"""
Regression tests for recipient binding (audit findings C2, H11, M4).

C2: the landing-page beacon identified the person by a plain `email` field
and accepted `submitted`, while its token is public by design (it sits in
the landing page). Anyone who received a simulation could read the token and
post "submitted" for any colleague. The beacon now identifies the recipient
only by GoPhish's per-recipient id (`rid` - random, unguessable, unique on
the GoPhish server), never accepts `submitted` (the signed webhook is the
only source for it), and answers the same way whether or not a rid is known.

H11: real GoPhish campaigns never created CampaignTarget rows (only the demo
seeder did), so the Tier-3 no-manager fallback never applied to real data.
Recipients are now recorded - with their rid - from the launch result, the
sync, and the signed webhook.

M4: webhook retries, sync + webhook overlap and repeated beacons stored
duplicate events.
"""
import json
import os
from datetime import datetime, timedelta, timezone
from itertools import count
from pathlib import Path

os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import app.db.base as base
base.engine = create_engine(
    "sqlite://", connect_args={"check_same_thread": False},
    poolclass=StaticPool, future=True)
base.SessionLocal.configure(bind=base.engine)

from app.main import app  # noqa: E402
from app.db import models as m  # noqa: E402
from app.db.base import init_db  # noqa: E402

BACKEND = Path(__file__).resolve().parents[2]
WEBHOOK = "/api/v1/integrations/gophish/webhook?tenant_id={}"
BEACON = "/api/v1/integrations/beacon/events?tenant_id={}"
_n = count(1)


@pytest.fixture(scope="module")
def client():
    init_db()
    return TestClient(app)


def _tenant(client):
    body = client.post("/api/v1/seed/synthetic",
                       json={"n_employees": 3, "n_campaigns": 1, "seed": 21}).json()
    u = next(u for u in body["demo_users"] if u["role"] == "org_admin")
    tok = client.post("/api/v1/auth/login", data={
        "username": u["email"], "password": u["password"]}).json()["access_token"]
    return body["tenant_id"], {"Authorization": f"Bearer {tok}"}


