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

from app.db import models as m  # noqa: E402
from app.db.base import init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.tests.accounts import login, make_user, seed_headers  # noqa: E402
from app.tests.legacy import boot_like_the_old_startup  # noqa: E402

BACKEND = Path(__file__).resolve().parents[2]
WEBHOOK = "/api/v1/integrations/gophish/webhook?tenant_id={}"
BEACON = "/api/v1/integrations/beacon/events?tenant_id={}"
_n = count(1)


@pytest.fixture(scope="module")
def client():
    init_db()
    return TestClient(app)


def _tenant(client):
    body = client.post("/api/v1/seed/synthetic", headers=seed_headers(),
                       json={"n_employees": 3, "n_campaigns": 1, "seed": 21}).json()
    u = make_user(body["tenant_id"], "org_admin")
    tok = login(client, u)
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



def test_sync_after_the_webhook_matches_times_with_an_offset(client, monkeypatch):
    """M8: GoPhish may report local times with an offset. SQLite has no
    time-zone type and the offset used to be dropped on the way in, so the
    stored wall time never matched the sync's UTC key and every sync added
    the event again. Times are stored as UTC now, whatever the offset."""
    from app.integrations import gophish_sync
    tid, _, emp, camp = _setup(client)
    _webhook(client, tid, camp, emp, "offsetRid", time="2027-01-11T11:30:00+02:00")
    monkeypatch.setattr(gophish_sync, "list_campaigns", lambda tenant: [{
        "id": int(camp["external_ref"]), "name": camp["name"],
        "results": [{"id": "offsetRid", "email": emp["email"]}],
        "timeline": [{"message": "Clicked Link", "email": emp["email"],
                      "time": "2027-01-11T11:30:00+02:00"}]}])
    for _ in range(2):
        s = base.SessionLocal()
        try:
            gophish_sync.sync_tenant(s, tid)
        finally:
            s.close()
    clicks = _events(emp["id"], "clicked")
    assert len(clicks) == 1
    assert clicks[0].occurred_at == datetime(2027, 1, 11, 9, 30, tzinfo=timezone.utc)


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
    from app.integrations import gophish_admin
    tid, h, emp, _ = _setup(client)
    monkeypatch.setattr(gophish_admin, "list_pages", lambda tenant: [])
    monkeypatch.setattr(gophish_admin, "create_campaign", lambda tenant, spec: {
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


# --- follow-ups from the Phase 2b security review ------------------------
def test_repeated_beacons_for_one_unknown_rid_share_one_pending_row(client):
    # Unbounded inserts per batch let one public-token holder fill the queue
    # with a single rid; one row per rid, merged, bounds that.
    tid, _, emp, camp = _setup(client)
    for secs in (5, 30, 12):
        _beacon(client, tid, "sameRid", {"type": "field_focus"}, {"type": "dwell", "seconds": secs})
    with Session(base.engine) as s:
        rows = s.query(m.BeaconPending).filter_by(tenant_id=tid, gophish_rid="sameRid").all()
        assert len(rows) == 1
        kinds = sorted(e["type"] for e in rows[0].events)
        longest = max(e["seconds"] for e in rows[0].events if e["type"] == "dwell")
    assert (kinds, longest) == (["dwell", "field_focus"], 30)
    _webhook(client, tid, camp, emp, "sameRid")          # ...and they still land
    assert len(_events(emp["id"], "field_focus")) == 1
    assert [e.value for e in _events(emp["id"], "dwell")] == [30]


def test_duplicate_webhook_is_logged(client, monkeypatch):
    # "one event, one row" must not hide a dropped event without a trace
    from app.integrations import gophish_webhook
    seen = []
    monkeypatch.setattr(gophish_webhook.log, "info", lambda msg, *a: seen.append(msg % a))
    tid, _, emp, camp = _setup(client)
    _webhook(client, tid, camp, emp, "logRid")
    _webhook(client, tid, camp, emp, "logRid")
    assert any("duplicate" in line for line in seen)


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


def _booted_without_alembic(tmp_path, monkeypatch):
    """A database at the previous head that the app then booted once without
    Alembic (docker-compose's default): init_db's create_all + ensure_* ran -
    as they were then (frozen), not from today's models."""
    cfg, eng = _db_at(tmp_path, monkeypatch, "b8c9d0e1f2a3")
    boot_like_the_old_startup(eng)
    return cfg, eng


def test_a_database_booted_without_alembic_can_upgrade_with_it(tmp_path, monkeypatch):
    # The startup helpers and the migrations must build the SAME objects: they
    # used to create unique indexes named like the migrations' unique
    # constraints, so Postgres refused the upgrade and SQLite drifted.
    from alembic import command
    cfg, eng = _booted_without_alembic(tmp_path, monkeypatch)
    command.upgrade(cfg, "head")
    command.check(cfg)                        # models == database, or it raises
    ix = {i["name"] for t in ("interaction_events", "beacon_pending")
          for i in inspect(eng).get_indexes(t)}
    assert {"ix_interaction_events_dedupe", "ix_beacon_pending_tenant_received"} <= ix
    command.downgrade(cfg, "b8c9d0e1f2a3")    # and it comes back down cleanly


def test_a_database_booted_without_alembic_can_be_stamped(tmp_path, monkeypatch):
    from alembic import command

    from app.db.legacy_schema import LEGACY_BASELINE
    cfg, _ = _booted_without_alembic(tmp_path, monkeypatch)
    command.stamp(cfg, LEGACY_BASELINE)       # the schema that startup built
    command.upgrade(cfg, "head")              # and every later migration applies
    command.check(cfg)


# --- code review: edits and re-links must reach the score ---------------
def test_editing_a_linked_campaign_rescores_its_recipients(client):
    # The sync links campaigns with default tier/vector, which Edit in Manage changes;
    # recipient rows must not freeze those defaults into the score.
    from app.scoring.service import score_tenant_from_db
    tid, h, emp, camp = _setup(client, tier=2)
    _webhook(client, tid, camp, emp, "editRid")
    r = client.patch(f"/api/v1/tenants/{tid}/manage/campaigns/{camp['id']}", headers=h,
                     json={"tier": 3, "attack_vector": "attachment_download"})
    assert r.status_code == 200, r.text
    s = base.SessionLocal()
    try:
        _, scores = score_tenant_from_db(s, tid)
    finally:
        s.close()
    cs = next(c for e, c in scores if e == emp["id"] and c.campaign_id == camp["id"])
    assert (cs.tier, cs.vector) == (3, "attachment_download")


def test_relinking_a_campaign_rebinds_its_recipients(client):
    tid, h, emp, camp = _setup(client)
    _webhook(client, tid, camp, emp, "oldRid1")
    assert client.patch(f"/api/v1/tenants/{tid}/manage/campaigns/{camp['id']}", headers=h,
                        json={"external_ref": "9901"}).status_code == 200
    camp["external_ref"] = "9901"
    _webhook(client, tid, camp, emp, "newRid1")
    assert _target(camp["id"], emp["id"]).gophish_rid == "newRid1"
    _beacon(client, tid, "newRid1", {"type": "field_focus"})
    assert len(_events(emp["id"], "field_focus")) == 1


# --- DB review: concurrency and bulk writes -------------------------------
def test_upsert_recipient_tolerates_a_concurrent_insert(client, monkeypatch):
    # Two first events for one recipient at once (open + click webhooks, or a
    # webhook during a sync): both look, find nothing, both insert. The loser
    # must pick up the winner's row, not fail on the uniqueness rule.
    from app.integrations import recipients
    _, _, emp, camp = _setup(client)
    s = base.SessionLocal()
    try:
        campaign, employee = s.get(m.Campaign, camp["id"]), s.get(m.Employee, emp["id"])
        recipients.upsert_recipient(s, campaign, employee, "raceRid")    # the winner
        s.commit()
        monkeypatch.setattr(recipients, "_find_target", lambda db, c, e: None)
        target = recipients.upsert_recipient(s, campaign, employee, "raceRid")
        s.commit()
        assert target.employee_id == emp["id"] and target.gophish_rid == "raceRid"
    finally:
        s.close()
    with Session(base.engine) as check:
        assert check.query(m.CampaignTarget).filter_by(campaign_id=camp["id"]).count() == 1


def test_sync_does_not_issue_statements_per_recipient(client, monkeypatch):
    # A sync used to flush per recipient, holding SQLite's write lock for the
    # whole loop so concurrent webhooks failed with "database is locked".
    from sqlalchemy import event

    from app.integrations import gophish_sync
    tid, _, _, camp = _setup(client)
    n = 150
    results = [{"id": f"bulkRid{i}", "email": f"bulk{i}@corp.test"} for i in range(n)]
    timeline = [{"message": "Clicked Link", "email": r["email"],
                 "time": "2027-01-12T10:00:00Z"} for r in results]
    monkeypatch.setattr(gophish_sync, "list_campaigns", lambda tenant: [{
        "id": int(camp["external_ref"]), "name": camp["name"],
        "results": results, "timeline": timeline}])
    statements = []
    listener = lambda *a, **k: statements.append(1)      # noqa: E731
    event.listen(base.engine, "before_cursor_execute", listener)
    try:
        s = base.SessionLocal()
        try:
            out = gophish_sync.sync_tenant(s, tid)
        finally:
            s.close()
    finally:
        event.remove(base.engine, "before_cursor_execute", listener)
    assert out["events_ingested"] == n
    assert len(statements) < 40, len(statements)     # a fixed handful, not ~16 per recipient
    with Session(base.engine) as check:
        assert check.query(m.CampaignTarget).filter_by(campaign_id=camp["id"]).count() == n


def test_startup_adds_recipient_binding_without_alembic(tmp_path, monkeypatch):
    from app.db import legacy_schema
    from app.db.maintenance import ensure_recipient_binding
    _, eng = _db_at(tmp_path, monkeypatch, "c9d0e1f2a3b4")
    legacy_schema.metadata.create_all(bind=eng)   # what init_db() did first then
    ensure_recipient_binding(eng)
    assert "gophish_rid" in {c["name"] for c in inspect(eng).get_columns("campaign_targets")}
    ensure_recipient_binding(eng)             # idempotent on every boot
