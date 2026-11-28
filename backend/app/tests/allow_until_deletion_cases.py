"""FX112 (the re-review's RB2-3, N633): "Allow until" given on a "To review" entry
at the moment another administrator deletes the person's account - on two real
connections at once. Shared by the SQLite tests (test_allow_until_meets_the_deletion.py)
and test_postgres.py. The deletion is the real route (manage/users.delete_user: the
person's row, then - ON DELETE CASCADE - their entries and allowances).

* The giver first: the giver holds the person's row (FOR KEY SHARE - the weakest lock
  that keeps a deletion out: nothing else on that row waits for it) and then the entry
  when the deletion comes. The deletion waits for the giver's commit, then deletes the
  account - its entries and the allowance just given go with it. Before FX112 the giver
  held only the entry (FX30): the deletion took the person's row, then waited for the
  entry, and the giver's commit waited for the person's row (its allowance's foreign
  key) - a deadlock on Postgres: one of the two was aborted, a 500.
* The deletion first: the deletion holds the person's row - deleted, not committed yet
  - when the giver comes. The giver waits, then finds the entry gone with the account:
  404, nothing kept. (So it was before FX112 too: FX30's hold waited for the entry.)
* SQLite has one writer: the two take turns, so both orders held there before FX112.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager

from fastapi.testclient import TestClient
from sqlalchemy import event, select, text
from sqlalchemy.exc import OperationalError

import app.db.base as base
from app.api import routes_review
from app.db import models as m
from app.mail import mailer
from app.main import app
from app.tests.accounts import login, make_user
from app.tests.allow_until_cleanup_cases import _allow, _ready, _waits

HOLD = "SELECT SIGN_IN_EVENTS.ID FROM SIGN_IN_EVENTS WHERE SIGN_IN_EVENTS.ID ="   # the giver's hold (FX30)
DELETE_PERSON = "DELETE FROM USERS"                       # the deletion's own statement (then the cascade)
WRITES = ("INSERT", "UPDATE", "DELETE")
# Postgres: a lock on the person's row that FOR KEY SHARE does not block - and FOR SHARE, FOR NO KEY
# UPDATE and FOR UPDATE do
PROBE = text("SELECT id FROM users WHERE id = :id FOR NO KEY UPDATE NOWAIT")


def _said(statement: str) -> str:
    return " ".join(statement.split()).upper()


def _remover(tid: str):
    """Another administrator of the organisation, signed in on a client of their own:
    (the client, their headers)."""
    client = TestClient(app)
    return client, {"Authorization": f"Bearer {login(client, make_user(tid, 'org_admin'))}"}


def _delete(remover, tid: str, person_id: str):
    client, auth = remover
    return client.delete(f"/api/v1/tenants/{tid}/manage/users/{person_id}", headers=auth)


def _answer(call):
    """The response - or the exception a 500 raised (the test client re-raises it)."""
    try:
        return call()
    except Exception as exc:                     # noqa: BLE001 - before FX112: the deadlock's abort
        return exc


def _status(answer):
    return answer if isinstance(answer, Exception) else answer.status_code


@contextmanager
def _a_write_not_from(thread_id: int):
    """An Event set once a thread other than `thread_id` sends a write (SQLite: the
    statement that needs the write lock the other transaction holds)."""
    began = threading.Event()

    def seen(conn, cursor, statement, parameters, context, executemany):
        if threading.get_ident() != thread_id and _said(statement).startswith(WRITES):
            began.set()
    event.listen(base.engine, "before_cursor_execute", seen)
    try:
        yield began
    finally:
        event.remove(base.engine, "before_cursor_execute", seen)


def _probe(person_id: str) -> str:
    """Postgres: does another transaction get a FOR NO KEY UPDATE lock on the person's
    row at once?"""
    with base.engine.connect() as c:
        try:
            c.execute(PROBE, {"id": person_id})
            return "went in"
        except OperationalError:
            return "waited"
        finally:
            c.rollback()


def _gone_with_the_account(person_id: str) -> tuple:
    e, a = m.SignInEvent, m.SignInAllowance
    with base.SessionLocal() as db:
        return (db.get(m.User, person_id), db.execute(select(e.id).where(e.user_id == person_id)).all(),
                db.execute(select(a.id).where(a.user_id == person_id)).all())


def giver_first(*, reviewed: bool) -> None:
    """The giver holds the entry - and, since FX112, the person's row before it - when the
    deletion comes: the deletion waits for the giver, then deletes the account (the new
    allowance with it). Never a deadlock, never a 500."""
    client, auth, tid, person, entry_id, now = _ready(reviewed)
    remover, seen = _remover(tid), {}

    def deletion_meanwhile(conn, cursor, statement, parameters, context, executemany):
        if "worker" in seen or not _said(statement).startswith(HOLD):
            return                               # ... the giver has just held the entry
        if base.engine.dialect.name == "postgresql":
            seen["probe"] = _probe(person["id"])
        with _a_write_not_from(threading.get_ident()) as began:
            seen["worker"] = threading.Thread(target=lambda: seen.update(
                deletion=_answer(lambda: _delete(remover, tid, person["id"]))))
            seen["worker"].start()
            seen["waited"] = _waits(seen["worker"], began)
    event.listen(base.engine, "after_cursor_execute", deletion_meanwhile)
    try:
        answer = _answer(lambda: _allow(client, auth, entry_id, now))
    finally:
        event.remove(base.engine, "after_cursor_execute", deletion_meanwhile)
    assert "worker" in seen, repr(answer)
    seen["worker"].join(30)
    mailer.wait_until_sent()                     # the allowance's email - into this test's outbox
    said = (_status(answer), _status(seen["deletion"]))
    assert said == (200, 200), f"(the giver, the deletion) = {said}"
    assert seen["waited"] is True, "the deletion did not come while the giver held the entry"
    if base.engine.dialect.name == "postgresql":
        assert seen["probe"] == "went in", "the giver holds the person's row more strongly than FOR KEY SHARE"
    left = _gone_with_the_account(person["id"])
    assert left == (None, [], []), f"(the account, its entries, its allowances) = {left}"


def deletion_first(*, reviewed: bool) -> None:
    """The deletion holds the person's row - deleted with their entries, not committed
    yet - when the giver comes: the giver waits, then finds the entry gone - 404,
    nothing kept."""
    client, auth, tid, person, entry_id, now = _ready(reviewed)
    remover, seen = _remover(tid), {}

    def giver_meanwhile(conn, cursor, statement, parameters, context, executemany):
        if "worker" in seen or not _said(statement).startswith(DELETE_PERSON):
            return                               # ... the deletion has sent its DELETE
        with _a_write_not_from(threading.get_ident()) as began:
            seen["worker"] = threading.Thread(target=lambda: seen.update(
                answer=_answer(lambda: _allow(client, auth, entry_id, now))))
            seen["worker"].start()
            seen["waited"] = _waits(seen["worker"], began)
    event.listen(base.engine, "after_cursor_execute", giver_meanwhile)
    try:
        deletion = _answer(lambda: _delete(remover, tid, person["id"]))
    finally:
        event.remove(base.engine, "after_cursor_execute", giver_meanwhile)
    assert "worker" in seen, repr(deletion)
    seen["worker"].join(30)
    mailer.wait_until_sent()
    answer = seen["answer"]
    said = (_status(deletion), _status(answer),
            None if isinstance(answer, Exception) else answer.json().get("detail"))
    assert said == (200, 404, routes_review.NOT_FOUND), f"(the deletion, the giver, its words) = {said}"
    assert seen["waited"] is True, "the giver did not come while the deletion held the account"
    a, log = m.SignInAllowance, m.AuditLog
    with base.SessionLocal() as db:              # nothing kept
        given = db.execute(select(a.id).where(a.user_id == person["id"])).all()
        recorded = db.execute(select(log.id).where(log.tenant_id == tid,
                                                   log.action == "sign_in_allowed")).all()
    assert (given, recorded) == ([], []), (given, recorded)
    assert _gone_with_the_account(person["id"]) == (None, [], [])


def the_giver_first_on_an_open_entry() -> None:
    giver_first(reviewed=False)


def the_giver_first_on_a_reviewed_entry() -> None:
    giver_first(reviewed=True)


def the_deletion_first_on_an_open_entry() -> None:
    deletion_first(reviewed=False)


def the_deletion_first_on_a_reviewed_entry() -> None:
    deletion_first(reviewed=True)


CASES = (the_giver_first_on_an_open_entry, the_giver_first_on_a_reviewed_entry,
         the_deletion_first_on_an_open_entry, the_deletion_first_on_a_reviewed_entry)
