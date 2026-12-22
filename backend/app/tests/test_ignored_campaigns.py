"""Phase 9c, D1 - (d) for the Susceptibility Index (PLAN_PHASE9C_BUILD.md section 9 D1 and section 12's
row "(d): a send moves no HRS, counts, trend or portal signal; the SI after 7 days"; GATE1_PHASE9C.md
section 5 and decisions 24 (1), 25 (1); GATE1_PHASE9B.md 4.4).

"sent" is a kind of event now (EventType.sent): who was sent a campaign. A local run's send writes one a
person, source "simulation", each once (N3112). A campaign whose only events are sends is IGNORED (the
engine's split, engine.ignored_campaign): it is never a campaign score - out of the HRS (the average, the
peak and the evidence floor's denominator), out of campaigns_scored and campaigns_engaged, out of the
summary's count and its "most damaging", and no row is stored for it - and it counts as a 0 in the
Susceptibility Index's own total (its weight added to the SI's denominator alone) once IGNORED_AFTER_DAYS
(7) have passed since its last send, judged against as_of: the same rule for the stored scores and for
each trend point. The summary says how many count. A send beside any other event adds nothing.

A local run that ended - halted or completed - before the 7 days had passed since the send is never counted
for somebody who was only sent it (H-b; the user, 22 Dec 2026: "Stop counting them"; design call N3691): not
in the index, not in "and N ignored", not in the explanation, at no later day. One still running, one that
ended later, and a campaign with no end on record - GoPhish's, the seed's - count as said above.

By hand (scoring/constants.py): a Tier 1 credential harvest clicked - depth 15, r 15 x 1.0 = 15.0 (HRS),
15 x 1.4 = 21.0 (SI). A weight is 0.5 ** (age / 180): 1 at age 0, 0.5 at 180 days. The server's default
blend, alpha 0.5.
* "a" clicked, dated A (weight 1); "b" ignored, dated 180 days before A (weight 0.5), sent 7 days before A.
  HRS: average 15 / max(1, 1) = 15, peak 15 - 15.0, Low (were "b" in the HRS: average 15 / 1.5 = 10, blend
  12.5). SI: 21 / max(1 + 0.5, 1) = 14.0 once "b" counts - 21.0 before.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select

import app.db.base as base
from app.api import routes_dashboard, routes_explain, sim_runs
from app.db import models as m
from app.main import app
from app.scoring import constants as C
from app.scoring import engine, service
from app.scoring.engine import CampaignContext, Event, score_campaign, score_employee
from app.scoring.explanation import explain
from app.tests.accounts import headers_for
from app.tests.local_runs import draft, make_run, organisation, person, runs_path, send, signed_in

UTC = timezone.utc
A = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)             # the moment scored at
WEEK = timedelta(days=7)                                  # the wait (decision 25 (1))
CLICKED = ("susceptibility {si}/100 across 1 campaign(s){ignored}. Most damaging: Tier-1 credential_harvest "
           "(depth 15).")


def _ctx(cid: str, dated: datetime) -> CampaignContext:
    return CampaignContext(campaign_id=cid, tier=1, vector="credential_harvest", campaign_date=dated)


def _clicked(dated: datetime = A):
    return score_campaign([Event("clicked", occurred_at=dated)], _ctx("a", dated))


def _ignored(sent: datetime, dated: datetime = A - timedelta(days=180), cid: str = "b"):
    return engine.ignored_campaign([Event("sent", occurred_at=sent)], _ctx(cid, dated))


def test_the_wait_is_7_days():
    assert C.IGNORED_AFTER_DAYS == 7


# --- the engine's split ------------------------------------------------------------------------------------
def test_a_campaign_whose_only_events_are_sends_is_ignored_with_its_last_send():
    dated = A - timedelta(days=180)
    first, last = A - timedelta(days=10), A - timedelta(days=2)
    events = [Event("sent", occurred_at=first), Event("sent", occurred_at=last)]
    assert engine.ignored_campaign(events, _ctx("b", dated)) == engine.Ignored("b", dated, last)
    # a naive time means UTC (app.timeutil)
    naive = engine.ignored_campaign([Event("sent", occurred_at=A.replace(tzinfo=None))],
                                    _ctx("b", dated.replace(tzinfo=None)))
    assert naive == engine.Ignored("b", dated, A)


@pytest.mark.parametrize("events", [
    [],
    [Event("clicked", occurred_at=A)],
    [Event("sent", occurred_at=A), Event("opened", occurred_at=A)],
    [Event("sent", occurred_at=A), Event("reported", occurred_at=A)],
])
def test_a_campaign_with_any_other_event_or_none_is_not_ignored(events):
    assert engine.ignored_campaign(events, _ctx("b", A)) is None


def test_a_send_beside_other_events_adds_nothing_to_the_campaign():
    for kinds in (["clicked"], ["opened", "clicked", "submitted"], ["reported"], ["opened", "reported"],
                  ["dwell"]):
        without = score_campaign([Event(k, occurred_at=A) for k in kinds], _ctx("a", A))
        with_send = score_campaign([Event("sent", occurred_at=A)] + [Event(k, occurred_at=A) for k in kinds],
                                   _ctx("a", A))
        assert with_send == without, kinds


# --- the HRS, its counts and its summary leave it out -------------------------------------------------------
def test_an_ignored_campaign_moves_no_hrs_count_or_most_damaging_and_lowers_the_si_once_it_counts():
    alone = score_employee([_clicked()], "Staff", as_of=A, aggregation="blend")
    counted = score_employee([_clicked()], "Staff", as_of=A, aggregation="blend",
                             ignored=[_ignored(A - WEEK)])
    for es in (alone, counted):
        assert (es.hrs, es.hrs_band, es.org_risk, es.campaigns_scored, es.campaigns_engaged) == (
            15.0, "Low", 15.0, 1, 1)
        assert [cs.campaign_id for cs in es.campaign_scores] == ["a"]
    assert (alone.susceptibility_index, alone.campaigns_ignored) == (21.0, 0)
    assert (counted.susceptibility_index, counted.campaigns_ignored) == (14.0, 1)
    assert alone.summary == "HRS 15.0/100 (Low); " + CLICKED.format(si=21, ignored="")
    assert counted.summary == "HRS 15.0/100 (Low); " + CLICKED.format(si=14, ignored=" and 1 ignored")


@pytest.mark.parametrize("mode", ["average", "peak", "blend"])
def test_in_every_mode_the_hrs_is_as_without_it(mode):
    for ignored in ([_ignored(A - WEEK)], [_ignored(A - WEEK), _ignored(A - 2 * WEEK, A, "c")]):
        assert score_employee([_clicked()], "Staff", as_of=A, aggregation=mode, ignored=ignored).hrs == 15.0


def test_the_most_damaging_campaign_is_never_an_ignored_one():
    """Bo only reported "a" (protective: r -10, his only residual) and ignored "b": the peak and "most
    damaging" are "a"'s - an ignored campaign's 0 is no residual. HRS 0.0 (held at 0); SI 0 / 1.5 = 0."""
    reported = score_campaign([Event("reported", occurred_at=A)], _ctx("a", A))
    es = score_employee([reported], "Staff", as_of=A, ignored=[_ignored(A - WEEK)])
    assert (es.hrs, es.susceptibility_index, es.campaigns_scored, es.campaigns_ignored) == (0.0, 0.0, 1, 1)
    assert es.summary == ("HRS 0.0/100 (Low); susceptibility 0/100 across 1 campaign(s) and 1 ignored. Most "
                          "damaging: Tier-1 credential_harvest (depth 0).")


