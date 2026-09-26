"""
Beacon ingestion (metadata-only, credential-rejecting) and trend endpoints.
"""
import json
import os

os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

import app.db.base as base

base.engine = create_engine(
    "sqlite://", connect_args={"check_same_thread": False},
    poolclass=StaticPool, future=True)
base.SessionLocal.configure(bind=base.engine)

from app.db import models as m  # noqa: E402
from app.db.base import init_db  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    init_db()
    return TestClient(app)


def _seed(client, **kw):
    return client.post("/api/v1/seed/synthetic",
                       json={"n_employees": 15, "n_campaigns": 3, "seed": 9, **kw}).json()


def _admin(client, body):
    u = next(u for u in body["demo_users"] if u["role"] == "org_admin")
    tok = client.post("/api/v1/auth/login",
                      data={"username": u["email"], "password": u["password"]}).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def _bind_recipient(client, tid, H, ref="gp-test-1", rid="ridTrend1"):
    """A GoPhish-linked campaign plus one recipient whose rid GoPhish has
    reported - via the signed webhook, as on a real first click. Returns
    (rid, employee). The beacon identifies people by that rid alone (C2)."""
    client.post(f"/api/v1/tenants/{tid}/manage/campaigns", headers=H, json={
        "name": f"Linked {ref}", "tier": 2, "attack_vector": "credential_harvest",
        "status": "running", "external_ref": ref})
    emp = client.get(f"/api/v1/tenants/{tid}/manage/employees", headers=H).json()[0]
    r = client.post(f"/api/v1/integrations/gophish/webhook?tenant_id={tid}", json={
        "campaign_id": ref, "email": emp["email"], "time": "2027-01-10T12:00:00Z",
        "message": "Clicked Link", "details": json.dumps({"payload": {"rid": [rid]}})})
    assert r.json()["status"] == "recorded", r.json()
    return rid, emp


def _events_of(emp_id):
    s = base.SessionLocal()
    try:
        return [(e.event_type.value, e.value) for e in
                s.query(m.InteractionEvent).filter_by(employee_id=emp_id)
                if (e.event_metadata or {}).get("source") in ("beacon", "gophish")]
    finally:
        s.close()


def test_beacon_records_metadata(client):
    body = _seed(client)
    tid = body["tenant_id"]
    H = _admin(client, body)
    rid, emp = _bind_recipient(client, tid, H)
    r = client.post(
        f"/api/v1/integrations/beacon/events?tenant_id={tid}",
        json={"rid": rid,
              "events": [{"type": "clicked"},
                         {"type": "field_focus"},
                         {"type": "dwell", "seconds": 22},
                         {"type": "typed_no_submit"}]})
    assert r.status_code == 202, r.text
    assert r.json() == {"status": "accepted"}
    # the click was already reported by GoPhish, so it is not stored twice;
    # the three landing-page signals are new - and only their metadata exists
    assert sorted(_events_of(emp["id"])) == [
        ("clicked", None), ("dwell", 22.0), ("field_focus", None), ("typed_no_submit", None)]


def test_beacon_rejects_credential_field(client):
    body = _seed(client, seed=10)
    tid = body["tenant_id"]
    H = _admin(client, body)
    rid, _ = _bind_recipient(client, tid, H, ref="gp-cred", rid="ridCred1")
    # a password field smuggled into an event -> 422 (extra field forbidden)
    r = client.post(
        f"/api/v1/integrations/beacon/events?tenant_id={tid}",
        json={"rid": rid, "events": [{"type": "field_focus", "password": "hunter2"}]})
    assert r.status_code == 422

    # a non-dwell event carrying a scalar -> rejected
    r2 = client.post(
        f"/api/v1/integrations/beacon/events?tenant_id={tid}",
        json={"rid": rid, "events": [{"type": "field_focus", "seconds": 5}]})
    assert r2.status_code == 422

    # an unknown event type -> rejected
    r3 = client.post(
        f"/api/v1/integrations/beacon/events?tenant_id={tid}",
        json={"rid": rid, "events": [{"type": "keylog"}]})
    assert r3.status_code == 422

    # top-level credential-looking key -> rejected by defence-in-depth scan
    r4 = client.post(
        f"/api/v1/integrations/beacon/events?tenant_id={tid}",
        json={"rid": rid, "otp": "123456", "events": [{"type": "clicked"}]})
    assert r4.status_code == 422


def test_beacon_unknown_rid_gets_the_same_answer(client):
    # The endpoint is public (its token sits in the landing page), so it must
    # not reveal which recipients exist: an unknown rid is answered exactly
    # like a known one, and nothing is recorded for anyone.
    body = _seed(client, seed=11)
    tid = body["tenant_id"]
    r = client.post(
        f"/api/v1/integrations/beacon/events?tenant_id={tid}",
        json={"rid": "ghostRid", "events": [{"type": "clicked"}]})
    assert r.status_code == 202 and r.json() == {"status": "accepted"}


