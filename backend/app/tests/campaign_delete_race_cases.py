"""Manage's delete of a campaign at the same moment as another request that writes it (Phase 9c, D-b - the
brief's "delete against send / halt"), shared by the SQLite tests (test_campaign_delete_races.py) and
test_postgres.py.

The delete took the events, the targets and the scores, then the campaign with what cascades from it (a
local run's row, drafts and messages). On Postgres the others take some of the same rows the other way
round - the send its run's row, then the targets and the campaign; the halt and the complete the run's row,
then the campaign - so each could wait for the other: a deadlock, one of the two a 500. And an event stored
between the delete's first statement and its last was left behind: the campaign's DELETE failed that
event's foreign key, a 500. Now the delete holds every row it takes before its first DELETE
(manage.campaigns._hold_for_delete), and never waits for the campaign's row while it holds another. Each
case answers 200 or the run's 404, never a 500, and leaves nothing of the campaign.

One of the two is paused right before a statement of its own; the other runs meanwhile until it ends or
waits at a lock the first one holds; then the first goes on (local_run_draft_race_cases holds a draft or a
kept copy against the delete the same way). Each case makes its own organisation (Postgres's database is
shared and outlives a run)."""
from __future__ import annotations

import threading
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select

import app.db.base as base
from app.api import sim_runs
from app.api.manage import common as manage_common
from app.api.two_step import BUSY
from app.db import models as m
from app.integrations import gophish_admin
from app.main import app
from app.tests.gophish_race_cases import STORE, Told
from app.tests.landing_race_cases import BEACON, TOKEN, _pc
from app.tests.local_run_draft_race_cases import WAIT, _before, _organisation, _run, _waits_or_ends
from app.tests.local_runs import draft, runs_path, signed_in

DELETE_CAMPAIGN = "DELETE FROM campaigns"
RECIPIENT = "INSERT INTO campaign_targets"
GONE = (404, sim_runs.RUN_NOT_FOUND)


def _said(r, key: str) -> tuple:
    """An answer: its status code, and its `key` - or its refusal's words, or the text of one that is no JSON
    (a 500)."""
    try:
        body = r.json()
    except ValueError:
        return r.status_code, r.text
    return r.status_code, body[key] if key in body else body["detail"]


def _client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)       # a 500 is an answer to compare here


class Run:
    """A local run of two people with its draft approved - sent when `sent` - and an operator signed in."""

    def __init__(self, *, sent: bool):
        self.tid, self.people = _organisation()
        self.auth, _ = signed_in(self.tid, "operator")
        self.id = _run(self.tid, self.people, self.auth)
        draft(self.id)
        if sent:
            assert self.ask("send") == (200, "running")

    def ask(self, what: str) -> tuple:
        """The run's own send, halt or complete: its answer, and the run's status in it."""
        return _said(_client().post(runs_path(self.tid, f"/{self.id}/{what}"), headers=self.auth,
                                    json={"authorized": True} if what == "send" else None), "status")

    def delete(self) -> tuple:
        return deleted(self.tid, self.id, self.auth)


def deleted(tid: str, campaign_id: str, auth: dict) -> tuple:
    """Manage's delete of the campaign: its answer, and the id it says it deleted."""
    return _said(_client().delete(f"/api/v1/tenants/{tid}/manage/campaigns/{campaign_id}", headers=auth),
                 "deleted")


def left(campaign_id: str) -> dict:
    """What is still stored of the campaign, by table: {table: rows} - {} when nothing is."""
    tables = (m.InteractionEvent, m.CampaignTarget, m.CampaignScoreRow, m.SimRun, m.AIDraft, m.SimMessage)
    with base.SessionLocal() as s:
        rows = {t.__tablename__: len(s.scalars(select(t.campaign_id)
                                               .where(t.campaign_id == campaign_id)).all()) for t in tables}
        rows["campaigns"] = int(s.get(m.Campaign, campaign_id) is not None)
    return {table: n for table, n in rows.items() if n}


@contextmanager
def _after(prefix: str, act):
    """`act()` once, right after the first statement that starts with `prefix` (_before's other side): the row
    written, its transaction still open. Yields whether it ran."""
    done: list = []

    def hook(conn, cursor, statement, parameters, context, executemany):
        if not done and statement.lstrip().startswith(prefix):
            done.append(True)
            act()
    event.listen(base.engine, "after_cursor_execute", hook)
    try:
        yield done
    finally:
        event.remove(base.engine, "after_cursor_execute", hook)