def test_a_person_with_only_ignored_campaigns_has_none_scored_and_is_told_how_many():
    es = score_employee([], "Staff", as_of=A, ignored=[_ignored(A - WEEK), _ignored(A - 2 * WEEK, A, "c")])
    assert (es.hrs, es.hrs_band, es.susceptibility_index, es.org_risk, es.campaigns_scored,
            es.campaigns_engaged, es.campaign_scores, es.campaigns_ignored) == (
        0.0, "Low", 0.0, 0.0, 0, 0, [], 2)
    assert es.summary == "No campaigns scored yet; 2 ignored."
    # one still waiting is not said
    es = score_employee([], "Staff", as_of=A, ignored=[_ignored(A - WEEK + timedelta(seconds=1))])
    assert (es.summary, es.campaigns_ignored) == (engine.NO_CAMPAIGNS, 0)


def test_the_portals_floor_keeps_the_ignored_count_in_its_words():
    es = score_employee([], "Staff", as_of=A, ignored=[_ignored(A - WEEK)])
    assert engine.lift_to_floor(es, 35.0) is True
    assert es.summary == ("HRS 35.0/100 (Moderate), held at the remediation portal's baseline floor; no "
                          "campaigns scored yet; 1 ignored.")
    es = score_employee([_clicked()], "Staff", as_of=A, aggregation="blend", ignored=[_ignored(A - WEEK)])
    assert engine.lift_to_floor(es, 35.0) is True
    assert es.summary == ("HRS 35.0/100 (Moderate), held at the remediation portal's baseline floor - 15.0 "
                          "from their campaigns; " + CLICKED.format(si=14, ignored=" and 1 ignored"))


@pytest.mark.parametrize("words", ["No campaigns scored yet; 0 ignored.",
                                   "No campaigns scored yet; 1 ignored",
                                   "No campaigns scored yet; one ignored.",
                                   "No campaigns scored yet, imported.",
                                   "No campaigns scored yet. Imported from the old system.",
                                   "No campaigns scored yet; 1 ignored. Imported from the old system."])
def test_words_that_only_look_like_the_ignored_count_are_kept_whole_under_the_floor(words):
    """N3252's rule: only score_of's own words are rewritten - any other words are kept, the floored HRS
    before them."""
    es = engine.EmployeeScore(hrs=10.0, hrs_band="Low", susceptibility_index=0.0, org_risk=10.0,
                              role_sensitivity=1.0, campaigns_scored=0, summary=words)
    assert engine.lift_to_floor(es, 35.0) is True
    assert es.summary == f"HRS 35.0/100 (Moderate), held at the remediation portal's baseline floor; {words}"