def test_org_and_employee_trend(client):
    body = _seed(client, seed=12)
    tid = body["tenant_id"]
    H = _admin(client, body)
    client.post(f"/api/v1/tenants/{tid}/recompute", headers=H)

    ot = client.get(f"/api/v1/tenants/{tid}/dashboard/trend?weeks=6", headers=H)
    assert ot.status_code == 200
    pts = ot.json()["points"]
    assert len(pts) == 6
    assert pts[0]["date"] <= pts[-1]["date"]          # oldest -> newest
    assert all("mean_hrs" in p for p in pts)

    emp = client.get(f"/api/v1/tenants/{tid}/dashboard/employees", headers=H).json()[0]
    et = client.get(
        f"/api/v1/tenants/{tid}/dashboard/employees/{emp['employee_id']}/trend?weeks=6",
        headers=H)
    assert et.status_code == 200
    ep = et.json()["points"]
    assert len(ep) == 6 and all(0 <= p["hrs"] <= 100 for p in ep)
    # most recent trend point should agree with the stored headline HRS
    assert abs(ep[-1]["hrs"] - emp["hrs"]) < 0.05


def _count_queries(fn):
    from sqlalchemy import event
    n = [0]

    def _one(*_a, **_k):
        n[0] += 1
    event.listen(base.engine, "before_cursor_execute", _one)
    try:
        fn()
    finally:
        event.remove(base.engine, "before_cursor_execute", _one)
    return n[0]


def test_trend_cost_does_not_grow_with_the_number_of_points(client):
    """Audit H17: every trend point used to re-read and re-score the whole
    tenant - up to 52 times in one request. The tenant is read once now."""
    body = _seed(client, seed=21)
    tid = body["tenant_id"]
    H = _admin(client, body)
    emp = client.get(f"/api/v1/tenants/{tid}/manage/employees", headers=H).json()[0]
    for path in ("trend", f"employees/{emp['id']}/trend"):
        url = f"/api/v1/tenants/{tid}/dashboard/{path}"
        few = _count_queries(lambda url=url: client.get(url + "?weeks=2", headers=H))
        many = _count_queries(lambda url=url: client.get(url + "?weeks=40", headers=H))
        assert many == few, (path, few, many)


def test_trend_points_only_count_what_had_happened_by_then(client):
    """N4: a past trend point also counted campaigns that happened after it
    - at full weight, as their age clamps to zero - so a failure from
    yesterday showed up weeks back and the line wasn't history."""
    from datetime import datetime, timedelta, timezone
    body = _seed(client, seed=33)
    tid = body["tenant_id"]
    H = _admin(client, body)
    client.post(f"/api/v1/tenants/{tid}/recompute", headers=H)
    emp = client.get(f"/api/v1/tenants/{tid}/dashboard/employees?sort=hrs&order=asc",
                     headers=H).json()[0]
    url = f"/api/v1/tenants/{tid}/dashboard/employees/{emp['employee_id']}/trend?weeks=6"
    before = client.get(url, headers=H).json()["points"]

    when = datetime.now(timezone.utc) - timedelta(days=1)
    s = base.SessionLocal()
    try:
        camp = m.Campaign(tenant_id=tid, name="Yesterday", tier=3,
                          attack_vector=m.AttackVector.credential_harvest,
                          status=m.CampaignStatus.completed, created_at=when)
        s.add(camp)
        s.flush()
        for et in ("opened", "clicked", "submitted"):
            s.add(m.InteractionEvent(tenant_id=tid, campaign_id=camp.id,
                                     employee_id=emp["employee_id"],
                                     event_type=m.EventType(et), occurred_at=when))
        s.commit()
    finally:
        s.close()

    after = client.get(url, headers=H).json()["points"]
    assert [p["date"] for p in after] == [p["date"] for p in before]
    assert after[:-1] == before[:-1]             # every point before yesterday
    assert after[-1]["hrs"] > before[-1]["hrs"]  # today's point has the failure


def test_an_employee_trend_scores_only_that_employee(client, monkeypatch):
    """Database review: one person's trend loaded and scored the whole tenant
    at every point. Each person is scored on their own, so it loads them
    only - one score per point."""
    from app.scoring import service
    body = _seed(client, seed=44)
    tid = body["tenant_id"]
    H = _admin(client, body)
    emp = client.get(f"/api/v1/tenants/{tid}/manage/employees", headers=H).json()[0]
    calls = []
    real = service.score_employee
    monkeypatch.setattr(service, "score_employee",
                        lambda *a, **k: calls.append(1) or real(*a, **k))
    r = client.get(f"/api/v1/tenants/{tid}/dashboard/employees/{emp['id']}/trend?weeks=4",
                   headers=H)
    assert r.status_code == 200 and len(r.json()["points"]) == 4
    assert len(calls) == 4
