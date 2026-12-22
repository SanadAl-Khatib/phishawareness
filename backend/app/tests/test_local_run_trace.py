"""Phase 9c, R9 (PLAN_PHASE9C_BUILD.md section 7; decision 23 (1); N3121, SR-02, SR-05): GET
/api/v1/tenants/{tid}/sim/runs/{id}/trace - the live trace of a local run.

* For each person of the run, by name: when they were sent it, opened it, clicked, focused a credential field,
  typed, sent the form and reported it - each the first in time of its kind, null without one -; their longest
  stay in whole seconds; and the compromise depth and the penetration ratio, computed on read by the engine's
  own score_campaign on the tier and vector the scores use (service.scored_as): the figures a Recompute then
  stores for each active person who did more than receive the message (tr-2: for one who has left it stores
  nothing, and the run's explanation leaves them out - N3113; the trace shows every person of the run).
* `status` - the run's, read before its events: once it is not "running", every event the run will ever have
  is in the same answer, so the console stops polling on it (N3514) - none is stored for a run that ended
  while it waited (N3575: test_local_run_end_races; on Postgres one past its last question when the end
  commits may come a moment after). `as_of` - when it was read.
* It writes nothing, and asks the database the same number of questions for 1 person and for 30.
* Polled, so it never keeps a session alive: a poll leaves auth_sessions.last_seen_at as it was, and a session
  that only polls ends after sessions.IDLE (SR-02). The managers only; department viewers 403; another
  organisation's run, or a campaign that is no local run, 404.

By hand (scoring/constants.py): opened 2, clicked 15, a stay above 10 s 5, a credential field focused 5, typed
without sending 10, the form sent 30 (then the typing scores nothing); reported after engaging: the depth x
0.4; reported alone: 0. The deepest one person goes on a credential_harvest page is 2 + 15 + 5 + 5 + 30 = 57 -
the typing's 10 or the form's 30, never both (H-d) -, in a link_only run 2 + 15 = 17: the ratio is the depth
of that. To 3 digits: 2 / 57 = 0.0351, 8.8 / 57 = 0.1544, 15 / 57 = 0.2632, 17 / 57 = 0.2982, 22 / 57 =
0.3860, 22.8 / 57 = 0.4, 25 / 57 = 0.4386, 37 / 57 = 0.6491, 57 / 57 = 1.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, text

import app.db.base as base
from app.accounts import sessions
from app.api import sim_landing, sim_runs
from app.db import models as m
from app.integrations import beacon
from app.main import app
from app.scoring.service import score_tenant_from_db
from app.tests.local_runs import (
    draft,
    make_run,
    organisation,
    person,
    runs_path,
    send,
    sent_run,
    signed_in,
)

T = datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc)
TIMES = ("sent_at", "opened_at", "clicked_at", "field_focus_at", "typed_at", "submitted_at", "reported_at")
NOTHING = {**dict.fromkeys(TIMES), "longest_stay_s": None, "compromise_depth": 0, "penetration_ratio": 0}


@pytest.fixture
def client(fresh_db, monkeypatch):
    monkeypatch.setattr(sim_runs, "_now", lambda: T)
    return TestClient(app)


@pytest.fixture
def acme(client):
    return organisation("Acme")


@pytest.fixture
def operator(acme):
    return signed_in(acme, "operator")[0]


def _path(tid, run_id):
    return runs_path(tid, f"/{run_id}/trace")


def _trace(client, tid, run_id, auth):
    r = client.get(_path(tid, run_id), headers=auth)
    assert r.status_code == 200, r.text
    return r.json()


def _at(seconds):
    return T + timedelta(seconds=seconds)


def _events(tid, run_id, who, *events):
    """The person's events of the run, stored in the order given: (kind, seconds after T[, value])."""
    with base.SessionLocal() as s:
        for kind, seconds, *value in events:
            s.add(m.InteractionEvent(tenant_id=tid, campaign_id=run_id, employee_id=who,
                                     event_type=m.EventType(kind), occurred_at=_at(seconds),
                                     value=value[0] if value else None))
            s.flush()
        s.commit()