# --- the SI after 7 days, judged against as_of -------------------------------------------------------------
@pytest.mark.parametrize("since, counts", [
    (WEEK, True),                                       # 7 days: it counts
    (WEEK + timedelta(days=300), True),
    (WEEK - timedelta(microseconds=1), False),          # a moment before: not yet ignored
    (timedelta(days=2), False),
    (timedelta(0), False),
    (-timedelta(days=30), False),                       # sent after as_of: not yet
])
def test_it_counts_in_the_si_only_once_7_days_have_passed_since_its_send(since, counts):
    es = score_employee([_clicked()], "Staff", as_of=A, ignored=[_ignored(A - since)])
    assert (es.susceptibility_index, es.campaigns_ignored, es.hrs) == ((14.0, 1, 15.0) if counts else
                                                                       (21.0, 0, 15.0))


def test_a_campaign_sent_again_waits_from_its_last_send():
    """Sent 10 days before A and again 2 days before: not ignored yet (N3271)."""
    again = engine.ignored_campaign([Event("sent", occurred_at=A - timedelta(days=10)),
                                     Event("sent", occurred_at=A - timedelta(days=2))],
                                    _ctx("b", A - timedelta(days=180)))
    assert score_employee([_clicked()], "Staff", as_of=A, ignored=[again]).susceptibility_index == 21.0


def test_its_weight_is_its_campaigns_age_decayed_as_any_campaigns():
    """Dated 360 days before A (weight 0.25): SI 21 / 1.25 = 16.8; dated at A (weight 1): 21 / 2 = 10.5."""
    for dated, si in ((A - timedelta(days=360), 16.8), (A, 10.5)):
        ignored = [_ignored(A - WEEK, dated)]
        assert score_employee([_clicked()], "Staff", as_of=A, ignored=ignored).susceptibility_index == si


def test_the_si_keeps_the_evidence_floor():
    """A lone click 180 days old (weight 0.5): 10.5 / max(0.5, 1) = 10.5; with an ignored campaign of weight
    0.5 the SI's total weight is 1.0 - still 10.5; with one of weight 1 it is 1.5: 10.5 / 1.5 = 7.0."""
    old = _clicked(A - timedelta(days=180))
    assert score_employee([old], "Staff", as_of=A).susceptibility_index == 10.5
    assert score_employee([old], "Staff", as_of=A, ignored=[_ignored(A - WEEK)]).susceptibility_index == 10.5
    assert score_employee([old], "Staff", as_of=A,
                          ignored=[_ignored(A - WEEK, A)]).susceptibility_index == 7.0


# --- the explanation shows it on the SI side ---------------------------------------------------------------
def test_the_explanation_shows_each_ignored_campaign_on_the_si_side():
    """"b" counts; "c" was sent two days ago; "d" is sent after as_of (its days held at 0, as an age is)."""
    counted, waiting = _ignored(A - WEEK), _ignored(A - timedelta(days=2), A - timedelta(days=360), "c")
    later = _ignored(A + timedelta(days=1), A, "d")
    ex = explain([_clicked()], "Staff", as_of=A, aggregation="blend", ignored=[counted, waiting, later])
    assert [(i.campaign_id, i.campaign_date, i.sent_at, i.days_since_sent, i.counts, i.age_days, i.w)
            for i in ex.ignored] == [("b", A - timedelta(days=180), A - WEEK, 7.0, True, 180.0, 0.5),
                                     ("c", A - timedelta(days=360), A - timedelta(days=2), 2.0, False, 360.0,
                                      0.25),
                                     ("d", A, A + timedelta(days=1), 0.0, False, 0.0, 1.0)]
    # the HRS side: as without them; the SI side: "b"'s weight in its own total, "c" not yet
    assert (ex.sum_w, ex.denominator, ex.hrs, ex.sum_w_si, ex.denominator_si, ex.si) == (
        1.0, 1.0, 15.0, 1.5, 1.5, 14.0)
    [a] = ex.campaigns
    assert (a.share, a.share_si) == (15.0, 14.0)
    without = explain([_clicked()], "Staff", as_of=A, aggregation="blend")
    assert (without.ignored, without.sum_w_si, without.denominator_si, without.si) == ((), 1.0, 1.0, 21.0)


def test_the_synthetic_scoring_splits_alike():
    """service.score_synthetic (scripts/run_synthetic.py): Ann clicked "a" and was only sent "b" - "b" is no
    campaign score, and a 0 in her SI once it counts."""
    from app.synthetic.generator import SynCampaign, SynEmployee, SynEvent, SyntheticDataset
    ann = SynEmployee(employee_id="e1", full_name="Ann", email="ann@acme.example", department="Finance",
                      job_title="Clerk", seniority_level="Staff", manager_email=None, _susceptibility=0.5)
    dataset = SyntheticDataset(
        tenant_name="Acme", employees=[ann],
        campaigns=[SynCampaign("a", "A", 1, "credential_harvest", A),
                   SynCampaign("b", "B", 1, "credential_harvest", A - timedelta(days=180))],
        events=[SynEvent("e1", "a", "clicked", occurred_at=A),
                SynEvent("e1", "b", "sent", occurred_at=A - WEEK)],
        assigned={("a", "e1"): ("credential_harvest", 1), ("b", "e1"): ("credential_harvest", 1)})
    scores, campaign_scores = service.score_synthetic(dataset, as_of=A)
    assert [(eid, cs.campaign_id) for eid, cs in campaign_scores] == [("e1", "a")]
    es = scores["e1"]
    assert (es.hrs, es.susceptibility_index, es.campaigns_scored, es.campaigns_ignored) == (15.0, 14.0, 1, 1)


