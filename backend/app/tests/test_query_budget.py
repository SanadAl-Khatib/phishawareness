"""
Query budgets (audit M7): lists and syncs must not run one query per row.

Each test measures the same request against a small and a larger data set
and requires the number of SELECTs to stay the same.
"""
import os
from datetime import datetime, timedelta, timezone

os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.pool import StaticPool

import app.db.base as base

base.engine = create_engine(
    "sqlite://", connect_args={"check_same_thread": False},
    poolclass=StaticPool, future=True)
base.SessionLocal.configure(bind=base.engine)

from app.db import models as m  # noqa: E402
from app.db.base import init_db  # noqa: E402
from app.integrations import entra  # noqa: E402
from app.main import app  # noqa: E402
from app.tests.accounts import login, make_user, seed_headers  # noqa: E402


@pytest.fixture(scope="module")
def client():
    init_db()
    return TestClient(app)


def _org(client, **kw):
    body = client.post("/api/v1/seed/synthetic", headers=seed_headers(),
                       json={"n_employees": 12, "n_campaigns": 2, "seed": 41, **kw}).json()
    u = make_user(body["tenant_id"], "org_admin")
    tok = login(client, u)
    return body["tenant_id"], {"Authorization": f"Bearer {tok}"}


def _selects(fn):
    n = [0]

    def _one(_conn, _cur, statement, *_a, **_k):
        if statement.lstrip().upper().startswith("SELECT"):
            n[0] += 1
    event.listen(base.engine, "before_cursor_execute", _one)
    try:
        fn()
    finally:
        event.remove(base.engine, "before_cursor_execute", _one)
    return n[0]


@pytest.mark.parametrize("path", ["dashboard/campaigns", "manage/campaigns"])
def test_campaign_lists_cost_the_same_for_more_campaigns(client, path):
    small, big = _org(client, n_campaigns=2), _org(client, n_campaigns=9)
    cost = []
    for tid, h in (small, big):
        url = f"/api/v1/tenants/{tid}/{path}"
        assert len(client.get(url, headers=h).json()) in (2, 9)
        cost.append(_selects(lambda url=url, h=h: client.get(url, headers=h)))
    assert cost[0] == cost[1], cost


def _directory(n):
    return [{"id": f"obj-{i}", "displayName": f"Person {i}", "mail": f"p{i}@dir.test",
             "department": "Ops", "jobTitle": "Analyst", "accountEnabled": True}
            for i in range(n)]


def test_directory_sync_costs_the_same_for_more_people(client, monkeypatch):
    cost = []
    for n in (3, 25):
        tid, h = _org(client)
        users = _directory(n)
        monkeypatch.setattr(entra, "fetch_users", lambda tenant, limit=None, u=users: u)
        url = f"/api/v1/tenants/{tid}/manage/integration/entra/sync"
        cost.append(_selects(lambda url=url, h=h: client.post(url, headers=h)))
        with base.SessionLocal() as s:     # and it did its job
            assert s.query(m.Employee).filter(m.Employee.tenant_id == tid,
                                              m.Employee.email.like("%@dir.test")).count() == n
    assert cost[0] == cost[1], cost


def test_directory_sync_still_merges_a_repeated_address(client, monkeypatch):
    """Two directory rows with one address (different ids) are one person -
    the page's own earlier row must be seen without a query per row."""
    tid, h = _org(client)
    users = _directory(2)
    users[1]["mail"] = users[0]["mail"].upper()
    monkeypatch.setattr(entra, "fetch_users", lambda tenant, limit=None: users)
    r = client.post(f"/api/v1/tenants/{tid}/manage/integration/entra/sync", headers=h)
    assert r.status_code == 200, r.text
    with base.SessionLocal() as s:
        assert s.query(m.Employee).filter_by(tenant_id=tid, email="p0@dir.test").count() == 1