def _of(trace, who):
    """The person's line of the trace: its times as times, without who it is."""
    [line] = [p for p in trace["people"] if p["employee_id"] == who]
    return {k: datetime.fromisoformat(v) if k in TIMES and v is not None else v for k, v in line.items()
            if k not in ("employee_id", "full_name")}


# --- the signals and the depth ------------------------------------------------------------------------------
def test_each_persons_signals_with_their_times_and_the_engines_depth(client, acme, operator):
    """* Ann: opened, clicked, stays of 11, 42 and 30 s, focused, typed, sent: 2 + 15 + 5 + 5 + 30 = 57, all
      of the 57 (the typing scores nothing once the form is sent): 1.
    * Bob: reported alone: 0.
    * Cy: opened, clicked, a stay of 10 s (not above it), focused, then reported: 22 x 0.4 = 8.8, 0.154.
    * Di: sent the run and nothing more: 0.
    * Ed: clicked and typed, never opened: 25, 0.439 - his opened_at null (decision 22: the click is no
      open)."""
    names = ["Ann Lee", "Bob Ray", "Cy Dunn", "Di Fox", "Ed Moss"]
    ann, bob, cy, di, ed = people = [person(acme, name) for name in names]
    run = sent_run(client, acme, operator, people)["id"]
    _events(acme, run, ann, ("opened", 5), ("clicked", 9), ("field_focus", 12), ("dwell", 20, 11),
            ("dwell", 51, 42), ("dwell", 52, 30), ("typed_no_submit", 51), ("submitted", 60))
    _events(acme, run, bob, ("reported", 7))
    _events(acme, run, cy, ("opened", 1), ("clicked", 2), ("dwell", 12, 10), ("field_focus", 3),
            ("reported", 30))
    _events(acme, run, ed, ("clicked", 4), ("typed_no_submit", 8))
    got = _trace(client, acme, run, operator)
    assert (got["run_id"], got["status"], datetime.fromisoformat(got["as_of"])) == (run, "running", T)
    assert [p["employee_id"] for p in got["people"]] == people
    assert [p["full_name"] for p in got["people"]] == names
    sent = {**NOTHING, "sent_at": T}
    assert _of(got, ann) == {**sent, "opened_at": _at(5), "clicked_at": _at(9), "field_focus_at": _at(12),
                             "typed_at": _at(51), "submitted_at": _at(60), "longest_stay_s": 42,
                             "compromise_depth": 57, "penetration_ratio": 1}
    assert _of(got, bob) == {**sent, "reported_at": _at(7)}
    assert _of(got, cy) == {**sent, "opened_at": _at(1), "clicked_at": _at(2), "field_focus_at": _at(3),
                            "reported_at": _at(30), "longest_stay_s": 10, "compromise_depth": 8.8,
                            "penetration_ratio": 0.154}
    assert _of(got, di) == sent
    assert _of(got, ed) == {**sent, "clicked_at": _at(4), "typed_at": _at(8), "compromise_depth": 25,
                            "penetration_ratio": 0.439}


