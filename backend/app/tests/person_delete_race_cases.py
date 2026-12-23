"""The roster's delete of a person at the same moment as another request that writes something of theirs
(Phase 9c, F-d - F-c's found item), shared by the SQLite tests (test_person_delete_races.py) and
test_postgres.py.

The delete held the organisation's row alone, then deleted the person's events, targets and scores, and last
the person. The webhook, the landing page and its beacon, the demo inbox and the events API take no
organisation's lock: on Postgres an event of theirs stored between the first of those statements and the last
was left behind, and the person's DELETE failed its foreign key - a 500. Now the delete holds every row it
takes before its first DELETE, as the campaign's does (manage.common.hold_for_delete). Each request answers
its own answer, never a 500, and nothing of the person is left.

One of the two is paused right before - or right after - a statement of its own; the other runs meanwhile
until it ends or waits at a lock the first one holds; then the first goes on (campaign_delete_race_cases'
at_once). Each case makes its own organisation (Postgres's database is shared and outlives a run)."""
from __future__ import annotations

import threading
import uuid

import pytest
from sqlalchemy import event, select

import app.db.base as base
from app.api import sim_runs
from app.api.manage import common
from app.api.two_step import BUSY
from app.db import models as m
from app.tests.campaign_delete_race_cases import (
    DELETE_CAMPAIGN,
    LANDING,
    STORE,
    Run,
    _after,
    _client,
    _edited,
    _inbox,
    _landing,
    _said,
    at_once,
    deleted,
)
from app.tests.gophish_race_cases import Told
from app.tests.local_run_draft_race_cases import WAIT, _waits_or_ends
from app.tests.local_runs import signed_in

NOT_THERE = (404, "employee not found")
# where the delete is paused: its events gone and the rest to come, and right before the person's own row
MOMENTS = ("DELETE FROM campaign_targets", "DELETE FROM employees")


class Person:
    """A person of the organisation `tid`, to be deleted from its roster by `auth`."""

    def __init__(self, tid: str, eid: str, auth: dict):
        self.tid, self.id, self.auth = tid, eid, auth

    def delete(self) -> tuple:
        path = f"/api/v1/tenants/{self.tid}/manage/employees/{self.id}"
        return _said(_client().delete(path, headers=self.auth), "deleted")

    def left(self) -> dict:
        """What is still stored of them, by table: {table: rows} - {} when nothing is."""
        tables = (m.InteractionEvent, m.CampaignTarget, m.CampaignScoreRow, m.EmployeeScoreRow, m.SimMessage)
        with base.SessionLocal() as s:
            rows = {t.__tablename__: len(s.scalars(select(t.employee_id)
                                                   .where(t.employee_id == self.id)).all()) for t in tables}
            rows["employees"] = int(s.get(m.Employee, self.id) is not None)
        return {table: n for table, n in rows.items() if n}

    def audited(self) -> int:
        with base.SessionLocal() as s:
            return s.query(m.AuditLog).filter_by(tenant_id=self.tid, action="delete_employee").count()


def _expect(got, want) -> None:
    assert got == want, got


def _holds(person: Person, answers: tuple, want: tuple) -> None:
    """Both answers as wanted, the delete on the audit trail once, and nothing of the person left."""
    _expect(answers, want)
    _expect((person.left(), person.audited()), ({}, 1))


def _told(message: str = "Clicked Link", *, known: bool = True) -> tuple[Told, Person]:
    told = Told(message, known=known)
    return told, Person(told.tid, told.eid, signed_in(told.tid, "operator")[0])


def _sent_run() -> tuple[Run, Person]:
    """A sent run of two people, and the first of them - whose link, message and beacon the requests are."""
    run = Run(sent=True)
    return run, Person(run.tid, run.people[0], run.auth)


