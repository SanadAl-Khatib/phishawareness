"""FX30 (the database review's DQ1): "Allow until" given on a "To review"
entry at the moment the 90-day cleanup deletes it - on two real connections
at once. Shared by the SQLite tests (test_allow_until_meets_the_cleanup.py)
and test_postgres.py.

* The giver first: the giver's transaction holds the entry when the
  cleanup's batch comes to it. The cleanup waits, then reads the allowances
  as they are committed by then: the entry stays, with its allowance - its
  Remove in reach (N214). Before FX30 Postgres's DELETE, once it had waited,
  re-checked only the entry's own row, not the allowances it had read before
  the wait: it deleted the entry, and the new allowance - active - lost it
  (event_id NULL): nobody could see or remove it until it ran out.
* The cleanup first: the cleanup's batch holds the entry (deleted, not
  committed yet) when the giver comes to it. The giver waits, then finds it
  gone: 404, nothing kept. Before FX30 the allowance's INSERT met the deleted
  entry: a foreign key error, a 500 - on SQLite too.
* SQLite has one writer: the two take turns, and the cleanup's DELETE reads
  the allowances under the write lock - the first case holds there by itself.
* Postgres alone: the cleanup holds a batch in the order of its ids, whatever
  order the database reads them in - two cleanups at once (several worker
  processes) never each hold a row the other waits for.
"""
from __future__ import annotations

import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

import app.db.base as base
from app.accounts import sign_in_watch, upkeep
from app.api import routes_review
from app.db import models as m
from app.main import app
from app.tests.accounts import login, make_user

LOCK_WAITS = text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                  "AND wait_event_type = 'Lock'")
LOCK_PERSON = "UPDATE USERS SET ID"          # the giver's first write on SQLite (sessions.lock_person)
CLEANUP_DELETE = "DELETE FROM SIGN_IN_EVENTS"
# a scan of the table, in the order its rows were written - no index read
TABLE_SCAN = "-c enable_indexscan=off -c enable_indexonlyscan=off -c enable_bitmapscan=off"


def _organisation() -> str:
    with base.SessionLocal() as db:
        row = m.Tenant(name=f"fx30 organisation {uuid.uuid4().hex[:8]}")
        db.add(row)
        db.commit()
        return row.id


def _blocked_entry(person_id: str, now: datetime, *, reviewed: bool) -> str:
    """A stopped sign-in on the "To review" list, 91 days old: the cleanup's to delete."""
    with base.SessionLocal() as db:
        entry = sign_in_watch._event(db, person_id, m.SessionApp.console, m.SignInEventKind.blocked_country,
                                     session_id=None, family=None, network="198.51.100.0/24",
                                     now=now - timedelta(days=91),
                                     detail={"country": "US", "outside": ["US"]}, listed=True)
        if reviewed:                            # the giver's UPDATE of it then matches nothing
            entry.reviewed_at, entry.reviewed_by = now - timedelta(days=90, hours=12), "someone@example.com"
        db.commit()
        return entry.id


def _ready(reviewed: bool):
    """An organisation administrator (signed in), one of their people and that person's
    blocked entry: (the client, the giver's headers, the organisation, the person, the
    entry, now)."""
    now = datetime.now(timezone.utc)
    tid = _organisation()
    giver, person = make_user(tid, "org_admin"), make_user(tid, "operator")
    client = TestClient(app)
    auth = {"Authorization": f"Bearer {login(client, giver)}"}
    return client, auth, tid, person, _blocked_entry(person["id"], now, reviewed=reviewed), now


def _allow(client, auth, entry_id: str, now: datetime):
    """"Allow until" these countries, to the end of tomorrow (UTC: the organisation has no setting)."""
    return client.post(f"/api/v1/review/{entry_id}/allow", headers=auth,
                       json={"scope": "these", "until": (now + timedelta(days=1)).date().isoformat()})


def _cleanup(ids: list[str], now: datetime) -> int:
    """The 90-day cleanup's batch of these events, as its run deletes it (its own transaction)."""
    old = next(which for name, _, which in upkeep._old(now) if name == "events")
    return upkeep._delete_batch(m.SignInEvent, ids, old)


