"""Phase 9c, C2 - a person's explanation (PLAN_PHASE9C_BUILD.md section 8; GATE1_PHASE9C.md 3.7 (2),
decision 29 (1)): `GET /api/v1/tenants/{tid}/dashboard/employees/{eid}/explanation` - one person's score,
live, step by step, on the trend's path (load_tenant_inputs for that person, TenantScoringInputs.explain -
C1's, held to the stored scores by its property test), as of now with every event (what a Recompute now
would store), and the stored scores' "as of". Scoped like the person API (routes_dashboard.py
employee_detail): every role of the organisation; a person who left, an unknown id or another
organisation's person 404; outside a department viewer's department 403; another organisation's path 403;
no session 401.

By hand (scoring/constants.py; the organisation's own blend, alpha 0.5), "now" fixed at NOW:
* Ann (Staff, a manager on file) - the gate's worked example (3.7 (5)): "Payroll", Tier 2, made 180 days
  before NOW; she clicked, stayed 30 s, focused the password field and sent the form: 15 + 5 + 5 + 30 = CD 55;
  r 55 x 1.3 = 71.5 (SI 55 x 1.2 = 66.0); w 0.5 ** (180 / 180) = 0.5; r x w 35.75, alone over the evidence
  floor's denominator max(0.5, 1) = 1: share, average, peak and blend 35.75 - shown 35.8, Moderate (25 to
  50); SI 33.0; organisation risk 35.8 x 1.0.
* Bo (Manager, 1.3; no manager on file) - "Board pack", Tier 3, made at NOW: weighed as Tier 2; he opened,
  clicked, stayed, focused, sent, downloaded, chatted 5 turns and gave a secret: 2 + 15 + 5 + 5 + 30 + 15 +
  30 (5 x 8 = 40, held at 30) + 15 = 117, held at 100; r 100 x 1.3 = 130, added up at most 100 (SI 120 too); w
  1: everything 100.0, Critical (75 to 100); organisation risk 100.0 x 1.3 = 130.0.
* Cy (Staff) clicked a Tier 1 "Notice" made at NOW: 15.0, under the portal's floor of 35: 35.0 Moderate.
The Susceptibility Index's side (Phase 9c, D1 - design call N3562): what Ann was only sent. "Parcel", made and
sent 12 days before NOW, counts as a 0 of weight 0.5 ** (12 / 180) = 0.9548 in the index's own total; "Rota",
3 days before NOW, waits (7 days) and weighs in neither. So her index is 33.0 / max(0.5 + 0.9548, 1) = 22.68,
shown 22.7, and her HRS stays 35.8.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.api import routes_explain
from app.db import models as m
from app.main import app
from app.scoring import constants as C
from app.tests.accounts import headers_for

NOW = datetime(2026, 12, 19, 9, 0, tzinfo=timezone.utc)
CLICK = ("clicked", 15, "clicked the link")
STAY = ("dwell_over_threshold", 5, "dwelled >10s on the landing page")
FOCUS = ("field_focus", 5, "focused a credential field")
SENT = ("submitted", 30, "submitted the fake form")


@pytest.fixture
def client(fresh_db, monkeypatch):
    monkeypatch.setattr(routes_explain, "_now", lambda: NOW)
    return TestClient(app)


def _path(tid, eid):
    return f"/api/v1/tenants/{tid}/dashboard/employees/{eid}/explanation"


def _organisation(name="Acme") -> tuple[str, dict, dict]:
    """The module's organisation: its id, {person: id} and {campaign: id}. Eve left (from Sales); Sal is in
    Sales."""
    v, ev = m.AttackVector, m.EventType
    with base.SessionLocal() as s:
        tenant = m.Tenant(name=name, hrs_aggregation="blend", hrs_blend_alpha=0.5)
        s.add(tenant)
        s.flush()

        def one(name, department, **kw):
            return m.Employee(tenant_id=tenant.id, full_name=name, email=f"{name.lower()}@acme.example",
                              department=department, job_title="Clerk", **kw)

        people = {"Ann": one("Ann", "Finance", seniority_level="Staff", manager_email="meg@acme.example"),
                  "Bo": one("Bo", "Finance", seniority_level="Manager"),
                  "Cy": one("Cy", "Finance", seniority_level="Staff", risk_floor=35.0),
                  "Eve": one("Eve", "Sales", active=False),
                  "Sal": one("Sal", "Sales", seniority_level="Staff")}

        def campaign(name, tier, vector, made):
            return m.Campaign(tenant_id=tenant.id, name=name, tier=tier, attack_vector=vector,
                              created_at=made)

        camps = {"Payroll": campaign("Payroll", 2, v.credential_harvest, NOW - timedelta(days=180)),
                 "Board pack": campaign("Board pack", 3, v.credential_harvest, NOW),
                 "Notice": campaign("Notice", 1, v.link_only, NOW)}
        s.add_all([*people.values(), *camps.values()])
        s.flush()

        def did(person, campaign, *kinds, value=None):
            for kind in kinds:
                s.add(m.InteractionEvent(tenant_id=tenant.id, campaign_id=camps[campaign].id,
                                         employee_id=people[person].id, event_type=kind,
                                         value=30.0 if kind is ev.dwell else value, occurred_at=NOW))

        did("Ann", "Payroll", ev.clicked, ev.dwell, ev.field_focus, ev.submitted)
        did("Bo", "Board pack", ev.opened, ev.clicked, ev.dwell, ev.field_focus, ev.submitted, ev.download,
            *[ev.chatbot_turn] * 5, ev.chatbot_disclosure)
        did("Cy", "Notice", ev.clicked)
        did("Eve", "Notice", ev.clicked)
        did("Sal", "Notice", ev.clicked)
        s.commit()
        return tenant.id, {k: p.id for k, p in people.items()}, {k: c.id for k, c in camps.items()}


def _steps(campaign):
    return [(st["stage"], st["points"], st["words"]) for st in campaign["steps"]]


def test_the_gates_worked_example_live(client):
    tid, people, camps = _organisation()
    auth = headers_for(client, tid, "operator")
    r = client.get(_path(tid, people["Ann"]), headers=auth)
    assert r.status_code == 200, r.text
    got = r.json()
    (c,) = got["campaigns"]
    assert (c["campaign_id"], c["campaign_name"], c["effective_tier"], c["vector"]) == (
        camps["Payroll"], "Payroll", 2, "credential_harvest")
    assert _steps(c) == [CLICK, STAY, FOCUS, SENT]
    assert (c["cap"], c["caps"], c["report_rule"]) == (None, [], None)
    assert (c["cd"], c["tier_weight_hrs"], c["tier_weight_si"], c["r"]) == (55, 1.3, 1.2, 71.5)
    assert (c["age_days"], c["w"], c["rw"], c["share"]) == (180.0, 0.5, 35.75, 35.75)
    person = {"employee_id": people["Ann"], "sum_w": 0.5, "evidence_floor": 1.0, "average": 35.75,
              "peak": 35.75, "peak_campaign_id": camps["Payroll"], "mode": "blend", "alpha": 0.5,
              "blend": 35.75, "risk_floor": None, "hrs": 35.8, "band": "Moderate", "band_low": 25,
              "band_high": 50, "si": 33.0, "org_risk": 35.8}
    assert {k: got[k] for k in person} == person
    assert datetime.fromisoformat(got["live_at"]) == NOW
    assert got["scores_as_of"] is None                       # no Recompute yet


def test_the_effective_tier_every_cap_and_the_seniority(client):
    tid, people, camps = _organisation()
    got = client.get(_path(tid, people["Bo"]), headers=headers_for(client, tid, "operator")).json()
    (c,) = got["campaigns"]
    assert (c["effective_tier"], c["tier_weight_hrs"], c["tier_weight_si"]) == (2, 1.3, 1.2)
    assert _steps(c) == [("opened", 2, "opened the email"), CLICK, STAY, FOCUS, SENT,
                         ("download", 15, "opened/downloaded the lure attachment"),
                         ("chatbot_turn", 30, "engaged the chatbot for 5 turn(s)"),
                         ("chatbot_disclosure", 15, "disclosed a secret/OTP to the chatbot")]
    assert [(k["what"], k["limit"], k["before"]) for k in c["caps"]] == [
        ("chatbot_turn", 30, 40), ("depth", 100, 117), ("risk", 100, 130), ("risk_si", 100, 120)]
    assert (c["cap"], c["cd"], c["r"], c["age_days"], c["w"], c["rw"], c["share"]) == (
        100, 100, 130, 0.0, 1.0, 100, 100)
    assert (got["hrs"], got["band"], got["band_low"], got["band_high"], got["si"], got["org_risk"]) == (
        100.0, "Critical", 75, 100, 100.0, 130.0)


def _only_sent(tid, who, name, days, *, tier=1):
    """A campaign made and sent to `who` `days` before NOW, and nothing done with it: its id."""
    at = NOW - timedelta(days=days)
    with base.SessionLocal() as s:
        camp = m.Campaign(tenant_id=tid, name=name, tier=tier, attack_vector=m.AttackVector.link_only,
                          created_at=at)
        s.add(camp)
        s.flush()
        s.add(m.InteractionEvent(tenant_id=tid, campaign_id=camp.id, employee_id=who,
                                 event_type=m.EventType.sent, occurred_at=at))
        s.commit()
        return camp.id


def test_the_susceptibility_index_side_with_nothing_ignored(client):
    tid, people, _ = _organisation()
    got = client.get(_path(tid, people["Ann"]), headers=headers_for(client, tid, "operator")).json()
    (c,) = got["campaigns"]
    assert (c["r_si"], c["rw_si"]) == (66.0, 33.0)
    assert (got["ignored"], got["sum_w_si"], got["ignored_after_days"]) == ([], 0.5, C.IGNORED_AFTER_DAYS)
    bo = client.get(_path(tid, people["Bo"]), headers=headers_for(client, tid, "operator")).json()
    assert (bo["campaigns"][0]["r_si"], bo["campaigns"][0]["rw_si"]) == (120, 100)      # added up at most 100


def test_a_campaign_only_sent_is_on_the_susceptibility_index_side_alone(client):
    tid, people, camps = _organisation()
    rota, parcel = _only_sent(tid, people["Ann"], "Rota", 3), _only_sent(tid, people["Ann"], "Parcel", 12)
    got = client.get(_path(tid, people["Ann"]), headers=headers_for(client, tid, "operator")).json()
    assert [c["campaign_id"] for c in got["campaigns"]] == [camps["Payroll"]]
    # the latest sent first
    assert [(i["campaign_id"], i["campaign_name"], i["counts"]) for i in got["ignored"]] == [
        (rota, "Rota", False), (parcel, "Parcel", True)]
    assert [(i["days_since_sent"], i["age_days"], round(i["w"], 4)) for i in got["ignored"]] == [
        (3.0, 3.0, 0.9885), (12.0, 12.0, 0.9548)]
    assert [datetime.fromisoformat(i["sent_at"]) for i in got["ignored"]] == [
        NOW - timedelta(days=3), NOW - timedelta(days=12)]
    assert (got["sum_w"], round(got["sum_w_si"], 4)) == (0.5, 1.4548)
    assert (got["hrs"], got["average"], got["si"]) == (35.8, 35.75, 22.7)


def test_a_person_only_ever_sent_campaigns_has_none_scored_and_they_are_shown(client):
    tid, people, _ = _organisation()
    with base.SessionLocal() as s:
        s.query(m.InteractionEvent).filter_by(employee_id=people["Sal"]).delete()
        s.commit()
    parcel = _only_sent(tid, people["Sal"], "Parcel", 12)
    got = client.get(_path(tid, people["Sal"]), headers=headers_for(client, tid, "operator")).json()
    assert (got["campaigns"], got["hrs"], got["si"]) == ([], 0.0, 0.0)
    assert [(i["campaign_id"], i["counts"]) for i in got["ignored"]] == [(parcel, True)]


def test_the_portals_floor_when_it_lifts_the_score(client):
    tid, people, _ = _organisation()
    got = client.get(_path(tid, people["Cy"]), headers=headers_for(client, tid, "operator")).json()
    assert (got["average"], got["peak"], got["blend"], got["risk_floor"], got["hrs"], got["band"]) == (
        15.0, 15.0, 15.0, 35.0, 35.0, "Moderate")


def test_its_figures_are_what_a_recompute_stores_and_it_says_when_the_stored_were_read(client):
    """A Recompute at NOW (its own two calls: the route takes no as_of) - the explanation equals the stored
    scores of every person; and `scores_as_of` is their stored scores' read moment."""
    from app.scoring.persist import persist_scores
    from app.scoring.service import score_tenant_from_db
    tid, people, _ = _organisation()
    with base.SessionLocal() as s:
        read_at = m._now()
        assert persist_scores(s, tid, *score_tenant_from_db(s, tid, as_of=NOW), read_at=read_at) is None
        stored = {r.employee_id: r for r in s.query(m.EmployeeScoreRow).filter_by(tenant_id=tid)}
    auth = headers_for(client, tid, "org_admin")
    for name in ("Ann", "Bo", "Cy", "Sal"):
        got = client.get(_path(tid, people[name]), headers=auth).json()
        row = stored[people[name]]
        assert (got["hrs"], got["band"], got["si"], got["org_risk"]) == (
            row.hrs, row.hrs_band, row.susceptibility_index, row.org_risk), name
        assert datetime.fromisoformat(got["scores_as_of"]) == row.computed_at, name