def at_once(first, second, statement: str, pause=_before) -> tuple:
    """`first()` paused right before its first statement that starts with `statement` (right after it:
    `pause=_after`), while `second()` runs until it ends or waits at a lock; then the rest of the first. Both
    answers."""
    said: dict = {}

    def go():
        try:
            said["second"] = second()
        except BaseException as exc:  # noqa: BLE001 - the case shows what it was
            said["second"] = repr(exc)
    other = threading.Thread(target=go)

    def meanwhile():
        other.start()
        _waits_or_ends(other)
    with pause(statement, meanwhile) as paused:
        answer = first()
    assert paused, f"the first request ran no {statement!r}"
    other.join(3 * WAIT)
    return answer, said.get("second")


def _holds(answers: tuple, want: tuple, campaign_id: str) -> None:
    """Both answers as wanted, and nothing of the campaign left."""
    assert answers == want, answers
    assert left(campaign_id) == {}, left(campaign_id)


def a_delete_as_the_run_is_sent_waits_for_the_send():
    """The send holds its run's row (its claim) and is about to write its people's targets and messages."""
    run = Run(sent=False)
    _holds(at_once(lambda: run.ask("send"), run.delete, "INSERT INTO sim_messages"),
           ((200, "running"), (200, run.id)), run.id)


def a_send_as_the_run_is_deleted_finds_it_gone():
    run = Run(sent=False)
    _holds(at_once(run.delete, lambda: run.ask("send"), DELETE_CAMPAIGN), ((200, run.id), GONE), run.id)


def a_delete_as_the_run_ends_waits_for_its_end():
    """The halt, and the complete: each holds its run's row and is about to write the campaign's status."""
    for what, status in (("halt", "halted"), ("complete", "completed")):
        run = Run(sent=True)
        _holds(at_once(lambda run=run, what=what: run.ask(what), run.delete, "UPDATE campaigns SET status"),
               ((200, status), (200, run.id)), run.id)


def an_end_as_the_run_is_deleted_finds_it_gone():
    for what in ("halt", "complete"):
        run = Run(sent=True)
        _holds(at_once(run.delete, lambda run=run, what=what: run.ask(what), DELETE_CAMPAIGN),
               ((200, run.id), GONE), run.id)


def a_delete_as_an_event_is_stored_takes_it_too():
    """A webhook's delivery holds its recipient's row and is about to store its event."""
    told = Told()
    auth, _ = signed_in(told.tid, "operator")
    _holds(at_once(told.deliver, lambda: deleted(told.tid, told.cid, auth), STORE),
           ((200, "recorded"), (200, told.cid)), told.cid)


def _landing(run: Run) -> dict:
    """What a sent run's first person does on its landing page, by name: a request to be called, which
    answers its status code - the link opened, the form sent, a flag of the page's beacon. Each stores its
    event through recipients.record_landing_events, as the demo inbox's Open and Report do (_inbox)."""
    with base.SessionLocal() as s:
        s.get(m.Tenant, run.tid).ingest_token = TOKEN
        rid = s.scalars(select(m.CampaignTarget.gophish_rid)
                        .where(m.CampaignTarget.campaign_id == run.id,
                               m.CampaignTarget.employee_id == run.people[0])).one()
        s.commit()
    link = f"/sim/l?rid={rid}"
    flag = {"token": TOKEN, "rid": rid, "events": [{"type": "field_focus"}]}
    return {"the link opened": lambda: _pc().get(link).status_code,
            "the form sent": lambda: _pc().post(link).status_code,
            "the beacon's flag": lambda: _client().post(BEACON.format(run.tid), json=flag).status_code}


LANDING = {"the link opened": 200, "the form sent": 200, "the beacon's flag": 202}


def a_delete_as_a_landing_event_is_stored_takes_it_too():
    """The person's request holds their target's row and is about to store its event, whose foreign key asks
    for the campaign's: a delete that held the campaign while it waited for the target would deadlock."""
    for what, code in LANDING.items():
        run = Run(sent=True)
        _holds(at_once(_landing(run)[what], run.delete, STORE), (code, (200, run.id)), run.id)


