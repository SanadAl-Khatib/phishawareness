"""Phase 9c, R8 (PLAN_PHASE9C_BUILD.md section 7; decision 22 (1); SR-05, SR-10, TR-01, N3112): POST
/api/v1/tenants/{tid}/sim/runs/{id}/messages/{mid}/open and .../report - the demo inbox's Open and "Report
phishing", a manager standing in for the person.

* Each records its event for the message's person - "opened", "reported", source "inbox" - once, whatever
  recorded it before; each call that stored one writes one audit row (the actor, the run, the message, the
  event); a second call stores nothing, writes no audit row and answers the same `Message` (N3511). Neither
  asks for the other: a report without an open is the best answer to a phishing email.
* The answer is `Message`, as the messages read shows it - `opened_at` and `reported_at` the times of the
  person's first "opened" and "reported" of the run, null without one; the messages read shows them too.
* Only while the run is running (N3510): a halted or completed run - whatever its campaign's status says,
  and one ended while the request waited for the person's row - is refused (409), nothing recorded.
* The message found by the organisation, the run and its own id together: another run's, another
  organisation's, or one gone meanwhile with its person or its run is 404.
* Body `{}` - or none, as the halt's; anything in it 422. The managers only (decision 42 (1)); department
  viewers 403; by cookie, the session's CSRF value.
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

import app.db.base as base
from app.api import sim_runs
from app.db import models as m
from app.main import app
from app.tests.accounts import make_user, sign_in
from app.tests.landing_race_cases import _kind
from app.tests.local_runs import make_run, messages, organisation, person, runs_path, sent_run, signed_in

T = datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc)
OPEN, REPORT = "open", "report"
BOTH = pytest.mark.parametrize("how", [OPEN, REPORT])
KIND = {OPEN: "opened", REPORT: "reported"}
AT = {OPEN: "opened_at", REPORT: "reported_at"}
OTHER = {OPEN: "reported_at", REPORT: "opened_at"}
ACTION = {OPEN: "open_sim_message", REPORT: "report_sim_message"}


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


@pytest.fixture
def acme(fresh_db):
    return organisation("Acme")


@pytest.fixture
def operator(acme):
    return signed_in(acme, "operator")


@pytest.fixture
def clock(monkeypatch):
    """The API's clock for a run: T, moved by the test."""
    now = [T]
    monkeypatch.setattr(sim_runs, "_now", lambda: now[0])
    return now


@pytest.fixture
def ann(acme):
    return person(acme, "Ann Lee")


@pytest.fixture
def bob(acme):
    return person(acme, "Bob Ray")


@pytest.fixture
def run(client, acme, operator, ann, bob):
    """A run of Ann and Bob, sent: its id."""
    return sent_run(client, acme, operator[0], [ann, bob])["id"]


def _mid(run_id, who):
    return messages(run_id)[who]["id"]


def _call(client, tenant_id, run_id, message_id, auth, how, **kw):
    kw.setdefault("json", {})
    return client.post(runs_path(tenant_id, f"/{run_id}/messages/{message_id}/{how}"), headers=auth, **kw)


def _inbox(client, tenant_id, run_id, auth):
    r = client.get(runs_path(tenant_id, f"/{run_id}/messages"), headers=auth)
    assert r.status_code == 200, r.text
    return {msg["employee_id"]: msg for msg in r.json()}


def _events(run_id):
    """The run's events but its send's: (person, kind, when, value, breached, metadata)."""
    with base.SessionLocal() as s:
        return [(e.employee_id, e.event_type.value, e.occurred_at, e.value, e.breached, e.event_metadata)
                for e in s.query(m.InteractionEvent).filter_by(campaign_id=run_id)
                .filter(m.InteractionEvent.event_type != m.EventType.sent)
                .order_by(m.InteractionEvent.occurred_at)]


def _audits():
    with base.SessionLocal() as s:
        return [(a.tenant_id, a.actor, a.action, a.detail) for a in
                s.query(m.AuditLog).filter(m.AuditLog.action.in_(ACTION.values()))
                .order_by(m.AuditLog.created_at)]


def _store(tenant_id, run_id, who, kind, at, source="landing"):
    with base.SessionLocal() as s:
        s.add(m.InteractionEvent(tenant_id=tenant_id, campaign_id=run_id, employee_id=who,
                                 event_type=m.EventType(kind), occurred_at=at,
                                 event_metadata={"source": source}))
        s.commit()


def _when(text):
    return None if text is None else datetime.fromisoformat(text)


