"""Phase 8, the user's answer of 30 Nov (N1139): a department viewer is served only their own campaigns.

A campaign is a department viewer's when it reached one of the people they may see - the organisation's
active people of their own department, the same people as every other figure they are told: one of them was
targeted (`campaign_targets`) or has an event in it (`interaction_events`: the events API and an older
GoPhish sync leave events without a target row, and an event reached its person as surely). Every answer
they can read names and counts their campaigns only - the campaigns list (`dashboard/campaigns`), the
summary's `campaigns`, Manage's list (`manage/campaigns`), a person's own page - and any other campaign of
the organisation is left out as if it did not exist. Someone who left makes no campaign theirs (N1126's
rule). Every other role is served every campaign of the organisation, as before.
"""
from itertools import count

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.db import models as m
from app.main import app
from app.tests.accounts import headers_for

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


def _targeted(tid, campaign, person):
    """`person` was sent `campaign` - a recipient, as a launch, a sync or the sample data records one."""
    with base.SessionLocal() as s:
        s.add(m.CampaignTarget(tenant_id=tid, campaign_id=campaign, employee_id=person,
                               assigned_vector=m.AttackVector.credential_harvest, effective_tier=1))
        s.commit()


def _event(tid, campaign, person, kind):
    """An event of `person` in `campaign` - with no target row of its own, as the events API records one."""
    with base.SessionLocal() as s:
        s.add(m.InteractionEvent(tenant_id=tid, campaign_id=campaign, employee_id=person,
                                 event_type=m.EventType(kind)))
        s.commit()


def _viewer(client, tid, department):
    return headers_for(client, tid, "dept_viewer", department_scope=department)


def _get(client, tid, path, headers):
    r = client.get(f"/api/v1/tenants/{tid}/{path}", headers=headers)
    assert r.status_code == 200, (path, r.text)
    return r


def _listed(client, tid, headers):
    """What each answer that lists or counts the campaigns serves `headers`: the campaigns list's names,
    Manage's list's names (both sorted) and the summary's count."""
    dash = sorted(c["name"] for c in _get(client, tid, "dashboard/campaigns", headers).json())
    manage = sorted(c["name"] for c in _get(client, tid, "manage/campaigns", headers).json())
    return dash, manage, _get(client, tid, "dashboard/summary", headers).json()["campaigns"]


def test_a_department_viewer_is_served_only_the_campaigns_that_targeted_their_people(client):
    tid = _tenant()
    spring, autumn = _campaign(tid, "Spring drill"), _campaign(tid, "Autumn drill")
    _campaign(tid, "Unsent draft")                            # it targets nobody yet
    _targeted(tid, spring, _person(tid, "Finance"))
    _targeted(tid, autumn, _person(tid, "Sales"))
    assert _listed(client, tid, _viewer(client, tid, "Finance")) == (["Spring drill"], ["Spring drill"], 1)
    assert _listed(client, tid, _viewer(client, tid, "Sales")) == (["Autumn drill"], ["Autumn drill"], 1)
    assert _listed(client, tid, _viewer(client, tid, "Legal")) == ([], [], 0)


def test_every_other_role_is_served_every_campaign_of_the_organisation(client):
    """A draft that targets nobody yet included; another organisation's campaigns never."""
    tid, other = _tenant(), _tenant("Other")
    spring = _campaign(tid, "Spring drill")
    _campaign(tid, "Unsent draft")
    _targeted(tid, spring, _person(tid, "Finance"))
    _targeted(other, _campaign(other, "Their drill"), _person(other, "Finance"))
    every = (["Spring drill", "Unsent draft"], ["Spring drill", "Unsent draft"], 2)
    for role in ("org_admin", "operator"):
        assert _listed(client, tid, headers_for(client, tid, role)) == every
    assert _listed(client, tid, headers_for(client, None, "super_admin")) == every


def test_a_person_who_left_makes_no_campaign_theirs(client):
    """Their target rows and events stay on record; they are no longer a person the viewer may see."""
    tid = _tenant()
    spring, winter = _campaign(tid, "Spring drill"), _campaign(tid, "Winter drill")
    gone = _person(tid, "Finance", active=False)
    _targeted(tid, winter, gone)
    _event(tid, winter, gone, "submitted")
    _targeted(tid, spring, gone)
    _targeted(tid, spring, _person(tid, "Finance"))
    assert _listed(client, tid, _viewer(client, tid, "Finance")) == (["Spring drill"], ["Spring drill"], 1)


def test_an_event_of_their_people_makes_a_campaign_theirs_without_a_target_row(client):
    """The events API (and an older GoPhish sync) records events with no target row: the campaign reached that
    person all the same, and the viewer is told their figures in it."""
    tid = _tenant()
    imported = _campaign(tid, "Imported drill")
    _event(tid, imported, _person(tid, "Finance"), "clicked")
    finance = _viewer(client, tid, "Finance")
    rows = _get(client, tid, "dashboard/campaigns", finance).json()
    assert [(c["name"], c["targets"], c["clicked"]) for c in rows] == [("Imported drill", 0, 1)]
    assert _listed(client, tid, finance) == (["Imported drill"], ["Imported drill"], 1)
    assert _listed(client, tid, _viewer(client, tid, "Sales")) == ([], [], 0)


