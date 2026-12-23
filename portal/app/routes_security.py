"""An employee's own Security page (Phase 7a; design calls N9, N11, N17, N38-N40 - the
backend's api/routes_security.py, for the portal): what signed in to their account,
from where, what the sign-in watch noticed - and what they can do about it. Their own
account only, through the usual employee checks (the browser and the network ones
too).

* GET: the running sign-in (an employee has one at a time - this one), the
  unfinished ones (the password typed, the code not yet), the devices of the last
  sign_in_watch.LOOK_BACK, the completed sign-ins of that time (and why each ended),
  the sign-in watch's events - each with where its network is, as the Activity list
  says it (Phase 7b, N410: sign_in_watch.where_from) - and - a list of their own, so
  they never crowd those out - the wrong passwords typed for the account, per minute:
  the newest LIST_MAX of each. Ids are row ids, never a token or a hash.
* End an unfinished sign-in (`ended_by_owner`); forget a device (its next sign-in
  is a new device again). This sign-in ends by signing out.
No code of their own is asked (N11): these only take access away - and an owner whose
phone was stolen may have none. From a network the session has not used they wait for
the employee's code as every request does (N19; the user's Gate 2 answer A2 withdrew
N126): an employee without the phone there signs out and in again with a recovery
code, or asks an administrator.
"""
from __future__ import annotations

import logging
from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import models as m
from app import sessions, two_step
from app.accounts import links, sign_in_watch
from app.db import get_db
from app.mail import mailer, templates
from app.security import RESET_BY_OWNER, clear_session_cookies, short_wait, signed_employee
from app.timeutil import as_utc

router = APIRouter(prefix="/api/portal/security", tags=["security"])
log = logging.getLogger(__name__)

LIST_MAX = 100
NOT_FOUND = "No such sign-in or device of yours is still there."
THIS_SIGN_IN = "That is this sign-in - sign out to end it."


def _at(value) -> str | None:
    return as_utc(value).isoformat() if value is not None else None


@router.get("")
def security_page(signed=Depends(signed_employee), db: Session = Depends(get_db)):
    """What signed in to this account, from where, and what was noticed."""
    user, this = signed
    now = sessions._now()
    since = now - sign_in_watch.LOOK_BACK
    s, d, e = m.PortalSession, m.PortalDevice, m.PortalSignInEvent
    devices = db.execute(select(d).where(d.user_id == user.id, d.last_seen_at >= since)
                         .order_by(d.last_seen_at.desc()).limit(LIST_MAX)).scalars()
    sign_ins = db.execute(select(s).where(s.kind == sessions.EMPLOYEE, s.subject == user.id,
                                          s.stage == sessions.ACTIVE, s.created_at >= since)
                          .order_by(s.created_at.desc()).limit(LIST_MAX)).scalars()
    events = db.execute(select(e).where(e.user_id == user.id, e.kind.in_(sign_in_watch.EVENT_KINDS),
                                        e.created_at >= since)
                        .order_by(e.created_at.desc()).limit(LIST_MAX)).scalars()
    wrong = db.execute(select(e).where(e.user_id == user.id, e.kind == sign_in_watch.WRONG_PASSWORD_KIND,
                                       e.created_at >= since)
                       .order_by(e.created_at.desc()).limit(LIST_MAX)).scalars()
    unfinished = sessions.live(db, sessions.EMPLOYEE, user.id, sessions.UNFINISHED, now=now)
    # an `unfinished` event whose sign-in can still be completed is waiting for its code,
    # not stopped (Gate 2, G2-F 2): read from that sign-in's own state now - one gone has stopped
    waiting = {row.id for row in unfinished}
    return {
        "sessions": [{"id": row.id, "this_one": row.id == this.id, "browser": row.ua_family,
                      "network": row.ip_prefix, "signed_in_at": _at(row.created_at),
                      "last_seen_at": _at(row.last_seen_at)}
                     for row in sessions.live(db, sessions.EMPLOYEE, user.id, sessions.ACTIVE_ONLY, now=now)],
        "unfinished": [{"id": row.id, "browser": row.ua_family, "network": row.ip_prefix,
                        "started_at": _at(row.created_at)}
                       for row in unfinished],
        "devices": [{"id": row.id, "browser": row.ua_family, "network": row.ip_prefix,
                     "first_seen_at": _at(row.first_seen_at), "last_seen_at": _at(row.last_seen_at)}
                    for row in devices],
        "sign_ins": [{"browser": row.ua_family, "network": row.ip_prefix, "at": _at(row.created_at),
                      "ended": sessions.why_ended(row, now)} for row in sign_ins],
        "events": [{"kind": row.kind, "browser": row.ua_family, "network": row.ip_prefix,
                    "at": _at(row.created_at), "count": row.count,
                    "waiting": row.kind == sign_in_watch.UNFINISHED_KIND and row.session_id in waiting,
                    "country": sign_in_watch.where_from(row),                 # Phase 7b: where it was (N410)
                    "how": sign_in_watch.how(row)}                            # W1 (N508): how it came about
                   for row in events],
        "wrong_passwords": [{"browser": row.ua_family, "network": row.ip_prefix, "at": _at(row.created_at),
                             "count": row.count} for row in wrong],
    }