# --- through the database: the send, the Recompute, the trends, the portal's signal ------------------------
TOKEN = "portal-service-token-ignored-0123456789abcdef"    # a test value, not a secret
S = datetime(2026, 11, 2, 9, 0, tzinfo=UTC)                # the run made and sent
WINTER = S + WEEK - timedelta(days=180)                     # Winter's date: 180 days old a week after the
                                                            # send


class _Clock(datetime):
    """The scoring service's and the trends' clock (Recompute and the trends score "now")."""
    at = S

    @classmethod
    def now(cls, tz=None):
        return cls.at.astimezone(tz) if tz is not None else cls.at.replace(tzinfo=None)


@pytest.fixture
def client(fresh_db, monkeypatch):
    monkeypatch.setattr(sim_runs, "_now", lambda: S)
    monkeypatch.setattr(service, "datetime", _Clock)
    monkeypatch.setattr(routes_dashboard, "datetime", _Clock)
    monkeypatch.setattr(routes_explain, "_now", lambda: _Clock.at)
    monkeypatch.setattr(_Clock, "at", S)
    return TestClient(app)


def _organisation(client, name: str, *, sent: bool) -> dict:
    """An organisation ticked and with a profile: Ann, Bo and Cy; Winter (a Tier 1 credential harvest) that
    Ann and Cy clicked; a local run of Ann and Bo made at S with its draft approved - sent at S when `sent`.
    Its ids, by name, its operator's header and its administrator's."""
    tid = organisation(name)
    people = {who: person(tid, who) for who in ("Ann", "Bo", "Cy")}
    with base.SessionLocal() as s:
        s.get(m.Tenant, tid).portal_service_token = TOKEN
        winter = m.Campaign(tenant_id=tid, name="Winter", tier=1,
                            attack_vector=m.AttackVector.credential_harvest,
                            status=m.CampaignStatus.completed, created_at=WINTER)
        s.add(winter)
        s.flush()
        for who in ("Ann", "Cy"):
            s.add(m.InteractionEvent(tenant_id=tid, campaign_id=winter.id, employee_id=people[who],
                                     event_type=m.EventType.clicked, occurred_at=WINTER,
                                     event_metadata={"source": "gophish"}))
        s.commit()
        winter_id = winter.id
    auth, _ = signed_in(tid, "operator")
    run = make_run(client, tid, auth, [people["Ann"], people["Bo"]], tier=1)
    draft(run["id"])
    if sent:
        assert send(client, tid, run["id"], auth).status_code == 200
    return {"tid": tid, "auth": auth, "admin": headers_for(client, tid), "run": run["id"],
            "Winter": winter_id, **people}


def _events(campaign_id: str) -> list[tuple]:
    """The campaign's events: (person, kind, source, when), by person."""
    e = m.InteractionEvent
    with base.SessionLocal() as s:
        return sorted((r.employee_id, r.event_type.value, (r.event_metadata or {}).get("source"),
                       r.occurred_at) for r in s.scalars(select(e).where(e.campaign_id == campaign_id)))


def _recompute(client, org: dict, at: datetime) -> dict:
    """POST recompute with the clock at `at`: its answer."""
    _Clock.at = at
    r = client.post(f"/api/v1/tenants/{org['tid']}/recompute", headers=org["admin"])
    assert r.status_code == 200, r.text
    return r.json()


def _stored(org: dict) -> dict:
    """The stored scores by name: each person's row and the campaign rows ((campaign, person) names)."""
    name = {org[who]: who for who in ("Ann", "Bo", "Cy")}
    campaign = {org["Winter"]: "Winter", org["run"]: "the run"}
    e, c = m.EmployeeScoreRow, m.CampaignScoreRow
    with base.SessionLocal() as s:
        people = {name[r.employee_id]: (r.hrs, r.hrs_band, r.org_risk, r.campaigns_scored,
                                        r.campaigns_engaged, r.susceptibility_index, r.summary)
                  for r in s.scalars(select(e).where(e.tenant_id == org["tid"]))}
        campaigns = sorted((campaign[r.campaign_id], name[r.employee_id])
                           for r in s.scalars(select(c).where(c.tenant_id == org["tid"])))
    return {"people": people, "campaigns": campaigns}


def _signals(client, org: dict) -> dict:
    """The portal's signal of each person, by name - all but their ids, address and organisation."""
    r = client.get(f"/api/v1/tenants/{org['tid']}/portal/employees", headers={"X-Portal-Token": TOKEN})
    assert r.status_code == 200, r.text
    name = {org[who]: who for who in ("Ann", "Bo", "Cy")}
    return {name[x["employee_id"]]: {k: v for k, v in x.items() if k not in ("employee_id", "email",
                                                                             "organisation", "full_name")}
            for x in r.json()}


def _trends(client, org: dict, at: datetime) -> tuple[list, list]:
    """The organisation's trend and Ann's, with the clock at `at`: three points a week apart."""
    _Clock.at = at
    prefix = f"/api/v1/tenants/{org['tid']}/dashboard"
    paths = (f"{prefix}/trend?weeks=3&step_days=7",
             f"{prefix}/employees/{org['Ann']}/trend?weeks=3&step_days=7")
    got = [client.get(path, headers=org["admin"]) for path in paths]
    assert [r.status_code for r in got] == [200, 200], [r.text for r in got]
    return got[0].json()["points"], got[1].json()["points"]


