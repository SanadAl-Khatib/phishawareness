"""What the routes around two-step sign-in share (Phase 6b): the answer to a
locked account, the "step-up" - a signed-in person proving it is them, now,
with a code of their own authenticator before something sensitive - and the
security notices.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.accounts import mfa
from app.api.security import StepRefused
from app.logging_config import get_logger
from app.mail import mailer, templates

log = get_logger(__name__)

WRONG_CODE = "That code is not right. Type the code your authenticator app shows now."
LOCKED = ("Too many wrong codes for this account - codes are not checked again for a few "
          "minutes.")


def locked(refused: mfa.Locked) -> StepRefused:
    """429: nothing is checked until `until` (also as Retry-After)."""
    wait = max(1, int((refused.until - mfa._now()).total_seconds()))
    return StepRefused(429, LOCKED, "locked", headers={"Retry-After": str(wait)},
                       until=refused.until.isoformat())


def step_up(db: Session, user_id: str, code, *, recovery: bool = False) -> StepRefused | None:
    """Is `code` the code of `user_id`'s own authenticator right now? None
    when it is - and it is used up, like every code. Otherwise the refusal
    for the caller to raise AFTER committing: the miss is counted on that
    person's account. Never a 401 (the console takes that for an ended
    session). A recovery code is no step-up (those are for getting in; one
    typed here is not used up) - unless `recovery`: replacing a lost
    authenticator, where a recovery code is all the person has (it is used
    up like any)."""
    try:
        mfa.check(db, user_id, code, recovery=recovery)
    except mfa.Locked as refused:
        return locked(refused)
    except mfa.Refused:
        return StepRefused(403, WRONG_CODE, "wrong_code")
    return None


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


def notify(mail: mailer.Mail | None) -> None:
    """Queue a security notice. It never fails the request it reports."""
    if mail is None:
        return
    try:
        mailer.enqueue(mail)
    except mailer.MailError as exc:
        log.warning("security notice (%s) not queued: %s", mail.subject, exc)
