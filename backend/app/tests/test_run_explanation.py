"""Phase 9c, C2 - a local run's explanation (PLAN_PHASE9C_BUILD.md section 8; GATE1_PHASE9C.md 3.7 (2)):
`GET /api/v1/tenants/{tid}/sim/runs/{id}/explanation` - for each person of the run, the HRS before the run (as
of its send, the events until then, the run's own campaign left out), now, and now without the run's campaign,
with the run's share (now less without); each as the service scores them - the portal's floor included - and
none before the send. Beside them the run's own campaign score of the person as a Recompute then stores it
(the manager's N3332): the tier it is weighed by NOW (service.scored_as - never the send's), its depth, r and
the report rule; and the floor when it holds the HRS now (`risk_floor`; N3643). The managers only (decision
42; department viewers 403); the run found by its id and the organisation together (another organisation's
run, or a campaign that is not a local run, 404 - SR-05); polled by the run's view (C6), so it authenticates
quietly: a poll leaves auth_sessions.last_seen_at as it was (SR-02), while the person's explanation - not
polled - counts as activity.

By hand (scoring/constants.py; the organisation's own mode, the average). The run - Tier 2, a credential
harvest - is made and sent at T1; "now" is NOW, 180 days later. "Autumn", a Tier 1 credential harvest, was
made 180 days before T1: at T1 its weight is 0.5, at NOW 0.25; the run's own at NOW 0.5. Each person's weights
add to at most 0.75, under the evidence floor: the denominator is 1.
* Ann - Autumn: clicked, focused, sent (CD 50, r 50.0); the run: opened at the send's own moment, then clicked
  and focused (CD 2 + 15 + 5 = 22, r 22 x 1.3 = 28.6). Before: 50 x 0.5 = 25.0, Moderate - the open stamped at
  the send is the run's, never "before" it. Now: 50 x 0.25 + 28.6 x 0.5 = 12.5 + 14.3 = 26.8, Moderate.
  Without the run: 12.5, Low. The run's share 26.8 - 12.5 = 14.3.
* Bo - Autumn: clicked before T1 (CD 15); focused after it (CD 20); nothing in the run. Before: 15 x 0.5 =
  7.5, Low (the later focus is not counted). Now, and without the run: 20 x 0.25 = 5.0, Low. Share 0.0.
* Cy - the portal's floor of 35; only the run: clicked (CD 15, r 19.5). Before: nothing, 0.0, held at 35.0.
  Now: 19.5 x 0.5 = 9.75 -> 9.8, held at 35.0. Without: 35.0. Moderate throughout; share 0.0.
* Di clicked the run's link and left since: no one's score - not listed (the scoring's rule, N3113).
The run's own score of each: Ann CD 22, r 28.6; Bo nothing scored - 0 and 0; Cy CD 15, r 15 x 1.3 = 19.5.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.db.base as base
from app.accounts import sessions
from app.api import routes_explain, sim_runs
from app.db import models as m
from app.main import app
from app.scoring.persist import persist_scores
from app.scoring.service import score_tenant_from_db
from app.tests.local_runs import (
    draft,
    make_run,
    organisation,
    per_run_cap,
    person,
    reads,
    runs_path,
    send,
    sent_run,
    signed_in,
)

T1 = datetime(2026, 6, 22, 9, 0, tzinfo=timezone.utc)     # the run made and sent
NOW = T1 + timedelta(days=180)
AUTUMN = T1 - timedelta(days=180)
HOUR = timedelta(hours=1)


@pytest.fixture
def client(fresh_db, monkeypatch):
    monkeypatch.setattr(sim_runs, "_now", lambda: T1)
    monkeypatch.setattr(routes_explain, "_now", lambda: NOW)
    return TestClient(app)


def _path(tid, run_id):
    return runs_path(tid, f"/{run_id}/explanation")


def _events(tid, campaign_id, who, *kinds, at):
    with base.SessionLocal() as s:
        for kind in kinds:
            s.add(m.InteractionEvent(tenant_id=tid, campaign_id=campaign_id, employee_id=who,
                                     event_type=m.EventType(kind), occurred_at=at))
        s.commit()


def _the_run(client):
    """The module's organisation and its sent run: (tid, the operator's header, {name: id}, the run's id, the
    Autumn campaign's id)."""
    tid = organisation()
    with base.SessionLocal() as s:
        s.execute(text("UPDATE tenants SET hrs_aggregation = 'average' WHERE id = :t"), {"t": tid})
        autumn = m.Campaign(tenant_id=tid, name="Autumn", tier=1,
                            attack_vector=m.AttackVector.credential_harvest,
                            status=m.CampaignStatus.completed, created_at=AUTUMN)
        s.add(autumn)
        s.commit()
        autumn_id = autumn.id
    people = {name: person(tid, name) for name in ("Ann", "Bo", "Cy", "Di")}
    with base.SessionLocal() as s:
        s.get(m.Employee, people["Cy"]).risk_floor = 35.0
        s.commit()
    _events(tid, autumn_id, people["Ann"], "clicked", "field_focus", "submitted", at=AUTUMN + HOUR)
    _events(tid, autumn_id, people["Bo"], "clicked", at=AUTUMN + HOUR)
    auth, _ = signed_in(tid, "operator")
    run = make_run(client, tid, auth, list(people.values()), tier=2)
    draft(run["id"])
    assert send(client, tid, run["id"], auth).status_code == 200
    _events(tid, run["id"], people["Ann"], "opened", at=T1)
    _events(tid, run["id"], people["Ann"], "clicked", "field_focus", at=T1 + HOUR)
    _events(tid, run["id"], people["Cy"], "clicked", at=T1 + HOUR)
    _events(tid, run["id"], people["Di"], "clicked", at=T1 + HOUR)
    _events(tid, autumn_id, people["Bo"], "field_focus", at=T1 + 2 * HOUR)
    with base.SessionLocal() as s:
        s.get(m.Employee, people["Di"]).active = False
        s.commit()
    return tid, auth, people, run["id"], autumn_id