def a_landing_event_as_its_run_is_deleted_is_not_stored():
    for what, code in LANDING.items():
        run = Run(sent=True)
        _holds(at_once(run.delete, _landing(run)[what], DELETE_CAMPAIGN), ((200, run.id), code), run.id)


INBOX = ("open", "report")          # the demo inbox's two (R8): each audited as <it>_sim_message


def _inbox(run: Run, how: str) -> tuple:
    """The demo inbox's Open or Report of the message of the run's first person, by the operator: its answer,
    and the message's id in it."""
    with base.SessionLocal() as s:
        message = s.scalars(select(m.SimMessage.id).where(m.SimMessage.campaign_id == run.id,
                                                          m.SimMessage.employee_id == run.people[0])).one()
    return lambda: _said(_client().post(runs_path(run.tid, f"/{run.id}/messages/{message}/{how}"),
                                        headers=run.auth, json={}), "id"), message


def _inbox_audits(run: Run, how: str) -> int:
    with base.SessionLocal() as s:
        return s.query(m.AuditLog).filter_by(tenant_id=run.tid, action=f"{how}_sim_message").count()


def a_delete_as_an_inbox_event_is_stored_takes_it_too():
    """An Open or a Report holds the person's target row and is about to store; the delete waits for its
    commit and takes the event with the rest. Its audit row says it was stored; it reads its message for the
    answer after that commit - 200, or the run's 404 when the delete was the quicker."""
    for how in INBOX:
        run = Run(sent=True)
        ask, message = _inbox(run, how)
        answer, gone = at_once(ask, run.delete, STORE)
        assert answer in ((200, message), GONE) and gone == (200, run.id), (answer, gone)
        assert left(run.id) == {}, left(run.id)
        assert _inbox_audits(run, how) == 1, how


def an_inbox_event_as_its_run_is_deleted_finds_it_gone():
    for how in INBOX:
        run = Run(sent=True)
        ask, _ = _inbox(run, how)
        _holds(at_once(run.delete, ask, DELETE_CAMPAIGN), ((200, run.id), GONE), run.id)
        assert _inbox_audits(run, how) == 0, how


def an_event_told_as_its_campaign_is_deleted_is_not_stored():
    told = Told()
    auth, _ = signed_in(told.tid, "operator")
    _holds(at_once(lambda: deleted(told.tid, told.cid, auth), told.deliver, DELETE_CAMPAIGN),
           ((200, told.cid), (200, "ignored")), told.cid)


IGNORED = (200, "ignored")


def _person_deleted(told: Told, auth: dict) -> tuple:
    """The roster's delete of the person: its answer, and the id it says it deleted."""
    return _said(_client().delete(f"/api/v1/tenants/{told.tid}/manage/employees/{told.eid}", headers=auth),
                 "deleted")


def _nothing_of_the_person(told: Told, audited: int = 0) -> None:
    """No recipient, no event, no signal waiting - and `audited` events on the trail, stored before the
    delete."""
    assert told.signals() == (None, [], 0), told.signals()
    assert told.stored() == ([], audited), told.stored()


def _as_its_campaign_is_deleted() -> tuple:
    """What a delivery about to write its recipient says when its campaign is deleted then: on Postgres it
    holds the campaign's row by now (gophish_webhook._still_linked, N3783), so the delete waits, and takes the
    event too; SQLite holds nothing before the first write."""
    return IGNORED if base.engine.dialect.name == "sqlite" else (200, "recorded")


def a_first_event_told_as_its_campaign_or_person_is_deleted_leaves_nothing():
    """A person with no target row yet - the first thing told of them, a send or a click: the delivery has
    found both and is about to record the recipient when the campaign, or the person, is deleted."""
    for message in ("Email Sent", "Clicked Link"):
        told = Told(message, known=False)
        auth, _ = signed_in(told.tid, "operator")
        _holds(at_once(told.deliver, lambda told=told, auth=auth: deleted(told.tid, told.cid, auth),
                       RECIPIENT), (_as_its_campaign_is_deleted(), (200, told.cid)), told.cid)
        told = Told(message, known=False)
        auth, _ = signed_in(told.tid, "operator")
        answers = at_once(told.deliver, lambda told=told, auth=auth: _person_deleted(told, auth), RECIPIENT)
        assert answers == (IGNORED, (200, told.eid)), answers
        _nothing_of_the_person(told)