def test_integration_status_counts_by_source_and_window(client):
    """Pins the health numbers before they moved from Python loops into SQL."""
    tid, h = _org(client, n_campaigns=1)
    now = datetime.now(timezone.utc)
    with base.SessionLocal() as s:
        seeded = s.query(m.InteractionEvent).filter_by(tenant_id=tid).count()
        camp = s.query(m.Campaign).filter_by(tenant_id=tid).first()
        emp = s.query(m.Employee).filter_by(tenant_id=tid).first()

        def add(etype, ago, meta):
            s.add(m.InteractionEvent(tenant_id=tid, campaign_id=camp.id, employee_id=emp.id,
                                     event_type=m.EventType(etype),
                                     occurred_at=now - ago, event_metadata=meta))
        add("clicked", timedelta(hours=1), {"source": "gophish"})
        add("opened", timedelta(hours=2), {"source": "gophish"})
        add("opened", timedelta(days=3), {"source": "gophish", "x": 1})
        add("dwell", timedelta(minutes=5), {"source": "beacon"})
        add("opened", timedelta(days=9), {"source": ""})
        add("opened", timedelta(days=9), {"note": "no source"})
        s.commit()

    j = client.get(f"/api/v1/tenants/{tid}/manage/integration/status", headers=h).json()
    src = {x["source"]: x for x in j["sources"]}

    def at(iso):
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).replace(tzinfo=timezone.utc)
    assert (src["gophish"]["total_events"], src["gophish"]["events_24h"]) == (3, 2)
    assert src["gophish"]["event_types"] == {"clicked": 1, "opened": 2}
    assert abs(at(src["gophish"]["last_event_at"]) - (now - timedelta(hours=1))) < timedelta(seconds=1)
    assert (src["beacon"]["total_events"], src["beacon"]["events_24h"]) == (1, 1)
    assert src["beacon"]["event_types"] == {"dwell": 1}
    assert j["other_events"] == seeded + 2
    assert abs(at(j["last_event_at"]) - (now - timedelta(minutes=5))) < timedelta(seconds=1)


def _login(client, body, role):
    u = make_user(body["tenant_id"], role)
    tok = login(client, u)
    return {"Authorization": f"Bearer {tok}"}, u


def test_campaign_counts_stay_inside_the_callers_scope(client):
    """Security review: the grouped counts are tenant-filtered, and a
    department viewer's campaign numbers - targets included - cover only
    their own department's active people, as every dashboard aggregate
    should. Another organisation's campaigns stay out of reach."""
    body = client.post("/api/v1/seed/synthetic", headers=seed_headers(),
                       json={"n_employees": 30, "n_campaigns": 3, "seed": 43}).json()
    other = client.post("/api/v1/seed/synthetic", headers=seed_headers(),
                        json={"n_employees": 8, "n_campaigns": 2, "seed": 44}).json()
    tid = body["tenant_id"]
    hv, viewer = _login(client, body, "dept_viewer")
    ha, _ = _login(client, body, "org_admin")
    with base.SessionLocal() as s:
        dept = s.query(m.User).filter_by(email=viewer["email"]).one().department_scope
        mine = {e.id for e in s.query(m.Employee).filter_by(
            tenant_id=tid, active=True, department=dept)}
        targets = {c.id: sum(1 for t in s.query(m.CampaignTarget).filter_by(campaign_id=c.id)
                             if t.employee_id in mine)
                   for c in s.query(m.Campaign).filter_by(tenant_id=tid)}
        events = {c.id: sum(1 for e in s.query(m.InteractionEvent).filter_by(campaign_id=c.id)
                            if e.employee_id in mine)
                  for c in s.query(m.Campaign).filter_by(tenant_id=tid)}
    assert mine and 0 < sum(targets.values())
    # only the campaigns that reached their people are listed (N1139) - and the data holds one that did not
    theirs = {cid for cid in targets if targets[cid] or events[cid]}
    assert theirs and theirs != set(targets)

    dash = client.get(f"/api/v1/tenants/{tid}/dashboard/campaigns", headers=hv).json()
    assert {c["campaign_id"]: c["targets"] for c in dash} == {cid: targets[cid] for cid in theirs}
    manage = client.get(f"/api/v1/tenants/{tid}/manage/campaigns", headers=hv).json()
    assert {c["id"]: (c["targets"], c["events"]) for c in manage} == {
        cid: (targets[cid], events[cid]) for cid in theirs}
    # the org admin still sees the whole organisation in Manage
    full = client.get(f"/api/v1/tenants/{tid}/manage/campaigns", headers=ha).json()
    assert sum(c["targets"] for c in full) > sum(targets.values())
    for path in ("dashboard/campaigns", "manage/campaigns", "manage/integration/status"):
        r = client.get(f"/api/v1/tenants/{other['tenant_id']}/{path}", headers=ha)
        assert r.status_code == 403, (path, r.status_code)