# --- recorded, once ----------------------------------------------------------------------------------------
@BOTH
def test_a_call_records_its_event_with_its_source_and_one_audit_row(client, acme, operator, clock, run, ann,
                                                                     bob, how):
    auth, account = operator
    mid = _mid(run, ann)
    clock[0] = T + timedelta(minutes=3)
    r = _call(client, acme, run, mid, auth, how)
    assert r.status_code == 200, r.text
    assert _events(run) == [(ann, KIND[how], T + timedelta(minutes=3), None, None, {"source": "inbox"})]
    assert _audits() == [(acme, account["email"], ACTION[how],
                          {"run": run, "message": mid, "event": KIND[how]})]
    assert (r.json()["id"], _when(r.json()[AT[how]]), r.json()[OTHER[how]]) == \
        (mid, T + timedelta(minutes=3), None)


@BOTH
def test_the_answer_is_the_message_as_the_inbox_shows_it(client, acme, operator, run, ann, bob, how):
    auth, _ = operator
    before = _inbox(client, acme, run, auth)
    r = _call(client, acme, run, _mid(run, ann), auth, how)
    after = _inbox(client, acme, run, auth)
    assert r.json() == after[ann]
    assert after[ann] == {**before[ann], AT[how]: r.json()[AT[how]]} and before[ann][AT[how]] is None
    assert after[bob] == before[bob]                       # the other person's message as it was


@BOTH
def test_a_second_call_stores_nothing_and_answers_the_same(client, acme, operator, clock, run, ann, how):
    auth, _ = operator
    mid = _mid(run, ann)
    first = _call(client, acme, run, mid, auth, how)
    stored, audited = _events(run), _audits()
    clock[0] = T + timedelta(hours=1)
    admin, _ = signed_in(acme, "org_admin")
    for who in (auth, admin):                              # the same manager again, and another one
        again = _call(client, acme, run, mid, who, how)
        assert (again.status_code, again.json()) == (200, first.json())
    assert _when(first.json()[AT[how]]) == T
    assert _events(run) == stored and len(stored) == 1
    assert _audits() == audited and len(audited) == 1


@pytest.mark.parametrize("order", [(OPEN, REPORT), (REPORT, OPEN)])
def test_neither_asks_for_the_other(client, acme, operator, clock, run, ann, order):
    auth, _ = operator
    mid = _mid(run, ann)
    for n, how in enumerate(order):
        clock[0] = T + timedelta(minutes=n)
        r = _call(client, acme, run, mid, auth, how)
        assert r.status_code == 200, r.text
    first, then = order
    assert (_when(r.json()[AT[first]]), _when(r.json()[AT[then]])) == (T, T + timedelta(minutes=1))
    assert [e[1] for e in _events(run)] == [KIND[first], KIND[then]] and len(_audits()) == 2


@BOTH
def test_an_event_recorded_already_whatever_its_source_is_not_recorded_again(client, acme, operator, run,
                                                                             ann, how):
    """N3112: each event once, whatever its source."""
    _store(acme, run, ann, KIND[how], T, source="elsewhere")
    r = _call(client, acme, run, _mid(run, ann), operator[0], how)
    assert (r.status_code, _when(r.json()[AT[how]])) == (200, T)
    assert [e[5] for e in _events(run)] == [{"source": "elsewhere"}] and _audits() == []


@BOTH
def test_another_persons_event_and_another_runs_are_not_this_messages(client, acme, operator, clock, run,
                                                                      ann, bob, how):
    auth, _ = operator
    second = sent_run(client, acme, auth, [ann], name="Second")["id"]
    _store(acme, run, bob, KIND[how], T - timedelta(hours=1))
    _store(acme, second, ann, KIND[how], T - timedelta(hours=2))
    assert _inbox(client, acme, run, auth)[ann][AT[how]] is None
    r = _call(client, acme, run, _mid(run, ann), auth, how)
    assert (r.status_code, _when(r.json()[AT[how]])) == (200, T)
    assert sum(e[0] == ann for e in _events(run)) == 1


def test_a_click_before_any_open_is_no_open(client, acme, operator, run, ann):
    """Decision 22: "opened" is the inbox's Open alone - the landing page's click is a click."""
    _store(acme, run, ann, "clicked", T)
    assert _inbox(client, acme, run, operator[0])[ann]["opened_at"] is None


def test_the_first_of_several_is_the_messages_time(client, acme, operator, run, ann):
    """Rows written by hand - the API stores one: the first in time is shown, whatever the order they came."""
    _store(acme, run, ann, "opened", T + timedelta(minutes=5))
    _store(acme, run, ann, "opened", T + timedelta(minutes=2))
    assert _when(_inbox(client, acme, run, operator[0])[ann]["opened_at"]) == T + timedelta(minutes=2)


def test_a_person_who_left_is_still_stood_in_for(client, acme, operator, run, ann):
    """A run's people stay its people: the inbox shows the message of one who left since, as its read does."""
    with base.SessionLocal() as s:
        s.get(m.Employee, ann).active = False
        s.commit()
    assert _call(client, acme, run, _mid(run, ann), operator[0], OPEN).status_code == 200