def a_first_event_that_comes_as_its_campaign_is_deleted_is_ignored():
    """The other way round: the delete under way, the recipient's insert waits for it and finds the campaign
    gone."""
    told = Told("Email Sent", known=False)
    auth, _ = signed_in(told.tid, "operator")
    _holds(at_once(lambda: deleted(told.tid, told.cid, auth), told.deliver, DELETE_CAMPAIGN),
           ((200, told.cid), IGNORED), told.cid)


def a_rid_bound_as_its_campaign_or_person_is_deleted_leaves_nothing():
    """A recipient on record without their rid: the delivery is about to write it on their row."""
    for whose in ("campaign", "person"):
        told = Told()
        with base.SessionLocal() as s:
            s.query(m.CampaignTarget).filter_by(campaign_id=told.cid).update({"gophish_rid": None})
            s.commit()
        auth, _ = signed_in(told.tid, "operator")
        delete = {"campaign": lambda told=told, auth=auth: deleted(told.tid, told.cid, auth),
                  "person": lambda told=told, auth=auth: _person_deleted(told, auth)}[whose]
        answers = at_once(told.deliver, delete, "UPDATE campaign_targets SET gophish_rid")
        want = ((_as_its_campaign_is_deleted(), (200, told.cid)) if whose == "campaign"
                else (IGNORED, (200, told.eid)))
        assert answers == want, answers
        _nothing_of_the_person(told, audited=want[0] != IGNORED)


def a_delete_as_the_events_api_stores_takes_it_too():
    """The events API holds no recipient: its INSERT - made, not committed yet - has the campaign's row alone
    (its foreign key's hold)."""
    told = Told()
    auth, _ = signed_in(told.tid, "operator")
    row = {"campaign_id": told.cid, "employee_id": told.eid, "event_type": "clicked"}

    def post():
        return _said(_client().post(f"/api/v1/tenants/{told.tid}/events", headers=auth,
                                    json={"events": [row]}), "ingested")
    _holds(at_once(post, lambda: deleted(told.tid, told.cid, auth), STORE, _after),
           ((200, 1), (200, told.cid)), told.cid)


def a_delete_as_the_scores_are_computed_again_takes_them_too():
    """A recompute has deleted the organisation's scores and is about to store the new ones - the campaign's
    among them - under the organisation's lock."""
    told = Told()
    auth, _ = signed_in(told.tid, "org_admin")
    assert told.deliver() == (200, "recorded")

    def recompute():
        return _said(_client().post(f"/api/v1/tenants/{told.tid}/recompute", headers=auth), "campaign_scores")
    assert recompute() == (200, 1)
    _holds(at_once(recompute, lambda: deleted(told.tid, told.cid, auth), "INSERT INTO campaign_scores"),
           ((200, 1), (200, told.cid)), told.cid)


def _edited(told: Told, auth: dict, change: dict):
    """Manage's edit of the campaign, to be called: its answer, and the field it changed."""
    path, field = f"/api/v1/tenants/{told.tid}/manage/campaigns/{told.cid}", next(iter(change), "name")
    return lambda: _said(_client().patch(path, headers=auth, json=change), field)


def _audited(told: Told, action: str) -> int:
    with base.SessionLocal() as s:
        return s.query(m.AuditLog).filter_by(tenant_id=told.tid, action=action).count()


def a_delete_as_its_link_is_changed_waits_for_the_edit():
    """Manage's edit of the GoPhish link has blanked its recipients' rids - it holds their rows - and is about
    to write the campaign's: a delete that held the campaign while it waited for them would deadlock with
    it."""
    told = Told()
    auth, _ = signed_in(told.tid, "operator")
    _holds(at_once(_edited(told, auth, {"external_ref": ""}), lambda: deleted(told.tid, told.cid, auth),
                   "UPDATE campaign_targets", _after), ((200, ""), (200, told.cid)), told.cid)


