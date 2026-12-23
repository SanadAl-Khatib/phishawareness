"""What the routes around two-step sign-in share (Phase 6b): the answer to a
locked account, the "step-up" - a signed-in person proving it is them, now,
with a code of their own authenticator before something sensitive - and the
security notices.
"""
from __future__ import annotations

from contextlib import contextmanager

from fastapi import HTTPException
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.accounts import mfa, sessions, sign_in_watch
from app.api import audit_context
from app.api.security import StepRefused
from app.db import base
from app.db import models as m
from app.logging_config import get_logger
from app.mail import mailer, templates

log = get_logger(__name__)

WRONG_CODE = "That code is not right. Type the code your authenticator app shows now."
LOCKED = "Too many wrong codes for this account - codes are not checked again for a while."
UNREADABLE = ("Your two-step sign-in cannot be read on this server - ask an administrator to reset it. "
              "One of your recovery codes still signs you in.")


def locked(refused: mfa.Locked, notices=()) -> StepRefused:
    """429: nothing is checked until `until` (also as Retry-After)."""
    wait = max(1, int((refused.until - mfa._now()).total_seconds()))
    return StepRefused(429, LOCKED, "locked", headers={"Retry-After": str(wait)}, notices=notices,
                       until=refused.until.isoformat())


def unreadable(refused: mfa.Unreadable) -> StepRefused:
    """403: the account's authenticator key was saved under an encryption key
    this server does not have, so its codes cannot be checked (N3760) - a
    lost backend/.env, or a database brought to another machine. No try is
    counted, and a sign-in goes on: a recovery code still completes it. The log
    names the account and the setting, never a value."""
    log.error("the authenticator key of account %s cannot be read (%s): its codes cannot be checked - list "
              "the old key in ENCRYPTION_OLD_KEYS, or reset its two-step sign-in (Manage -> Users; the super "
              "administrator's: python -m app.admin_recovery --reset-two-step)", refused.user_id,
              refused.why)
    return StepRefused(403, UNREADABLE, "two_step_unreadable")


SIGN_IN_WAIT_MS = 5000          # a sign-in, a sign-out, a two-step change: at most this for the write lock
BUSY = "The server is busy - try again in a moment."


@contextmanager
def short_wait(db: Session):
    """At most SIGN_IN_WAIT_MS for the database's write lock: a sign-in, a
    sign-out or a change of two-step sign-in (an administrator's reset -
    review P2) must not hang behind a directory sync or a roster import (they
    hold it for their whole run) and then fail with a 500 - busy is a 503
    with Retry-After, nothing written (review FX3). Postgres: a lock wait or
    a deadlock alike."""
    try:
        restore = base.short_lock_wait(db.connection(), SIGN_IN_WAIT_MS)
        try:
            yield
        finally:
            restore()
    except OperationalError:
        raise HTTPException(503, BUSY, headers={"Retry-After": "5"}) from None


def record(db: Session, user, action: str, *, ip: str | None = None,
           user_agent: str | None = None, **detail) -> None:
    """A wrong-code event on the record (review S1): whoever holds a password
    and guesses at the second step leaves a trace. `user`: the account the
    code was typed for. The row says which sign-in, address and browser by
    itself (app/api/audit_context.py) - unless they are given here: the
    portal's server calls for an admin who sits somewhere else."""
    db.add(m.AuditLog(tenant_id=user.tenant_id, actor=user.email, action=action, detail=detail,
                      ip=ip, user_agent=user_agent[:audit_context.UA_MAX] if user_agent else None))


def record_miss(db: Session, user, action: str, **detail) -> None:
    """record() for a wrong code, which this transaction has just counted: a
    row the database does not take must not undo the count, or codes could be
    tried without end (N3907). So the row has a savepoint of its own, and when
    it fails the server's log says what the record lacks."""
    try:
        with db.begin_nested():
            record(db, user, action, **detail)
    except Exception:       # deliberate: whatever broke, the miss stays counted
        log.exception("%s: not written to the audit log, for account %s", action, user.id)