def _employee(client, tid, h, manager=True):
    i = next(_n)
    body = {"full_name": f"Person {i}", "email": f"person{i}@corp.test",
            "department": "Finance", "job_title": "Analyst"}
    if manager:
        body["manager_email"] = "boss@corp.test"
    r = client.post(f"/api/v1/tenants/{tid}/manage/employees", headers=h, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _campaign(client, tid, h, tier=2, vector="credential_harvest", ref=None):
    ref = ref or str(5000 + next(_n))
    r = client.post(f"/api/v1/tenants/{tid}/manage/campaigns", headers=h, json={
        "name": f"Campaign {ref}", "tier": tier, "attack_vector": vector,
        "status": "running", "external_ref": ref})
    assert r.status_code == 201, r.text
    return r.json()


def _setup(client, **kw):
    tid, h = _tenant(client)
    emp = _employee(client, tid, h, manager=kw.pop("manager", True))
    camp = _campaign(client, tid, h, **kw)
    return tid, h, emp, camp


def _webhook(client, tid, camp, emp, rid, message="Clicked Link",
             time="2027-01-10T12:00:00Z"):
    return client.post(WEBHOOK.format(tid), json={
        "campaign_id": int(camp["external_ref"]), "email": emp["email"],
        "time": time, "message": message,
        "details": json.dumps({"payload": {"rid": [rid]}})})


def _beacon(client, tid, rid, *events):
    return client.post(BEACON.format(tid), json={"rid": rid, "events": list(events)})


def _events(emp_id, kind=None):
    with Session(base.engine) as s:
        q = s.query(m.InteractionEvent).filter_by(employee_id=emp_id)
        if kind:
            q = q.filter_by(event_type=m.EventType(kind))
        return q.all()


def _target(camp_id, emp_id):
    with Session(base.engine) as s:
        return s.query(m.CampaignTarget).filter_by(
            campaign_id=camp_id, employee_id=emp_id).first()


# --- C2: the beacon is bound to a GoPhish recipient ----------------------
def test_beacon_no_longer_accepts_an_email(client):
    tid, _, emp, camp = _setup(client)
    r = client.post(BEACON.format(tid), json={
        "campaign_ref": camp["external_ref"], "email": emp["email"],
        "events": [{"type": "field_focus"}]})
    assert r.status_code == 422


def test_beacon_cannot_report_a_submission(client):
    tid, _, emp, camp = _setup(client)
    _webhook(client, tid, camp, emp, "subRid1")
    r = _beacon(client, tid, "subRid1", {"type": "submitted"})
    assert r.status_code == 422
    assert _events(emp["id"], "submitted") == []


def test_beacon_event_goes_to_the_recipient_its_rid_belongs_to(client):
    tid, _, emp, camp = _setup(client)
    assert _webhook(client, tid, camp, emp, "boundRid1").json()["status"] == "recorded"
    assert _target(camp["id"], emp["id"]).gophish_rid == "boundRid1"
    r = _beacon(client, tid, "boundRid1", {"type": "field_focus"})
    assert r.status_code == 202
    assert len(_events(emp["id"], "field_focus")) == 1


def test_knowing_a_colleagues_email_is_not_enough(client):
    tid, _, victim, camp = _setup(client)
    _webhook(client, tid, camp, victim, "victimRid")
    # the attacker can read the public token and knows the victim's email,
    # but has no way to learn the victim's random rid
    for guess in ("aaaaaaa", victim["email"].replace("@", "_").replace(".", "_")):
        _beacon(client, tid, guess, {"type": "field_focus"}, {"type": "typed_no_submit"})
    assert _events(victim["id"], "field_focus") == []
    assert _events(victim["id"], "typed_no_submit") == []


def test_beacon_answers_the_same_whether_or_not_a_rid_is_known(client):
    tid, _, emp, camp = _setup(client)
    _webhook(client, tid, camp, emp, "knownRid1")
    known = _beacon(client, tid, "knownRid1", {"type": "field_focus"})
    unknown = _beacon(client, tid, "nobodyRid", {"type": "field_focus"})
    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())


def test_beacon_before_gophish_reports_the_rid_is_applied_later(client):
    tid, _, emp, camp = _setup(client)
    # the landing page often loads before GoPhish's own webhook arrives
    _beacon(client, tid, "earlyRid1", {"type": "field_focus"}, {"type": "dwell", "seconds": 40})
    assert _events(emp["id"]) == []
    _webhook(client, tid, camp, emp, "earlyRid1")
    assert len(_events(emp["id"], "field_focus")) == 1
    assert [e.value for e in _events(emp["id"], "dwell")] == [40]
    with Session(base.engine) as s:
        assert s.query(m.BeaconPending).filter_by(gophish_rid="earlyRid1").count() == 0


def test_pending_beacon_events_expire_and_are_capped(client, monkeypatch):
    from app.integrations import beacon
    tid, _, _, _ = _setup(client)
    with Session(base.engine) as s:
        s.add(m.BeaconPending(tenant_id=tid, gophish_rid="staleRid", events=[{"type": "clicked"}],
                              received_at=datetime.now(timezone.utc) - timedelta(hours=25)))
        s.commit()
    monkeypatch.setattr(beacon, "PENDING_CAP_PER_TENANT", 2)
    for rid in ("capRid1", "capRid2", "capRid3"):
        assert _beacon(client, tid, rid, {"type": "clicked"}).status_code == 202
    with Session(base.engine) as s:
        rids = {p.gophish_rid for p in s.query(m.BeaconPending).filter_by(tenant_id=tid)}
    assert rids == {"capRid1", "capRid2"}          # stale one purged, cap held