def _batch(told: Told, person: Person):
    """The events API's post of one event of theirs: its status code, how many stored, how many rejected."""
    row = {"campaign_id": told.cid, "employee_id": told.eid, "event_type": "reported"}

    def post():
        r = _client().post(f"/api/v1/tenants/{told.tid}/events", headers=person.auth, json={"events": [row]})
        return (r.status_code, r.json()["ingested"], r.json()["rejected"]) if r.status_code == 200 else (
            r.status_code, r.text)
    return post


# --- an event of theirs, on its way when the delete comes: it is stored, and goes with them ----------------
def a_delete_as_a_webhook_stores_their_event_takes_it_too():
    """GoPhish's webhook: about their recipient on record, and about one it makes first."""
    for known in (True, False):
        told, person = _told(known=known)
        _holds(person, at_once(told.deliver, person.delete, STORE), ((200, "recorded"), (200, person.id)))


def a_delete_as_a_landing_event_of_theirs_is_stored_takes_it_too():
    for what, code in LANDING.items():
        run, person = _sent_run()
        _holds(person, at_once(_landing(run)[what], person.delete, STORE), (code, (200, person.id)))


def a_delete_as_an_inbox_event_of_theirs_is_stored_takes_it_too():
    """The Open or the Report reads its message for the answer after its commit: 200, or "message not found"
    when the delete was the quicker."""
    for how in ("open", "report"):
        run, person = _sent_run()
        ask, message = _inbox(run, how)
        answer, gone = at_once(ask, person.delete, STORE)
        assert answer in ((200, message), (404, sim_runs.MESSAGE_NOT_FOUND)), answer
        _holds(person, (gone,), ((200, person.id),))


def a_delete_as_the_events_api_stores_their_event_takes_it_too():
    """Its INSERT made, not committed yet: it holds the person's row (the foreign key's hold)."""
    told, person = _told()
    _holds(person, at_once(_batch(told, person), person.delete, STORE, _after),
           ((200, 1, 0), (200, person.id)))


# --- an event of theirs that comes while the delete is under way: it waits, and is not stored --------------
def a_webhook_as_its_person_is_deleted_is_ignored():
    for moment in MOMENTS:
        for known in (True, False):
            told, person = _told(known=known)
            _holds(person, at_once(person.delete, told.deliver, moment), ((200, person.id), (200, "ignored")))


def a_landing_event_as_its_person_is_deleted_is_not_stored():
    for moment in MOMENTS:
        for what, code in LANDING.items():
            run, person = _sent_run()
            _holds(person, at_once(person.delete, _landing(run)[what], moment), ((200, person.id), code))


def an_inbox_event_as_its_person_is_deleted_finds_no_message():
    for moment in MOMENTS:
        for how in ("open", "report"):
            run, person = _sent_run()
            ask, _ = _inbox(run, how)
            _holds(person, at_once(person.delete, ask, moment),
                   ((200, person.id), (404, sim_runs.MESSAGE_NOT_FOUND)))


def an_event_of_the_events_api_as_its_person_is_deleted_is_rejected():
    for moment in MOMENTS:
        told, person = _told()
        _holds(person, at_once(person.delete, _batch(told, person), moment), ((200, person.id), (200, 0, 1)))


# --- the requests that take the same rows another way round: neither waits for the other for ever ----------
def _in_turn(person: Person, other, said: tuple, others_statement: str) -> None:
    """Both orders of the person's delete and `other()`, whose answer is `said`: paused at `others_statement`
    of its own, or the delete paused at its first moment. Each order needs a person of its own, so one call is
    one order: `others_statement` "" - the delete first."""
    if others_statement:
        _holds(person, at_once(other, person.delete, others_statement), (said, (200, person.id)))
    else:
        _holds(person, at_once(person.delete, other, MOMENTS[0]), ((200, person.id), said))


def a_delete_and_their_runs_send_at_once_take_turns():
    """The send holds the organisation's row from before it reads the people (rf-1); sent to who is left when
    the delete was first."""
    for statement in ("INSERT INTO sim_messages", ""):
        run = Run(sent=False)
        _in_turn(Person(run.tid, run.people[0], run.auth), lambda run=run: run.ask("send"), (200, "running"),
                 statement)