# --- scoped like the person API ---------------------------------------------------------------------------
@pytest.mark.parametrize("role", ["org_admin", "operator", "dept_viewer"])
def test_every_role_of_the_organisation_and_the_super_admin(client, role):
    tid, people, _ = _organisation()
    for auth in (headers_for(client, tid, role), headers_for(client, None, "super_admin")):
        assert client.get(_path(tid, people["Ann"]), headers=auth).status_code == 200


@pytest.mark.parametrize("role", ["org_admin", "operator", "dept_viewer"])
def test_a_person_who_left_an_unknown_id_and_another_organisations_person_are_not_found(client, role):
    """For a Finance viewer too: Eve left from Sales - not found, before any department (the person API's
    order)."""
    tid, people, _ = _organisation()
    _, theirs, _ = _organisation("Other")
    auth = headers_for(client, tid, role)
    for eid in (people["Eve"], "00000000-0000-0000-0000-000000000000", theirs["Ann"]):
        r = client.get(_path(tid, eid), headers=auth)
        assert (r.status_code, r.json()) == (404, {"detail": "employee not found"}), eid


def test_a_department_viewer_outside_their_department_is_refused(client):
    tid, people, _ = _organisation()
    finance = headers_for(client, tid, "dept_viewer")                     # the seed's "Finance"
    sales = headers_for(client, tid, "dept_viewer", department_scope="Sales")
    assert client.get(_path(tid, people["Sal"]), headers=finance).status_code == 403
    assert client.get(_path(tid, people["Ann"]), headers=sales).json() == {
        "detail": "outside your department scope"}
    assert client.get(_path(tid, people["Sal"]), headers=sales).status_code == 200


def test_another_organisations_path_is_refused_and_no_session_is_signed_out(client):
    tid, people, _ = _organisation()
    other, theirs, _ = _organisation("Other")
    ours = headers_for(client, tid, "org_admin")
    assert client.get(_path(other, theirs["Ann"]), headers=ours).status_code == 403
    r = TestClient(app).get(_path(tid, people["Ann"]))          # a browser with no session (no cookie)
    assert (r.status_code, r.json()["code"]) == (401, "signed_out")
