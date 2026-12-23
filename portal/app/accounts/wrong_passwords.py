"""Wrong passwords on employees' accounts (Phase 7a; design calls N8, N55-N60 and the
user's Gate 1 answer Q5 - the backend's app/accounts/wrong_passwords.py, for the
portal): noted off the request path, written by the upkeep job, never mailed.

* The employee sign-in that refuses a wrong password for an account that can sign
  in - confirmed, not departed; also one whose password "This wasn't me" set aside
  (security.RESET_BY_OWNER: someone may still try the old one) - NOTES it (note):
  in memory only - the 401 makes no database write and takes no longer: the same
  answer, in the same time, as for an unknown address (which notes nothing).
* What is noted waits as ONE entry per employee and minute: a count and the
  minute's first browser and network. At most MAX_KEYS entries wait - a new one
  beyond that is dropped and logged (at most once a DROPPED_LOG_EVERY), so a
  flood fills neither the memory nor the log.
* The upkeep job writes them (write), first in every run: ONE
  portal_sign_in_events row (sign_in_watch.WRONG_PASSWORD_KIND) per employee and
  minute - a later run adds to its minute's row (two processes may each write
  one - a later count goes to one of them, review PY2). A write that fails - a busy
  database or anything else - keeps them waiting for the next run. The
  employee's Security page lists them; nobody is mailed.
* Heavy guessing (Q5): HEAVY wrong passwords on one account within HEAVY_WINDOW
  put ONE entry on the administrators' Activity review list (N20) - at most one
  per account in HEAVY_EVERY. Not high risk: PhishAwareness's alert endpoint
  takes Q2's five kinds only.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select, update

from app import models as m
from app import sessions
from app.accounts import sign_in_watch
from app.db import SessionLocal
from app.timeutil import AHEAD

log = logging.getLogger(__name__)

MAX_KEYS = 10_000                        # employee / minute entries waiting, at most
DROPPED_LOG_EVERY = timedelta(minutes=1)
HEAVY = 20                               # wrong passwords on one account ...
HEAVY_WINDOW = timedelta(hours=1)        # ... within this long: heavy guessing (Q5)
HEAVY_EVERY = timedelta(days=1)          # at most one review-list entry per account


@dataclass
class _Minute:
    count: int
    family: str | None
    network: str | None


_lock = threading.Lock()
_waiting: dict[tuple[str, datetime], _Minute] = {}
_dropped = 0
_dropped_logged: datetime | None = None


def _now() -> datetime:
    return sessions._now()


def note(user_id: str, *, family: str | None, network: str | None) -> None:
    """A wrong password for the employee `user_id`, from that browser and
    network. Memory only: it never waits and never writes."""
    global _dropped, _dropped_logged
    now = _now()
    key = (user_id, now.replace(second=0, microsecond=0))
    with _lock:
        minute = _waiting.get(key)
        if minute is not None:
            minute.count += 1
            return
        if len(_waiting) < MAX_KEYS:
            _waiting[key] = _Minute(1, family, network)
            return
        _dropped += 1
        if _dropped_logged is not None and now - _dropped_logged < DROPPED_LOG_EVERY:
            return
        dropped, _dropped, _dropped_logged = _dropped, 0, now
    log.warning("wrong passwords: %d not recorded - %d entries already wait for the upkeep job",
                dropped, MAX_KEYS)


def clear() -> None:
    """Forget what waits (the tests: one test's notes are not another's)."""
    global _dropped, _dropped_logged
    with _lock:
        _waiting.clear()
        _dropped, _dropped_logged = 0, None


def _take() -> dict[tuple[str, datetime], _Minute]:
    global _waiting
    with _lock:
        taken, _waiting = _waiting, {}
    return taken


def _put_back(taken: dict[tuple[str, datetime], _Minute]) -> None:
    """What a failed write kept from being written waits again - before what
    was noted meanwhile, within MAX_KEYS."""
    lost = 0
    with _lock:
        for key, minute in taken.items():
            there = _waiting.get(key)
            if there is not None:                # noted meanwhile: the taken one came first
                _waiting[key] = _Minute(minute.count + there.count, minute.family, minute.network)
            elif len(_waiting) < MAX_KEYS:
                _waiting[key] = minute
            else:
                lost += minute.count
    if lost:
        log.warning("wrong passwords: %d not recorded - %d entries already wait for the upkeep job",
                    lost, MAX_KEYS)


def write(now: datetime) -> int:
    """Write what waits; how many wrong passwords. Should it fail - a busy
    database (OperationalError) or anything else - it all waits again for the
    next run, and the error is raised. (No account is removed meanwhile: the
    portal never deletes an employee's account - review DB4 is the backend's.)"""
    taken = _take()
    if not taken:
        return 0
    try:
        with SessionLocal() as db:
            written = _write(db, taken, now)
            db.commit()
    except Exception:                        # deliberate: whatever stopped it, nothing noted is lost (PY3)
        _put_back(taken)
        raise
    return written


def _write(db, taken: dict[tuple[str, datetime], _Minute], now: datetime) -> int:
    e, kind = m.PortalSignInEvent, sign_in_watch.WRONG_PASSWORD_KIND
    exists: dict[str, bool] = {}
    latest: dict[str, tuple[datetime, _Minute]] = {}
    written = 0
    for (user_id, at), minute in taken.items():
        if user_id not in exists:
            exists[user_id] = db.get(m.PortalUser, user_id) is not None
        if not exists[user_id]:                  # the account was removed meanwhile
            continue
        row = db.execute(select(e.id).where(e.user_id == user_id, e.kind == kind, e.created_at == at)
                         .limit(1)).scalar()
        if row is None:
            db.add(e(user_id=user_id, kind=kind, ua_family=minute.family, ip_prefix=minute.network,
                     count=minute.count, created_at=at))
        else:                                    # ONE row: two processes may each have written one (PY2)
            db.execute(update(e).where(e.id == row).values(count=e.count + minute.count)
                       .execution_options(synchronize_session=False))
        written += minute.count
        if user_id not in latest or at > latest[user_id][0]:
            latest[user_id] = (at, minute)
    db.flush()
    for user_id, (at, minute) in latest.items():
        _heavy_guessing(db, user_id, at, minute, now)
    return written


def _heavy_guessing(db, user_id: str, at: datetime, minute: _Minute, now: datetime) -> None:
    """HEAVY wrong passwords on the account in the HEAVY_WINDOW up to its latest
    minute `at`: on the administrators' review list, unless it went there
    within HEAVY_EVERY."""
    e = m.PortalSignInEvent
    total = db.execute(select(func.sum(e.count)).where(
        e.user_id == user_id, e.kind == sign_in_watch.WRONG_PASSWORD_KIND,
        e.created_at > at - HEAVY_WINDOW, e.created_at <= at)).scalar() or 0
    if total < HEAVY:
        return
    if db.execute(select(e.id).where(e.user_id == user_id, e.kind == sign_in_watch.HEAVY_GUESSING_KIND,
                                     e.created_at > now - HEAVY_EVERY,
                                     e.created_at <= now + AHEAD).limit(1)).first() is not None:      # N3784
        return
    db.add(e(user_id=user_id, kind=sign_in_watch.HEAVY_GUESSING_KIND, ua_family=minute.family,
             ip_prefix=minute.network, count=total, created_at=now, listed_at=now))