# --- only while the run is running (N3510) -----------------------------------------------------------------
@BOTH
@pytest.mark.parametrize("ended, status", [("halt", "halted"), ("complete", "completed")])
def test_an_ended_run_records_nothing(client, acme, operator, run, ann, bob, how, ended, status):
    auth, _ = operator
    assert _call(client, acme, run, _mid(run, bob), auth, how).status_code == 200
    assert client.post(runs_path(acme, f"/{run}/{ended}"), headers=auth).status_code == 200
    before = _events(run), _audits(), _inbox(client, acme, run, auth)
    for who in (ann, bob):                                 # one not recorded yet, one recorded before the end
        r = _call(client, acme, run, _mid(run, who), auth, how)
        assert (r.status_code, r.json()) == (
            409, {"detail": sim_runs.RECORDS_WHEN_RUNNING.format(status=status)})
    assert (_events(run), _audits(), _inbox(client, acme, run, auth)) == before


@BOTH
@pytest.mark.parametrize("ended", ["halt", "complete"])
def test_an_ended_run_whose_status_says_running_records_nothing(client, acme, operator, run, ann, bob, how,
                                                               ended):
    """The run's own row says it ended, whatever its campaign's status says (N3210's rule) - for a message
    recorded before the end, too."""
    auth, _ = operator
    assert _call(client, acme, run, _mid(run, bob), auth, how).status_code == 200
    before = _events(run), _audits()
    assert client.post(runs_path(acme, f"/{run}/{ended}"), headers=auth).status_code == 200
    with base.SessionLocal() as s:
        s.get(m.Campaign, run).status = m.CampaignStatus.running
        s.commit()
    for who in (ann, bob):
        r = _call(client, acme, run, _mid(run, who), auth, how)
        assert (r.status_code, r.json()) == (409, {"detail": sim_runs.ENDED_SO_NOT_RECORDED})
    assert (_events(run), _audits()) == before


def _at_the_hold(engine, act):
    """`act` run once, in a transaction of its own, just before the request holds the person's target row -
    as another request's commit while this one waits for the row. (The listener, to be removed; whether it
    ran.)"""
    ran = []

    def before(conn, cursor, statement, parameters, context, executemany):
        if not ran and _kind(statement) == "hold":
            ran.append(True)
            act()

    event.listen(engine, "before_cursor_execute", before)
    return before, ran


@BOTH
@pytest.mark.parametrize("ended", ["halt", "complete"])
def test_a_run_ended_while_the_request_waited_records_nothing(client, fresh_db, acme, operator, run, ann,
                                                              how, ended):
    """The end committed between the request's look at the run and its hold of the person's row (the wait for
    another writer - a sync, an import, the nightly recompute): asked again under the hold, it is refused -
    nothing recorded after a halt, no audit row."""
    auth, _ = operator
    mid = _mid(run, ann)
    before, ran = _at_the_hold(fresh_db, lambda: client.post(runs_path(acme, f"/{run}/{ended}"),
                                                             headers=auth))
    try:
        r = _call(client, acme, run, mid, auth, how)
    finally:
        event.remove(fresh_db, "before_cursor_execute", before)
    assert ran == [True]
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.ENDED_SO_NOT_RECORDED})
    assert _events(run) == [] and _audits() == []


# --- the message, found by the organisation, the run and its id ---------------------------------------------
@BOTH
def test_another_runs_message_is_not_found(client, acme, operator, run, ann, how):
    auth, _ = operator
    second = sent_run(client, acme, auth, [ann], name="Second")["id"]
    r = _call(client, acme, second, _mid(run, ann), auth, how)
    assert (r.status_code, r.json()) == (404, {"detail": sim_runs.MESSAGE_NOT_FOUND})
    assert _events(run) == _events(second) == [] and _audits() == []


@BOTH
def test_another_organisations_message_is_not_found(client, acme, operator, run, ann, how):
    """Their message by an id of this organisation's run, then by their run: neither is told apart from one
    that does not exist (SR-05)."""
    bolt = organisation("Bolt")
    auth, _ = signed_in(bolt, "org_admin")
    ours = sent_run(client, bolt, auth, [person(bolt)])["id"]
    r = _call(client, bolt, ours, _mid(run, ann), auth, how)
    assert (r.status_code, r.json()) == (404, {"detail": sim_runs.MESSAGE_NOT_FOUND})
    r = _call(client, bolt, run, _mid(run, ann), auth, how)
    assert (r.status_code, r.json()) == (404, {"detail": sim_runs.RUN_NOT_FOUND})
    assert _call(client, acme, run, _mid(run, ann), auth, how).status_code == 403
    assert _events(run) == _events(ours) == [] and _audits() == []


