"""Phase 8, review S-1 (the manager's call N1126): the summary's breached figure counts the viewer's people.

`GET /api/v1/tenants/{tid}/dashboard/summary`'s `employees_with_breached_submission` counts what its name
says and no more: the PEOPLE this viewer may see - the same people as `employees` (the organisation's active
people; a department viewer's own department only) - who have at least one breached submission among the
saved campaign scores, each person once. It counted every breached campaign-score ROW of the organisation:
every department's, the rows of people who had left, and a person breached in two campaigns twice.
"""
from itertools import count

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.db import models as m
from app.main import app
from app.tests.accounts import headers_for, seed_headers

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


def _campaign(tid, name):
    with base.SessionLocal() as s:
        campaign = m.Campaign(tenant_id=tid, name=name, tier=1,
                              attack_vector=m.AttackVector.credential_harvest)
        s.add(campaign)
        s.commit()
        return campaign.id


def _person(tid, department, *, active=True):
    with base.SessionLocal() as s:
        n = next(_n)
        person = m.Employee(tenant_id=tid, full_name=f"Person {n}", email=f"person{n}@example.test",
                            department=department, job_title="Clerk", active=active)
        s.add(person)
        s.commit()
        return person.id


def _scored(tid, person, campaign, *, breached):
    """A saved score of `person` in `campaign`, as a recompute writes one: breached or not."""
    with base.SessionLocal() as s:
        s.add(m.CampaignScoreRow(tenant_id=tid, campaign_id=campaign, employee_id=person,
                                 compromise_depth=60.0, campaign_risk_severity=50.0,
                                 campaign_risk_susceptibility=40.0, penetration_ratio=0.5,
                                 reported=False, breached=breached, reasons=[]))
        s.commit()


