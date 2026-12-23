"""A person's own Security page (Phase 7a; design calls N9, N11, N17 and the
user's Gate 1 answers Q2, Q3): what signed in to their account, from where,
what the sign-in watch noticed - and what they can do about it. Every role,
their own account only.

* GET: the running sign-ins in each app (this one marked), the unfinished
  ones (the password typed, the code not yet), the devices of the last
  sign_in_watch.LOOK_BACK, the completed sign-ins of that time, the sign-in
  watch's events and - a list of their own, so they never crowd those out -
  the wrong passwords typed for the account, per minute (Q5): the newest
  LIST_MAX of each. Each event says where its network is (Phase 7b:
  sign_in_watch.where_from).
* End another running sign-in or an unfinished one (`ended_by_owner`); forget
  a device (its next sign-in is a new device again). This sign-in ends by
  signing out.
* "This wasn't me" (N9, Q3): every sign-in and unfinished sign-in ends
  (`reported`), the password stops working (RESET_BY_OWNER) and a one-hour
  reset link goes to the account's address at once, every device is forgotten
  and the unused recovery codes are cancelled - the authenticator app stays (a
  reset of it too would let a mailbox alone take the account). High risk: the
  person and their administrators are told; on the record. The link is sent
  in the request, after the commit (FX27, N128): the answer says whether it
  went (`link`: "sent" / "not_sent"); the report stands either way, and a
  link not sent is on the administrators' "To review" list
  (`wasnt_me_mail_failed`) and in the log.
No code of their own is asked (N11): these only take access away - and an
owner whose phone was stolen may have none. From a network the session has
not used they wait for the owner's code as every request does (N19; the
user's Gate 2 answer A2 withdrew N126): an owner without the phone there
signs out and in again with a recovery code, or asks an administrator.
"""
from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.accounts import links, sessions, sign_in_watch
from app.api import schemas as s
from app.api import two_step
from app.api.security import (
    RESET_BY_OWNER,
    CurrentUser,
    clear_session_cookies,
    get_current_user,
)
from app.db import models as m
from app.db.base import get_db
from app.logging_config import get_logger
from app.mail import mailer, templates

router = APIRouter(prefix="/api/v1/security", tags=["security"])
log = get_logger(__name__)

LIST_MAX = 100
WASNT_ME = "wasnt_me"                    # who made the reset link (AccountLink.created_by)
NOT_FOUND = "No such sign-in or device of yours is still there."
THIS_SIGN_IN = "That is this sign-in - sign out to end it."
# the events list: every kind but the wrong passwords (their own list) - named, so
# ix_sign_in_events_user_kind reads only these (review DB5): an account under
# guessing has many wrong_password rows
EVENT_KINDS = tuple(kind for kind in m.SignInEventKind if kind != m.SignInEventKind.wrong_password)


def _audit(db: Session, user: CurrentUser, action: str, detail: dict) -> None:
    """On the record - the row names the sign-in, address and browser itself
    (api/audit_context.py)."""
    db.add(m.AuditLog(tenant_id=user.tenant_id, actor=user.email, action=action, detail=detail))


