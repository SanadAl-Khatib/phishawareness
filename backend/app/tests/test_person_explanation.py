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
from app.tests.local_runs import reads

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


# --- the what-if: the same person some days ahead, with no new event (C7; decision 32 (3); N3563) -----------
def _ahead(client, tid, eid, auth):
    """{days: the explanation as of that many days ahead}, for each number of days it is offered for."""
    got = {}
    for days in (0, 30, 90, 180, 365):
        r = client.get(_path(tid, eid), headers=auth, params={"as_of_days": days})
        assert r.status_code == 200, r.text
        got[days] = r.json()
        # worked out now, for then: the answer says which
        assert (got[days]["as_of_days"], datetime.fromisoformat(got[days]["live_at"])) == (days, NOW)
    return got


def test_some_days_ahead_the_weights_alone_have_moved(client):
    """Ann's one campaign is 180 days old: r 71.5 x 0.5 ** ((180 + days) / 180) = 31.85 at +30, 25.28 at +90,
    17.875 at +180, 8.77 at +365 - the same steps, depth and r; the bands as each figure shows. No
    `as_of_days` is today."""
    tid, people, _ = _organisation()
    auth = headers_for(client, tid, "dept_viewer")
    got = _ahead(client, tid, people["Ann"], auth)
    assert client.get(_path(tid, people["Ann"]), headers=auth).json() == got[0]
    assert {days: (x["hrs"], x["band"], x["si"]) for days, x in got.items()} == {
        0: (35.8, "Moderate", 33.0), 30: (31.8, "Moderate", 29.4), 90: (25.3, "Moderate", 23.3),
        180: (17.9, "Low", 16.5), 365: (8.8, "Low", 8.1)}
    assert {days: x["campaigns"][0]["age_days"] for days, x in got.items()} == {
        0: 180.0, 30: 210.0, 90: 270.0, 180: 360.0, 365: 545.0}
    for x in got.values():
        (c,) = x["campaigns"]
        assert (_steps(c), c["cd"], c["r"]) == ([CLICK, STAY, FOCUS, SENT], 55, 71.5)


def test_what_time_alone_does_not_lower(client):
    """Sal clicked two Tier 1 campaigns made at NOW, and focused a field in one: r 15 and 20. Every campaign
    ages alike, so the average stays 17.5 while their weights add up to 1 or more - at +180 days exactly 1 -
    and only then falls: 35 x 0.5 ** (365 / 180) = 8.58 at +365. The peak falls from the first day: 20, 17.82,
    14.14, 10, 4.90. Cy's HRS is held by the portal's floor, 35.0, however long."""
    tid, people, camps = _organisation()
    with base.SessionLocal() as s:
        second = m.Campaign(tenant_id=tid, name="Second", tier=1, created_at=NOW,
                            attack_vector=m.AttackVector.credential_harvest)
        s.add(second)
        s.flush()
        for kind in (m.EventType.clicked, m.EventType.field_focus):
            s.add(m.InteractionEvent(tenant_id=tid, campaign_id=second.id, employee_id=people["Sal"],
                                     event_type=kind, occurred_at=NOW))
        s.commit()
    auth = headers_for(client, tid, "operator")
    got = _ahead(client, tid, people["Sal"], auth)
    assert {days: (round(x["sum_w"], 3), round(x["average"], 2), round(x["peak"], 2), x["hrs"])
            for days, x in got.items()} == {
        0: (2.0, 17.5, 20.0, 18.8), 30: (1.782, 17.5, 17.82, 17.7), 90: (1.414, 17.5, 14.14, 15.8),
        180: (1.0, 17.5, 10.0, 13.8), 365: (0.49, 8.58, 4.9, 6.7)}
    held = _ahead(client, tid, people["Cy"], auth)
    assert {(x["hrs"], x["band"], x["risk_floor"]) for x in held.values()} == {(35.0, "Moderate", 35.0)}