def test_the_demos_flow_each_signal_shows_at_the_next_poll(client, acme, operator, monkeypatch):
    """The real writers, one after the other - the inbox's Open, the message's link, the beacon's three, the
    form's post, the inbox's Report: 2; + 15; + 5 for the field; + 5 for 11 s and 10 for the typing; the form
    sent + 30, the typing then nothing: 57; reported after it all: x 0.4 = 22.8, of 57 0.4."""
    clock = [T]
    for module in (sim_runs, sim_landing, beacon):
        monkeypatch.setattr(module, "_now", lambda: clock[0])
    with base.SessionLocal() as s:
        s.get(m.Tenant, acme).ingest_token = "acme-own-beacon-token-0123456789"
        s.commit()
    ann = person(acme, "Ann Lee")
    run = sent_run(client, acme, operator, [ann])["id"]
    [message] = client.get(runs_path(acme, f"/{run}/messages"), headers=operator).json()
    page = urlsplit(message["link"])
    rid = parse_qs(page.query)["rid"][0]
    browser = TestClient(app, base_url=f"{page.scheme}://{page.netloc}", client=("127.0.0.1", 50000))

    def inbox(how):
        return client.post(runs_path(acme, f"/{run}/messages/{message['id']}/{how}"), json={},
                           headers=operator)

    def tells(*events):
        return browser.post(f"/api/v1/integrations/beacon/events?tenant_id={acme}",
                            json={"token": "acme-own-beacon-token-0123456789", "rid": rid,
                                  "events": list(events)})

    line = {**NOTHING, "sent_at": T}
    assert _of(_trace(client, acme, run, operator), ann) == line
    for seconds, act, told in (
        (5, lambda: inbox("open"), {"opened_at": _at(5), "compromise_depth": 2, "penetration_ratio": 0.035}),
        (9, lambda: browser.get(message["link"]),
         {"clicked_at": _at(9), "compromise_depth": 17, "penetration_ratio": 0.298}),
        (12, lambda: tells({"type": "field_focus"}),
         {"field_focus_at": _at(12), "compromise_depth": 22, "penetration_ratio": 0.386}),
        (20, lambda: tells({"type": "dwell", "seconds": 11}, {"type": "typed_no_submit"}),
         {"longest_stay_s": 11, "typed_at": _at(20), "compromise_depth": 37, "penetration_ratio": 0.649}),
        (25, lambda: browser.post(message["link"]),
         {"submitted_at": _at(25), "compromise_depth": 57, "penetration_ratio": 1}),
        (40, lambda: inbox("report"),
         {"reported_at": _at(40), "compromise_depth": 22.8, "penetration_ratio": 0.4}),
    ):
        clock[0] = _at(seconds)
        assert act().status_code in (200, 202), told
        line.update(told)
        assert _of(_trace(client, acme, run, operator), ann) == line


def test_a_link_only_run_goes_no_deeper_than_its_click(client, acme, operator):
    ann, bob = person(acme, "Ann Lee"), person(acme, "Bob Ray")
    run = sent_run(client, acme, operator, [ann, bob], vector="link_only")["id"]
    _events(acme, run, ann, ("opened", 1), ("clicked", 2))
    _events(acme, run, bob, ("clicked", 2))
    got = _trace(client, acme, run, operator)
    assert [(p["compromise_depth"], p["penetration_ratio"]) for p in got["people"]] == [(17, 1), (15, 0.882)]


def test_each_time_is_the_first_of_its_kind_whatever_the_order_stored(client, acme, operator):
    ann = person(acme)
    run = sent_run(client, acme, operator, [ann])["id"]
    kinds = {"opened": "opened_at", "clicked": "clicked_at", "field_focus": "field_focus_at",
             "typed_no_submit": "typed_at", "submitted": "submitted_at", "reported": "reported_at"}
    for n, kind in enumerate(kinds):
        _events(acme, run, ann, (kind, 90 + n), (kind, 30 + n), (kind, 60 + n))
    line = _of(_trace(client, acme, run, operator), ann)
    assert {name: line[name] for name in kinds.values()} == {name: _at(30 + n)
                                                             for n, name in enumerate(kinds.values())}


@pytest.mark.parametrize("stays, longest, depth", [
    ([24.0], 24, 20),
    ([10.0], 10, 15),            # 10 s is not above 10: the click alone
    ([10.4], 11, 20),            # above it, and shown so (N3513)
    ([0.2], 1, 15),
    ([0.0], 0, 15),
    ([None], 0, 15),             # a stay that came without its seconds: of none, as the engine reads it
    ([3.0, None, 12.0], 12, 20),
])
def test_the_longest_stay_in_whole_seconds_agrees_with_the_depth(client, acme, operator, stays, longest,
                                                                 depth):
    """N3513: rounded up - above 10 as shown exactly when it is above 10 as scored. The click 15, the stay
    above 10 s 5 more."""
    ann = person(acme)
    run = sent_run(client, acme, operator, [ann])["id"]
    _events(acme, run, ann, ("clicked", 1), *[("dwell", 5 + n, s) for n, s in enumerate(stays)])
    line = _of(_trace(client, acme, run, operator), ann)
    assert (line["longest_stay_s"], line["compromise_depth"]) == (longest, depth)