def test_each_person_before_the_run_now_and_without_it(client):
    tid, auth, people, run_id, _ = _the_run(client)
    r = client.get(_path(tid, run_id), headers=auth)
    assert r.status_code == 200, r.text
    got = r.json()
    assert (got["run_id"], datetime.fromisoformat(got["started_at"])) == (run_id, T1)
    assert [(p["employee_id"], p["hrs_before"], p["band_before"], p["hrs_now"], p["band_now"],
             p["hrs_without_run"], p["run_share"]) for p in got["people"]] == [
        (people["Ann"], 25.0, "Moderate", 26.8, "Moderate", 12.5, 14.3),
        (people["Bo"], 7.5, "Low", 5.0, "Low", 5.0, 0.0),
        (people["Cy"], 35.0, "Moderate", 35.0, "Moderate", 35.0, 0.0)]


def _of_the_run(client, tid, auth, run_id):
    """Each person's own score of the run as the explanation serves it: {id: (tier, cd, r, report_rule)}."""
    got = client.get(_path(tid, run_id), headers=auth)
    assert got.status_code == 200, got.text
    return {p["employee_id"]: (p["tier"], p["cd"], p["r"], p["report_rule"]) for p in got.json()["people"]}


def _recomputed(tid, run_id):
    """What a Recompute at NOW stores of the run (its own two calls: the route takes no as_of): {id: (depth,
    r)}."""
    with base.SessionLocal() as s:
        assert persist_scores(s, tid, *score_tenant_from_db(s, tid, as_of=NOW), read_at=m._now()) is None
        return {row.employee_id: (row.compromise_depth, row.campaign_risk_severity)
                for row in s.query(m.CampaignScoreRow).filter_by(tenant_id=tid, campaign_id=run_id)}


def test_the_runs_own_score_of_each_person_is_what_a_recompute_stores(client):
    tid, auth, people, run_id, _ = _the_run(client)
    own = _of_the_run(client, tid, auth, run_id)
    assert own == {people["Ann"]: (2, 22, 28.6, None), people["Bo"]: (2, 0, 0, None),
                   people["Cy"]: (2, 15, 19.5, None)}
    # Bo did nothing in it: no row - and so nothing scored
    assert _recomputed(tid, run_id) == {people["Ann"]: (22, 28.6), people["Cy"]: (15, 19.5)}


