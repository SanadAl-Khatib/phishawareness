"""Phase 8, SUM (the manager's call N1007): the Overview's summary says when its scores were computed - since
N3080, when the events they count were read (each store stamps its rows with its read's moment).

`GET /api/v1/tenants/{tid}/dashboard/summary` carries ONE new field, `scores_as_of`: the newest `computed_at`
of the saved scores the answer counts - the same rows as `scored` (the organisation's active people; a
department viewer's own department only) - written as the dashboard writes its other times (a campaign's
`created_at`: ISO 8601 with its UTC offset, as `datetime.isoformat()` writes it); `null` when the answer
counts none. The key is always there.
"""
from datetime import datetime, timedelta, timezone
from itertools import count

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.db import models as m
from app.main import app
from app.tests.accounts import headers_for, seed_headers

UTC = timezone.utc
OLD = datetime(2026, 11, 20, 8, 30, 15, 123456, tzinfo=UTC)
NEWER = datetime(2026, 11, 26, 17, 5, 0, 654321, tzinfo=UTC)
NEWEST = datetime(2026, 11, 28, 23, 59, 59, 1, tzinfo=UTC)
_n = count(1)


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


def _tenant(name="Acme"):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name=name)
        s.add(tenant)
        s.commit()
        return tenant.id


def _person(tid, department, *, scored_at=None, active=True):
    """A person of `tid` in `department`; with a saved score computed at `scored_at` unless that is None."""
    with base.SessionLocal() as s:
        n = next(_n)
        person = m.Employee(tenant_id=tid, full_name=f"Person {n}", email=f"person{n}@example.test",
                            department=department, job_title="Clerk", active=active)
        s.add(person)
        s.flush()
        if scored_at is not None:
            s.add(m.EmployeeScoreRow(tenant_id=tid, employee_id=person.id, hrs=40.0, hrs_band="Moderate",
                                     susceptibility_index=30.0, org_risk=20.0, campaigns_scored=1,
                                     computed_at=scored_at))
        s.commit()
        return person.id


def _summary(client, tid, headers):
    r = client.get(f"/api/v1/tenants/{tid}/dashboard/summary", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_the_newest_computed_at_of_the_scores_the_answer_counts(client):
    tid = _tenant()
    _person(tid, "Finance", scored_at=OLD)
    _person(tid, "Sales", scored_at=NEWER)
    _person(tid, "Sales", scored_at=OLD)
    body = _summary(client, tid, headers_for(client, tid, "org_admin"))
    assert body["scored"] == 3
    assert body["scores_as_of"] == "2026-11-26T17:05:00.654321+00:00"
    assert datetime.fromisoformat(body["scores_as_of"]) == NEWER


def test_written_as_the_dashboard_writes_its_other_times(client):
    """The same form as a campaign's `created_at` in the dashboard's campaign list: `isoformat()`."""
    tid = _tenant()
    _person(tid, "Finance", scored_at=NEWEST)
    with base.SessionLocal() as s:
        s.add(m.Campaign(tenant_id=tid, name="Spring", tier=1, attack_vector=m.AttackVector.link_only,
                         created_at=NEWEST))
        s.commit()
    headers = headers_for(client, tid, "operator")
    campaigns = client.get(f"/api/v1/tenants/{tid}/dashboard/campaigns", headers=headers).json()
    created = campaigns[0]["created_at"]
    as_of = _summary(client, tid, headers)["scores_as_of"]
    assert as_of == created == NEWEST.isoformat() == "2026-11-28T23:59:59.000001+00:00"


def test_a_department_viewer_is_told_the_time_of_their_departments_scores_only(client):
    tid = _tenant()
    _person(tid, "Finance", scored_at=OLD)
    _person(tid, "Sales", scored_at=NEWEST)
    viewer = _summary(client, tid, headers_for(client, tid, "dept_viewer", department_scope="Finance"))
    assert viewer["scope"] == {"department": "Finance"} and viewer["scored"] == 1
    assert viewer["scores_as_of"] == OLD.isoformat()
    admin = _summary(client, tid, headers_for(client, tid, "org_admin"))
    assert admin["scored"] == 2 and admin["scores_as_of"] == NEWEST.isoformat()


def test_null_when_the_answer_counts_no_score(client):
    tid = _tenant()
    _person(tid, "Finance")                         # people, but nothing computed yet
    body = _summary(client, tid, headers_for(client, tid, "org_admin"))
    assert body["scored"] == 0
    assert "scores_as_of" in body and body["scores_as_of"] is None


def test_null_for_a_department_viewer_whose_department_has_no_score(client):
    tid = _tenant()
    _person(tid, "Finance")
    _person(tid, "Sales", scored_at=NEWEST)         # another department's score is not theirs to count
    viewer = _summary(client, tid, headers_for(client, tid, "dept_viewer", department_scope="Finance"))
    assert viewer["scored"] == 0
    assert "scores_as_of" in viewer and viewer["scores_as_of"] is None


def test_scores_the_answer_does_not_count_never_move_it(client):
    """A person who left (no longer active) and another organisation: their newer scores are not counted."""
    tid, other = _tenant(), _tenant("Other")
    _person(tid, "Finance", scored_at=OLD)
    _person(tid, "Finance", scored_at=NEWEST, active=False)
    _person(other, "Finance", scored_at=NEWEST)
    body = _summary(client, tid, headers_for(client, tid, "org_admin"))
    assert body["scored"] == 1
    assert body["scores_as_of"] == OLD.isoformat()


def test_a_recompute_moves_it_to_its_own_time(client):
    """Through the real routes: the sample data, then Recompute - the answer is that recompute's time."""
    seeded = client.post("/api/v1/seed/synthetic", headers=seed_headers(),
                         json={"n_employees": 12, "n_campaigns": 2, "seed": 3})
    assert seeded.status_code == 200, seeded.text
    tid = seeded.json()["tenant_id"]
    headers = headers_for(client, tid, "operator")
    before = datetime.now(UTC)
    r = client.post(f"/api/v1/tenants/{tid}/recompute", headers=headers)
    assert r.status_code == 200, r.text
    after = datetime.now(UTC)
    body = _summary(client, tid, headers)
    assert body["scored"] == 12
    as_of = datetime.fromisoformat(body["scores_as_of"])
    assert before - timedelta(seconds=1) <= as_of <= after + timedelta(seconds=1)
    assert as_of.utcoffset() == timedelta(0)
