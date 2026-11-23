""""Allow until" and the 90-day cleanup at the same moment, on the portal's own SQLite
FILE (FX30, the database review's DQ1 - the backend's allow_until_cleanup_cases.py).
The portal's database has one writer:
* the giver first - its transaction holds the write lock when the cleanup's DELETE
  comes: the DELETE waits, then reads the allowances as committed - the entry stays,
  with its allowance (so it was before FX30 too);
* the cleanup first - its DELETE holds the write lock (not committed yet) when the giver
  comes: the giver's first write holds the entry, which is gone once the cleanup
  commits: 404, nothing kept. Before FX30 the giver checked the entry in its session's
  memory, not in the database: its INSERT met the deleted entry - a foreign key error,
  a 500.
The real route and the real cleanup batch run; the wait is seen, not slept: the other
side sent its write and has not ended half a second later. Only the clocks and the mail
transport are replaced; PhishAwareness is conftest's fake.
"""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from datetime import timedelta

import pytest
from sqlalchemy import event

import app.db as dbm
from app import models as m
from app import routes_admin, upkeep
from app.accounts import sign_in_watch
from app.tests import test_admin_allow_until as allow
from app.tests import test_employee_sign_in_countries as c

pytestmark = pytest.mark.usefixtures("file_db")
mail_env, table, clock, people = c.mail_env, c.table, c.clock, c.people          # their fixtures

# the giver's first write: the entry held (before FX30: the entry marked reviewed)
ENTRY_WRITE = "UPDATE PORTAL_SIGN_IN_EVENTS"
CLEANUP_DELETE = "DELETE FROM PORTAL_SIGN_IN_EVENTS"


def _old_entry(*, reviewed: bool) -> str:
    """ann's stopped sign-in on the Activity review, 91 days old: the cleanup's to delete."""
    at = c.NOW - timedelta(days=91)
    with dbm.SessionLocal() as db:
        row = m.PortalSignInEvent(user_id=c._id(c.ANN), kind=sign_in_watch.BLOCKED_KIND, created_at=at,
                                  listed_at=at, ua_family="Firefox on Windows", ip_prefix=c.US_NET,
                                  detail={"country": "US", "outside": ["US"]},
                                  reviewed_at=at + timedelta(hours=1) if reviewed else None,
                                  reviewed_by="earlier@acme.test" if reviewed else None)
        db.add(row)
        db.commit()
        return row.id


def _cleanup(entry_id: str) -> int:
    """The 90-day cleanup's batch of that entry, as its run deletes it (its own transaction)."""
    old = next(which for name, _, which in upkeep._old(c.NOW) if name == "events")
    return upkeep._delete_batch(m.PortalSignInEvent, [entry_id], old)


@contextmanager
def _sent(prefix: str):
    """An Event set once a statement that starts with `prefix` is sent from another thread."""
    here, began = threading.get_ident(), threading.Event()

    def seen(conn, cursor, statement, parameters, context, executemany):
        if threading.get_ident() != here and statement.lstrip().upper().startswith(prefix):
            began.set()
    event.listen(dbm.engine, "before_cursor_execute", seen)
    try:
        yield began
    finally:
        event.remove(dbm.engine, "before_cursor_execute", seen)


def _waits(worker: threading.Thread, began: threading.Event) -> bool:
    """Has `worker` sent the write that waits for the other one's write lock (`began`),
    and not ended half a second later? False when it ended without it."""
    deadline = time.monotonic() + 30
    while worker.is_alive() and not began.wait(0.05) and time.monotonic() < deadline:
        pass
    worker.join(0.5)
    return began.is_set() and worker.is_alive()


@pytest.mark.parametrize("reviewed", [False, True], ids=["open", "reviewed"])
def test_an_allowance_given_as_the_cleanup_comes_keeps_its_entry(fake_pa, people, mail_env, reviewed):
    c._set("block")
    entry = _old_entry(reviewed=reviewed)
    boss = allow._admin(fake_pa)
    seen: dict = {}

    def cleanup_meanwhile(session, _context):     # the giver's flush: the allowance written, not committed
        if "worker" in seen or not any(isinstance(row, m.PortalSignInAllowance) for row in session.new):
            return
        seen["worker"] = threading.Thread(target=lambda: seen.update(deleted=_cleanup(entry)))
        seen["worker"].start()
        seen["waited"] = _waits(seen["worker"], began)
    with _sent(CLEANUP_DELETE) as began:
        event.listen(dbm.SessionLocal, "after_flush", cleanup_meanwhile)
        try:
            r = allow._allow(boss, entry)
        finally:
            event.remove(dbm.SessionLocal, "after_flush", cleanup_meanwhile)
        assert "worker" in seen, r.text
        seen["worker"].join(30)
    assert r.status_code == 200, r.text
    assert seen["waited"] is True                 # the cleanup came to the entry while the giver held it
    assert seen.get("deleted") == 0               # the entry stays ...
    assert [given[4] for given in allow._allowances()] == [entry]          # ... with its allowance
    [listed] = boss.get(allow.REVIEW, params={"state": "allowed"}).json()["entries"]
    assert (listed["id"], [a["id"] for a in listed["allowances"]]) == (entry, [r.json()["allowance"]["id"]])


@pytest.mark.parametrize("reviewed", [False, True], ids=["open", "reviewed"])
def test_an_entry_the_cleanup_deletes_meanwhile_is_not_found(fake_pa, people, mail_env, reviewed):
    c._set("block")
    entry = _old_entry(reviewed=reviewed)
    boss = allow._admin(fake_pa)
    here, seen = threading.get_ident(), {}

    def give():
        try:
            seen["answer"] = allow._allow(boss, entry)
        except Exception as exc:                  # before FX30: IntegrityError - the foreign key (a 500)
            seen["answer"] = exc

    def giver_meanwhile(session):                 # the cleanup's commit: the entry deleted, not committed
        if threading.get_ident() != here or "worker" in seen:
            return
        seen["worker"] = threading.Thread(target=give)
        seen["worker"].start()
        seen["waited"] = _waits(seen["worker"], began)
    with _sent(ENTRY_WRITE) as began:
        event.listen(dbm.SessionLocal, "before_commit", giver_meanwhile)
        try:
            deleted = _cleanup(entry)
        finally:
            event.remove(dbm.SessionLocal, "before_commit", giver_meanwhile)
        assert "worker" in seen
        seen["worker"].join(30)
    answer = seen["answer"]
    assert not isinstance(answer, Exception), repr(answer)
    assert seen["waited"] is True                 # the giver came to the entry while the cleanup held it
    assert (deleted, answer.status_code, answer.json()["detail"]) == (1, 404, routes_admin.NOT_TO_REVIEW)
    assert allow._allowances() == [] and allow._records("sign_in_allowed") == []        # nothing kept
    assert allow._notices(routes_admin.ALLOWED) == []
