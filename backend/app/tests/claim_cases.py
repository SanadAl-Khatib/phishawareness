"""The upkeep's claims on two REAL connections at once (review DB6 / PY4, FX12),
shared by the SQLite tests (test_upkeep_claims.py) and test_postgres.py.

* Two at once: one connection claims and has not committed yet; the other
  claims the same rows meanwhile - on Postgres it waits for the first one's row
  locks, on SQLite for the write lock - and, once the first commits, finds
  nothing left: its UPDATE re-checks the claim's condition against what was
  committed.
* In one order: every claim takes its rows in the order of their ids, so two
  processes lock them in the same order - never each holding a row the other
  waits for (a deadlock: the run fails and waits for the next one).
"""
from __future__ import annotations

import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import event

import app.db.base as base
from app.accounts import upkeep
from app.db import models as m
from app.tests.accounts import make_user

T = datetime(2026, 11, 10, 9, 0, tzinfo=timezone.utc)
K = m.SignInEventKind


def events(ids: list[str], **values) -> list[str]:
    """Sign-in events of one person with these ids, written in this order, all
    made at the same moment; `values` sets their other columns."""
    user = make_user(None, "super_admin")
    with base.SessionLocal() as db:
        for i in ids:
            db.add(m.SignInEvent(id=i, user_id=user["id"], app=m.SessionApp.console, kind=K.unfinished,
                                 detail={"step": "code"}, session_id=f"session-{i}",
                                 created_at=T - timedelta(minutes=30), **values))
            db.flush()
        db.commit()
    return ids


def due(ids: list[str]) -> list[str]:
    """Delayed sign-in emails that came due."""
    return events(ids, notify_after=T - timedelta(minutes=10))


def listed(ids: list[str]) -> list[str]:
    """Entries new on the "To review" list - each listed a minute after the one before."""
    events(ids)
    with base.SessionLocal() as db:
        for n, i in enumerate(ids):
            db.get(m.SignInEvent, i).listed_at = T - timedelta(minutes=20 - n)
        db.commit()
    return ids


def two_at_once(claim) -> tuple[list[str], list[str], bool]:
    """`claim(db)` on one connection, not committed yet; meanwhile the same
    claim on a second connection, in a thread; then the first commits.
    (what the first took, what the second took, did the second wait)."""
    out: dict = {}

    def second():
        with base.SessionLocal() as db:
            out["second"] = claim(db)
            db.commit()
    with base.SessionLocal() as db:
        first = claim(db)
        other = threading.Thread(target=second)
        other.start()
        time.sleep(1.0)                          # it reaches the rows (or the write lock) and waits
        waited = other.is_alive()
        db.commit()
    other.join(30)
    assert not other.is_alive(), "the second claim never finished"
    return first, out["second"], waited


def claimed_in_order(run, ids: list[str]) -> list[str]:
    """Which of `ids` `run()` claimed, in the order its UPDATEs took them."""
    taken: list[str] = []

    def seen(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("UPDATE SIGN_IN_EVENTS"):
            values = parameters.values() if isinstance(parameters, dict) else parameters
            taken.extend(v for v in values if v in ids)
    event.listen(base.engine, "before_cursor_execute", seen)
    try:
        run()
    finally:
        event.remove(base.engine, "before_cursor_execute", seen)
    return taken


def summary_claim(db):
    return upkeep._claim_for_summary(db, T)


def email_claim(ids):
    return lambda db: upkeep._claim(db, ids)


def delayed_emails_at_once() -> None:
    ids = due(fresh_ids())
    first, second, waited = two_at_once(email_claim(ids))
    assert sorted(first) == sorted(ids) and second == [] and waited


def summary_entries_at_once() -> None:
    ids = listed(fresh_ids())
    first, second, waited = two_at_once(summary_claim)
    assert set(ids) <= set(first) and second == [] and waited


def delayed_emails_in_order() -> None:
    ids = due(fresh_ids())
    assert claimed_in_order(lambda: upkeep.deliver(T), ids) == sorted(ids)


def summary_entries_in_order() -> None:
    ids = listed(fresh_ids())
    assert claimed_in_order(lambda: upkeep.summarise(T), ids) == sorted(ids)


CASES = (delayed_emails_at_once, summary_entries_at_once, delayed_emails_in_order, summary_entries_in_order)


def fresh_ids() -> list[str]:
    """Three new ids, to be written in this order - their ids' order is the
    other way round (a database kept between runs - Postgres - has older ones)."""
    run = uuid.uuid4().hex[:12]
    return [f"ev-{run}-3", f"ev-{run}-2", f"ev-{run}-1"]
