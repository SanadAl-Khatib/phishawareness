"""The portal's upkeep job (Phase 7a, N15) - the backend's app/accounts/upkeep.py,
for the portal: one daemon thread ("portal-upkeep") that wakes every EVERY - or
at once when woken - and runs Job.run_once(now). Tests call run_once with their
own clock; the PORTAL_UPKEEP setting keeps the thread from starting (the tests
turn it off). A failed run is logged and the next one comes.

* Every run tells an organisation's administrators, through PhishAwareness, of
  an employee's high-risk sign-in events (tell_administrators - the outbox of
  N12). The portal does not know who an organisation's administrators are -
  PhishAwareness does, and words the email (its POST .../portal/security-alerts).
  A high-risk event (app/accounts/sign_in_watch.py) therefore waits on its row:
  `admins_after` (due since) until `admins_told_at` (PhishAwareness took it).
  While that fails - PhishAwareness away, no service token, a busy database -
  the log says so at most once a FAILURE_LOG_EVERY per kind of failure (a run
  every five minutes would say it 288 times a day), with how many it left out;
  once it works again, the next failure is news at once.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError

from app import models as m
from app import pa_client as pa
from app import sessions
from app.config import settings
from app.db import SessionLocal

log = logging.getLogger(__name__)

EVERY = timedelta(minutes=5)           # the job's runs
BATCH = 50                             # events given to PhishAwareness per run
CLAIM_FOR = timedelta(minutes=5)       # a claimed event is due again after this (a failure, a run that died)
NOT_ON_ROSTER = 422                    # PhishAwareness: no active employee with that address - final
FAILURE_LOG_EVERY = timedelta(days=1)  # the same failure, logged at most this often


def _now() -> datetime:
    return sessions._now()


# --- a failure that comes back at every run: logged about once a day ------------------------
_log_lock = threading.Lock()
_failures: dict[str, list] = {}        # what failed -> [when it was last logged, how many since]


def _failed(what: str, now: datetime, message: str, *args) -> None:
    """Log a failure that would otherwise be logged at every run: the same
    one (`what`) at most once a FAILURE_LOG_EVERY, with how many such failures
    were left out since its last line."""
    with _log_lock:
        seen = _failures.get(what)
        if seen is not None and now - seen[0] < FAILURE_LOG_EVERY:
            seen[1] += 1
            return
        left_out = seen[1] if seen is not None else 0
        _failures[what] = [now, 0]
    if left_out:
        message, args = message + " - %d more such failures since the last such line", (*args, left_out)
    log.warning(message, *args)


def _worked(what: str) -> None:
    """`what` works again: its next failure is news at once."""
    with _log_lock:
        _failures.pop(what, None)


def clear() -> None:
    """Forget the failures logged (the tests: one test's are not another's)."""
    with _log_lock:
        _failures.clear()


# --- the administrators' alerts (N12) ---------------------------------------------------------
def tell_administrators(now: datetime | None = None) -> int:
    """Give PhishAwareness the high-risk events that wait for the
    administrators (N12): the oldest first, at most BATCH a run. Each is
    CLAIMED first - its admins_after moves CLAIM_FOR ahead, by an UPDATE only
    one process can win - and the claims are committed BEFORE PhishAwareness
    is asked: no database connection is held during the call. "sent" or
    "throttled": done (admins_told_at); 422 - the employee is not on the
    roster: done too, it never will be; anything else (no answer, an error,
    a PhishAwareness older than the endpoint): due again once its claim runs
    out, and this run stops - one failure says enough. Without a service
    token nothing is claimed. Returns how many are done; never raises (the
    next run tries again)."""
    now = now or _now()
    try:
        conn, claimed, stuck = _claim(now)
    except SQLAlchemyError as exc:
        _failed("busy", now, "administrators' alerts: the database is busy (%s) - the next run tries again",
                type(exc).__name__)
        return 0
    _worked("busy")
    if conn.token and conn.tenant_id:
        _worked("no_token")
    elif stuck:
        _failed("no_token", now, "administrators' alerts: %d wait, but the PhishAwareness connection has "
                                 "no service token or organisation", stuck)
    done = 0
    for event_id, kind, email, family, network, at in claimed:
        try:
            pa.security_alert(conn, kind=kind, email=email, browser=family, network=network, at=at)
        except pa.PAError as exc:
            if exc.status != NOT_ON_ROSTER:
                _failed("unreachable", now, "administrators' alerts: PhishAwareness could not be told (%s) - "
                                            "they are tried again in a few minutes", pa.describe(exc))
                break
            log.warning("administrators' alert %s (%s) given up: PhishAwareness has no active "
                        "employee with that address on the roster", event_id, kind)
        _worked("unreachable")
        done += _told(event_id, now)
    return done


def _claim(now: datetime) -> tuple[pa.PAConn, list, int]:
    """(this portal's PhishAwareness connection, the events this run claimed:
    id, kind, the employee's address, browser, network, when - committed;
    how many wait in vain: due, but no service token or organisation)."""
    e, u = m.PortalSignInEvent, m.PortalUser
    with SessionLocal() as db:
        due = db.execute(select(e.id, e.admins_after).where(
            e.admins_told_at.is_(None), e.admins_after.is_not(None), e.admins_after <= now)
            .order_by(e.admins_after).limit(BATCH)).all()
        conn = pa.resolve_conn(db)
        if not due:
            return conn, [], 0
        if not (conn.token and conn.tenant_id):
            return conn, [], len(due)
        claimed = [event_id for event_id, after in due if db.execute(
            update(e).where(e.id == event_id, e.admins_told_at.is_(None), e.admins_after == after)
            .values(admins_after=now + CLAIM_FOR)).rowcount == 1]
        rows = db.execute(select(e.id, e.kind, u.email, e.ua_family, e.ip_prefix, e.created_at)
                          .join(u, u.id == e.user_id).where(e.id.in_(claimed))
                          .order_by(e.created_at)).all()
        db.commit()
    return conn, rows, 0


def _told(event_id: str, now: datetime) -> int:
    """Done with it - in its own short transaction, after the call. A busy
    database: logged; the claim runs out and it is sent again (PhishAwareness
    throttles a second one within the hour). 1 when this run marked it."""
    e = m.PortalSignInEvent
    try:
        with SessionLocal() as db:
            changed = db.execute(update(e).where(e.id == event_id, e.admins_told_at.is_(None))
                                 .values(admins_told_at=now)).rowcount
            db.commit()
    except SQLAlchemyError as exc:
        log.warning("administrators' alert %s: told, but not marked (%s) - it may be sent again",
                    event_id, type(exc).__name__)
        return 0
    return changed


# --- one process's job -----------------------------------------------------------------------
@dataclass
class Job:
    """What one process's upkeep remembers between runs."""
    started: datetime = field(default_factory=_now)

    def run_once(self, now: datetime | None = None) -> None:
        now = now or _now()
        tell_administrators(now)


