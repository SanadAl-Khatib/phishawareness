"""Roster-only sign-up (audit H3, Phase 5c).

The old sign-up let anyone register with a colleague's address (and see
their risk score, and do their training), and created a PhishAwareness
roster record for any unknown address. Now:

* The request takes an address only and ALWAYS gets the same answer: it
  just queues the address (request()); one background worker does the rest,
  so neither the answer nor its timing says whether the address is known.
* An ACTIVE person on the organisation's roster (PhishAwareness by-email,
  never `ensure`) gets an activation link; the account is made only when the
  link is used - by whoever can read that mailbox.
* An address with a confirmed account gets a notice without a link (at most
  one an hour); an account made before 5c gets its confirmation link, which
  also sets a new password (Gate 1 Q1).
* Anyone else - unknown, departed, a malformed address, PhishAwareness
  unreachable - gets nothing; the log says why, with the address masked.
* At most PER_HOUR links per address an hour (links.recent), QUEUE_MAX
  addresses waiting (a full queue drops the request, logged).
* No database session is open during the PhishAwareness call.
"""
from __future__ import annotations

import logging
import queue
import threading
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import func

from app import models as m
from app import pa_client as pa
from app.accounts import links
from app.db import SessionLocal
from app.mail import mailer, templates
from app.mail.mailer import InvalidMail, mask

log = logging.getLogger(__name__)

QUEUE_MAX = 200
PER_HOUR = 3                         # links per address an hour (any purpose)
NOTICE_EVERY = timedelta(hours=1)    # "you already have an account" at most this often

_queue: queue.Queue = queue.Queue(maxsize=QUEUE_MAX)
_worker: threading.Thread | None = None
_worker_lock = threading.Lock()
_noticed: dict[str, datetime] = {}   # address -> last notice (this process)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def request(email: str) -> bool:
    """Queue a sign-up and return at once; False (logged) when QUEUE_MAX are
    already waiting. Nothing about the address is decided here."""
    try:
        _queue.put_nowait(email)
    except queue.Full:
        log.error("sign-up: %s requests already waiting - the one for %s was dropped",
                  QUEUE_MAX, mask(str(email).strip().lower()))
        return False
    _start_worker()
    return True


def _start_worker() -> None:
    global _worker
    with _worker_lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_work, name="signup-worker", daemon=True)
            _worker.start()


def _work() -> None:
    while True:
        email = _queue.get()
        try:
            _handle(email)
        except Exception:            # the worker must outlive any one request
            log.exception("sign-up for %s failed", mask(str(email).strip().lower()))
        finally:
            _queue.task_done()


def wait_until_done(timeout: float = 30) -> bool:
    """True once every sign-up queued so far has been handled (tests, shutdown)."""
    deadline = time.monotonic() + timeout
    while _queue.unfinished_tasks:
        if time.monotonic() > deadline:
            return False
        time.sleep(0.01)
    return True


def _handle(email: str) -> None:
    address = str(email).strip().lower()
    try:
        mailer.check_address(address)
        if len(address) > 200:                       # the column
            raise InvalidMail("too long")
    except InvalidMail:
        log.info("sign-up: %s is not an address an account can have - ignored", mask(address))
        return
    now = _now()
    with SessionLocal() as db:
        if links.recent(db, address, since=now - timedelta(hours=1)) >= PER_HOUR:
            log.info("sign-up: %s was sent %d links in the last hour - ignored",
                     mask(address), PER_HOUR)
            return
        user = (db.query(m.PortalUser)
                .filter(func.lower(m.PortalUser.email) == address).one_or_none())
        if user is not None and user.confirmed_at is not None:
            _notice(address, now)
            return
        user_id = user.id if user is not None else None
        conn = pa.resolve_conn(db)
    # no session open from here while PhishAwareness is asked
    try:
        person = pa.get_by_email(conn, address)
    except pa.PAError as exc:
        if pa.not_on_roster(exc):
            log.info("sign-up: %s is on no roster record - nothing sent", mask(address))
        else:
            log.warning("sign-up: PhishAwareness could not be asked about %s (%s) - "
                        "nothing sent; the person can ask again",
                        mask(address), exc.status or "unreachable")
        return
    if person.get("active") is False:
        log.info("sign-up: %s has left the organisation - nothing sent", mask(address))
        return
    purpose = m.LINK_CONFIRM if user_id else m.LINK_ACTIVATION
    with SessionLocal() as db:
        token, _ = links.issue(db, address, purpose, user_id=user_id, now=now)
        db.commit()
    make = templates.address_confirmation if user_id else templates.activation
    mailer.enqueue(make(address, link=links.url(token),
                        expires_hours=links.TTL_HOURS[purpose]))


def _notice(address: str, now: datetime) -> None:
    last = _noticed.get(address)
    if last is not None and now - last < NOTICE_EVERY:
        log.info("sign-up: %s already has an account (notice sent recently)", mask(address))
        return
    _noticed[address] = now
    mailer.enqueue(templates.security_notice(
        address, headline="Someone asked to create an Awareness Portal account for you",
        facts=[("Your account", "you already have one - sign in, or choose "
                                "Forgot password on the sign-in page")]))