def test_the_runs_send_writes_one_sent_a_person_from_the_simulation_at_its_send(client):
    org = _organisation(client, "Acme", sent=True)
    assert _events(org["run"]) == sorted([(org["Ann"], "sent", "simulation", S),
                                          (org["Bo"], "sent", "simulation", S)])
    with base.SessionLocal() as s:
        assert s.get(m.SimRun, org["run"]).sent_at == S
    # a second send stores nothing (refused: a run is sent once)
    assert send(client, org["tid"], org["run"], org["auth"]).status_code == 409
    assert len(_events(org["run"])) == 2


def test_a_person_with_a_send_on_record_gets_no_second(client):
    """N3112: each event once, whatever its source - a "sent" already in the run's campaign for Ann (from
    elsewhere) stays the only one; Bo gets his."""
    org = _organisation(client, "Acme", sent=False)
    earlier = S - timedelta(hours=1)
    with base.SessionLocal() as s:
        s.add(m.InteractionEvent(tenant_id=org["tid"], campaign_id=org["run"], employee_id=org["Ann"],
                                 event_type=m.EventType.sent, occurred_at=earlier,
                                 event_metadata={"source": "somewhere"}))
        s.commit()
    assert send(client, org["tid"], org["run"], org["auth"]).status_code == 200
    assert _events(org["run"]) == sorted([(org["Ann"], "sent", "somewhere", earlier),
                                          (org["Bo"], "sent", "simulation", S)])


@pytest.mark.parametrize("refused", ["not authorised", "not approved"])
def test_a_refused_send_writes_no_send(client, refused):
    tid = organisation("Acme")
    ann = person(tid, "Ann")
    auth, _ = signed_in(tid, "operator")
    run = make_run(client, tid, auth, [ann], tier=1)
    if refused == "not authorised":
        draft(run["id"])
        r = client.post(runs_path(tid, f"/{run['id']}/send"), headers=auth, json={"authorized": False})
    else:
        draft(run["id"], status="ready")
        r = send(client, tid, run["id"], auth)
    assert r.status_code in (409, 422), r.text
    assert _events(run["id"]) == []


def test_a_send_moves_no_hrs_count_trend_or_portal_signal_and_lowers_the_si_only_after_7_days(client):
    """Two organisations alike but for the run's send. By hand, a week after the send (WINTER 180 days old,
    weight 0.5; the run's campaign 7 days old, weight 0.5 ** (7 / 180) = 0.9734): Ann and Cy - 15 x 0.5 = 7.5,
    Low; SI 21 x 0.5 = 10.5 over max(0.5, 1). Ann's run, ignored and counted: SI 10.5 / (0.5 + 0.9734) = 7.1;
    were it scored, her average 7.5 / 1.4734 = 5.1 and her blend 6.3. Bo - only the run: nothing scored, 0.0;
    "1 ignored" once it counts."""
    sent, unsent = _organisation(client, "Sent", sent=True), _organisation(client, "Unsent", sent=False)
    hrs = slice(0, 5)                                           # hrs, band, org risk, scored, engaged
    for at in (S + timedelta(days=1), S + WEEK - timedelta(seconds=1), S + WEEK,
               S + WEEK + timedelta(days=30)):
        answers = [_recompute(client, org, at) for org in (sent, unsent)]
        assert [(a["employees_scored"], a["campaign_scores"]) for a in answers] == [(3, 2), (3, 2)], at
        stored = [_stored(org) for org in (sent, unsent)]
        # no row for the run's campaign in either
        assert stored[0]["campaigns"] == stored[1]["campaigns"] == [("Winter", "Ann"), ("Winter", "Cy")]
        assert {who: row[hrs] for who, row in stored[0]["people"].items()} == {
            who: row[hrs] for who, row in stored[1]["people"].items()}, at
        signals = [_signals(client, org) for org in (sent, unsent)]
        trends = [_trends(client, org, at) for org in (sent, unsent)]
        assert trends[0][0] == trends[1][0], at                 # the organisation's trend
        assert [(p["date"], p["hrs"], p["hrs_band"]) for p in trends[0][1]] == [
            (p["date"], p["hrs"], p["hrs_band"]) for p in trends[1][1]], at
        for who in ("Ann", "Bo", "Cy"):
            assert {k: v for k, v in signals[0][who].items() if k != "susceptibility_index"} == {
                k: v for k, v in signals[1][who].items() if k != "susceptibility_index"}, (at, who)
        if at < S + WEEK:                                        # within the week: the SI moves neither
            assert stored[0]["people"] == stored[1]["people"], at
            assert signals[0] == signals[1], at
            assert trends[0][1] == trends[1][1], at
    # a week after the send, and later: Ann's SI lower, Bo told; Cy as in the other organisation
    _recompute(client, sent, S + WEEK)
    _recompute(client, unsent, S + WEEK)
    people = [_stored(org)["people"] for org in (sent, unsent)]
    assert people[0]["Ann"][:6] == (7.5, "Low", 7.5, 1, 1, 7.1)
    assert people[1]["Ann"][:6] == (7.5, "Low", 7.5, 1, 1, 10.5)
    assert people[0]["Ann"][6] == ("HRS 7.5/100 (Low); susceptibility 7/100 across 1 campaign(s) and 1 "
                                   "ignored. Most damaging: Tier-1 credential_harvest (depth 15).")
    assert (people[0]["Bo"], people[1]["Bo"]) == ((0.0, "Low", 0.0, 0, 0, 0.0, "No campaigns scored yet; 1 "
                                                   "ignored."),
                                                  (0.0, "Low", 0.0, 0, 0, 0.0, engine.NO_CAMPAIGNS))
    assert people[0]["Cy"] == people[1]["Cy"]
    assert [_signals(client, org)["Ann"]["susceptibility_index"] for org in (sent, unsent)] == [7.1, 10.5]
    # Ann's trend: the week's point before the send and the send's own point as the other organisation's; the
    # point a week after it lower
    ann = [_trends(client, org, S + WEEK)[1] for org in (sent, unsent)]
    assert [p["susceptibility_index"] for p in ann[0]][:2] == [p["susceptibility_index"] for p in ann[1]][:2]
    assert (ann[0][2]["susceptibility_index"], ann[1][2]["susceptibility_index"]) == (7.1, 10.5)