# --- the thread --------------------------------------------------------------------------------
_lock = threading.Lock()
_thread: threading.Thread | None = None
_stop, _wake, _ran = threading.Event(), threading.Event(), threading.Event()


def _loop(job: Job) -> None:
    while not _stop.is_set():
        try:
            job.run_once()
        except Exception:        # deliberate: one failed run must not end the job - the log says why
            log.exception("upkeep: a run failed")
        _ran.set()
        _wake.wait(EVERY.total_seconds())
        _wake.clear()


def start() -> None:
    """Start the thread (once) - unless the PORTAL_UPKEEP setting is off."""
    global _thread
    if not settings.UPKEEP:
        return
    with _lock:
        if _thread is not None and _thread.is_alive():
            return
        _stop.clear()
        _wake.clear()
        _ran.clear()
        _thread = threading.Thread(target=_loop, args=(Job(),), name="portal-upkeep", daemon=True)
        _thread.start()


def wake() -> None:
    """Run now rather than at the next EVERY."""
    _wake.set()


def running() -> bool:
    return _thread is not None and _thread.is_alive()


def wait_for_a_run(timeout: float) -> bool:
    """Did a run finish (since the start) within `timeout` seconds? For tests."""
    return _ran.wait(timeout)


def stop(timeout: float = 5) -> None:
    """Stop the thread, waiting up to `timeout` seconds for a run to finish."""
    global _thread
    with _lock:
        thread, _thread = _thread, None
    if thread is not None:
        _stop.set()
        _wake.set()
        thread.join(timeout)