def test_a_campaign_by_its_id_is_refused_to_a_department_viewer_alike_theirs_or_not(client):
    """Nothing a department viewer may open takes a campaign's id: every path that does is a manager's and
    refuses them before the campaign is looked up - one answer for their own campaign, another department's
    and an id that does not exist, so no id can be told to exist."""
    tid = _tenant()
    spring, autumn = _campaign(tid, "Spring drill"), _campaign(tid, "Autumn drill")
    _targeted(tid, spring, _person(tid, "Finance"))
    _targeted(tid, autumn, _person(tid, "Sales"))
    viewer = _viewer(client, tid, "Finance")
    answers = {}
    for cid in (spring, autumn, "00000000-0000-0000-0000-000000000000"):
        answers[cid] = (
            client.patch(f"/api/v1/tenants/{tid}/manage/campaigns/{cid}", json={"name": "x"}, headers=viewer),
            client.delete(f"/api/v1/tenants/{tid}/manage/campaigns/{cid}", headers=viewer),
            client.post(f"/api/v1/tenants/{tid}/campaigns/{cid}/link", json={"external_ref": "7"},
                        headers=viewer),
        )
    assert {tuple((r.status_code, r.text) for r in rs) for rs in answers.values()} == {
        tuple((r.status_code, r.text) for r in answers[spring])}
    assert [r.status_code for r in answers[spring]] == [403, 403, 403]


def _organisation():
    """One organisation with every case at once, and another organisation; the first's campaigns' ids by
    name.

    Finance: f1 targeted in Spring (and submitted), f2 targeted in Shared and with an event, and no target
    row, in Imported; someone of Finance who left, targeted in Winter (and submitted). Sales: s1 targeted in
    Autumn (and clicked) and in Shared. A draft targets nobody. The other organisation's campaign targeted
    its own Finance."""
    tid, other = _tenant(), _tenant("Other")
    ids = {name: _campaign(tid, name) for name in
           ("Spring drill", "Autumn drill", "Shared drill", "Winter drill", "Imported drill", "Unsent draft")}
    f1, f2, s1 = _person(tid, "Finance"), _person(tid, "Finance"), _person(tid, "Sales")
    gone = _person(tid, "Finance", active=False)
    _targeted(tid, ids["Spring drill"], f1)
    _event(tid, ids["Spring drill"], f1, "submitted")
    _targeted(tid, ids["Autumn drill"], s1)
    _event(tid, ids["Autumn drill"], s1, "clicked")
    _targeted(tid, ids["Shared drill"], f2)
    _targeted(tid, ids["Shared drill"], s1)
    _event(tid, ids["Imported drill"], f2, "opened")
    _targeted(tid, ids["Winter drill"], gone)
    _event(tid, ids["Winter drill"], gone, "submitted")
    _targeted(other, _campaign(other, "Their drill"), _person(other, "Finance"))
    return tid, ids


THEIRS = {"Finance": ["Imported drill", "Shared drill", "Spring drill"],
          "Sales": ["Autumn drill", "Shared drill"],
          "Legal": []}


def every_case_at_once(client):
    """The campaigns each viewer is served by the three answers that list or count them, in one organisation
    with every case at once. Also run on Postgres (test_postgres.py): the choice is the database's."""
    tid, ids = _organisation()
    every = sorted(ids)
    assert _listed(client, tid, headers_for(client, tid, "org_admin")) == (every, every, 6)
    for department, theirs in THEIRS.items():
        assert _listed(client, tid, _viewer(client, tid, department)) == (theirs, theirs, len(theirs))
    # a campaign of two departments is listed for each, with each one's own people in its figures
    shared = {who: {c["name"]: c["targets"] for c in
                    _get(client, tid, "dashboard/campaigns", headers).json()}["Shared drill"]
              for who, headers in (("admin", headers_for(client, tid, "org_admin")),
                                   ("Finance", _viewer(client, tid, "Finance")),
                                   ("Sales", _viewer(client, tid, "Sales")))}
    assert shared == {"admin": 2, "Finance": 1, "Sales": 1}


def test_every_case_at_once(client):
    every_case_at_once(client)


def test_no_answer_a_department_viewer_can_read_names_a_campaign_that_is_not_theirs(client):
    """Every read a department viewer may make, after a real Recompute (so their people's own pages list the
    campaigns they were scored in): none names a campaign that is not theirs, by its id or by its name - and
    their own are named on the pages of the people they reached."""
    tid, ids = _organisation()
    r = client.post(f"/api/v1/tenants/{tid}/recompute", headers=headers_for(client, tid, "operator"))
    assert r.status_code == 200, r.text
    for department, theirs in THEIRS.items():
        viewer = _viewer(client, tid, department)
        texts = [_get(client, tid, path, viewer).text for path in (
            "dashboard/summary", "dashboard/departments", "dashboard/campaigns", "dashboard/employees",
            "dashboard/trend", "manage/campaigns", "manage/export/employees.csv")]
        pages = []
        for row in _get(client, tid, "dashboard/employees", viewer).json():
            page = _get(client, tid, f"dashboard/employees/{row['employee_id']}", viewer)
            pages.append(page)
            texts.append(page.text)
            texts.append(_get(client, tid, f"dashboard/employees/{row['employee_id']}/trend", viewer).text)
        for name, cid in ids.items():
            if name not in theirs:
                assert not [t for t in texts if name in t or cid in t], (department, name)
        named = sorted({c["campaign_name"] for p in pages for c in p.json()["campaigns"]})
        # scored where an event was: Spring (f1), Imported (f2), Autumn (s1); Shared had targets only
        assert named == {"Finance": ["Imported drill", "Spring drill"], "Sales": ["Autumn drill"],
                         "Legal": []}[department]
