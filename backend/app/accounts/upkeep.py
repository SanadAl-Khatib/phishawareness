"""The upkeep job (Phase 7a, design calls N15 and N46-N54): one daemon thread
that wakes every EVERY - or at once when woken - and runs Job.run_once(now).
Tests call run_once with their own clock; the UPKEEP setting keeps the thread
from starting (the tests turn it off).

* The 90-day cleanup (cleanup), once every CLEANUP_EVERY - the first
  FIRST_DAILY after the start: sign-in events and devices older than KEEP,
  sessions that ended more than KEEP ago with their networks, account links
  used, revoked or expired more than KEEP ago. Nothing else - never the audit
  log, the two-step tables or any other record. In batches of BATCH rows,
  each its own short transaction; a busy database ("database is locked") is
  logged and the next run tries again: the cleanup counts as done only when
  every batch went through.
* Several processes (workers on Postgres) each clean up - deleting what is
  gone already is harmless.
* The wrong passwords noted since the last run (wrong_passwords.write, Q5), at
  every run, first: one row per person, app and minute; heavy guessing goes on
  the "To review" list. A busy database keeps them for the next run.
* The delayed emails (deliver), at every run: the sign-in watch's events that
  came due (sign_in_watch.DELAY after a sign-in stopped part-way, N7 / N19) -
  each claimed by an UPDATE first, so of several processes exactly one tells
  it; what still_news says is old news is dropped; the rest goes to the person
  as ONE email - at most one per sign_in_watch.DELAYED_EVERY: what comes due
  within that time waits for the next one and is told with it.
* The administrators' summary (summarise), once every SUMMARY_EVERY - the
  first FIRST_DAILY after the start: each administrator who sees entries new
  on the "To review" list gets ONE email of how many (N20) - every entry, claimed
  by an UPDATE, in one summary only.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.exc import OperationalError

from app.accounts import sign_in_watch, wrong_passwords
from app.config import settings
from app.db import base
from app.db import models as m
from app.logging_config import get_logger
from app.mail import mailer, templates
from app.timeutil import as_utc

log = get_logger(__name__)

KEEP = timedelta(days=90)
BATCH = 500
EVERY = timedelta(minutes=5)
CLEANUP_EVERY = timedelta(days=1)
SUMMARY_EVERY = timedelta(days=1)
FIRST_DAILY = timedelta(minutes=1)       # the first cleanup and summary: this long after the start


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


# --- the delayed emails ------------------------------------------------------------------
def deliver(now: datetime) -> int:
    """Tell what came due by `now`; how many emails went."""
    e = m.SignInEvent
    with base.SessionLocal() as db:
        due = db.execute(select(e.user_id, e.id).where(e.notify_after <= now, e.notified_at.is_(None))
                         .order_by(e.created_at)).all()
    people: dict[str, list[str]] = {}
    for user_id, event_id in due:
        people.setdefault(user_id, []).append(event_id)
    sent = 0
    for user_id, ids in people.items():
        try:
            sent += _deliver_to(user_id, ids, now)
        except OperationalError as exc:
            log.warning("upkeep: a delayed sign-in email waits for the next run - the database was busy (%s)",
                        exc)
    return sent


def _claim(db, ids: list[str]) -> list[str]:
    """The rows of `ids` this process tells - each taken by clearing its due
    time in ONE statement: one another process took first is not among them."""
    e = m.SignInEvent
    return [i for i in ids if db.execute(
        update(e).where(e.id == i, e.notify_after.is_not(None), e.notified_at.is_(None))
        .values(notify_after=None).execution_options(synchronize_session=False)).rowcount == 1]


def _deliver_to(user_id: str, ids: list[str], now: datetime) -> int:
    e = m.SignInEvent
    with base.SessionLocal() as db:
        last = db.execute(select(func.max(e.notified_at)).where(
            e.user_id == user_id, e.kind.in_(sign_in_watch.DELAYED_KINDS),
            e.notified_at > now - sign_in_watch.DELAYED_EVERY)).scalar()
        if last is not None:                 # told lately: these wait, and go with the next email
            db.execute(update(e).where(e.id.in_(ids), e.notify_after.is_not(None), e.notified_at.is_(None))
                       .values(notify_after=as_utc(last) + sign_in_watch.DELAYED_EVERY)
                       .execution_options(synchronize_session=False))
            db.commit()
            return 0
        claimed = _claim(db, ids)
        rows = db.execute(select(e).where(e.id.in_(claimed)).order_by(e.created_at)).scalars().all()
        news = [row for row in rows if sign_in_watch.still_news(db, row)]
        user = db.get(m.User, user_id)
        mail = None
        if news and user is not None and user.status == m.UserStatus.active:
            for row in news:
                row.notified_at = now
                if row.kind in sign_in_watch.LISTED_WHEN_TOLD:
                    row.listed_at = now
            mail = sign_in_watch.stopped_notice(user.email, news)
        db.commit()
    if mail is None:
        return 0
    _send(mail)
    return 1


# --- the administrators' daily summary ---------------------------------------------------
def _claim_for_summary(db, now: datetime) -> list[str]:
    """The entries new on the "To review" list that this process summarises -
    each taken in ONE statement: one another process took is not among them."""
    e = m.SignInEvent
    ids = db.execute(select(e.id).where(e.listed_at.is_not(None), e.reviewed_at.is_(None),
                                        e.summarised_at.is_(None),
                                        e.created_at >= now - sign_in_watch.LOOK_BACK)).scalars().all()
    return [i for i in ids if db.execute(
        update(e).where(e.id == i, e.summarised_at.is_(None)).values(summarised_at=now)
        .execution_options(synchronize_session=False)).rowcount == 1]


def summarise(now: datetime) -> int:
    """Tell each administrator, in ONE email, how much is new on their "To
    review" list (N20) - the list's own audience (admins_to_tell); every entry
    in one summary only. How many emails went."""
    e = m.SignInEvent
    with base.SessionLocal() as db:
        seen: dict[str, dict] = {}
        for row in db.execute(select(e).where(e.id.in_(_claim_for_summary(db, now)))).scalars():
            account = db.get(m.User, row.user_id)
            for admin in sign_in_watch.admins_to_tell(db, account) if account is not None else ():
                theirs = seen.setdefault(admin, {"accounts": set(), "events": 0, "high": 0})
                theirs["accounts"].add(account.id)
                theirs["events"] += 1
                theirs["high"] += row.kind in sign_in_watch.HIGH_RISK
        mails = [templates.review_summary(to, accounts=len(t["accounts"]), events=t["events"], high=t["high"])
                 for to, t in sorted(seen.items())]
        db.commit()
    for mail in mails:
        _send(mail)
    return len(mails)


def _send(mail) -> None:
    try:
        mailer.enqueue(mail)
    except Exception as exc:       # deliberate: what it reports is committed - the log says what was lost
        log.warning("upkeep: an email (%s) was not queued: %s", mail.subject, exc)


# --- one process's job -----------------------------------------------------------------
@dataclass
class Job:
    """What one process's upkeep remembers between runs."""
    started: datetime = field(default_factory=_now)
    cleaned: datetime | None = None
    summarised: datetime | None = None

    def _due(self, last: datetime | None, every: timedelta) -> datetime:
        return self.started + FIRST_DAILY if last is None else last + every

    def run_once(self, now: datetime | None = None) -> None:
        now = now or _now()
        try:
            wrong_passwords.write(now)
        except OperationalError as exc:
            log.warning("upkeep: the wrong passwords noted wait for the next run - the database was "
                        "busy (%s)", exc)
        try:
            deliver(now)
        except OperationalError as exc:
            log.warning("upkeep: the delayed sign-in emails wait for the next run - the database was "
                        "busy (%s)", exc)
        if now >= self._due(self.cleaned, CLEANUP_EVERY):
            try:
                done = cleanup(now)
            except OperationalError as exc:
                log.warning("upkeep: the 90-day cleanup did not finish - the database was busy (%s); "
                            "the next run tries again", exc)
            else:
                self.cleaned = now
                if any(done.values()):
                    log.info("upkeep: the 90-day cleanup deleted %s", done)
        if now >= self._due(self.summarised, SUMMARY_EVERY):
            try:
                summarise(now)
            except OperationalError as exc:
                log.warning("upkeep: the administrators' summary waits for the next run - the database "
                            "was busy (%s)", exc)
            else:
                self.summarised = now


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