def test_the_depth_is_what_a_recompute_then_stores(client, acme, operator):
    """The trace and the scores read the same events by the same rule: each person's depth and ratio in the
    trace are their campaign score's - of the active people who did more than receive it; one who left since
    keeps their line in the trace and has no score."""
    people = [person(acme, name) for name in ("Ann Lee", "Bob Ray", "Cy Dunn", "Di Fox")]
    left = person(acme, "Ed Moss")
    run = sent_run(client, acme, operator, [*people, left])["id"]
    _events(acme, run, left, ("clicked", 2))
    with base.SessionLocal() as s:
        s.get(m.Employee, left).active = False
        s.commit()
    _events(acme, run, people[0], ("opened", 1), ("clicked", 2), ("dwell", 20, 18), ("submitted", 30))
    _events(acme, run, people[1], ("reported", 5))
    _events(acme, run, people[2], ("clicked", 2), ("field_focus", 3), ("reported", 5))
    got = _trace(client, acme, run, operator)
    with base.SessionLocal() as s:
        _, scored = score_tenant_from_db(s, acme)
    scored = {who: (cs.compromise_depth, cs.penetration_ratio) for who, cs in scored}
    assert set(scored) == set(people[:3])                    # Di was sent it and did nothing: no score at all
    traced = {p["employee_id"]: (p["compromise_depth"], p["penetration_ratio"]) for p in got["people"]}
    assert traced == {**scored, people[3]: (0, 0), left: (15, 0.263)}


def test_each_person_is_scored_on_the_tier_and_vector_the_scores_use(client, acme, operator, monkeypatch):
    """N3121: a Tier 3 run's person with no manager on file is scored at Tier 2, as the scores do - and one
    whose manager came onto the roster since the run was made at Tier 3."""
    ann = person(acme, "Ann Lee", manager_email="mia@acme.example")
    bob, cy = person(acme, "Bob Ray"), person(acme, "Cy Dunn")
    run = sent_run(client, acme, operator, [ann, bob, cy], tier=3)["id"]
    with base.SessionLocal() as s:
        s.get(m.Employee, cy).manager_email = "mia@acme.example"
        s.commit()
    seen, score = [], sim_runs.score_campaign

    def scored(events, ctx):
        seen.append((ctx.campaign_id, ctx.tier, ctx.vector, [e.event_type for e in events]))
        return score(events, ctx)

    monkeypatch.setattr(sim_runs, "score_campaign", scored)
    _trace(client, acme, run, operator)
    assert seen == [(run, 3, "credential_harvest", ["sent"]), (run, 2, "credential_harvest", ["sent"]),
                    (run, 3, "credential_harvest", ["sent"])]


# --- whose events ------------------------------------------------------------------------------------------
def test_only_this_runs_events_of_its_own_people(client, acme, operator):
    ann, bob = person(acme, "Ann Lee"), person(acme, "Bob Ray")
    first = sent_run(client, acme, operator, [ann])["id"]
    second = sent_run(client, acme, operator, [ann, bob], name="Second")["id"]
    _events(acme, second, ann, ("clicked", 3))
    _events(acme, first, bob, ("clicked", 4))                # not a person of the first run
    got = _trace(client, acme, first, operator)
    assert [p["employee_id"] for p in got["people"]] == [ann]
    assert _of(got, ann) == {**NOTHING, "sent_at": T}
    assert _of(_trace(client, acme, second, operator), ann)["clicked_at"] == _at(3)


def test_an_event_of_a_kind_this_version_does_not_know_is_left_out(client, acme, operator):
    """M3 (N3010): a newer version's kind, read after going back to this one."""
    ann = person(acme)
    run = sent_run(client, acme, operator, [ann])["id"]
    _events(acme, run, ann, ("clicked", 3), ("opened", 1))
    with base.engine.begin() as c:
        c.execute(text("UPDATE interaction_events SET event_type = 'hovered' WHERE event_type = 'opened'"))
    assert _of(_trace(client, acme, run, operator), ann) == {
        **NOTHING, "sent_at": T, "clicked_at": _at(3), "compromise_depth": 15, "penetration_ratio": 0.263}