def test_a_trend_point_between_a_send_and_the_first_reaction_counts_nothing_of_the_campaign(client):
    """Two organisations alike but for the run's send. Ann opens the run's email and clicks 2 days after it
    was sent: a point a day after the send - scored on what had happened by then, a send alone - has her HRS,
    band, counts and index as if the run had not been sent, and the run among the ignored, waiting. Judged on
    all of her events the run would be a campaign of depth 0 on that day: 2 campaigns, her average 15 x w /
    (w + w_run) and her HRS lower (the final review's s5-scores-5). By hand, from the click on: 2 + 15 = 17,
    Tier 1, r 17.0; at the point 3 days after the send Winter weighs 0.5 ** (176 / 180) = 0.5078 and the run
    0.5 ** (3 / 180) = 0.9885: the worst 16.80, the average (7.62 + 16.80) / 1.4963 = 16.32, half of each
    16.6."""
    day = timedelta(days=1)
    sent, unsent = _organisation(client, "Sent", sent=True), _organisation(client, "Unsent", sent=False)
    with base.SessionLocal() as s:
        s.add_all(m.InteractionEvent(tenant_id=sent["tid"], campaign_id=sent["run"], employee_id=sent["Ann"],
                                     event_type=m.EventType(kind), occurred_at=S + 2 * day)
                  for kind in ("opened", "clicked"))
        s.commit()
        apart = [service.load_tenant_inputs(s, org["tid"]) for org in (sent, unsent)]
        between = [inputs.score(S + day, until=S + day)[0][org["Ann"]]
                   for inputs, org in zip(apart, (sent, unsent), strict=True)]
        told = [(es.hrs, es.hrs_band, es.susceptibility_index, es.campaigns_scored, es.campaigns_engaged,
                 es.campaigns_ignored, es.summary) for es in between]
        assert told[0] == told[1] and told[0][3:6] == (1, 1, 0)
        ex = apart[0].explain(sent["Ann"], as_of=S + day, until=S + day)
        assert [c.campaign_id for c in ex.campaigns] == [sent["Winter"]]
        assert [(i.campaign_id, i.counts) for i in ex.ignored] == [(sent["run"], False)]
        after = apart[0].score(S + 3 * day, until=S + 3 * day)[0][sent["Ann"]]
        assert (after.campaigns_scored, after.hrs) == (2, 16.6)
    # and through the trend's own route: points 2 days apart, the last 3 days after the send
    _Clock.at = S + 3 * day
    points = [client.get(f"/api/v1/tenants/{org['tid']}/dashboard/employees/{org['Ann']}/trend"
                         "?weeks=2&step_days=2", headers=org["admin"]).json()["points"]
              for org in (sent, unsent)]
    assert points[0][0] == points[1][0] and points[0][1]["hrs"] == 16.6


def test_the_explanation_of_a_person_on_the_trends_path_lists_the_run_as_ignored(client):
    org = _organisation(client, "Acme", sent=True)
    with base.SessionLocal() as s:
        inputs = service.load_tenant_inputs(s, org["tid"])
        for at, counts in ((S + WEEK - timedelta(seconds=1), False), (S + WEEK, True)):
            ex = inputs.explain(org["Ann"], as_of=at)
            assert [(i.campaign_id, i.sent_at, i.counts) for i in ex.ignored] == [(org["run"], S, counts)]
            assert [c.campaign_id for c in ex.campaigns] == [org["Winter"]]
            scores, campaign_scores = inputs.score(at)
            ann = scores[org["Ann"]]
            assert (ex.hrs, ex.si, sum(i.counts for i in ex.ignored)) == (
                ann.hrs, ann.susceptibility_index, ann.campaigns_ignored)
            assert {cs.campaign_id for _, cs in campaign_scores} == {org["Winter"]}
        # a trend point before the send: no send yet, nothing ignored
        before = inputs.explain(org["Ann"], as_of=S - timedelta(days=1), until=S - timedelta(days=1))
        assert before.ignored == ()