def a_delete_and_their_runs_end_at_once_take_turns():
    for what, status in (("halt", "halted"), ("complete", "completed")):
        for statement in ("UPDATE campaigns SET status", ""):
            run, person = _sent_run()
            _in_turn(person, lambda run=run, what=what: run.ask(what), (200, status), statement)


def a_delete_and_their_campaigns_delete_at_once_take_turns():
    for statement in (DELETE_CAMPAIGN, ""):
        told, person = _told()
        _in_turn(person, lambda told=told, person=person: deleted(told.tid, told.cid, person.auth),
                 (200, told.cid), statement)


def a_delete_as_their_campaigns_link_is_changed_waits_for_the_edit():
    """The edit has blanked its recipients' rids - it holds their target - and is about to write the
    campaign."""
    told, person = _told()
    _holds(person, at_once(_edited(told, person.auth, {"external_ref": ""}), person.delete,
                           "UPDATE campaign_targets", _after), ((200, ""), (200, person.id)))


def a_second_delete_of_them_at_once_finds_them_gone():
    for moment in MOMENTS:
        _, person = _told()
        _holds(person, at_once(person.delete, person.delete, moment), ((200, person.id), NOT_THERE))


# --- the portal's two writes about them: the baseline floor and the in-person mark -------------------------
PORTAL_TOKEN = "person-delete-portal-token-0123456789"
WRITES = {"risk-floor": ({"value": 25}, "portal_set_risk_floor"),
          "inperson-flag": ({"on": True, "reason": "Stuck High"}, "portal_set_inperson_flag")}


def _portal(person: Person, what: str):
    """The portal's write about them, to be called: its answer, and the person in it."""
    with base.SessionLocal() as s:
        s.get(m.Tenant, person.tid).portal_service_token = PORTAL_TOKEN
        s.commit()
    path = f"/api/v1/tenants/{person.tid}/portal/employees/{person.id}/{what}"
    return lambda: _said(_client().post(path, headers={"X-Portal-Token": PORTAL_TOKEN}, json=WRITES[what][0]),
                         "employee_id")


def _written(person: Person, what: str) -> int:
    with base.SessionLocal() as s:
        return s.query(m.AuditLog).filter_by(tenant_id=person.tid, action=WRITES[what][1]).count()


def a_portals_write_as_its_person_is_deleted_finds_them_gone():
    """The portal has read the person when the delete comes, and ends before the write: 404, nothing kept."""
    for what in WRITES:
        _, person = _told()
        _holds(person, at_once(_portal(person, what), person.delete, ("INSERT INTO audit_log", "UPDATE")),
               (NOT_THERE, (200, person.id)))
        _expect(_written(person, what), 0)


def a_portals_write_whose_person_is_deleted_right_after_it_finds_them_gone():
    """Deleted between the write's commit and its answer - for the floor, before the scores are stored again:
    the write was made, and there is nobody to answer about."""
    for what in WRITES:
        _, person = _told()
        gone: list = []

        def committed(_session, person=person, gone=gone):
            if wrote and not gone:
                gone.append(None)                    # once: the delete below commits too
                other = threading.Thread(target=lambda: gone.append(person.delete()))
                other.start()
                other.join(WAIT)
        ask = _portal(person, what)
        with _after("UPDATE employees", lambda: None) as wrote:
            event.listen(base.SessionLocal, "after_commit", committed)
            try:
                answer = ask()
            finally:
                event.remove(base.SessionLocal, "after_commit", committed)
        _holds(person, (answer, gone[-1]), (NOT_THERE, (200, person.id)))
        _expect(_written(person, what), 1)


def a_portals_write_beside_no_delete_answers_the_person():
    for what in WRITES:
        _, person = _told()
        _expect((_portal(person, what)(), _written(person, what)), ((200, person.id), 1))