# --- M4: nothing is stored twice ----------------------------------------
def test_repeated_beacon_flags_are_stored_once(client):
    tid, _, emp, camp = _setup(client)
    _webhook(client, tid, camp, emp, "repeatRid")
    for secs in (5, 40, 12):
        _beacon(client, tid, "repeatRid", {"type": "field_focus"}, {"type": "dwell", "seconds": secs})
    assert len(_events(emp["id"], "field_focus")) == 1
    assert max(e.value for e in _events(emp["id"], "dwell")) == 40
    assert len(_events(emp["id"], "dwell")) == 2      # 12 s added nothing new


def test_webhook_retry_is_not_recorded_twice(client):
    tid, _, emp, camp = _setup(client)
    first = _webhook(client, tid, camp, emp, "retryRid")
    again = _webhook(client, tid, camp, emp, "retryRid")
    assert first.json()["status"] == "recorded"
    assert again.json()["status"] == "duplicate"
    assert len(_events(emp["id"], "clicked")) == 1


def test_sync_after_the_webhook_does_not_duplicate_events(client, monkeypatch):
    from app.integrations import gophish_sync
    tid, _, emp, camp = _setup(client)
    _webhook(client, tid, camp, emp, "overlapRid", time="2027-01-11T09:30:00.123456789Z")
    monkeypatch.setattr(gophish_sync, "list_campaigns", lambda tenant: [{
        "id": int(camp["external_ref"]), "name": camp["name"],
        "results": [{"id": "overlapRid", "email": emp["email"]}],
        "timeline": [{"message": "Clicked Link", "email": emp["email"],
                      "time": "2027-01-11T09:30:00.123456789Z"}]}])
    s = base.SessionLocal()
    try:
        gophish_sync.sync_tenant(s, tid)
    finally:
        s.close()
    assert len(_events(emp["id"], "clicked")) == 1


# --- H11: real campaigns record their recipients -------------------------
def test_webhook_records_the_recipient_with_the_tier_3_fallback(client):
    tid, h, with_mgr, camp = _setup(client, tier=3)
    without_mgr = _employee(client, tid, h, manager=False)
    _webhook(client, tid, camp, with_mgr, "t3RidA")
    _webhook(client, tid, camp, without_mgr, "t3RidB")
    assert _target(camp["id"], with_mgr["id"]).effective_tier == 3
    # a Tier-3 lure impersonates the manager; with none on file it is Tier 2
    assert _target(camp["id"], without_mgr["id"]).effective_tier == 2


def test_sync_records_every_recipient_even_without_events(client, monkeypatch):
    from app.integrations import gophish_sync
    tid, h, emp, camp = _setup(client)
    quiet = _employee(client, tid, h)
    monkeypatch.setattr(gophish_sync, "list_campaigns", lambda tenant: [{
        "id": int(camp["external_ref"]), "name": camp["name"],
        "results": [{"id": "syncRidA", "email": emp["email"]},
                    {"id": "syncRidB", "email": quiet["email"].upper()}],
        "timeline": []}])
    s = base.SessionLocal()
    try:
        gophish_sync.sync_tenant(s, tid)
    finally:
        s.close()
    assert _target(camp["id"], emp["id"]).gophish_rid == "syncRidA"
    assert _target(camp["id"], quiet["id"]).gophish_rid == "syncRidB"


def test_launch_records_the_recipients_gophish_returns(client, monkeypatch):
    from app.api import routes_manage
    tid, h, emp, _ = _setup(client)
    monkeypatch.setattr(routes_manage._gpa, "list_pages", lambda tenant: [])
    monkeypatch.setattr(routes_manage._gpa, "create_campaign", lambda tenant, spec: {
        "id": 8801, "status": "In progress",
        "results": [{"id": "launchRid1", "email": emp["email"]}]})
    r = client.post(f"/api/v1/tenants/{tid}/manage/integration/gophish/campaigns/launch",
                    headers=h, json={"name": "Launch test", "template": "T", "page": "P",
                                     "smtp": "S", "group": "G", "url": "https://x.test",
                                     "tier": 2, "attack_vector": "credential_harvest",
                                     "authorized": True})
    assert r.status_code == 200, r.text
    t = _target(r.json()["local_campaign_id"], emp["id"])
    assert t is not None and t.gophish_rid == "launchRid1"