def an_edit_as_its_campaign_is_deleted_finds_it_gone():
    """The edit has read the campaign when the delete comes, and ends before the edit writes: 404 - for its
    name, for its link (which writes the recipients too), and for an edit of nothing or of what is stored
    already, which writes no row of the campaign (the tenth adversarial check's D10-3)."""
    for change in ({"name": "Renamed"}, {"external_ref": ""}, {}, {"name": "Race"}, {"status": "running"},
                   {"tier": 2}):
        told = Told()
        auth, _ = signed_in(told.tid, "operator")
        _holds(at_once(_edited(told, auth, change),
                       lambda told=told, auth=auth: deleted(told.tid, told.cid, auth),
                       "SELECT campaigns.", _after), ((404, "campaign not found"), (200, told.cid)), told.cid)
        assert _audited(told, "update_campaign") == 0, change


def a_link_made_as_its_campaign_is_deleted_finds_it_gone():
    """The other way to link a campaign, POST .../campaigns/{id}/link (D10-4): deleted while GoPhish is asked
    whether the new campaign is there - and, for the link it has already, which asks nothing, right after its
    read. 404, and no link on the audit trail."""
    for ref in ("another", "the same"):
        told = Told()
        auth, _ = signed_in(told.tid, "operator")
        said: list = []

        def link(told=told, auth=auth, ref=ref):
            return _said(_client().post(f"/api/v1/tenants/{told.tid}/campaigns/{told.cid}/link", headers=auth,
                                        json={"external_ref": told.ref if ref == "the same" else "9001"}),
                         "external_ref")

        def delete(*_args, told=told, auth=auth, said=said):
            said.append(deleted(told.tid, told.cid, auth))
            return gophish_admin.LinkCheck()                     # GoPhish has no problem with the link
        if ref == "another":
            with pytest.MonkeyPatch.context() as mp:
                mp.setattr(gophish_admin, "link_check", delete)
                answer = link()
        else:
            with _after("SELECT campaigns.", delete):
                answer = link()
        _holds((answer, *said), ((404, "campaign not found"), (200, told.cid)), told.cid)
        assert _audited(told, "link_gophish") == 0, ref


def a_delete_right_after_an_edit_leaves_the_edit_its_answer():
    """The campaign deleted between the edit's commit and its answer: the edit was made - 200 with what it
    stored, never a 500 for a campaign it cannot read again."""
    told = Told()
    auth, _ = signed_in(told.tid, "operator")
    said: list = []

    def committed(_session):
        if wrote and not said:
            said.append(None)                    # once: the delete below commits too
            other = threading.Thread(target=lambda: said.append(deleted(told.tid, told.cid, auth)))
            other.start()
            other.join(WAIT)
    with _after("UPDATE campaigns SET", lambda: None) as wrote:
        event.listen(base.SessionLocal, "after_commit", committed)
        try:
            answer = _edited(told, auth, {"name": "Renamed"})()
        finally:
            event.remove(base.SessionLocal, "after_commit", committed)
    _holds((answer, said[-1]), ((200, "Renamed"), (200, told.cid)), told.cid)


def a_second_delete_at_once_finds_the_campaign_gone():
    """Two managers delete it at the same moment: the first one's delete is on the audit trail, and the second
    is told there is none (on SQLite too - the tenth adversarial check's D10-5)."""
    for statement in ("DELETE FROM interaction_events", DELETE_CAMPAIGN):
        run = Run(sent=True)
        _holds(at_once(run.delete, run.delete, statement),
               ((200, run.id), (404, "campaign not found")), run.id)
        with base.SessionLocal() as s:
            rows = s.query(m.AuditLog).filter_by(tenant_id=run.tid, action="delete_campaign").count()
        assert rows == 1, rows