# --- Manage's edit of them (H-b: the campaign's rule, N3529 and N3607) --------------------------------------
def _person_edited(person: Person, change: dict):
    """Manage's edit of the person, to be called: its answer, and the field it changed."""
    path = f"/api/v1/tenants/{person.tid}/manage/employees/{person.id}"
    return lambda: _said(_client().patch(path, headers=person.auth, json=change),
                         next(iter(change), "full_name"))


def _edits(person: Person) -> int:
    with base.SessionLocal() as s:
        return s.query(m.AuditLog).filter_by(tenant_id=person.tid, action="update_employee").count()


def an_edit_as_its_person_is_deleted_finds_them_gone():
    """The edit has read the person when the delete comes, and ends before the edit writes: 404 and no audit
    row - for a name, a new address (which takes the organisation's lock first), for leaving, and for an edit
    of nothing or of what is stored already, which writes no row of theirs."""
    for change in ({"full_name": "Renamed"}, {"email": f"new.{uuid.uuid4().hex[:8]}@race.example"},
                   {"active": False}, {}, {"active": True}):
        _, person = _told()
        _holds(person, at_once(_person_edited(person, change), person.delete, "SELECT employees.", _after),
               (NOT_THERE, (200, person.id)))
        _expect((change, _edits(person)), (change, 0))


def a_delete_as_they_are_edited_waits_for_the_edit():
    """Their row written, not committed yet - for an edit of nothing, held as if it were: the edit has its
    answer, and the delete takes them after it."""
    for change, answer, statement in (({"full_name": "Renamed"}, "Renamed", "UPDATE employees"),
                                      ({}, "Ann Lee", "SELECT employees.id \nFROM employees")):
        _, person = _told()
        _holds(person, at_once(_person_edited(person, change), person.delete, statement, _after),
               ((200, answer), (200, person.id)))
        _expect(_edits(person), 1)


def a_delete_right_after_their_edit_leaves_the_edit_its_answer():
    """Deleted between the edit's commit and its answer: the edit was made - 200 with what it stored."""
    _, person = _told()
    gone: list = []

    def committed(_session):
        if wrote and not gone:
            gone.append(None)                    # once: the delete below commits too
            other = threading.Thread(target=lambda: gone.append(person.delete()))
            other.start()
            other.join(WAIT)
    with _after("UPDATE employees", lambda: None) as wrote:
        event.listen(base.SessionLocal, "after_commit", committed)
        try:
            answer = _person_edited(person, {"full_name": "Renamed"})()
        finally:
            event.remove(base.SessionLocal, "after_commit", committed)
    _holds(person, (answer, gone[-1]), ((200, "Renamed"), (200, person.id)))


def a_person_of_another_organisation_is_not_found_and_stays():
    """Asked for by the organisation in the path and the id together."""
    told, person = _told()
    other, theirs = _told()
    stranger = Person(told.tid, other.eid, person.auth)
    _expect(stranger.delete(), NOT_THERE)
    _expect((theirs.left(), stranger.audited()), ({"campaign_targets": 1, "employees": 1}, 0))


CASES = [a_delete_as_a_webhook_stores_their_event_takes_it_too,
         a_delete_as_a_landing_event_of_theirs_is_stored_takes_it_too,
         a_delete_as_an_inbox_event_of_theirs_is_stored_takes_it_too,
         a_delete_as_the_events_api_stores_their_event_takes_it_too,
         a_webhook_as_its_person_is_deleted_is_ignored,
         a_landing_event_as_its_person_is_deleted_is_not_stored,
         an_inbox_event_as_its_person_is_deleted_finds_no_message,
         an_event_of_the_events_api_as_its_person_is_deleted_is_rejected,
         a_delete_and_their_runs_send_at_once_take_turns,
         a_delete_and_their_runs_end_at_once_take_turns,
         a_delete_and_their_campaigns_delete_at_once_take_turns,
         a_delete_as_their_campaigns_link_is_changed_waits_for_the_edit,
         a_second_delete_of_them_at_once_finds_them_gone,
         a_portals_write_as_its_person_is_deleted_finds_them_gone,
         a_portals_write_whose_person_is_deleted_right_after_it_finds_them_gone,
         a_portals_write_beside_no_delete_answers_the_person,
         an_edit_as_its_person_is_deleted_finds_them_gone,
         a_delete_as_they_are_edited_waits_for_the_edit,
         a_delete_right_after_their_edit_leaves_the_edit_its_answer,
         a_person_of_another_organisation_is_not_found_and_stays]


