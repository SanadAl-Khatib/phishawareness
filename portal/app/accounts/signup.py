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

"Forgot password?" (forgot()) runs on the same worker with the same rules:
one answer, a 1 h reset link for a confirmed open account, the confirmation
link instead for an account made before 5c, nothing for anyone else, the
same per-address limit, and never ending a link already sent. So does the
confirmation after a correct sign-in to such an account
(confirm_after_sign_in()). Each job's email and log lines say which of the
three it was (review RF5).
"""
from __future__ import annotations

import logging
import queue
import threading
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func

from app import models as m
from app import pa_client as pa
from app.accounts import links
from app.db import SessionLocal
from app.mail import mailer, templates
from app.mail.mailer import InvalidMail, mask
from app.security import RESET_BY_OWNER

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
    return _put("_handle", email)


def forgot(email: str) -> bool:
    """Queue a "forgot password" request - like request()."""
    return _put("_handle_forgot", email)


def confirm_after_sign_in(email: str) -> bool:
    """Queue the confirmation link after a correct sign-in to an account made
    before 5c (Gate 1 Q1) - like request()."""
    return _put("_handle_sign_in", email)


def _put(job: str, email: str) -> bool:
    try:
        _queue.put_nowait((job, email))
    except queue.Full:
        log.error("account email: %s requests already waiting - the one for %s was dropped",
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
        job, email = _queue.get()
        try:
            globals()[job](email)    # looked up now: a test may replace a job
        except Exception:            # the worker must outlive any one request
            log.exception("%s for %s failed", job, mask(str(email).strip().lower()))
        finally:
            _queue.task_done()


def pending() -> int:
    """Sign-up requests queued or running (the shutdown log)."""
    return _queue.unfinished_tasks


def wait_until_done(timeout: float = 30) -> bool:
    """True once every sign-up queued so far has been handled (tests, shutdown)."""
    deadline = time.monotonic() + timeout
    while _queue.unfinished_tasks:
        if time.monotonic() > deadline:
            return False
        time.sleep(0.01)
    return True


def _address(email: str, what: str) -> str | None:
    """The address as accounts store it, or None (logged) when no account
    could ever have it."""
    address = str(email).strip().lower()
    try:
        mailer.check_address(address)
        if len(address) > 200:                       # the column
            raise InvalidMail("too long")
    except InvalidMail:
        # not even masked: it is not an address, and it may be built to forge log lines
        log.info("%s: an address no account can have - ignored", what)
        return None
    return address


def _over_limit(db, address: str, now: datetime, what: str) -> bool:
    if links.recent(db, address, since=now - timedelta(hours=1)) < PER_HOUR:
        return False
    log.info("%s: %s was sent %d links in the last hour - ignored", what, mask(address),
             PER_HOUR)
    return True


def _account(db, address: str) -> m.PortalUser | None:
    return (db.query(m.PortalUser)
            .filter(func.lower(m.PortalUser.email) == address).one_or_none())


def _handle(email: str) -> None:
    address = _address(email, "sign-up")
    if address is None:
        return
    now = _now()
    with SessionLocal() as db:
        if _over_limit(db, address, now, "sign-up"):
            return
        user = _account(db, address)
        if user is not None and user.confirmed_at is not None:
            _notice(address, now)
            return
        user_id = user.id if user is not None else None
        conn = pa.resolve_conn(db)
    _link_for_roster_person(address, user_id, conn, now, what="sign-up", reason="request")


def _handle_sign_in(email: str) -> None:
    address = _address(email, "sign-in")
    if address is None:
        return
    now = _now()
    with SessionLocal() as db:
        if _over_limit(db, address, now, "sign-in"):
            return
        user = _account(db, address)
        # re-read: confirmed, closed or deleted since the sign-in -> nothing to confirm
        if user is None or user.confirmed_at is not None or user.status == m.STATUS_DEPARTED:
            log.info("sign-in: %s has no account waiting for confirmation - nothing sent",
                     mask(address))
            return
        user_id, conn = user.id, pa.resolve_conn(db)
    _link_for_roster_person(address, user_id, conn, now, what="sign-in", reason="sign_in")


def _handle_forgot(email: str) -> None:
    address = _address(email, "forgot password")
    if address is None:
        return
    now = _now()
    with SessionLocal() as db:
        if _over_limit(db, address, now, "forgot password"):
            return
        user = _account(db, address)
        if user is None or user.status == m.STATUS_DEPARTED:
            log.info("forgot password: %s has no open account - nothing sent", mask(address))
            return
        user_id, confirmed = user.id, user.confirmed_at is not None
        set_aside = user.password_hash == RESET_BY_OWNER      # "This wasn't me" (N120)
        conn = None if confirmed else pa.resolve_conn(db)
    if not confirmed:                        # made before 5c: confirm it instead (Q1)
        _link_for_roster_person(address, user_id, conn, now, what="forgot password",
                                reason="request")
        return
    _issue_and_send(address, m.LINK_RESET, user_id=user_id, now=now, what="forgot password",
                    build=lambda link, hours: templates.password_reset(
                        address, link=link, expires_hours=hours, set_aside=set_aside))


def _link_for_roster_person(address: str, user_id: str | None, conn, now: datetime, *,
                            what: str, reason: str) -> None:
    """Ask the roster (no session open) and, for an ACTIVE person, send the
    activation link - or, for an account made before 5c, its confirmation
    (`reason` for its wording). `what` names the job in the log."""
    try:
        person = pa.get_by_email(conn, address)
    except pa.PAError as exc:
        if pa.not_on_roster(exc):
            log.info("%s: %s is on no roster record - nothing sent", what, mask(address))
        else:
            log.warning("%s: PhishAwareness could not be asked about %s (%s) - "
                        "nothing sent; the person can ask again",
                        what, mask(address), pa.describe(exc))
        return
    if person.get("active") is not True:     # only a clear yes (review CR L1)
        log.info("%s: %s is not an active roster record - nothing sent", what, mask(address))
        return
    if user_id:
        _issue_and_send(address, m.LINK_CONFIRM, user_id=user_id, now=now, what=what,
                        build=lambda link, hours: templates.address_confirmation(
                            address, link=link, expires_hours=hours, reason=reason))
    else:
        _issue_and_send(address, m.LINK_ACTIVATION, user_id=None, now=now, what=what,
                        build=lambda link, hours: templates.activation(
                            address, link=link, expires_hours=hours))


def _issue_and_send(address: str, purpose: str, *, user_id: str | None, now: datetime,
                    what: str, build) -> None:
    """Issue a link and hand its email to the mailer (review SF-5). The email
    is built BEFORE the link is committed: a PORTAL_URL the mailer refuses
    keeps no link. A link whose email cannot even be queued is taken back -
    nobody has it, and it would count against the hourly limit."""
    with SessionLocal() as db:
        token, link = links.issue(db, address, purpose, user_id=user_id, now=now)
        try:
            mail = build(links.url(token), links.TTL_HOURS[purpose])
        except InvalidMail as exc:
            db.rollback()
            log.error("%s: no %s email for %s - %s; check PORTAL_URL", what, purpose,
                      mask(address), exc)
            return
        db.commit()
        link_id = link.id
    if mailer.enqueue(mail):
        return
    with SessionLocal() as db:
        db.execute(delete(m.AccountLink).where(m.AccountLink.id == link_id))
        db.commit()
    log.error("%s: the %s email for %s could not be queued - its link was taken back; "
              "the person can ask again", what, purpose, mask(address))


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