# --- a local run that ended before the 7 days (N3691) -------------------------------------------------------
MINUTE, SECOND = timedelta(minutes=1), timedelta(seconds=1)
# how the run ended and when, and whether it counts for the ones who were only sent it, from 7 days after
ENDS = {"still running": (None, None, True),
        "halted a minute after the send": ("halt", MINUTE, False),
        "completed on day 3": ("complete", timedelta(days=3), False),
        "halted a second before the 7 days": ("halt", WEEK - SECOND, False),
        "completed a second before the 7 days": ("complete", WEEK - SECOND, False),
        "completed at the 7 days": ("complete", WEEK, True),
        "halted at the 7 days": ("halt", WEEK, True),
        "completed on day 8": ("complete", timedelta(days=8), True)}
# Ann's index by hand, (not counted, counted): Winter is 180 days old at day 7, weight 0.5, and 203 at day 30,
# 0.4576; the run's campaign weighs 0.9734 and 0.8909 there: 21 x 0.5 = 10.5, / 1.4734 = 7.1; 21 x 0.4576 =
# 9.6, / 1.3485 = 7.1. Her HRS is 15 x Winter's weight whatever the run did
INDEX = {timedelta(days=6.99): (10.5, 10.5), WEEK: (10.5, 7.1), timedelta(days=30): (9.6, 7.1)}
ANNS_HRS = {timedelta(days=6.99): 7.5, WEEK: 7.5, timedelta(days=30): 6.9}


def _end(client, org: dict, monkeypatch, how: str | None, after: timedelta | None) -> None:
    """The run ended through its own route, `after` its send."""
    if how is None:
        return
    monkeypatch.setattr(sim_runs, "_now", lambda: S + after)
    r = client.post(runs_path(org["tid"], f"/{org['run']}/{how}"), headers=org["auth"])
    assert r.status_code == 200, r.text


def _explained(client, org: dict, who: str, at: datetime, days: int = 0) -> dict:
    _Clock.at = at
    r = client.get(f"/api/v1/tenants/{org['tid']}/dashboard/employees/{org[who]}/explanation",
                   params={"as_of_days": days}, headers=org["auth"])
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("how, after, counts", ENDS.values(), ids=ENDS)
def test_a_run_that_ended_before_the_7_days_is_never_counted_as_ignored(client, monkeypatch, how, after,
                                                                        counts):
    """Ann - Winter clicked - and Bo - nothing else - were sent the run and did nothing with it: what
    Recompute stores and says, the explanation, the what-if, their trends and the portal's figure, before the
    7 days, at them and at day 30. The HRS moves for neither."""
    org = _organisation(client, "Acme", sent=True)
    _end(client, org, monkeypatch, how, after)
    for since, indexes in INDEX.items():
        at, counted = S + since, counts and since >= WEEK
        _recompute(client, org, at)
        people = _stored(org)["people"]
        assert people["Ann"][:6] == (ANNS_HRS[since], "Low", ANNS_HRS[since], 1, 1, indexes[counted]), since
        assert ("and 1 ignored" in people["Ann"][6]) is counted, since
        assert people["Bo"] == (0.0, "Low", 0.0, 0, 0, 0.0, "No campaigns scored yet; 1 ignored." if counted
                                else engine.NO_CAMPAIGNS), since
        for who, index in (("Ann", indexes[counted]), ("Bo", 0.0)):
            told = _explained(client, org, who, at)
            assert [(i["campaign_id"], i["counts"]) for i in told["ignored"]] == (
                [(org["run"], counted)] if counts else []), (since, who)
            assert told["si"] == index, (since, who)
        assert _signals(client, org)["Ann"]["susceptibility_index"] == indexes[counted], since
        assert _trends(client, org, at)[1][-1]["susceptibility_index"] == indexes[counted], since
    # the what-if from day 1 of a run that has ended by then: it promises no 0 that will never come
    if after is None or after == MINUTE:
        told = _explained(client, org, "Ann", S + timedelta(days=1), days=30)
        assert [i["counts"] for i in told["ignored"]] == ([True] if counts else [])


def test_who_reacted_before_the_run_ended_is_scored_as_ever(client, monkeypatch):
    """Ann opened the run's email within its minute - depth 2, r 2 x 1.0, the index's 2 x 1.4 = 2.8 - and Bo
    reported it; the run halted after that: both campaigns are scored, and nothing of theirs is ignored."""
    org = _organisation(client, "Acme", sent=True)
    with base.SessionLocal() as s:
        for who, kind in (("Ann", "opened"), ("Bo", "reported")):
            s.add(m.InteractionEvent(tenant_id=org["tid"], campaign_id=org["run"], employee_id=org[who],
                                     event_type=m.EventType(kind), occurred_at=S + SECOND,
                                     event_metadata={"source": "inbox"}))
        s.commit()
    _end(client, org, monkeypatch, "halt", MINUTE)
    _recompute(client, org, S + WEEK)
    stored = _stored(org)
    assert stored["campaigns"] == [("Winter", "Ann"), ("Winter", "Cy"), ("the run", "Ann"), ("the run", "Bo")]
    # (21 x 0.5 + 2.8 x 0.9734) / 1.4734 = 9.0
    assert (stored["people"]["Ann"][3:6], stored["people"]["Bo"][3:6]) == ((2, 1, 9.0), (1, 0, 0.0))
    assert _explained(client, org, "Ann", S + WEEK)["ignored"] == []


