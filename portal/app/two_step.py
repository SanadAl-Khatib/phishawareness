"""What the portal's routes around two-step sign-in share (Phase 6c; the
backend's app/api/two_step.py for the console): the answer to a locked
account, the record of what happened to an employee's account
(portal_audit_log), and the security notices.
"""
from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app import models as m
from app.accounts import mfa, sign_in_watch
from app.mail import mailer, templates
from app.security import StepRefused

log = logging.getLogger(__name__)

WRONG_CODE = "That code is not right. Type the code your authenticator app shows now."
LOCKED = "Too many wrong codes for this account - codes are not checked again for a while."
UNREADABLE = ("Your two-step sign-in cannot be read on this server - ask an administrator to reset it. "
              "One of your recovery codes still signs you in.")


def locked(refused: mfa.Locked, notices=()) -> StepRefused:
    """429: nothing is checked until `until` (also as Retry-After). `notices`:
    the emails of the lock (note_lock's), sent once the caller has committed
    (refuse)."""
    wait = max(1, int((refused.until - mfa._now()).total_seconds()))
    return StepRefused(429, LOCKED, "locked", headers={"Retry-After": str(wait)}, notices=notices,
                       until=refused.until.isoformat())


def unreadable(refused: mfa.Unreadable) -> StepRefused:
    """403: the account's authenticator key was saved under an encryption key
    this server does not have, so its codes cannot be checked (N3760) - a
    lost portal/.env, or a database brought to another machine. No try is
    counted, and a sign-in goes on: a recovery code still completes it. The log
    names the account and the setting, never a value."""
    log.error("the authenticator key of employee %s cannot be read (%s): its codes cannot be checked - list "
              "the old key in PORTAL_ENCRYPTION_OLD_KEYS, or reset its two-step sign-in (Employees)",
              refused.user_id, refused.why)
    return StepRefused(403, UNREADABLE, "two_step_unreadable")


def refuse(refusal: StepRefused) -> StepRefused:
    """`refusal`, to raise once the request has COMMITTED what it counted:
    the emails it carries (StepRefused.notices - a lock, too many wrong
    codes; Phase 7a) are queued first."""
    notify(*refusal.notices)
    return refusal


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


def note_lock(db: Session, user: m.PortalUser, refused: mfa.Refused, at: str, *,
              family: str | None = None, network: str | None = None, **where) -> list[mailer.Mail]:
    """The wrong code that LOCKED an account's code checks goes on the record
    - once: the refusals that follow checked nothing. `at`: what was being
    done; `family` / `network`: from which browser and network. Returns the
    email that tells the employee (Phase 7a, N27 - the administrators hear of
    it through PhishAwareness), for the caller to send once it has committed."""
    if not (isinstance(refused, mfa.Locked) and refused.just_now):
        return []
    record(db, user, "two_step_locked", at=at, until=refused.until.isoformat(), **where)
    return sign_in_watch.code_locked(db, user, at=at, until=refused.until, family=family,
                                     network=network)


def step_up(db: Session, user: m.PortalUser, code, at: str, *, recovery: bool = False,
            session: m.PortalSession | None = None) -> tuple[StepRefused | None, str | None]:
    """Is `code` the code of `user`'s own authenticator right now? (None, how
    it passed - mfa.BY_APP or mfa.BY_RECOVERY_CODE) when it is - and it is
    used up, like every code. Otherwise (the refusal, None), for the caller to
    raise AFTER committing: the miss is counted on the account and is on the
    record (`at`: what the code was asked for). Never a 401 (the page takes
    that for an ended session). A recovery code is no step-up - unless
    `recovery`: replacing a lost authenticator, where a recovery code is all
    the person has (used up like any; the caller puts that on the record)."""
    where = {"ip": session.ip, "session_id": session.id} if session is not None else {}
    try:
        return None, mfa.check(db, user.id, code, recovery=recovery)
    except mfa.Locked as refused:
        notices = note_lock(db, user, refused, at, family=session and session.ua_family,
                            network=session and session.ip_prefix, **where)
        return locked(refused, notices), None
    except mfa.Refused:
        record(db, user, "step_up_refused", at=at, **where)
        return StepRefused(403, WRONG_CODE, "wrong_code"), None


def changed_notice(user: m.PortalUser, headline: str, session: m.PortalSession) -> mailer.Mail:
    """Tells an employee what was changed on their account, from which
    browser and network (no link)."""
    return templates.security_notice(
        user.email, headline=headline,
        facts=[("Browser", session.ua_family or "unknown"),
               ("Network", session.ip_prefix or "unknown")])


def replace_by_recovery_code_notice(user: m.PortalUser, session: m.PortalSession,
                                    left: int) -> mailer.Mail:
    """A recovery code opened "Change authenticator app" (the old phone is
    gone) - told like one that signed in: else a change that is then given up
    leaves a spent code nobody can explain."""
    return templates.security_notice(
        user.email, headline="A recovery code was used to begin changing your authenticator app",
        facts=[("Browser", session.ua_family or "unknown"),
               ("Network", session.ip_prefix or "unknown"),
               ("Recovery codes left", str(left)),
               ("What happens now", "the new app takes over once you confirm it with a code - until "
                                    "then the old one keeps working")])


def reset_notice(user: m.PortalUser, by: str) -> mailer.Mail:
    """Tells an employee that their two-step sign-in was reset, and by whom."""
    return templates.security_notice(
        user.email, headline="Two-step sign-in was reset for your account",
        facts=[("Reset by", by),
               ("What happens now", "every sign-in of your account has ended; at your next "
                                    "sign-in you set it up again")])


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


RECOVERY_CODE_USED = "A recovery code was used to sign in to your account"
RECOVERY_CODE_STOPPED = "A recovery code was used up on a sign-in that was stopped"     # FX17, N434


def recovery_code_notice(user: m.PortalUser, left: int, *, family: str | None,
                         network: str | None, stopped: bool = False) -> mailer.Mail:
    """A recovery code signed `user` in - or was spent on a sign-in Block
    stopped (`stopped` - Phase 7b, N284): no link (the portal's notices never
    carry one). `family` and `network`: the browser and network that typed
    it. A stopped sign-in has words of its own - no "signed in", the Block
    email's "if this was you" (FX17, the silent-failure review's F4, N434)."""
    from app.accounts.sign_in_watch import BLOCKED_IF_YOU
    return templates.security_notice(
        user.email, headline=RECOVERY_CODE_STOPPED if stopped else RECOVERY_CODE_USED,
        facts=[("Browser", family or "unknown"),
               ("Network", network or "unknown"),
               ("Recovery codes left", str(left))],
        if_you=BLOCKED_IF_YOU if stopped else templates.IF_YOU)
