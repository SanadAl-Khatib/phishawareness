"""
Regression tests for people leaving or being renamed in the directory
(audit finding M6).

Directory sync only ever added or updated people: someone who left stayed
in the roster, in the scores and in GoPhish targeting forever, and a changed
email address became a second person with none of the first one's history.
Departed people are now marked inactive (history kept, hidden from scores,
dashboards, targeting and the portal), matched by the directory's own
stable id so a rename updates the same record.
"""
import os

os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import app.db.base as base

base.engine = create_engine(
    "sqlite://", connect_args={"check_same_thread": False},
    poolclass=StaticPool, future=True)
base.SessionLocal.configure(bind=base.engine)

from app.config import settings  # noqa: E402
from app.db import models as m  # noqa: E402
from app.db.base import init_db  # noqa: E402
from app.integrations import entra, ldap_dir  # noqa: E402
from app.integrations import gophish_admin as gpa  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    init_db()
    return TestClient(app)


@pytest.fixture
def org(client):
    body = client.post("/api/v1/seed/synthetic",
                       json={"n_employees": 5, "n_campaigns": 1, "seed": 31}).json()
    u = next(u for u in body["demo_users"] if u["role"] == "org_admin")
    tok = client.post("/api/v1/auth/login", data={
        "username": u["email"], "password": u["password"]}).json()["access_token"]
    return body["tenant_id"], {"Authorization": f"Bearer {tok}"}


def _people(*rows):
    """Entra users: (object id, email[, enabled])."""
    return [{"id": r[0], "displayName": r[1].split("@")[0].title(), "mail": r[1],
             "department": "Ops", "jobTitle": "Analyst",
             "accountEnabled": r[2] if len(r) > 2 else True} for r in rows]