@contextmanager
def _sent(prefix: str):
    """An Event set once a statement that starts with `prefix` is sent from another thread."""
    here, began = threading.get_ident(), threading.Event()

    def seen(conn, cursor, statement, parameters, context, executemany):
        if threading.get_ident() != here and statement.lstrip().upper().startswith(prefix):
            began.set()
    event.listen(base.engine, "before_cursor_execute", seen)
    try:
        yield began
    finally:
        event.remove(base.engine, "before_cursor_execute", seen)


def _waits(worker: threading.Thread, began: threading.Event) -> bool:
    """Has `worker` come to wait for a lock the other transaction holds? Postgres: one of
    this database's connections waits for a lock. SQLite (no such view): the worker sent
    the statement that needs the write lock (`began`) and has not ended half a second
    later. False when the worker ended without waiting."""
    deadline = time.monotonic() + 30
    if base.engine.dialect.name == "postgresql":
        while worker.is_alive() and time.monotonic() < deadline:
            with base.engine.connect() as c:
                if c.execute(LOCK_WAITS).scalar():
                    return True
            time.sleep(0.05)
        return False
    while worker.is_alive() and not began.wait(0.05) and time.monotonic() < deadline:
        pass
    worker.join(0.5)
    return began.is_set() and worker.is_alive()


def giver_first(*, reviewed: bool) -> None:
    """The giver's transaction holds the entry - its allowance written, not committed yet -
    when the cleanup's batch comes to it: the entry stays, with its allowance."""
    client, auth, _, _, entry_id, now = _ready(reviewed)
    seen: dict = {}

    def cleanup_meanwhile(session, _context):
        if "worker" in seen or not any(isinstance(row, m.SignInAllowance) for row in session.new):
            return
        seen["worker"] = threading.Thread(target=lambda: seen.update(deleted=_cleanup([entry_id], now)))
        seen["worker"].start()
        seen["waited"] = _waits(seen["worker"], began)
    with _sent(CLEANUP_DELETE) as began:
        event.listen(base.SessionLocal, "after_flush", cleanup_meanwhile)
        try:
            answer = _allow(client, auth, entry_id, now)
        finally:
            event.remove(base.SessionLocal, "after_flush", cleanup_meanwhile)
        assert "worker" in seen, answer.text
        seen["worker"].join(30)
    assert answer.status_code == 200, answer.text
    assert seen["waited"] is True, "the cleanup did not come to the entry while the giver held it"
    allowance_id = answer.json()["allowance"]["id"]
    with base.SessionLocal() as db:
        kept = seen.get("deleted"), db.get(m.SignInAllowance, allowance_id).event_id
        entry = db.get(m.SignInEvent, entry_id)
    # the entry stays, with its allowance ...
    assert kept == (0, entry_id) and entry is not None, f"(deleted, the allowance's entry) = {kept}"
    listed = client.get("/api/v1/review", params={"state": "allowed"}, headers=auth).json()["entries"]
    seen_listed = [(row["id"], [a["id"] for a in row["allowances"]]) for row in listed]
    assert seen_listed == [(entry_id, [allowance_id])], seen_listed           # ... and in reach of its Remove


def cleanup_first(*, reviewed: bool) -> None:
    """The cleanup's batch holds the entry - deleted, not committed yet - when the giver
    comes to it: the giver finds it gone - 404, nothing kept."""
    client, auth, tid, person, entry_id, now = _ready(reviewed)
    here, seen = threading.get_ident(), {}

    def give():
        try:
            seen["answer"] = _allow(client, auth, entry_id, now)
        except Exception as exc:                 # before FX30: IntegrityError - the foreign key (a 500)
            seen["answer"] = exc

    def giver_meanwhile(session):                # the cleanup's commit: the entry deleted, not committed
        if threading.get_ident() != here or "worker" in seen:
            return
        seen["worker"] = threading.Thread(target=give)
        seen["worker"].start()
        seen["waited"] = _waits(seen["worker"], began)
    with _sent(LOCK_PERSON) as began:
        event.listen(base.SessionLocal, "before_commit", giver_meanwhile)
        try:
            deleted = _cleanup([entry_id], now)
        finally:
            event.remove(base.SessionLocal, "before_commit", giver_meanwhile)
        assert "worker" in seen
        seen["worker"].join(30)
    answer = seen["answer"]
    assert not isinstance(answer, Exception), repr(answer)
    assert seen["waited"] is True, "the giver did not come to the entry while the cleanup held it"
    said = (deleted, answer.status_code, answer.json().get("detail"))
    assert said == (1, 404, routes_review.NOT_FOUND), said
    a, log = m.SignInAllowance, m.AuditLog
    with base.SessionLocal() as db:              # nothing kept
        given = db.execute(select(a.id).where(a.user_id == person["id"])).all()
        recorded = db.execute(select(log.id).where(log.tenant_id == tid,
                                                   log.action == "sign_in_allowed")).all()
    assert (given, recorded) == ([], []), (given, recorded)