def test_the_tier_is_the_one_the_person_is_scored_on_now_not_the_sends(client):
    """A Tier 3 run: Meg had a manager on file at the send and Nik none - sent Tier 3 and Tier 2. Since then
    Meg's was taken off the roster and Nik's added: the scores weigh Meg's as Tier 2 (22 x 1.3 = 28.6) and
    Nik's as Tier 3 (22 x 1.6 = 35.2), and so does the explanation - the run's own list keeps what each was
    sent."""
    tid = organisation()
    meg = person(tid, "Meg", manager_email="boss@acme.example")
    nik = person(tid, "Nik")
    person(tid, "The boss", email="boss@acme.example")
    auth, _ = signed_in(tid, "operator")
    run = sent_run(client, tid, auth, [meg, nik], tier=3)
    for who in (meg, nik):
        _events(tid, run["id"], who, "opened", "clicked", "field_focus", at=T1 + HOUR)
    assert _of_the_run(client, tid, auth, run["id"]) == {meg: (3, 22, 35.2, None), nik: (2, 22, 28.6, None)}
    with base.SessionLocal() as s:
        s.get(m.Employee, meg).manager_email = None
        s.get(m.Employee, nik).manager_email = "boss@acme.example"
        s.commit()
    assert _of_the_run(client, tid, auth, run["id"]) == {meg: (2, 22, 28.6, None), nik: (3, 22, 35.2, None)}
    assert _recomputed(tid, run["id"]) == {meg: (22, 28.6), nik: (22, 35.2)}
    sent_as = client.get(runs_path(tid, f"/{run['id']}"), headers=auth).json()["people"]
    assert {p["employee_id"]: p["effective_tier"] for p in sent_as} == {meg: 3, nik: 2}


def test_the_report_rule_and_what_it_leaves(client):
    """Reported without engaging: depth 0, r the protective credit, -10. Reported after a click: CD (2 + 15) x
    0.4 = 6.8, x 1.3 = 8.84."""
    tid = organisation()
    pat, quin = person(tid, "Pat"), person(tid, "Quin")
    auth, _ = signed_in(tid, "operator")
    run = sent_run(client, tid, auth, [pat, quin])
    _events(tid, run["id"], pat, "opened", "reported", at=T1 + HOUR)
    _events(tid, run["id"], quin, "opened", "clicked", "reported", at=T1 + HOUR)
    assert _of_the_run(client, tid, auth, run["id"]) == {pat: (2, 0, -10, "protective"),
                                                         quin: (2, 6.8, 8.84, "partial_credit")}
    assert _recomputed(tid, run["id"]) == {pat: (0, -10), quin: (6.8, 8.84)}


def test_the_floor_is_named_only_when_it_holds_the_score_now_as_the_persons_own_explanation_names_it(client):
    """`risk_floor` (the fourteenth check's fig-2; N3643): the portal's baseline floor when it lifted the HRS
    now, as it is on file - else none, whatever it did to the HRS before the run or without it. Each clicked
    and focused the run's page: CD 20, r 20 x 1.3 = 26.0, at NOW x 0.5 = 13.0.
    * Hal - 25.04: 13.0 lifted to 25.0, and the floor said as on file, 25.04.
    * Ida - 10: 13.0 stands on its own - none, though without the run (and before it) she is held at 10.0.
    * Jon - 13.0: the floor equals his score, so it lifts nothing.
    * Kim - no floor. Lou - 40, nothing done: 0.0 held at 40.0."""
    tid = organisation()
    floors = {"Hal": 25.04, "Ida": 10.0, "Jon": 13.0, "Kim": None, "Lou": 40.0}
    people = {name: person(tid, name) for name in floors}
    with base.SessionLocal() as s:
        for name, floor in floors.items():
            s.get(m.Employee, people[name]).risk_floor = floor
        s.commit()
    auth, _ = signed_in(tid, "operator")
    run_id = sent_run(client, tid, auth, list(people.values()))["id"]
    for name in ("Hal", "Ida", "Jon", "Kim"):
        _events(tid, run_id, people[name], "clicked", "field_focus", at=T1 + HOUR)
    got = {p["employee_id"]: p for p in client.get(_path(tid, run_id), headers=auth).json()["people"]}
    assert {name: (got[eid]["hrs_before"], got[eid]["hrs_now"], got[eid]["hrs_without_run"],
                   got[eid]["risk_floor"]) for name, eid in people.items()} == {
        "Hal": (25.0, 25.0, 25.0, 25.04), "Ida": (10.0, 13.0, 10.0, None), "Jon": (13.0, 13.0, 13.0, None),
        "Kim": (0.0, 13.0, 0.0, None), "Lou": (40.0, 40.0, 40.0, 40.0)}
    for eid in people.values():
        own = client.get(f"/api/v1/tenants/{tid}/dashboard/employees/{eid}/explanation", headers=auth).json()
        assert (own["risk_floor"], own["hrs"]) == (got[eid]["risk_floor"], got[eid]["hrs_now"])