def _sync(client, org, monkeypatch, users):
    tid, h = org
    monkeypatch.setattr(entra, "fetch_users", lambda tenant, limit=None: users)
    r = client.post(f"/api/v1/tenants/{tid}/manage/integration/entra/sync", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _emp(tid, email):
    with Session(base.engine) as s:
        return s.query(m.Employee).filter_by(tenant_id=tid, email=email).one_or_none()


def _others_active(tid):
    """The synthetic roster - never synced from a directory."""
    with Session(base.engine) as s:
        return all(e.active for e in s.query(m.Employee).filter_by(tenant_id=tid)
                   if e.directory_id is None)


def test_people_gone_from_the_directory_become_inactive(client, org, monkeypatch):
    tid, _ = org
    _sync(client, org, monkeypatch, _people(("o1", "ann@acme.io"), ("o2", "bob@acme.io")))
    out = _sync(client, org, monkeypatch, _people(("o1", "ann@acme.io")))
    assert out["deactivated"] == 1
    bob = _emp(tid, "bob@acme.io")
    assert bob.active is False and bob.deactivated_at is not None
    assert _emp(tid, "ann@acme.io").active is True
    assert _others_active(tid)                     # CSV/manual people are never touched

    out = _sync(client, org, monkeypatch, _people(("o1", "ann@acme.io"), ("o2", "bob@acme.io")))
    assert out["reactivated"] == 1
    bob = _emp(tid, "bob@acme.io")
    assert bob.active is True and bob.deactivated_at is None


def test_a_disabled_account_counts_as_departed(client, org, monkeypatch):
    tid, _ = org
    _sync(client, org, monkeypatch, _people(("o5", "cat@acme.io"), ("o6", "dan@acme.io")))
    _sync(client, org, monkeypatch, _people(("o5", "cat@acme.io"), ("o6", "dan@acme.io", False)))
    assert _emp(tid, "dan@acme.io").active is False
    _sync(client, org, monkeypatch, _people(("o7", "eve@acme.io", False)))
    assert _emp(tid, "eve@acme.io") is None        # never added only to be hidden


def test_an_empty_directory_answer_deactivates_nobody(client, org, monkeypatch):
    tid, _ = org
    _sync(client, org, monkeypatch, _people(("o8", "fay@acme.io")))
    assert _sync(client, org, monkeypatch, [])["deactivated"] == 0
    assert _emp(tid, "fay@acme.io").active is True


def test_a_renamed_address_keeps_the_same_person(client, org, monkeypatch):
    tid, _ = org
    _sync(client, org, monkeypatch, _people(("o9", "gus@acme.io")))
    gus = _emp(tid, "gus@acme.io")
    with Session(base.engine) as s:
        camp = s.query(m.Campaign).filter_by(tenant_id=tid).first()
        s.add(m.InteractionEvent(tenant_id=tid, campaign_id=camp.id, employee_id=gus.id,
                                 event_type=m.EventType.clicked))
        s.commit()
    out = _sync(client, org, monkeypatch, _people(("o9", "gus.new@acme.io")))
    assert out["renamed"] == 1 and out["created"] == 0
    assert _emp(tid, "gus@acme.io") is None
    renamed = _emp(tid, "gus.new@acme.io")
    assert renamed.id == gus.id
    with Session(base.engine) as s:
        assert s.query(m.InteractionEvent).filter_by(employee_id=gus.id).count() == 1


def test_inactive_people_are_hidden_but_not_deleted(client, org, monkeypatch):
    tid, h = org
    _sync(client, org, monkeypatch, _people(("p1", "hal@acme.io"), ("p2", "ivy@acme.io")))
    _sync(client, org, monkeypatch, _people(("p1", "hal@acme.io")))
    ivy = _emp(tid, "ivy@acme.io")
    assert client.post(f"/api/v1/tenants/{tid}/recompute", headers=h).status_code == 200
    with Session(base.engine) as s:
        assert s.query(m.EmployeeScoreRow).filter_by(employee_id=ivy.id).count() == 0
        t = s.get(m.Tenant, tid)
        t.portal_service_token, t.gophish_api_key = "portal-tok", "gp-key"
        s.commit()

    board = client.get(f"/api/v1/tenants/{tid}/dashboard/employees", headers=h).json()
    assert ivy.id not in str(board)
    portal = client.get(f"/api/v1/tenants/{tid}/portal/employees",
                        headers={"X-Portal-Token": "portal-tok"}).json()
    assert "ivy@acme.io" not in {e["email"] for e in portal}
    export = client.get(f"/api/v1/tenants/{tid}/manage/export/employees.csv", headers=h).text
    assert "ivy@acme.io" not in export

    pushed = {}
    monkeypatch.setattr(settings, "INTEGRATION_HOST_ALLOWLIST", "*")
    monkeypatch.setattr(gpa, "_request", lambda b, k, method, path, body=None, verify=True:
                        pushed.update(body or {}) or ([] if method == "GET" else {"id": 1}))
    assert client.post(f"/api/v1/tenants/{tid}/manage/integration/gophish/groups/from-roster",
                       headers=h, json={"name": "Everyone"}).status_code == 200
    assert "ivy@acme.io" not in {t["email"] for t in pushed["targets"]}

    roster = {e["email"]: e for e in client.get(
        f"/api/v1/tenants/{tid}/manage/employees", headers=h).json()}
    assert roster["ivy@acme.io"]["active"] is False          # still in Manage
    r = client.patch(f"/api/v1/tenants/{tid}/manage/employees/{ivy.id}", headers=h,
                     json={"active": True})
    assert r.status_code == 200 and r.json()["active"] is True


def test_ldap_reads_the_object_guid_and_disabled_flag():
    row = ldap_dir._map({"mail": "jo@corp.local", "displayName": "Jo",
                         "objectGUID": b"\x01\x02\xab", "userAccountControl": 514})
    assert row["directory_id"] == "0102ab" and row["enabled"] is False
    row = ldap_dir._map({"mail": "kim@corp.local", "objectGUID": "{1234-abcd}",
                         "userAccountControl": "512"})
    assert row["directory_id"] == "{1234-abcd}" and row["enabled"] is True


# --- review follow-ups -------------------------------------------------------
def _ldap_sync(client, org, monkeypatch, rows):
    tid, h = org
    monkeypatch.setattr(ldap_dir, "fetch_users", lambda tenant, limit=None: rows)
    r = client.post(f"/api/v1/tenants/{tid}/manage/integration/ldap/sync", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _connect_both(tid):
    with Session(base.engine) as s:
        t = s.get(m.Tenant, tid)
        t.entra_tenant_id, t.entra_client_id, t.entra_client_secret = "dir", "app", "sec"
        t.ldap_uri, t.ldap_bind_dn = "ldaps://dc.corp.local", "cn=svc"
        t.ldap_bind_password, t.ldap_base_dn = "pw", "dc=corp"
        s.commit()


def test_a_person_in_both_directories_stays_active(client, org, monkeypatch):
    tid, _ = org
    _connect_both(tid)                                  # both directories in use
    _sync(client, org, monkeypatch, _people(("r1", "ann@acme.io")))
    ad = [{"mail": "ann@acme.io", "displayName": "Ann", "objectGUID": "g-ann",
           "userAccountControl": 512}]
    out = _ldap_sync(client, org, monkeypatch, ad)
    assert out["conflicts"] == 0 and out["deactivated"] == 0
    _ldap_sync(client, org, monkeypatch, ad)
    _sync(client, org, monkeypatch, _people(("r1", "ann@acme.io")))
    assert _emp(tid, "ann@acme.io").active is True
    _ldap_sync(client, org, monkeypatch, [])                # LDAP never owned Ann
    _ldap_sync(client, org, monkeypatch, [{"mail": "x@corp.local", "objectGUID": "g-x"}])
    assert _emp(tid, "ann@acme.io").active is True


def test_a_recreated_account_is_the_same_person(client, org, monkeypatch):
    tid, _ = org
    _sync(client, org, monkeypatch, _people(("r2", "zoe@acme.io")))
    zoe = _emp(tid, "zoe@acme.io")
    out = _sync(client, org, monkeypatch, _people(("r2-new", "zoe@acme.io")))
    assert out["conflicts"] == 0 and out["deactivated"] == 0 and out["created"] == 0
    again = _emp(tid, "zoe@acme.io")
    assert again.id == zoe.id and again.active is True


def test_new_people_are_not_counted_as_reactivated(client, org, monkeypatch):
    out = _sync(client, org, monkeypatch, _people(("r3", "new@acme.io")))
    assert out["created"] == 1 and out["reactivated"] == 0


def test_gophish_follows_a_renamed_recipient_by_rid(client, org, monkeypatch):
    import json

    from app.integrations import gophish_sync
    tid, _ = org
    _sync(client, org, monkeypatch, _people(("r4", "gus@acme.io")))
    gus = _emp(tid, "gus@acme.io")
    with Session(base.engine) as s:
        camp = m.Campaign(tenant_id=tid, name="Linked", tier=2,
                          attack_vector=m.AttackVector.credential_harvest,
                          status=m.CampaignStatus.running, external_ref="8800")
        s.add(camp)
        s.flush()
        s.add(m.CampaignTarget(tenant_id=tid, campaign_id=camp.id, employee_id=gus.id,
                               assigned_vector=m.AttackVector.credential_harvest,
                               effective_tier=2, gophish_rid="rid-gus"))
        s.commit()
        camp_id = camp.id
    _sync(client, org, monkeypatch, _people(("r4", "gus.new@acme.io")))   # renamed

    # GoPhish still knows the old address; the rid says who it is
    monkeypatch.setattr(gophish_sync, "list_campaigns", lambda tenant: [{
        "id": 8800, "name": "Linked", "results": [{"id": "rid-gus", "email": "gus@acme.io"}],
        "timeline": [{"email": "gus@acme.io", "message": "Clicked Link",
                      "time": "2027-01-02T00:00:00Z"}]}])
    with Session(base.engine) as s:
        out = gophish_sync.sync_tenant(s, tid)
    assert out["employees_created"] == 0
    assert _emp(tid, "gus@acme.io") is None
    r = client.post(f"/api/v1/integrations/gophish/webhook?tenant_id={tid}", json={
        "campaign_id": 8800, "email": "gus@acme.io", "message": "Email Opened",
        "time": "2027-01-02T00:05:00Z",
        "details": json.dumps({"payload": {"rid": ["rid-gus"]}})})
    assert r.json().get("status") == "recorded", r.text
    with Session(base.engine) as s:
        kinds = {e.event_type.value for e in s.query(m.InteractionEvent).filter_by(
            campaign_id=camp_id, employee_id=gus.id)}
    assert kinds == {"clicked", "opened"}


def test_a_launch_refuses_a_group_that_still_holds_departed_people(client, org, monkeypatch):
    tid, h = org
    _sync(client, org, monkeypatch, _people(("s1", "kay@acme.io"), ("s2", "lee@acme.io")))
    _sync(client, org, monkeypatch, _people(("s1", "kay@acme.io")))          # Lee left
    with Session(base.engine) as s:
        s.get(m.Tenant, tid).gophish_api_key = "gp-key"
        s.commit()
    monkeypatch.setattr(settings, "INTEGRATION_HOST_ALLOWLIST", "*")
    created = []

    def fake(b, k, method, path, body=None, verify=True):
        if path == "/api/groups/":
            return [{"name": "Old list", "targets": [{"email": "KAY@acme.io"},
                                                     {"email": "lee@acme.io"}]}]
        if method == "POST":
            created.append(body)
            return {"id": 9100, "results": []}
        return []
    monkeypatch.setattr(gpa, "_request", fake)
    r = client.post(f"/api/v1/tenants/{tid}/manage/integration/gophish/campaigns/launch",
                    headers=h, json={"name": "Q", "template": "T", "page": "P", "smtp": "S",
                                     "group": "Old list", "url": "https://x.test",
                                     "authorized": True})
    assert r.status_code == 409 and "left" in r.json()["detail"] and created == []


def test_the_portal_can_tell_a_departed_person(client, org, monkeypatch):
    tid, _ = org
    _sync(client, org, monkeypatch, _people(("t1", "mo@acme.io"), ("t2", "ned@acme.io")))
    _sync(client, org, monkeypatch, _people(("t1", "mo@acme.io")))
    with Session(base.engine) as s:
        s.get(m.Tenant, tid).portal_service_token = "portal-tok"
        s.commit()
    r = client.get(f"/api/v1/tenants/{tid}/portal/employees/by-email",
                   params={"email": "ned@acme.io"}, headers={"X-Portal-Token": "portal-tok"})
    assert r.status_code == 200 and r.json()["active"] is False



def test_a_new_directory_takes_over_from_one_no_longer_used(client, org, monkeypatch):
    # moving from LDAP to Entra: LDAP never syncs again, so Entra must own
    # (and be able to deactivate) the people LDAP brought in
    tid, _ = org
    ad = [{"mail": "amy@acme.io", "objectGUID": "g-amy"},
          {"mail": "ben@acme.io", "objectGUID": "g-ben"}]
    _ldap_sync(client, org, monkeypatch, ad)
    _sync(client, org, monkeypatch, _people(("e-amy", "amy@acme.io"), ("e-ben", "ben@acme.io")))
    out = _sync(client, org, monkeypatch, _people(("e-amy", "amy@acme.io")))
    assert out["deactivated"] == 1 and _emp(tid, "ben@acme.io").active is False
