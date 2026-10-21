"""What the portal's routes around two-step sign-in share (Phase 6c; the
backend's app/api/two_step.py for the console): the answer to a locked
account, the record of what happened to an employee's account
(portal_audit_log), and the security notices.
"""
from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app import models as m
from app.accounts import mfa
from app.mail import mailer, templates
from app.security import StepRefused

log = logging.getLogger(__name__)

WRONG_CODE = "That code is not right. Type the code your authenticator app shows now."
LOCKED = "Too many wrong codes for this account - codes are not checked again for a while."


def locked(refused: mfa.Locked) -> StepRefused:
    """429: nothing is checked until `until` (also as Retry-After)."""
    wait = max(1, int((refused.until - mfa._now()).total_seconds()))
    return StepRefused(429, LOCKED, "locked", headers={"Retry-After": str(wait)},
                       until=refused.until.isoformat())


def record(db: Session, user: m.PortalUser, action: str, *, actor_id: str | None = None,
           actor_email: str | None = None, ip: str | None = None,
           session_id: str | None = None, **detail) -> None:
    """Something happened to `user`'s account - on the record, in the
    caller's transaction. The actor is the employee themself unless given
    (an administrator, step 5)."""
    db.add(m.PortalAuditLog(
        action=action, actor_id=actor_id or user.id, actor_email=actor_email or user.email,
        subject_id=user.id, subject_email=user.email, detail=detail or None, ip=ip,
        session_id=session_id))


def note_lock(db: Session, user: m.PortalUser, refused: mfa.Refused, at: str, **where) -> None:
    """The wrong code that LOCKED an account's code checks goes on the record
    - once: the refusals that follow checked nothing. `at`: what was being
    done."""
    if isinstance(refused, mfa.Locked) and refused.just_now:
        record(db, user, "two_step_locked", at=at, until=refused.until.isoformat(), **where)


def notify(*mails: mailer.Mail | None) -> None:
    """Queue security notices (None: nothing to say). Call it once the
    request has COMMITTED what they report - nothing is mailed for a change
    that rolls back - and it never fails that request (G53)."""
    for mail in mails:
        if mail is None:
            continue
        try:
            mailer.enqueue(mail)
        except mailer.MailError as exc:
            log.warning("security notice (%s) not queued: %s", mail.subject, exc)
        except Exception as exc:   # deliberate: what it reports is committed - the log says
            log.exception("security notice (%s) not queued: %s", mail.subject, exc)


def recovery_code_notice(user: m.PortalUser, session: m.PortalSession, left: int) -> mailer.Mail:
    """A recovery code signed `user` in: no link (the portal's notices never
    carry one)."""
    return templates.security_notice(
        user.email, headline="A recovery code was used to sign in to your account",
        facts=[("Browser", session.ua_family or "unknown"),
               ("Network", session.ip_prefix or "unknown"),
               ("Recovery codes left", str(left))])