def test_before_its_send_nothing_is_scored_and_the_tier_is_known(client):
    tid = organisation()
    ann = person(tid, "Ann", manager_email="boss@acme.example")
    bo = person(tid, "Bo")
    auth, _ = signed_in(tid, "operator")
    run = make_run(client, tid, auth, [ann, bo], tier=3)
    assert _of_the_run(client, tid, auth, run["id"]) == {ann: (3, 0, 0, None), bo: (2, 0, 0, None)}


def test_before_its_send_a_run_has_no_before_and_no_share(client):
    tid, auth, people, _, _ = _the_run(client)
    later = make_run(client, tid, auth, [people["Ann"], people["Bo"]], name="Not sent yet")
    got = client.get(_path(tid, later["id"]), headers=auth).json()
    assert got["started_at"] is None
    assert [(p["hrs_before"], p["band_before"], p["hrs_now"], p["hrs_without_run"], p["run_share"])
            for p in got["people"]] == [(None, None, 26.8, 26.8, 0.0), (None, None, 5.0, 5.0, 0.0)]


@pytest.mark.parametrize("role", ["org_admin", "operator"])
def test_the_managers_and_the_super_admin_read_it_and_a_department_viewer_does_not(client, role):
    tid, _, _, run_id, _ = _the_run(client)
    assert client.get(_path(tid, run_id), headers=signed_in(tid, role)[0]).status_code == 200
    assert client.get(_path(tid, run_id), headers=signed_in(None, "super_admin")[0]).status_code == 200
    viewer = client.get(_path(tid, run_id), headers=signed_in(tid, "dept_viewer")[0])
    assert viewer.status_code == 403


def test_another_organisations_run_and_a_campaign_that_is_no_run_are_not_found(client):
    tid, auth, _, run_id, autumn_id = _the_run(client)
    other = organisation("Other")
    theirs = make_run(client, other, signed_in(other, "operator")[0], [person(other, "Oz")])
    for rid in (theirs["id"], autumn_id, "00000000-0000-0000-0000-000000000000"):
        r = client.get(_path(tid, rid), headers=auth)
        assert (r.status_code, r.json()) == (404, {"detail": "run not found"}), rid
    # and their path, by this organisation's operator
    assert client.get(_path(other, theirs["id"]), headers=auth).status_code == 403


def _last_seen(account):
    with base.engine.connect() as c:
        return c.execute(text("SELECT last_seen_at FROM auth_sessions "
                              "WHERE user_id = :u AND stage = 'active'"), {"u": account["id"]}).scalar_one()


def test_a_poll_never_keeps_the_session_alive(client, monkeypatch):
    """The run's explanation leaves last_seen_at as it was; the person's explanation - not polled - counts."""
    tid, _, people, run_id, _ = _the_run(client)
    clock = [datetime(2026, 12, 19, 9, 0, tzinfo=timezone.utc)]
    monkeypatch.setattr(sessions, "_now", lambda: clock[0])
    auth, account = signed_in(tid, "operator")
    before = _last_seen(account)
    clock[0] += timedelta(minutes=5)                # a touch is due (sessions.TOUCH_EVERY)
    assert client.get(_path(tid, run_id), headers=auth).status_code == 200
    assert _last_seen(account) == before
    person_path = f"/api/v1/tenants/{tid}/dashboard/employees/{people['Ann']}/explanation"
    assert client.get(person_path, headers=auth).status_code == 200
    assert _last_seen(account) != before


