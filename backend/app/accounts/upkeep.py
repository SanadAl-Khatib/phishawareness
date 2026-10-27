"""The upkeep job (Phase 7a, design calls N15 and N46-N48): one daemon thread
that wakes every EVERY - or at once when woken - and runs Job.run_once(now).
Tests call run_once with their own clock; the UPKEEP setting keeps the thread
from starting (the tests turn it off).

* The 90-day cleanup (cleanup), once every CLEANUP_EVERY - the first
  FIRST_CLEANUP after the start: sign-in events and devices older than KEEP,
  sessions that ended more than KEEP ago with their networks, account links
  used, revoked or expired more than KEEP ago. Nothing else - never the audit
  log, the two-step tables or any other record. In batches of BATCH rows,
  each its own short transaction; a busy database ("database is locked") is
  logged and the next run tries again: the cleanup counts as done only when
  every batch went through.
* Several processes (workers on Postgres) each clean up - deleting what is
  gone already is harmless.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, delete, or_, select
from sqlalchemy.exc import OperationalError

from app.config import settings
from app.db import base
from app.db import models as m
from app.logging_config import get_logger

log = get_logger(__name__)

KEEP = timedelta(days=90)
BATCH = 500
EVERY = timedelta(minutes=5)
CLEANUP_EVERY = timedelta(days=1)
FIRST_CLEANUP = timedelta(minutes=1)


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --- the 90-day cleanup --------------------------------------------------------------
def _old(cutoff: datetime):
    """What the cleanup deletes: (name, model, which rows)."""
    e, d, s, link = m.SignInEvent, m.Device, m.AuthSession, m.AccountLink
    return (
        ("events", e, e.created_at < cutoff),
        ("devices", d, d.last_seen_at < cutoff),
        # revoked then - or never revoked and run out by then (expires_at is never before its end)
        ("sessions", s, or_(s.revoked_at < cutoff, and_(s.revoked_at.is_(None), s.expires_at < cutoff))),
        ("links", link, or_(link.expires_at < cutoff, link.used_at < cutoff, link.revoked_at < cutoff)),
    )


def _delete_batch(model, ids: list[str]) -> None:
    """One batch, in its own transaction - a session's networks with it."""
    with base.SessionLocal() as db:
        if model is m.AuthSession:
            db.execute(delete(m.SessionNetwork).where(m.SessionNetwork.session_id.in_(ids)))
        db.execute(delete(model).where(model.id.in_(ids)))
        db.commit()


def cleanup(now: datetime) -> dict[str, int]:
    """Delete what is older than KEEP at `now`; how many rows of each kind.
    OperationalError when the database is busy - the caller tries again."""
    done = {}
    for name, model, old in _old(now - KEEP):
        done[name] = 0
        while True:
            with base.SessionLocal() as db:
                ids = list(db.execute(select(model.id).where(old).limit(BATCH)).scalars())
            if ids:
                _delete_batch(model, ids)
                done[name] += len(ids)
            if len(ids) < BATCH:
                break
    return done


# --- one process's job -----------------------------------------------------------------
@dataclass
class Job:
    """What one process's upkeep remembers between runs."""
    started: datetime = field(default_factory=_now)
    cleaned: datetime | None = None

    def run_once(self, now: datetime | None = None) -> None:
        now = now or _now()
        due = self.started + FIRST_CLEANUP if self.cleaned is None else self.cleaned + CLEANUP_EVERY
        if now < due:
            return
        try:
            done = cleanup(now)
        except OperationalError as exc:
            log.warning("upkeep: the 90-day cleanup did not finish - the database was busy (%s); "
                        "the next run tries again", exc)
            return
        self.cleaned = now
        if any(done.values()):
            log.info("upkeep: the 90-day cleanup deleted %s", done)


# --- the thread ----------------------------------------------------------------------------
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
    """Start the thread (once) - unless the UPKEEP setting is off."""
    global _thread
    if not settings.UPKEEP:
        return
    with _lock:
        if _thread is not None and _thread.is_alive():
            return
        _stop.clear()
        _wake.clear()
        _ran.clear()
        _thread = threading.Thread(target=_loop, args=(Job(),), name="upkeep", daemon=True)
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