@router.get("", response_model=s.SecurityPage, responses=s.refusals(401))
def security_page(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """What signed in to this account, from where, and what was noticed."""
    now = sessions._now()
    since = now - sign_in_watch.LOOK_BACK
    a, d, e = m.AuthSession, m.Device, m.SignInEvent
    devices = db.execute(select(d).where(d.user_id == user.id, d.last_seen_at >= since)
                         .order_by(d.last_seen_at.desc()).limit(LIST_MAX)).scalars()
    sign_ins = db.execute(select(a).where(a.user_id == user.id, a.stage == m.SessionStage.active,
                                          a.created_at >= since)
                          .order_by(a.created_at.desc()).limit(LIST_MAX)).scalars()
    events = db.execute(select(e).where(e.user_id == user.id, e.kind.in_(EVENT_KINDS),
                                        e.created_at >= since)
                        .order_by(e.created_at.desc()).limit(LIST_MAX)).scalars()
    wrong = db.execute(select(e).where(e.user_id == user.id, e.kind == m.SignInEventKind.wrong_password,
                                       e.created_at >= since)
                       .order_by(e.created_at.desc()).limit(LIST_MAX)).scalars()
    unfinished = sessions.live(db, user.id, sessions.UNFINISHED, now=now)
    # an `unfinished` event whose sign-in can still be completed is waiting for its code,
    # not stopped (Gate 2, G2-F 2): read from that sign-in's own state now - one gone has stopped
    waiting = {row.id for row in unfinished}
    return {
        "sessions": [{"id": row.id, "app": row.app.value, "this_one": row.id == user.session.id,
                      "browser": row.ua_family, "network": row.ip_prefix, "signed_in_at": row.created_at,
                      "last_seen_at": row.last_seen_at}
                     for row in sessions.live(db, user.id, sessions.ACTIVE_ONLY, now=now)],
        "unfinished": [{"id": row.id, "app": row.app.value, "browser": row.ua_family,
                        "network": row.ip_prefix, "started_at": row.created_at}
                       for row in unfinished],
        "devices": [{"id": row.id, "app": row.app.value, "browser": row.ua_family, "network": row.ip_prefix,
                     "first_seen_at": row.first_seen_at, "last_seen_at": row.last_seen_at}
                    for row in devices],
        "sign_ins": [{"app": row.app.value, "browser": row.ua_family, "network": row.ip_prefix,
                      "at": row.created_at, "ended": sessions.why_ended(row, now)} for row in sign_ins],
        "events": [{"kind": row.kind.value, "app": row.app.value, "browser": row.ua_family,
                    "network": row.ip_prefix, "at": row.created_at, "count": row.count,
                    "waiting": row.kind == m.SignInEventKind.unfinished and row.session_id in waiting,
                    "country": sign_in_watch.where_from(row),                 # Phase 7b: where it was
                    "how": sign_in_watch.how(row)}                            # W1 (N508): how it came about
                   for row in events],
        "wrong_passwords": [{"app": row.app.value, "browser": row.ua_family, "network": row.ip_prefix,
                             "at": row.created_at, "count": row.count} for row in wrong],
    }


@router.post("/sessions/{session_id}/end", response_model=s.SecurityDone,
             responses=s.SECURITY_END_REFUSALS)
def end_sign_in(session_id: str, user: CurrentUser = Depends(get_current_user),
                db: Session = Depends(get_db)):
    """End one of this account's other sign-ins, running or unfinished."""
    if session_id == user.session.id:
        raise HTTPException(409, THIS_SIGN_IN)
    with two_step.short_wait(db):
        sessions.lock_person(db, user.id)
        row = db.get(m.AuthSession, session_id)
        if row is None or row.user_id != user.id or sessions.why_ended(row) is not None:
            raise HTTPException(404, NOT_FOUND)
        sessions.revoke(db, row.id, sessions.ENDED_BY_OWNER)
        _audit(db, user, "session_ended_by_owner", {"app": row.app.value, "stage": row.stage.value})
    db.commit()
    return {"status": "ended"}


@router.post("/devices/{device_id}/forget", response_model=s.SecurityDone,
             responses=s.refusals(401, 404, 503))
def forget_device(device_id: str, user: CurrentUser = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    """Forget one of this account's devices: its next sign-in is a new device."""
    with two_step.short_wait(db):
        row = db.get(m.Device, device_id)
        if row is None or row.user_id != user.id:
            raise HTTPException(404, NOT_FOUND)
        _audit(db, user, "device_forgotten", {"app": row.app.value, "browser": row.ua_family})
        sign_in_watch.device_forgotten(db, user.id, row)
        db.delete(row)
    db.commit()
    return {"status": "forgotten"}


@router.post("/wasnt-me", response_model=s.WasntMeDone, responses=s.refusals(401, 503))
def wasnt_me(request: Request, response: Response, user: CurrentUser = Depends(get_current_user),
             db: Session = Depends(get_db)):
    """A sign-in to this account wasn't its owner: take every way in away,
    and send the owner a link to choose a new password."""
    now = sessions._now()
    this = user.session
    where = {"session_id": this.id, "family": this.ua_family, "network": this.ip_prefix}
    app = m.SessionApp(this.app)
    with two_step.short_wait(db):
        ended = sessions.revoke_all(db, user.id, sessions.REPORTED, now=now)     # the person's lock first
        account = db.get(m.User, user.id)
        account.password_hash = RESET_BY_OWNER
        forgotten = db.execute(delete(m.Device).where(m.Device.user_id == user.id)
                               .execution_options(synchronize_session=False)).rowcount
        cancelled = db.execute(delete(m.RecoveryCode).where(m.RecoveryCode.user_id == user.id,
                                                            m.RecoveryCode.used_at.is_(None))
                               .execution_options(synchronize_session=False)).rowcount
        token, _link = links.issue(db, account, m.LinkPurpose.reset, created_by=WASNT_ME)
        notices = sign_in_watch.wasnt_me(db, account, user.session)
        _audit(db, user, "wasnt_me", {"sessions_ended": ended, "devices_forgotten": forgotten,
                                      "recovery_codes_cancelled": cancelled})
    db.commit()
    link = _send_link(db, lambda: templates.password_reset(
        account.email, link=links.url(token), expires_hours=links.TTL_HOURS[m.LinkPurpose.reset],
        set_aside=True,                  # not "the password stays" (D1)
        reason="wasnt_me"),              # its opening says why (G2-F 4)
        user.id, app, where)
    two_step.notify(*notices)
    clear_session_cookies(request, response)
    return {"status": "reported", "link": link}


def _send_link(db: Session, write: Callable[[], mailer.Mail], user_id: str, app: m.SessionApp,
               where: dict) -> str:
    """Send the reset link now (the report is committed and stands either
    way): "sent", or "not_sent" - logged and on the "To review" list. The
    email is written here too: a CONSOLE_URL that the templates refuse is
    one more reason why it was not sent (N3842)."""
    try:
        mailer.send(write())
        return "sent"
    except Exception as exc:     # deliberate: whatever broke, the report stands - the answer says so
        log.error("This wasn't me: the reset link was not sent (user %s) - %s: %s", user_id,
                  type(exc).__name__, exc)
    try:
        sign_in_watch.wasnt_me_mail_failed(db, user_id, app, **where)
        db.commit()
    except Exception:            # deliberate: the answer still says not_sent; the log has both
        db.rollback()
        log.exception("This wasn't me: the reset link was not sent (user %s), and its entry for "
                      "the administrators could not be written", user_id)
    return "not_sent"