def the_giver_first_on_an_open_entry() -> None:
    giver_first(reviewed=False)


def the_giver_first_on_a_reviewed_entry() -> None:
    giver_first(reviewed=True)


def the_cleanup_first_on_an_open_entry() -> None:
    cleanup_first(reviewed=False)


def the_cleanup_first_on_a_reviewed_entry() -> None:
    cleanup_first(reviewed=True)


def a_batch_is_held_in_the_order_of_its_ids() -> None:
    """Postgres: the cleanup holds a batch in the order of its ids, whatever order the
    database reads the rows in. Here a scan of the table (no index read) finds them in the
    order they were written, the other way round; another transaction holds one of them.
    The cleanup waits for it holding none with a higher id - which a second cleanup would
    otherwise wait for, while holding the one this one waits for."""
    now = datetime.now(timezone.utc)
    user = make_user(_organisation(), "operator")
    run = uuid.uuid4().hex[:12]
    ids = [f"ev-{run}-3", f"ev-{run}-2", f"ev-{run}-1"]          # written in this order
    with base.SessionLocal() as db:
        for i in ids:
            db.add(m.SignInEvent(id=i, user_id=user["id"], app=m.SessionApp.console,
                                 kind=m.SignInEventKind.unfinished, detail={"step": "code"},
                                 created_at=now - timedelta(days=91)))
            db.flush()
        db.commit()
    with base.engine.connect() as c:
        read = c.execute(text("SELECT id FROM sign_in_events WHERE id = ANY(:ids) ORDER BY ctid"),
                         {"ids": ids}).scalars().all()
    # a row read before one with a lower id: the scan takes it first, the ids' order after that one
    inverted = [(r, b) for n, r in enumerate(read) for b in read[n + 1:] if r > b]
    assert inverted, read                        # written the other way round: never read in the ids' order
    early, waited_for = inverted[0]
    scan = create_engine(base.engine.url, connect_args={"options": TABLE_SCAN}, poolclass=NullPool)
    bind, out = base.SessionLocal.kw.get("bind"), {}
    holder = base.engine.connect()
    holder.execute(text("SELECT id FROM sign_in_events WHERE id = :id FOR UPDATE"), {"id": waited_for})
    base.SessionLocal.configure(bind=scan)
    try:
        worker = threading.Thread(target=lambda: out.update(deleted=_cleanup(ids, now)))
        worker.start()
        assert _waits(worker, threading.Event()), "the cleanup did not wait for the held row"   # it waits ...
        with base.engine.connect() as c:                         # ... holding none with a higher id
            try:
                c.execute(text("SELECT id FROM sign_in_events WHERE id = :id FOR UPDATE NOWAIT"),
                          {"id": early})
                free = True
            except OperationalError:
                free = False
            c.rollback()
        assert free, f"the cleanup held {early} before it waited for {waited_for}"
    finally:
        holder.rollback()
        holder.close()
        worker.join(30)
        base.SessionLocal.configure(bind=bind)
        scan.dispose()
    assert out.get("deleted") == 3, out


CASES = (the_giver_first_on_an_open_entry, the_giver_first_on_a_reviewed_entry,
         the_cleanup_first_on_an_open_entry, the_cleanup_first_on_a_reviewed_entry)
POSTGRES_CASES = (*CASES, a_batch_is_held_in_the_order_of_its_ids)