# --- every event counts, and only the run's people are read (chat 72: the check's fig-4 and backend-2) ------
def test_an_event_stamped_ahead_of_this_pcs_clock_counts_as_a_recompute_counts_it(client):
    """An event's time is its sender's - a GoPhish server whose clock is ahead, an ingested `occurred_at` -,
    and no score cuts the events at "now" (N3253): each figure of now takes one stamped 3 minutes after NOW,
    as the Recompute at NOW does.
    * Bo: Autumn's submit, ahead: (15 + 5 + 30) x 1.0 = 50 x 0.25 = 12.5, with the run and without it (cut at
      NOW: 5.0).
    * Cy: the run's focus, ahead: CD 15 + 5 = 20, r 26.0 x 0.5 = 13.0 - over his floor, now 10, which then
      holds nothing (cut at NOW: 19.5 x 0.5 = 9.8, held at 10.0)."""
    tid, auth, people, run_id, autumn_id = _the_run(client)
    with base.SessionLocal() as s:
        s.get(m.Employee, people["Cy"]).risk_floor = 10.0
        s.commit()
    ahead = NOW + timedelta(minutes=3)
    _events(tid, autumn_id, people["Bo"], "submitted", at=ahead)
    _events(tid, run_id, people["Cy"], "field_focus", at=ahead)
    got = {p["employee_id"]: p for p in client.get(_path(tid, run_id), headers=auth).json()["people"]}
    bo, cy = got[people["Bo"]], got[people["Cy"]]
    assert (bo["hrs_before"], bo["hrs_now"], bo["hrs_without_run"], bo["run_share"]) == (7.5, 12.5, 12.5, 0.0)
    assert (cy["cd"], cy["r"], cy["hrs_now"], cy["risk_floor"]) == (20, 26.0, 13.0, None)
    assert _recomputed(tid, run_id)[people["Cy"]] == (20, 26.0)
    with base.SessionLocal() as s:
        stored = {row.employee_id: row.hrs for row in s.query(m.EmployeeScoreRow).filter_by(tenant_id=tid)}
    assert {eid: p["hrs_now"] for eid, p in got.items()} == {eid: stored[eid] for eid in got}


def test_it_is_one_load_of_the_runs_people_alone(client):
    """The run's explanation is polled: it only reads, in as many statements for 10 people as for 1 - one
    load, scored three times -, and 50 more people of the organisation with events of their own, in a
    campaign the run's people were in too, change neither the statements nor one row that they return."""
    tid = organisation()
    per_run_cap(10)
    auth, _ = signed_in(tid, "operator")
    everyone = [person(tid) for _ in range(11)]
    runs = [sent_run(client, tid, auth, people, name=f"Run of {len(people)}")["id"]
            for people in (everyone[:1], everyone[1:])]
    with base.SessionLocal() as s:
        autumn = m.Campaign(tenant_id=tid, name="Autumn", tier=1, attack_vector=m.AttackVector.link_only,
                            status=m.CampaignStatus.completed, created_at=AUTUMN)
        s.add(autumn)
        s.commit()
        autumn_id = autumn.id

    def took_part(who):
        with base.SessionLocal() as s:
            s.add_all(m.CampaignTarget(tenant_id=tid, campaign_id=autumn_id, employee_id=p, effective_tier=1,
                                       assigned_vector=m.AttackVector.link_only) for p in who)
            s.commit()
        for p in who:
            _events(tid, autumn_id, p, "opened", "clicked", at=AUTUMN + HOUR)

    took_part(everyone)
    one, ten = (reads(lambda run_id=run_id: client.get(_path(tid, run_id), headers=auth)) for run_id in runs)
    assert [q for q, _ in ten if not q.startswith("SELECT")] == []
    assert [q for q, _ in one] == [q for q, _ in ten]
    assert sum("FROM interaction_events" in q for q, _ in ten) == 1
    took_part([person(tid) for _ in range(50)])
    assert reads(lambda: client.get(_path(tid, runs[1]), headers=auth)) == ten