CASES = [a_delete_as_the_run_is_sent_waits_for_the_send, a_send_as_the_run_is_deleted_finds_it_gone,
         a_delete_as_the_run_ends_waits_for_its_end, an_end_as_the_run_is_deleted_finds_it_gone,
         a_delete_as_an_event_is_stored_takes_it_too, an_event_told_as_its_campaign_is_deleted_is_not_stored,
         a_first_event_told_as_its_campaign_or_person_is_deleted_leaves_nothing,
         a_first_event_that_comes_as_its_campaign_is_deleted_is_ignored,
         a_rid_bound_as_its_campaign_or_person_is_deleted_leaves_nothing,
         a_delete_as_a_landing_event_is_stored_takes_it_too,
         a_landing_event_as_its_run_is_deleted_is_not_stored,
         a_delete_as_an_inbox_event_is_stored_takes_it_too,
         an_inbox_event_as_its_run_is_deleted_finds_it_gone,
         a_delete_as_the_events_api_stores_takes_it_too,
         a_delete_as_the_scores_are_computed_again_takes_them_too,
         a_delete_as_its_link_is_changed_waits_for_the_edit,
         an_edit_as_its_campaign_is_deleted_finds_it_gone,
         a_link_made_as_its_campaign_is_deleted_finds_it_gone,
         a_delete_right_after_an_edit_leaves_the_edit_its_answer,
         a_second_delete_at_once_finds_the_campaign_gone]


# --- Postgres's alone (SQLite's one writer has the whole database from the delete's first statement) --------
def a_recipient_recorded_between_the_deletes_holds_is_held_too():
    """The delete has held every recipient it saw and is about to hold the campaign, when a delivery records a
    new one and commits; that person's next event - a click, or their page's beacon - holds their row and is
    about to store, which asks for the campaign's row: a delete that held the campaign alone would then wait
    for theirs - a deadlock (the tenth adversarial check's D10-1)."""
    for what in ("a click", "the beacon"):
        told = Told()
        late, (auth, _) = told.another(), signed_in(told.tid, "operator")
        said: dict = {}
        holding = threading.Event()
        deleting = threading.Thread(target=lambda told=told, auth=auth, said=said: said.update(
            delete=deleted(told.tid, told.cid, auth)))
        following = threading.Thread(target=lambda late=late, what=what, said=said: said.update(
            next=late.deliver() if what == "a click" else late.beacon()))

        def between(conn, cursor, statement, parameters, context, executemany, *, said=said, late=late,
                    following=following, holding=holding, deleting=deleting):
            if "SKIP LOCKED" in statement and "FROM campaigns" in statement and "first" not in said:
                said["first"] = late.deliver("Email Opened")
                following.start()
                holding.wait(WAIT)
            elif said.get("first") and statement.startswith(STORE) and not holding.is_set():
                holding.set()                    # their row held: until the delete waits for it, or has ended
                _waits_or_ends(deleting)
        event.listen(base.engine, "before_cursor_execute", between)
        try:
            deleting.start()
            deleting.join(3 * WAIT)
            assert holding.is_set(), "the second event never came to its store"
            following.join(3 * WAIT)
        finally:
            event.remove(base.engine, "before_cursor_execute", between)
        after = (200, "recorded") if what == "a click" else 202
        _holds((said.get("first"), said.get("next"), said.get("delete")),
               ((200, "recorded"), after, (200, told.cid)), told.cid)


def a_campaign_held_every_time_is_busy_and_nothing_is_deleted():
    """The campaign's row held by another request at the delete's one try (HOLD_TRIES here: 1): it lets go
    of all it held - the run's row can be taken - and waits; then 503 with Retry-After, everything still
    there."""
    run = Run(sent=True)
    before = left(run.id)
    answers: list = []

    def go():
        r = _client().delete(f"/api/v1/tenants/{run.tid}/manage/campaigns/{run.id}", headers=run.auth)
        answers.append((*_said(r, "deleted"), r.headers.get("retry-after")))
    with pytest.MonkeyPatch.context() as mp, base.SessionLocal() as other:
        mp.setattr(manage_common, "HOLD_TRIES", 1)
        other.execute(select(m.Campaign.id).where(m.Campaign.id == run.id)
                      .with_for_update(read=True, key_share=True)).one()
        deleting = threading.Thread(target=go)
        deleting.start()
        _waits_or_ends(deleting)
        other.execute(select(m.SimRun.campaign_id).where(m.SimRun.campaign_id == run.id)
                      .with_for_update(nowait=True)).one()
        other.rollback()
        deleting.join(WAIT)
    assert answers == [(503, BUSY, "5")], answers
    assert left(run.id) == before, left(run.id)


POSTGRES_CASES = [a_recipient_recorded_between_the_deletes_holds_is_held_too,
                  a_campaign_held_every_time_is_busy_and_nothing_is_deleted]