@router.post("/sessions/{session_id}/end")
def end_sign_in(session_id: str, signed=Depends(signed_employee), db: Session = Depends(get_db)):
    """End one of this account's other sign-ins - an unfinished one (an
    employee has one running sign-in at a time: this one)."""
    user, this = signed
    if session_id == this.id:
        raise HTTPException(409, THIS_SIGN_IN)
    with short_wait(db):
        sessions.lock_subject(db, sessions.EMPLOYEE, user.id)
        row = db.execute(select(m.PortalSession).where(m.PortalSession.id == session_id)
                         .execution_options(populate_existing=True)).scalar_one_or_none()
        if (row is None or row.kind != sessions.EMPLOYEE or row.subject != user.id
                or sessions.why_ended(row) is not None):
            raise HTTPException(404, NOT_FOUND)
        sessions.revoke(db, row.id, sessions.ENDED_BY_OWNER)
        two_step.record(db, user, "session_ended_by_owner", ip=this.ip, session_id=this.id, stage=row.stage)
    db.commit()
    return {"status": "ended"}


@router.post("/devices/{device_id}/forget")
def forget_device(device_id: str, signed=Depends(signed_employee), db: Session = Depends(get_db)):
    """Forget one of this account's devices: its next sign-in is a new device."""
    user, this = signed
    with short_wait(db):
        row = db.get(m.PortalDevice, device_id)
        if row is None or row.user_id != user.id:
            raise HTTPException(404, NOT_FOUND)
        two_step.record(db, user, "device_forgotten", ip=this.ip, session_id=this.id, browser=row.ua_family)
        sign_in_watch.device_forgotten(db, user.id, row)
        db.delete(row)
    db.commit()
    return {"status": "forgotten"}


@router.post("/wasnt-me")
def wasnt_me(response: Response, signed=Depends(signed_employee), db: Session = Depends(get_db)):
    """A sign-in to this account wasn't its owner (N9, N41, Q3): take every
    way in away - every sign-in and unfinished sign-in ends (`reported`), the
    password stops working (RESET_BY_OWNER), every device is forgotten, the
    unused recovery codes are cancelled, earlier reset links stop working -
    and send the owner a one-hour link to choose a new password. The
    authenticator app stays (Q3). High risk: on the administrators' list and,
    through PhishAwareness, told to them; the owner is told; on the record.
    One transaction; mailed only after the commit - the reset link in the
    request (FX27, N128): the answer says whether it went (`link`: "sent" /
    "not_sent"); the report stands either way, and a link not sent is on the
    administrators' list (`wasnt_me_mail_failed`) and in the log."""
    user, this = signed
    where = {"session_id": this.id, "family": this.ua_family, "network": this.ip_prefix}
    with short_wait(db):
        ended = sessions.revoke_all(db, sessions.EMPLOYEE, user.id, sessions.REPORTED)   # the person's lock
        user.password_hash = RESET_BY_OWNER
        forgotten = db.execute(delete(m.PortalDevice).where(m.PortalDevice.user_id == user.id)
                               .execution_options(synchronize_session=False)).rowcount
        cancelled = db.execute(delete(m.PortalRecoveryCode).where(m.PortalRecoveryCode.user_id == user.id,
                                                                  m.PortalRecoveryCode.used_at.is_(None))
                               .execution_options(synchronize_session=False)).rowcount
        links.revoke(db, user.email, m.LINK_RESET)
        token, _link = links.issue(db, user.email, m.LINK_RESET, user_id=user.id)
        notices = sign_in_watch.wasnt_me(db, user, this)
        two_step.record(db, user, "wasnt_me", ip=this.ip, session_id=this.id, sessions_ended=ended,
                        devices_forgotten=forgotten, recovery_codes_cancelled=cancelled)
    db.commit()
    link = _send_link(db, lambda: templates.password_reset(
        user.email, link=links.url(token), expires_hours=links.TTL_HOURS[m.LINK_RESET],
        set_aside=True,                  # not "the password stays" (D1)
        reason="wasnt_me"),              # its opening says why (G2-F 4)
        user.id, where)
    two_step.notify(*notices)
    clear_session_cookies(response, sessions.EMPLOYEE)
    return {"status": "reported", "link": link}


def _send_link(db: Session, write: Callable[[], mailer.Mail], user_id: str, where: dict) -> str:
    """Send the reset link now (the report is committed and stands either
    way): "sent", or "not_sent" - logged and on the administrators' list. The
    email is written here too: a PORTAL_URL that the templates refuse is one
    more reason why it was not sent (N3842)."""
    try:
        mailer.send(write())
        return "sent"
    except Exception as exc:     # deliberate: whatever broke, the report stands - the answer says so
        log.error("This wasn't me: the reset link was not sent (employee %s) - %s: %s", user_id,
                  type(exc).__name__, exc)
    try:
        sign_in_watch.wasnt_me_mail_failed(db, user_id, **where)
        db.commit()
    except Exception:            # deliberate: the answer still says not_sent; the log has both
        db.rollback()
        log.exception("This wasn't me: the reset link was not sent (employee %s), and its entry for "
                      "the administrators could not be written", user_id)
    return "not_sent"