@pytest.mark.parametrize("what", ["GoPhish's, completed", "a run whose own row is gone"])
def test_a_campaign_with_no_end_on_record_counts_as_ever(client, monkeypatch, what):
    """GoPhish's campaigns and the seed's have a status, and no moment they ended; so has a local run after a
    downgrade and an upgrade, which leave no sim_runs row."""
    org = _organisation(client, "Acme", sent=True)
    _end(client, org, monkeypatch, "complete", MINUTE)
    with base.SessionLocal() as s:
        if what == "a run whose own row is gone":
            s.query(m.SimRun).delete()
        else:
            linked = m.Campaign(tenant_id=org["tid"], name="GoPhish's", tier=1, external_ref="77",
                                attack_vector=m.AttackVector.credential_harvest, created_at=S,
                                status=m.CampaignStatus.completed)
            s.add(linked)
            s.flush()
            s.add(m.InteractionEvent(tenant_id=org["tid"], campaign_id=linked.id, employee_id=org["Ann"],
                                     event_type=m.EventType.sent, occurred_at=S))
        s.commit()
    _recompute(client, org, S + WEEK)
    ann = _stored(org)["people"]["Ann"]
    assert (ann[5], "and 1 ignored" in ann[6]) == (7.1, True)


# what Ann was only sent, and the day it ended: a local run through its own route, GoPhish's by its status in
# Manage's edit, which is no end on record; then the days its line in the drawer says "not yet", and those on
# which it counts
LINES = {"a run still running": ("run", None, None, range(0, 7), range(7, 10)),
         "a run halted on day 3": ("run", "halt", 3, range(0, 3), ()),
         "a run completed on day 6": ("run", "complete", 6, range(0, 6), ()),
         "a run completed on day 8": ("run", "complete", 8, range(0, 7), range(7, 10)),
         "GoPhish's, still running": ("GoPhish's", None, None, range(0, 7), range(7, 10)),
         "GoPhish's, completed on day 3": ("GoPhish's", "complete", 3, range(0, 7), range(7, 10))}


@pytest.mark.parametrize("whose, how, end, waits, counted", LINES.values(), ids=LINES)
def test_the_drawers_line_of_a_campaign_only_sent_promises_no_count_that_never_comes(
        client, monkeypatch, whose, how, end, waits, counted):
    """The drawer draws a line for each of the explanation's `ignored`: "in the Susceptibility Index from 7
    days after its send, 3 so far" - not yet -, then a 0 in it. Read on each day as it comes: while it says
    "not yet", the campaign counts 30 days on, as things stand; from the day a run ends early on there is no
    line, that day's nor one 30 days on (S-a; ScoreExplanation.jsx's OnlySent)."""
    org = _organisation(client, "Acme", sent=whose == "run")
    cid = org["run"]
    if whose != "run":
        with base.SessionLocal() as s:
            linked = m.Campaign(tenant_id=org["tid"], name="GoPhish's", tier=1, external_ref="77",
                                attack_vector=m.AttackVector.credential_harvest, created_at=S,
                                status=m.CampaignStatus.running)
            s.add(linked)
            s.flush()
            s.add(m.InteractionEvent(tenant_id=org["tid"], campaign_id=linked.id, employee_id=org["Ann"],
                                     event_type=m.EventType.sent, occurred_at=S))
            s.commit()
            cid = linked.id
    for day in range(10):
        if day == end and whose == "run":
            _end(client, org, monkeypatch, how, timedelta(days=day))
        elif day == end:
            r = client.patch(f"/api/v1/tenants/{org['tid']}/manage/campaigns/{cid}", headers=org["auth"],
                             json={"status": "completed"})
            assert r.status_code == 200, r.text
        now, ahead = (_explained(client, org, "Ann", S + timedelta(days=day), days) for days in (0, 30))
        assert now["ignored_after_days"] == 7
        assert [(i["campaign_id"], i["days_since_sent"], i["counts"]) for i in now["ignored"]] == (
            [(cid, day, day in counted)] if day in waits or day in counted else []), day
        assert [(i["campaign_id"], i["counts"]) for i in ahead["ignored"]] == (
            [(cid, True)] if now["ignored"] else []), day


def test_the_ends_are_read_once_whatever_the_number_of_runs_and_people(client, monkeypatch):
    """One query of two columns for the organisation's runs that ended - never one a run or a person, and
    another organisation's are not read."""
    org, other = _organisation(client, "Acme", sent=True), _organisation(client, "Bolt", sent=True)
    for one in (org, other):
        _end(client, one, monkeypatch, "halt", MINUTE)
    for n in range(3):
        run = make_run(client, org["tid"], org["auth"], [org["Cy"]], name=f"Run {n}")
        draft(run["id"])
        assert send(client, org["tid"], run["id"], org["auth"]).status_code == 200
    seen = []

    def before(conn, cursor, statement, parameters, context, executemany):
        if "sim_runs" in statement:
            seen.append((statement, parameters))
    for people in (None, [org["Ann"]]):
        with base.SessionLocal() as s:
            event.listen(base.engine, "before_cursor_execute", before)
            try:
                service.load_tenant_inputs(s, org["tid"], people)
            finally:
                event.remove(base.engine, "before_cursor_execute", before)
            [(statement, parameters)] = seen
            rows = s.connection().exec_driver_sql(statement, parameters).fetchall()
            assert [row[0] for row in rows] == [org["run"]] and len(rows[0]) == 2
        seen.clear()