def test_a_person_who_left_stays_and_one_removed_is_left_out(client, acme, operator):
    """As the run's other reads: its people are its targets, active or not - one deleted from the roster is
    gone with their events."""
    ann, bob = person(acme, "Ann Lee"), person(acme, "Bob Ray")
    run = sent_run(client, acme, operator, [ann, bob])["id"]
    _events(acme, run, ann, ("clicked", 3))
    with base.SessionLocal() as s:
        s.get(m.Employee, ann).active = False
        s.query(m.InteractionEvent).filter_by(employee_id=bob).delete()
        s.query(m.CampaignTarget).filter_by(employee_id=bob).delete()
        s.query(m.Employee).filter_by(id=bob).delete()
        s.commit()
    got = _trace(client, acme, run, operator)
    assert [(p["employee_id"], p["compromise_depth"]) for p in got["people"]] == [(ann, 15)]


# --- the run's status --------------------------------------------------------------------------------------
def test_before_its_send_a_run_has_its_people_and_no_signal(client, acme, operator):
    ann = person(acme)
    run = make_run(client, acme, operator, [ann])
    got = _trace(client, acme, run["id"], operator)
    assert got["status"] == "draft" and _of(got, ann) == NOTHING


@pytest.mark.parametrize("how, status", [("halt", "halted"), ("complete", "completed")])
def test_an_ended_runs_trace_is_still_read_with_its_status(client, acme, operator, how, status):
    ann = person(acme)
    run = sent_run(client, acme, operator, [ann])["id"]
    _events(acme, run, ann, ("clicked", 3))
    assert client.post(runs_path(acme, f"/{run}/{how}"), headers=operator).status_code == 200
    got = _trace(client, acme, run, operator)
    assert (got["status"], _of(got, ann)["clicked_at"]) == (status, _at(3))


def test_the_status_is_read_before_the_events(client, fresh_db, acme, operator, monkeypatch):
    """N3514: were the events read first, one recorded and the run halted between the two reads would give an
    answer that says "halted" without that event - and a console that stops on it would never show it. The
    clock before both: nothing in the answer is said to be newer than it may be."""
    ann = person(acme)
    run = sent_run(client, acme, operator, [ann])["id"]
    reads = []
    monkeypatch.setattr(sim_runs, "_now", lambda: reads.append("the clock") or T)

    def before(conn, cursor, statement, parameters, context, executemany):
        for table, name in (("sim_runs", "the run"), ("interaction_events", "the events")):
            if table in statement:
                reads.append(name)

    event.listen(fresh_db, "before_cursor_execute", before)
    try:
        _trace(client, acme, run, operator)
    finally:
        event.remove(fresh_db, "before_cursor_execute", before)
    assert reads == ["the clock", "the run", "the events"]


# --- it writes nothing, in a fixed number of questions ----------------------------------------------------
def _statements(engine, act):
    seen = []

    def before(conn, cursor, statement, parameters, context, executemany):
        seen.append(statement)

    event.listen(engine, "before_cursor_execute", before)
    try:
        act()
    finally:
        event.remove(engine, "before_cursor_execute", before)
    return seen


def _run_of(tid, n):
    """A sent, running run of `n` people - past R1's cap, written by hand - each with a click."""
    people = [person(tid) for _ in range(n)]
    with base.SessionLocal() as s:
        campaign = m.Campaign(tenant_id=tid, name=f"Run of {n}", tier=3, status=m.CampaignStatus.running,
                              attack_vector=m.AttackVector.credential_harvest)
        s.add(campaign)
        s.flush()
        s.add(m.SimRun(campaign_id=campaign.id, tenant_id=tid, created_by="op@accounts.test", sent_at=T))
        s.add_all(m.CampaignTarget(tenant_id=tid, campaign_id=campaign.id, employee_id=p, effective_tier=2,
                                   assigned_vector=m.AttackVector.credential_harvest) for p in people)
        s.commit()
        run_id = campaign.id
    for p in people:
        _events(tid, run_id, p, ("sent", 0), ("clicked", 2), ("dwell", 9, 12))
    return run_id