def note_lock(db: Session, user, refused: mfa.Refused, at: str, *, family: str | None = None,
              network: str | None = None, **where) -> list[mailer.Mail]:
    """The wrong code that LOCKED an account's code checks goes on the record
    - once: the refusals that follow checked nothing. `at`: what was being
    done; `family` / `network`: from which browser and network. Returns the
    emails that tell the person and their administrators (Phase 7a, closes
    6b's G5), for the caller to send once it has committed."""
    if not (isinstance(refused, mfa.Locked) and refused.just_now):
        return []
    record_miss(db, user, "two_step_locked", at=at, until=refused.until.isoformat(), **where)
    return sign_in_watch.code_locked(db, user, at=at, until=refused.until, family=family,
                                     network=network)


def step_up(db: Session, user, code, at: str, *, recovery: bool = False,
            **about) -> tuple[StepRefused | None, str | None]:
    """Is `code` the code of `user`'s own authenticator right now? (None,
    how it passed - mfa.BY_APP or mfa.BY_RECOVERY_CODE) when it is - and it
    is used up, like every code. Otherwise (the refusal, None), for the
    caller to raise AFTER committing: the miss is counted on that person's
    account and is on the record (`at`: what the code was asked for, `about`:
    whom or what it concerned). Never a 401 (the console takes that for an
    ended session). A recovery code is no step-up (those are for getting in;
    one typed here is not used up) - unless `recovery`: replacing a lost
    authenticator, where a recovery code is all the person has (it is used
    up like any - and the caller puts that on the record: review S5)."""
    try:
        return None, mfa.check(db, user.id, code, recovery=recovery)
    except mfa.Locked as refused:
        session = user.session                           # the person's own browser and network
        notices = note_lock(db, user, refused, at, family=session.ua_family, network=session.ip_prefix,
                            **about)                     # whom and where, as the refusals (review S3)
        return locked(refused, notices), None
    except mfa.Refused:
        record_miss(db, user, "step_up_refused", at=at, **about)
        return StepRefused(403, WRONG_CODE, "wrong_code"), None


@contextmanager
def own_code(db: Session, user):
    """A step-up in front of what outlasts the session it was asked for in -
    an invitation, a service token, a new secret: a session alone, left open
    or stolen, makes none (the user's word, 23 December 2026). Yields the
    question: ask(code, at, **about), as step_up's.

        with own_code(db, user) as ask:
            ...                       # what else can refuse the request: the code is not looked at
            ask(body.code, "at")      # refused: nothing below runs
            ...                       # the writes
        ...                           # committed: now an email may go

    Under the person's own row (a second click waits for the first) and with
    a short wait for it: busy is a 503. A refused code is committed as
    counted, then raised. Whatever else the block raises is rolled back with
    the request, and the code's use with it: it is still good."""
    refusal = None

    def ask(code, at: str, **about) -> None:
        nonlocal refusal
        refusal, _ = step_up(db, user, code, at, **about)
        if refusal is not None:
            raise refusal
    try:
        with short_wait(db):
            sessions.lock_person(db, user.id)
            yield ask
    except StepRefused:
        if refusal is None:
            raise
    db.commit()                                  # a counted miss stays counted
    if refusal is not None:
        raise refuse(refusal)


def reset_notice(to: str, by: str) -> mailer.Mail:
    """Tells an account that its two-step sign-in was reset, and by whom."""
    return templates.security_notice(
        to, headline="Two-step sign-in was reset for your account",
        facts=[("Reset by", by),
               ("What happens now", "every sign-in of the account has ended; at your next "
                                    "sign-in you set it up again")])


def changed_notice(to: str, headline: str, session) -> mailer.Mail:
    """Tells an account what was changed on it, from which browser and network."""
    return templates.security_notice(
        to, headline=headline,
        facts=[("Browser", session.ua_family or "unknown"),
               ("Network", session.ip_prefix or "unknown")])


def refuse(refusal):
    """`refusal`, to raise once the request has COMMITTED what it counted:
    the emails it carries (StepRefused.notices - a lock, too many wrong
    codes) are queued first."""
    notify(*getattr(refusal, "notices", ()))
    return refusal


def notify(*mails: mailer.Mail | None) -> None:
    """Queue security notices (None: nothing to say). Call it once the
    request has COMMITTED what they report - nothing is mailed for a change
    that rolls back - and it never fails that request."""
    for mail in mails:
        if mail is None:
            continue
        try:
            mailer.enqueue(mail)
        except mailer.MailError as exc:
            log.warning("security notice (%s) not queued: %s", mail.subject, exc)
        except Exception as exc:   # deliberate: what it reports is committed - the log says
            log.exception("security notice (%s) not queued: %s", mail.subject, exc)