@pytest.mark.parametrize("column", ["tenant_id", "campaign_id"])
def test_a_message_is_the_runs_and_the_organisations_both(client, acme, operator, run, ann, column):
    """Each of the two asked for itself: a row that names this run and another organisation, or the other way
    round (only a write by hand could make one), is not found."""
    bolt = organisation("Bolt")
    theirs = sent_run(client, bolt, signed_in(bolt, "org_admin")[0], [person(bolt)])["id"]
    mid = _mid(run, ann)
    with base.SessionLocal() as s:
        setattr(s.get(m.SimMessage, mid), column, bolt if column == "tenant_id" else theirs)
        s.commit()
    r = _call(client, acme, run, mid, operator[0], OPEN)
    assert (r.status_code, r.json()) == (404, {"detail": sim_runs.MESSAGE_NOT_FOUND})
    assert _events(run) == [] and _audits() == []


def test_a_run_not_sent_has_no_message(client, acme, operator, ann):
    draft_run = make_run(client, acme, operator[0], [ann])["id"]
    r = _call(client, acme, draft_run, "00000000-0000-4000-8000-000000000000", operator[0], OPEN)
    assert (r.status_code, r.json()) == (404, {"detail": sim_runs.MESSAGE_NOT_FOUND})


def _delete_run(run_id):
    with base.SessionLocal() as s:
        s.delete(s.get(m.Campaign, run_id))
        s.commit()


def _delete_person(employee_id):
    with base.SessionLocal() as s:
        s.query(m.InteractionEvent).filter_by(employee_id=employee_id).delete()
        s.query(m.CampaignTarget).filter_by(employee_id=employee_id).delete()      # their message with it
        s.query(m.Employee).filter_by(id=employee_id).delete()
        s.commit()


@BOTH
@pytest.mark.parametrize("gone", ["run", "person"])
def test_one_deleted_while_the_request_waited_is_not_found(client, fresh_db, acme, operator, run, ann, how,
                                                           gone):
    """The run deleted in Manage, or the person on the roster, before the request held their row: its 404 -
    never a 500, never an event that names someone gone."""
    mid = _mid(run, ann)
    before, ran = _at_the_hold(fresh_db, lambda: _delete_run(run) if gone == "run" else _delete_person(ann))
    try:
        r = _call(TestClient(app, raise_server_exceptions=False), acme, run, mid, operator[0], how)
    finally:
        event.remove(fresh_db, "before_cursor_execute", before)
    assert ran == [True]
    detail = sim_runs.RUN_NOT_FOUND if gone == "run" else sim_runs.MESSAGE_NOT_FOUND
    assert (r.status_code, r.json()) == (404, {"detail": detail})
    assert _events(run) == [] and _audits() == []


# --- the body ----------------------------------------------------------------------------------------------
@BOTH
def test_no_body_is_taken_as_an_empty_one(client, acme, operator, run, ann, how):
    r = _call(client, acme, run, _mid(run, ann), operator[0], how, json=None)
    assert (r.status_code, len(_events(run))) == (200, 1)


@BOTH
@pytest.mark.parametrize("body", [{"event": "clicked"}, {"employee_id": "x"}, [], "open"])
def test_a_body_that_says_anything_is_refused(client, acme, operator, run, ann, how, body):
    r = _call(client, acme, run, _mid(run, ann), operator[0], how, json=body)
    assert r.status_code == 422
    assert _events(run) == [] and _audits() == []


# --- who may -----------------------------------------------------------------------------------------------
@BOTH
@pytest.mark.parametrize("role", ["org_admin", "super_admin"])
def test_the_managers_may(client, acme, run, ann, how, role):
    auth, account = signed_in(None if role == "super_admin" else acme, role)
    assert _call(client, acme, run, _mid(run, ann), auth, how).status_code == 200
    assert [a[1] for a in _audits()] == [account["email"]]


@BOTH
def test_a_department_viewer_and_the_signed_out_may_not(client, acme, run, ann, how):
    mid = _mid(run, ann)
    viewer, _ = signed_in(acme, "dept_viewer")
    assert _call(client, acme, run, mid, viewer, how).status_code == 403
    assert _call(client, acme, run, mid, {}, how).status_code == 401
    assert _events(run) == [] and _audits() == []


@BOTH
def test_by_cookie_it_needs_the_sessions_csrf_value(client, acme, run, ann, how):
    account = make_user(acme, "operator")
    browser = TestClient(app)
    sign_in(browser, account["email"], account["password"])
    path = runs_path(acme, f"/{run}/messages/{_mid(run, ann)}/{how}")
    assert browser.post(path, json={}).status_code == 403
    assert _events(run) == []
    r = browser.post(path, json={}, headers={"X-CSRF-Token": browser.cookies["pa_csrf"]})
    assert r.status_code == 200, r.text