def _summary(client, tid, headers):
    r = client.get(f"/api/v1/tenants/{tid}/dashboard/summary", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _breached(client, tid, headers):
    return _summary(client, tid, headers)["employees_with_breached_submission"]


def test_a_department_viewer_counts_the_people_of_their_own_department_only(client):
    tid = _tenant()
    spring = _campaign(tid, "Spring")
    _scored(tid, _person(tid, "Finance"), spring, breached=True)
    for _ in range(2):
        _scored(tid, _person(tid, "Sales"), spring, breached=True)
    finance = _summary(client, tid, headers_for(client, tid, "dept_viewer", department_scope="Finance"))
    assert finance["scope"] == {"department": "Finance"} and finance["employees"] == 1
    assert finance["employees_with_breached_submission"] == 1
    assert _breached(client, tid, headers_for(client, tid, "dept_viewer", department_scope="Sales")) == 2
    assert _breached(client, tid, headers_for(client, tid, "dept_viewer", department_scope="Legal")) == 0


def test_every_other_role_counts_the_whole_organisations_people(client):
    tid = _tenant()
    spring = _campaign(tid, "Spring")
    _scored(tid, _person(tid, "Finance"), spring, breached=True)
    _scored(tid, _person(tid, "Sales"), spring, breached=True)
    for role in ("org_admin", "operator"):
        assert _breached(client, tid, headers_for(client, tid, role)) == 2
    assert _breached(client, tid, headers_for(client, None, "super_admin")) == 2


def test_a_person_who_left_is_not_counted(client):
    """Their saved scores stay until the next recompute (it scores active people only): not the viewer's."""
    tid = _tenant()
    spring = _campaign(tid, "Spring")
    _scored(tid, _person(tid, "Finance"), spring, breached=True)
    _scored(tid, _person(tid, "Finance", active=False), spring, breached=True)
    admin = _summary(client, tid, headers_for(client, tid, "org_admin"))
    assert admin["employees"] == 1 and admin["employees_with_breached_submission"] == 1
    assert _breached(client, tid, headers_for(client, tid, "dept_viewer", department_scope="Finance")) == 1


def test_a_person_breached_in_two_campaigns_is_counted_once(client):
    tid = _tenant()
    spring, autumn = _campaign(tid, "Spring"), _campaign(tid, "Autumn")
    twice = _person(tid, "Finance")
    _scored(tid, twice, spring, breached=True)
    _scored(tid, twice, autumn, breached=True)
    once = _person(tid, "Finance")
    _scored(tid, once, spring, breached=True)
    _scored(tid, once, autumn, breached=False)
    assert _breached(client, tid, headers_for(client, tid, "org_admin")) == 2
    assert _breached(client, tid, headers_for(client, tid, "dept_viewer", department_scope="Finance")) == 2


def test_people_without_a_breached_submission_are_not_counted(client):
    tid = _tenant()
    spring = _campaign(tid, "Spring")
    _scored(tid, _person(tid, "Finance"), spring, breached=False)
    _person(tid, "Finance")                          # nothing saved for them at all
    body = _summary(client, tid, headers_for(client, tid, "org_admin"))
    assert body["employees"] == 2 and body["employees_with_breached_submission"] == 0


def test_another_organisations_breached_people_never_count(client):
    tid, other = _tenant(), _tenant("Other")
    _person(tid, "Finance")
    _scored(other, _person(other, "Finance"), _campaign(other, "Theirs"), breached=True)
    assert _breached(client, tid, headers_for(client, tid, "org_admin")) == 0
    assert _breached(client, tid, headers_for(client, tid, "dept_viewer", department_scope="Finance")) == 0


def every_case_at_once(client):
    """One organisation with every case above at once - a department viewer, someone who left, someone
    breached twice, someone not breached, another organisation - and the figure each viewer is told. Also
    run on Postgres (test_postgres.py): the count is the database's."""
    tid, other = _tenant(), _tenant("Other")
    spring, autumn = _campaign(tid, "Spring"), _campaign(tid, "Autumn")
    twice = _person(tid, "Finance")
    _scored(tid, twice, spring, breached=True)
    _scored(tid, twice, autumn, breached=True)
    once = _person(tid, "Finance")
    _scored(tid, once, spring, breached=True)
    _scored(tid, once, autumn, breached=False)
    _scored(tid, _person(tid, "Finance", active=False), spring, breached=True)
    _scored(tid, _person(tid, "Finance"), spring, breached=False)
    _scored(tid, _person(tid, "Sales"), autumn, breached=True)
    _scored(other, _person(other, "Finance"), _campaign(other, "Theirs"), breached=True)
    assert _breached(client, tid, headers_for(client, tid, "org_admin")) == 3
    assert _breached(client, tid, headers_for(client, tid, "dept_viewer", department_scope="Finance")) == 2
    assert _breached(client, tid, headers_for(client, tid, "dept_viewer", department_scope="Sales")) == 1
    assert _breached(client, tid, headers_for(client, tid, "dept_viewer", department_scope="Legal")) == 0


def test_every_case_at_once(client):
    every_case_at_once(client)


def test_through_the_real_routes_the_people_whose_own_page_shows_a_breached_password(client):
    """The sample data and a real Recompute. For the administrator and for a department viewer of every
    department, the figure is the number of the viewer's people whose own page (the drill-down) shows a
    breached campaign; and a person who leaves drops out at once - before the next recompute, while their
    saved scores are still there."""
    seeded = client.post("/api/v1/seed/synthetic", headers=seed_headers(),
                         json={"n_employees": 30, "n_campaigns": 8, "seed": 26})
    assert seeded.status_code == 200, seeded.text
    tid = seeded.json()["tenant_id"]
    admin = headers_for(client, tid, "operator")
    r = client.post(f"/api/v1/tenants/{tid}/recompute", headers=admin)
    assert r.status_code == 200, r.text

    def shown_breached(headers):
        """{person: (department, how many campaigns their own page shows breached)}, for whom `headers`
        sees."""
        listed = client.get(f"/api/v1/tenants/{tid}/dashboard/employees", headers=headers)
        assert listed.status_code == 200, listed.text
        found = {}
        for row in listed.json():
            page = client.get(f"/api/v1/tenants/{tid}/dashboard/employees/{row['employee_id']}",
                              headers=headers)
            assert page.status_code == 200, page.text
            n = sum(1 for c in page.json()["campaigns"] if c["breached"])
            if n:
                found[row["employee_id"]] = (row["department"], n)
        return found

    everyone = shown_breached(admin)
    # the data holds what must be counted once: someone breached in more than one campaign
    assert any(n > 1 for _, n in everyone.values()), everyone
    assert _breached(client, tid, admin) == len(everyone)
    departments = {row["department"] for row in
                   client.get(f"/api/v1/tenants/{tid}/dashboard/employees", headers=admin).json()}
    assert departments - {d for d, _ in everyone.values()}, "a department with nobody breached is checked too"
    for department in sorted(departments):
        viewer = headers_for(client, tid, "dept_viewer", department_scope=department)
        theirs = shown_breached(viewer)
        assert theirs == {k: v for k, v in everyone.items() if v[0] == department}
        assert _breached(client, tid, viewer) == len(theirs)

    # the person breached most often leaves (Manage, the roster): their saved scores stay until the next
    # recompute, the figure drops at once
    gone = max(everyone, key=lambda k: everyone[k][1])
    r = client.patch(f"/api/v1/tenants/{tid}/manage/employees/{gone}", json={"active": False}, headers=admin)
    assert r.status_code == 200, r.text
    with base.SessionLocal() as s:
        kept = s.query(m.CampaignScoreRow).filter_by(employee_id=gone, breached=True).count()
    assert kept == everyone[gone][1] > 1
    assert _breached(client, tid, admin) == len(everyone) - 1