def test_gophish_campaigns_need_a_concrete_vector(client):
    # A GoPhish campaign sends one template and one landing page, so "mixed"
    # (a per-recipient random vector) only exists in the synthetic demo.
    tid, h = _tenant(client)
    base_url = f"/api/v1/tenants/{tid}/manage"
    r = client.post(f"{base_url}/campaigns", headers=h, json={
        "name": "Mixed linked", "tier": 2, "attack_vector": "mixed",
        "status": "running", "external_ref": "7100"})
    assert r.status_code == 422
    mixed = client.post(f"{base_url}/campaigns", headers=h, json={
        "name": "Mixed local", "tier": 2, "attack_vector": "mixed", "status": "draft"}).json()
    assert client.patch(f"{base_url}/campaigns/{mixed['id']}", headers=h,
                        json={"external_ref": "7101"}).status_code == 422
    assert client.post(f"/api/v1/tenants/{tid}/campaigns/{mixed['id']}/link", headers=h,
                       json={"external_ref": "7102"}).status_code == 422
    r = client.post(f"{base_url}/integration/gophish/campaigns/launch", headers=h, json={
        "name": "L", "template": "T", "page": "P", "smtp": "S", "group": "G",
        "url": "https://x.test", "attack_vector": "mixed", "authorized": True})
    assert r.status_code == 422


def test_legacy_mixed_linked_campaign_is_scored_concretely_and_flagged(client):
    tid, h, emp, _ = _setup(client)
    camp = client.post(f"/api/v1/tenants/{tid}/manage/campaigns", headers=h, json={
        "name": "Legacy mixed", "tier": 2, "attack_vector": "mixed", "status": "running"}).json()
    with Session(base.engine) as s:           # linked before the rule existed
        s.get(m.Campaign, camp["id"]).external_ref = "7200"
        s.commit()
    camp["external_ref"] = "7200"
    _webhook(client, tid, camp, emp, "legacyRid")
    assert _target(camp["id"], emp["id"]).assigned_vector == m.AttackVector.credential_harvest
    listed = {c["id"]: c for c in client.get(f"/api/v1/tenants/{tid}/manage/campaigns",
                                             headers=h).json()}
    assert listed[camp["id"]]["notice"]


# --- upgrade paths --------------------------------------------------------
def _db_at(tmp_path, monkeypatch, revision):
    from alembic import command
    from alembic.config import Config

    from app.config import settings
    url = f"sqlite:///{(tmp_path / 'upgrade.db').as_posix()}"
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    command.upgrade(cfg, revision)
    return cfg, create_engine(url, future=True)


def test_alembic_upgrade_adds_recipient_binding(tmp_path, monkeypatch):
    from alembic import command
    cfg, eng = _db_at(tmp_path, monkeypatch, "c9d0e1f2a3b4")
    command.upgrade(cfg, "head")
    insp = inspect(eng)
    assert "gophish_rid" in {c["name"] for c in insp.get_columns("campaign_targets")}
    assert "beacon_pending" in insp.get_table_names()


def test_startup_adds_recipient_binding_without_alembic(tmp_path, monkeypatch):
    from app.db.maintenance import ensure_recipient_binding
    _, eng = _db_at(tmp_path, monkeypatch, "c9d0e1f2a3b4")
    base.Base.metadata.create_all(bind=eng)   # what init_db() does first
    ensure_recipient_binding(eng)
    assert "gophish_rid" in {c["name"] for c in inspect(eng).get_columns("campaign_targets")}
    ensure_recipient_binding(eng)             # idempotent on every boot
