"""Phase 8, the manager's call N1137 (S-4): the drill-down does not serve a person who left.

`GET /api/v1/tenants/{tid}/dashboard/employees/{id}` served a person who LEFT - their name, address, scores
and campaigns - to anyone of the organisation who had the id, a department viewer of their department too,
while their trend (`.../employees/{id}/trend`) answered 404 and every list, figure and export leaves them out
(audit M6). Now it answers as it does for an id that does not exist - 404 "employee not found" - for every
role, as their trend does. The record is kept (their saved scores stay until the next recompute), and a
person who comes back is served again. An active person of another department is refused as before (403).
"""
from itertools import count

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.db import models as m
from app.main import app
from app.tests.accounts import headers_for, seed_headers

_n = count(1)
NOBODY = "00000000-0000-0000-0000-000000000000"


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


def _tenant():
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Acme")
        s.add(tenant)
        s.commit()
        return tenant.id


def _person(tid, department, *, active=True):
    with base.SessionLocal() as s:
        n = next(_n)
        person = m.Employee(tenant_id=tid, full_name=f"Person {n}", email=f"person{n}@example.test",
                            department=department, job_title="Clerk", active=active)
        s.add(person)
        s.commit()
        return person.id


def _scored(tid, person):
    """A saved score of `person`, as a recompute wrote it before they left: their own and one campaign's."""
    with base.SessionLocal() as s:
        campaign = m.Campaign(tenant_id=tid, name="Spring drill", tier=1,
                              attack_vector=m.AttackVector.credential_harvest)
        s.add(campaign)
        s.flush()
        s.add(m.EmployeeScoreRow(tenant_id=tid, employee_id=person, hrs=61.0, hrs_band="High",
                                 susceptibility_index=55.0, org_risk=40.0, campaigns_scored=1))
        s.add(m.CampaignScoreRow(tenant_id=tid, campaign_id=campaign.id, employee_id=person,
                                 compromise_depth=60.0, campaign_risk_severity=50.0,
                                 campaign_risk_susceptibility=40.0, penetration_ratio=0.5,
                                 reported=False, breached=True, reasons=[]))
        s.commit()


def _page(tid, person):
    return f"/api/v1/tenants/{tid}/dashboard/employees/{person}"


def test_a_person_who_left_answers_as_one_that_does_not_exist(client):
    """For every role - a department viewer of their own department and of another one too - and as their
    trend does."""
    tid = _tenant()
    gone = _person(tid, "Finance", active=False)
    _scored(tid, gone)
    admin = headers_for(client, tid, "org_admin")
    nobody = client.get(_page(tid, NOBODY), headers=admin)
    assert nobody.status_code == 404
    for headers in (admin, headers_for(client, tid, "operator"), headers_for(client, None, "super_admin"),
                    headers_for(client, tid, "dept_viewer", department_scope="Finance"),
                    headers_for(client, tid, "dept_viewer", department_scope="Sales")):
        r = client.get(_page(tid, gone), headers=headers)
        assert (r.status_code, r.json()) == (404, nobody.json()), r.text
        assert client.get(f"{_page(tid, gone)}/trend", headers=headers).status_code == 404


def test_a_person_who_comes_back_is_served_again(client):
    """The record is kept: Manage's roster sets them active again, and their page is served."""
    tid = _tenant()
    back = _person(tid, "Finance", active=False)
    _scored(tid, back)
    admin = headers_for(client, tid, "operator")
    assert client.get(_page(tid, back), headers=admin).status_code == 404
    r = client.patch(f"/api/v1/tenants/{tid}/manage/employees/{back}", json={"active": True}, headers=admin)
    assert r.status_code == 200, r.text
    r = client.get(_page(tid, back), headers=admin)
    assert r.status_code == 200, r.text
    assert (r.json()["employee_id"], r.json()["hrs"], len(r.json()["campaigns"])) == (back, 61.0, 1)


def test_active_people_are_served_as_before(client):
    tid = _tenant()
    finance, sales = _person(tid, "Finance"), _person(tid, "Sales")
    viewer = headers_for(client, tid, "dept_viewer", department_scope="Finance")
    assert client.get(_page(tid, finance), headers=viewer).status_code == 200
    r = client.get(_page(tid, sales), headers=viewer)
    assert (r.status_code, r.json()["detail"]) == (403, "outside your department scope")
    for role in ("org_admin", "operator"):
        assert client.get(_page(tid, sales), headers=headers_for(client, tid, role)).status_code == 200


def test_through_the_roster_a_person_who_leaves_is_not_served_at_once(client):
    """The sample data and a real Recompute: someone leaves (Manage's roster) - their page answers 404 at
    once, before the next recompute, while their saved scores are still there; their trend says the same."""
    seeded = client.post("/api/v1/seed/synthetic", headers=seed_headers(),
                         json={"n_employees": 12, "n_campaigns": 3, "seed": 26})
    assert seeded.status_code == 200, seeded.text
    tid = seeded.json()["tenant_id"]
    admin = headers_for(client, tid, "operator")
    assert client.post(f"/api/v1/tenants/{tid}/recompute", headers=admin).status_code == 200
    row = client.get(f"/api/v1/tenants/{tid}/dashboard/employees", headers=admin).json()[0]
    who = row["employee_id"]
    viewer = headers_for(client, tid, "dept_viewer", department_scope=row["department"])
    for headers in (admin, viewer):
        assert client.get(_page(tid, who), headers=headers).status_code == 200
    r = client.patch(f"/api/v1/tenants/{tid}/manage/employees/{who}", json={"active": False}, headers=admin)
    assert r.status_code == 200, r.text
    with base.SessionLocal() as s:
        assert s.query(m.EmployeeScoreRow).filter_by(employee_id=who).count() == 1      # still saved
    for headers in (admin, viewer):
        assert client.get(_page(tid, who), headers=headers).status_code == 404
        assert client.get(f"{_page(tid, who)}/trend", headers=headers).status_code == 404