def test_it_only_reads_and_as_often_for_1_person_as_for_30(client, fresh_db, acme, operator):
    counts = {}
    for n in (1, 30):
        run_id = _run_of(acme, n)
        traces = []
        seen = _statements(fresh_db, lambda run_id=run_id, traces=traces: traces.append(
            _trace(client, acme, run_id, operator)))
        assert [p["compromise_depth"] for p in traces[0]["people"]] == [20] * n
        assert [q for q in seen if not q.lstrip().upper().startswith("SELECT")] == []
        counts[n] = len(seen)
    assert counts[1] == counts[30]


# --- a poll is no activity (SR-02) ------------------------------------------------------------------------
def _last_seen(account):
    with base.engine.connect() as c:
        return c.execute(text("SELECT last_seen_at FROM auth_sessions "
                              "WHERE user_id = :u AND stage = 'active'"), {"u": account["id"]}).scalar_one()


def test_a_poll_never_keeps_the_session_alive(client, acme, operator, monkeypatch):
    """Polled every 5 minutes, the session's last activity stays its sign-in's; past sessions.IDLE the next
    poll is refused - where the run's own read, which counts, would have kept it."""
    run = sent_run(client, acme, operator, [person(acme)])["id"]
    clock = [datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc)]
    monkeypatch.setattr(sessions, "_now", lambda: clock[0])
    auth, account = signed_in(acme, "operator")
    signed = clock[0]
    before = _last_seen(account)
    while clock[0] + timedelta(minutes=5) < signed + sessions.IDLE:
        clock[0] += timedelta(minutes=5)                     # past sessions.TOUCH_EVERY: a touch would be due
        assert client.get(_path(acme, run), headers=auth).status_code == 200
        assert _last_seen(account) == before
    clock[0] = signed + sessions.IDLE + timedelta(seconds=1)
    assert client.get(_path(acme, run), headers=auth).status_code == 401
    # the control: the run's own read counts
    auth, account = signed_in(acme, "operator")
    before = _last_seen(account)
    clock[0] += timedelta(minutes=5)
    assert client.get(runs_path(acme, f"/{run}"), headers=auth).status_code == 200
    assert _last_seen(account) != before


# --- who may -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("role", ["org_admin", "operator", "super_admin"])
def test_the_managers_may_read_it(client, acme, operator, role):
    run = sent_run(client, acme, operator, [person(acme)])["id"]
    auth, _ = signed_in(None if role == "super_admin" else acme, role)
    assert len(_trace(client, acme, run, auth)["people"]) == 1


def test_a_department_viewer_and_the_signed_out_may_not(client, acme, operator):
    run = sent_run(client, acme, operator, [person(acme)])["id"]
    assert client.get(_path(acme, run), headers=signed_in(acme, "dept_viewer")[0]).status_code == 403
    assert client.get(_path(acme, run)).status_code == 401


def test_another_organisations_run_and_a_campaign_that_is_no_run_are_not_found(client, acme, operator):
    run = sent_run(client, acme, operator, [person(acme)])["id"]
    bolt = organisation("Bolt")
    auth, _ = signed_in(bolt, "org_admin")
    with base.SessionLocal() as s:
        campaign = m.Campaign(tenant_id=bolt, name="A GoPhish one", tier=2,
                              attack_vector=m.AttackVector.credential_harvest)
        s.add(campaign)
        s.commit()
        gophish = campaign.id
    for run_id in (run, gophish, "00000000-0000-4000-8000-000000000000"):
        r = client.get(_path(bolt, run_id), headers=auth)
        assert (r.status_code, r.json()) == (404, {"detail": sim_runs.RUN_NOT_FOUND}), run_id
    assert client.get(_path(acme, run), headers=auth).status_code == 403


def test_a_run_deleted_is_not_found(client, acme, operator):
    run = make_run(client, acme, operator, [person(acme)])["id"]
    draft(run)
    assert send(client, acme, run, operator).status_code == 200
    with base.SessionLocal() as s:
        s.delete(s.get(m.Campaign, run))
        s.commit()
    r = client.get(_path(acme, run), headers=operator)
    assert (r.status_code, r.json()) == (404, {"detail": sim_runs.RUN_NOT_FOUND})