# --- Postgres's alone (SQLite's one writer has the whole database from the delete's first statement) --------
def a_recipient_of_theirs_recorded_between_the_deletes_holds_is_held_too():
    """The delete has held the targets it saw - none - and is about to hold the person, when a delivery
    records their first and commits; their next event - a click, or their page's beacon - holds that target
    and is about to store, which asks for the person's row: a delete that held the person alone would wait for
    the target, and the event for the person - a deadlock (the campaign's D10-1, N3605)."""
    for what in ("a click", "the beacon"):
        told, person = _told(known=False)
        said: dict = {}
        holding = threading.Event()
        deleting = threading.Thread(target=lambda person=person, said=said: said.update(
            delete=person.delete()))
        following = threading.Thread(target=lambda told=told, what=what, said=said: said.update(
            next=told.deliver() if what == "a click" else told.beacon()))

        def between(conn, cursor, statement, parameters, context, executemany, *, said=said, told=told,
                    following=following, holding=holding, deleting=deleting):
            if "SKIP LOCKED" in statement and "FROM employees" in statement and "first" not in said:
                said["first"] = told.deliver("Email Opened")
                following.start()
                holding.wait(WAIT)
            elif said.get("first") and statement.startswith(STORE) and not holding.is_set():
                holding.set()               # their target held: until the delete waits for it, or has ended
                _waits_or_ends(deleting)
        event.listen(base.engine, "before_cursor_execute", between)
        try:
            deleting.start()
            deleting.join(3 * WAIT)
            assert holding.is_set(), "the second event never came to its store"
            following.join(3 * WAIT)
        finally:
            event.remove(base.engine, "before_cursor_execute", between)
        _holds(person, (said.get("first"), said.get("next"), said.get("delete")),
               ((200, "recorded"), (200, "recorded") if what == "a click" else 202, (200, person.id)))


def a_person_held_every_time_is_busy_and_nothing_is_deleted():
    """Their row held by another request at the delete's one try (HOLD_TRIES here: 1): it lets go of all it
    held - their target can be taken - and waits; then 503 with Retry-After, everything still there."""
    told, person = _told()
    before = person.left()
    answers: list = []

    def go():
        r = _client().delete(f"/api/v1/tenants/{told.tid}/manage/employees/{person.id}", headers=person.auth)
        answers.append((*_said(r, "deleted"), r.headers.get("retry-after")))
    with pytest.MonkeyPatch.context() as mp, base.SessionLocal() as other:
        mp.setattr(common, "HOLD_TRIES", 1)
        other.execute(select(m.Employee.id).where(m.Employee.id == person.id)
                      .with_for_update(read=True, key_share=True)).one()
        deleting = threading.Thread(target=go)
        deleting.start()
        _waits_or_ends(deleting)
        other.execute(select(m.CampaignTarget.id).where(m.CampaignTarget.employee_id == person.id)
                      .with_for_update(nowait=True)).one()
        other.rollback()
        deleting.join(WAIT)
    _expect(answers, [(503, BUSY, "5")])
    _expect((person.left(), person.audited()), (before, 0))


POSTGRES_CASES = [a_recipient_of_theirs_recorded_between_the_deletes_holds_is_held_too,
                  a_person_held_every_time_is_busy_and_nothing_is_deleted]
