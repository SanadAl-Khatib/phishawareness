"""The console's account-link page (Phase 5b-1, decisions C and H): every
setup, invite and reset link opens "choose your password". No login - the
link is the proof, and each works once (app/accounts/links.py).

* inspect: whose link it is (address, organisation, purpose), without using it;
* complete: the password policy first (app/accounts/passwords.py - it may ask
  Have I Been Pwned, so no transaction is open meanwhile), then ONE short
  write: use the link, store the password, activate the account, confirm its
  address (every link proves the mailbox), end its other links. A setup link
  also closes setup and - after a recovery - disables the previous super
  administrator. Completing any link ends the account's sessions in every
  app (Phase 6a-1); Phase 6b adds the 2FA enrolment here.
Every unusable link, whatever the reason, gets the same 400.

* forgot: "Forgot password?" - ALWAYS the same answer. Only a real, active
  account whose address a link has confirmed is emailed a reset link (an
  account from before invitations has an address nobody checked - an
  administrator sends its reset; review SEC-L4), at most FORGOT_PER_HOUR an
  hour, in the background, so neither the text, the status nor the wait says
  whether the address has an account (the residual: a real account does a
  little more database work). A failure here is logged, never shown.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.accounts import links, sessions, setup
from app.accounts import passwords as policy
from app.api import schemas as s
from app.api.manage.common import _audit
from app.api.security import RESET_BY_OWNER, hash_password, is_password_hash
from app.db import models as m
from app.db.base import NulInText, get_db
from app.logging_config import get_logger
from app.mail import mailer, templates
from app.timeutil import AHEAD, as_utc

log = get_logger(__name__)

router = APIRouter(prefix="/api/v1/account", tags=["account"])

FORGOT_ANSWER = ("If that address has an account, an email with a reset link is on its way. "
                 "The link works for 1 hour.")
FORGOT_PER_HOUR = 3
SELF_SERVICE = "self-service"

_DONE = {m.LinkPurpose.setup: "account_activated", m.LinkPurpose.invite: "account_activated",
         m.LinkPurpose.reset: "password_reset"}


def _invalid() -> HTTPException:
    return HTTPException(400, links.LinkInvalid().args[0])


def _owner(db: Session, link: m.AccountLink) -> m.User:
    user = db.get(m.User, link.user_id)
    if user is None or user.status == m.UserStatus.disabled:
        raise _invalid()
    return user


def _setup_still_open(db: Session, link: m.AccountLink) -> None:
    """A setup link works only while setup or its recovery is open: once a
    recovery has ended, the replacement it invited takes over nothing
    (review SEC-M1)."""
    if link.purpose != m.LinkPurpose.setup:
        return
    code = setup.open_code(db)
    if code is None:
        raise _invalid()
    # a link from before the open RECOVERY code belongs to an earlier recovery
    # (focused review M1); a first-run link outlives a restart's new code
    if (code.purpose == m.SetupPurpose.recovery
            and as_utc(link.created_at) < as_utc(code.created_at)):
        raise _invalid()


def _organisation(db: Session, user: m.User) -> str | None:
    tenant = db.get(m.Tenant, user.tenant_id) if user.tenant_id else None
    return tenant.name if tenant else None


@router.post("/link/inspect", response_model=s.LinkInfo, responses=s.refusals(400, 429))
def inspect_link(body: s.LinkToken, db: Session = Depends(get_db)):
    try:
        link = links.find(db, body.token)
    except links.LinkInvalid:
        raise _invalid() from None
    user = _owner(db, link)
    _setup_still_open(db, link)
    return {"purpose": link.purpose.value, "email": user.email,
            "organisation": _organisation(db, user), "expires_at": link.expires_at}


@router.post("/link/complete", response_model=s.LinkCompleted, responses={
    **s.refusals(400, 429, 503),
    422: {"model": s.PasswordProblems,
          "description": "The password breaks rules: detail.password lists them all."}})
def complete_link(body: s.LinkComplete, db: Session = Depends(get_db)):
    try:
        found = links.find(db, body.token)
    except links.LinkInvalid:
        raise _invalid() from None
    user = _owner(db, found)
    _setup_still_open(db, found)
    user_id, email, org = user.id, user.email, _organisation(db, user)
    db.rollback()                        # no transaction while the policy may call out
    try:
        problems = policy.problems(body.password, email=email, org_name=org)
    except policy.ListUnavailable:       # logged at startup; never set a password unchecked
        raise HTTPException(503, "The password check is unavailable right now, so no password "
                                 "can be set - the server log says why.") from None
    if problems:
        raise HTTPException(422, {"password": problems})
    # PBKDF2 takes ~180 ms: before the write, not while it holds the lock (review CR-L6)
    password_hash = hash_password(policy.normalise(body.password))
    now = datetime.now(timezone.utc)
    try:
        link = links.consume(db, body.token, now=now)
        user = _owner(db, link)
        _setup_still_open(db, link)          # again, inside the write: it may have ended
    except (links.LinkInvalid, HTTPException):
        db.rollback()
        raise _invalid() from None
    if user.id != user_id:               # cannot happen: one link, one account
        db.rollback()
        raise _invalid()
    user.password_hash = password_hash
    user.status = m.UserStatus.active
    if user.confirmed_at is None:
        user.confirmed_at = now
    links.revoke(db, user.id, now=now)   # its other unused links
    # a session started before the new password never outlives it (audit H1)
    sessions.revoke_all(db, user.id, sessions.PASSWORD_CHANGED, now=now)
    if link.purpose == m.LinkPurpose.setup:
        setup.close(db)
        replaced = (db.query(m.User)
                    .filter(m.User.role == m.UserRole.super_admin, m.User.id != user.id,
                            m.User.status != m.UserStatus.disabled)
                    .order_by(m.User.email).all())
        for other in replaced:           # one super administrator (recovery)
            other.status = m.UserStatus.disabled
            links.revoke(db, other.id, now=now)
            sessions.revoke_all(db, other.id, sessions.REMOVED, now=now)
        if replaced:
            _audit(db, None, user.email, "super_admin_replaced",
                   {"disabled": [other.email for other in replaced]})
    _audit(db, user.tenant_id, user.email, _DONE[link.purpose], {"purpose": link.purpose.value})
    db.commit()
    return {"email": user.email, "purpose": link.purpose.value}


@router.post("/forgot", status_code=202, response_model=s.ForgotAnswer,
             responses=s.refusals(429))
def forgot_password(body: s.ForgotPassword, db: Session = Depends(get_db)):
    try:
        _send_reset_link(db, body.email.strip().lower())
    except NulInText:   # the request's own text, refused as malformed - it says nothing of accounts (main.py)
        raise
    except Exception:   # deliberate: the answer must not depend on it - but the log says
        db.rollback()
        log.exception("forgot password: a reset link for %s could not be prepared",
                      _for_the_log(body.email))
    return {"message": FORGOT_ANSWER}


def _for_the_log(typed: str) -> str:
    """What a stranger typed, safe for the log: masked, and only if it IS a
    plain address - anything else (line breaks, a forged log line) is not
    written at all (focused review L2)."""
    try:
        return mailer.mask(mailer.check_address(typed.strip().lower()))
    except mailer.InvalidMail:
        return "an address that is not valid"


def _hold(db: Session, email: str) -> None:
    """Make the hourly count and the new link ONE step (review DB-L9): the
    first statement writes, so simultaneous requests for one address wait
    for each other instead of all counting the same links. SQLite: a no-op
    UPDATE takes the database write lock - as the transaction's first
    statement (a transaction that has read cannot take it once another
    writer has committed); Postgres: the account's row FOR UPDATE. An
    unknown address does the same work."""
    if db.get_bind().dialect.name == "sqlite":
        db.execute(update(m.User).where(func.lower(m.User.email) == email)
                   .values(email=m.User.email))
    else:
        db.execute(select(m.User.id).where(func.lower(m.User.email) == email).with_for_update())


def _send_reset_link(db: Session, email: str) -> None:
    _hold(db, email)
    user = db.query(m.User).filter(func.lower(m.User.email) == email).first()
    if (user is None or user.status != m.UserStatus.active
            or not (is_password_hash(user.password_hash)
                    or user.password_hash == RESET_BY_OWNER)):   # "This wasn't me" (Phase 7a, N9)
        return
    if user.confirmed_at is None:        # never confirmed: an administrator sends its reset
        log.info("forgot password: account %s has an unconfirmed address - no self-service "
                 "reset (an administrator can send one)", user.id)
        return
    try:
        mailer.check_address(user.email)
    except mailer.InvalidMail:
        log.warning("forgot password: the stored address of account %s cannot receive email",
                    user.id)
        return
    now = datetime.now(timezone.utc)
    recent = db.query(func.count(m.AccountLink.id)).filter(
        m.AccountLink.user_id == user.id, m.AccountLink.purpose == m.LinkPurpose.reset,
        m.AccountLink.created_by == SELF_SERVICE,
        m.AccountLink.created_at > now - timedelta(hours=1),
        m.AccountLink.created_at <= now + AHEAD).scalar()     # not of a clock that was ahead (N3784)
    if recent >= FORGOT_PER_HOUR:
        log.info("forgot password: account %s already had %d reset emails this hour",
                 user.id, recent)
        return
    # earlier links stay: this email goes in the background and may never
    # arrive (anyone can ask) - using any link ends the others
    token, _link = links.issue(db, user, m.LinkPurpose.reset, created_by=SELF_SERVICE, now=now,
                               revoke_earlier=False)
    mail = templates.password_reset(user.email, link=links.url(token),
                                    expires_hours=links.TTL_HOURS[m.LinkPurpose.reset],
                                    set_aside=user.password_hash == RESET_BY_OWNER)   # N120
    _audit(db, user.tenant_id, SELF_SERVICE, "reset_requested", {"email": user.email})
    db.commit()
    mailer.enqueue(mail)          # background: the answer never waits for the mail server