def test_a_campaign_only_sent_lowers_the_index_ahead_once_its_wait_is_over(client):
    """"Rota", sent 3 days before NOW, does not count today: Ann's index 33.0. At +30 it does, 33 days old:
    66 x 0.4454 = 29.40 over max(0.4454 + 0.8807, 1) = 1.3261: 22.2, not 29.4 - and the HRS is as without
    it."""
    tid, people, _ = _organisation()
    _only_sent(tid, people["Ann"], "Rota", 3)
    got = _ahead(client, tid, people["Ann"], headers_for(client, tid, "operator"))
    assert [(x["ignored"][0]["counts"], x["si"], x["hrs"]) for x in (got[0], got[30])] == [
        (False, 33.0, 35.8), (True, 22.2, 31.8)]


@pytest.mark.parametrize("days", ["1", "31", "-30", "366", "3650", "soon", ""])
def test_any_other_number_of_days_is_refused(client, days):
    tid, people, _ = _organisation()
    r = client.get(_path(tid, people["Ann"]), headers=headers_for(client, tid, "operator"),
                   params={"as_of_days": days})
    assert r.status_code == 422, (days, r.text)
    assert "as_of_days" in r.text


def test_the_what_if_stores_nothing(client):
    tid, people, _ = _organisation()
    auth = headers_for(client, tid, "operator")
    _ahead(client, tid, people["Ann"], auth)
    with base.SessionLocal() as s:
        assert [s.query(t).filter_by(tenant_id=tid).count()
                for t in (m.EmployeeScoreRow, m.CampaignScoreRow)] == [0, 0]


# --- every event counts, and this person alone is read (chat 72: the fourteenth check's fig-4, backend-2) ---
@pytest.mark.parametrize("days, hrs", [(0, 20.0), (30, 17.8)])
def test_an_event_stamped_ahead_of_this_pcs_clock_counts_as_a_recompute_counts_it(client, days, hrs):
    """An event's time is its sender's - a GoPhish server whose clock is ahead, an ingested `occurred_at` -,
    and no score cuts the events at "now" (N3253). Sal clicked "Notice" at NOW and focused a field in it,
    stamped 3 minutes later: 15 + 5 = 20.0 today (15.0 without it), 20 x 0.5 ** (30 / 180) = 17.82 at +30 -
    what a Recompute at NOW, and one 30 days on, stores."""
    from app.scoring.persist import persist_scores
    from app.scoring.service import score_tenant_from_db
    tid, people, camps = _organisation()
    with base.SessionLocal() as s:
        s.add(m.InteractionEvent(tenant_id=tid, campaign_id=camps["Notice"], employee_id=people["Sal"],
                                 event_type=m.EventType.field_focus, occurred_at=NOW + timedelta(minutes=3)))
        s.commit()
        scored = score_tenant_from_db(s, tid, as_of=NOW + timedelta(days=days))
        assert persist_scores(s, tid, *scored, read_at=m._now()) is None
        stored = s.query(m.EmployeeScoreRow.hrs).filter_by(employee_id=people["Sal"]).scalar()
    got = client.get(_path(tid, people["Sal"]), headers=headers_for(client, tid, "operator"),
                     params={"as_of_days": days}).json()
    assert [st["stage"] for st in got["campaigns"][0]["steps"]] == ["clicked", "field_focus"]
    assert got["hrs"] == stored == hrs


def test_it_reads_that_person_alone(client):
    """50 more people with events in the campaign Sal clicked in change neither the statements nor one row
    that they return - and each statement of the load returns Sal's rows: one person, her one event."""
    tid, people, camps = _organisation()
    auth = headers_for(client, tid, "operator")

    def read():
        return client.get(_path(tid, people["Sal"]), headers=auth)

    alone = reads(read)
    assert [n for q, n in alone if "FROM interaction_events" in q] == [1]
    with base.SessionLocal() as s:
        others = [m.Employee(tenant_id=tid, full_name=f"Other {n}", email=f"other{n}@acme.example",
                             department="Sales", job_title="Clerk") for n in range(50)]
        s.add_all(others)
        s.flush()
        s.add_all(m.CampaignTarget(tenant_id=tid, campaign_id=camps["Notice"], employee_id=e.id,
                                   assigned_vector=m.AttackVector.link_only, effective_tier=1)
                  for e in others)
        s.add_all(m.InteractionEvent(tenant_id=tid, campaign_id=camps["Notice"], employee_id=e.id,
                                     event_type=m.EventType.clicked, occurred_at=NOW) for e in others)
        s.commit()
    assert reads(read) == alone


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
