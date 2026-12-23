"""First-run setup and super-administrator recovery (Phase 5b-1, audit N6):
the console's setup screen. No login - the one-time code printed on the server
console is the proof (app/accounts/setup.py). Answers 404 once the super
administrator is active and no recovery is open."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.accounts import links, setup
from app.api import schemas as s
from app.api.addresses import account_address, add_account
from app.api.mail_errors import send_or_undo, written
from app.api.manage.common import _audit
from app.db import models as m
from app.db.base import get_db
from app.logging_config import get_logger
from app.mail import mailer, templates

log = get_logger(__name__)

router = APIRouter(prefix="/api/v1/setup", tags=["setup"])

ACTOR = "setup-code"
WHAT = "The confirmation email"


@router.get("/status", response_model=s.SetupStatus, responses=s.refusals(429))
def setup_status(db: Session = Depends(get_db)):
    return {"needed": setup.is_needed(db)}


@router.post("", status_code=202, response_model=s.SetupStarted,
             responses=s.refusals(403, 404, 409, 429, 500, 502, 503))
def start_setup(body: s.SetupStart, db: Session = Depends(get_db)):
    """The code + the super administrator's address: an invited account and a
    setup link by email. Sending it again replaces the pending address."""
    try:
        code = setup.check(db, body.code)
    except setup.SetupClosed:
        if not setup.has_active_super_admin(db):     # needed, but no code is open
            log.warning("first-run setup was tried, but no setup code is open (there is no "
                        "active super administrator) - restart the server to print one")
            raise HTTPException(409, "No setup code is open - restart the server to print "
                                     "a new one on its console.") from None
        raise HTTPException(404, "Not Found") from None
    except setup.WrongCode:
        raise HTTPException(403, "That code is not right - check the server console.") from None
    try:
        email = account_address(body.email)
    except mailer.InvalidMail:
        raise HTTPException(422, "Enter a valid email address.") from None
    pending = [u for u in db.query(m.User).filter(m.User.role == m.UserRole.super_admin,
                                                  m.User.status == m.UserStatus.invited)]
    taken = db.query(m.User).filter(func.lower(m.User.email) == email).one_or_none()
    if taken is not None and taken not in pending:
        raise HTTPException(409, "That address already has an account.")
    replaced = bool(pending)
    for user in pending:                 # a typo in the address: start again
        db.delete(user)
    db.flush()
    user = m.User(tenant_id=None, email=email, role=m.UserRole.super_admin,
                  status=m.UserStatus.invited)
    add_account(db, user)                # taken meanwhile: 409
    purpose = code.purpose
    recovery = purpose == m.SetupPurpose.recovery
    # a recovery's link ends with its code (review SEC-M1)
    token, _link = links.issue(db, user, m.LinkPurpose.setup, created_by=ACTOR,
                               not_after=code.expires_at if recovery else None)
    started = "recovery_started" if recovery else "setup_started"
    _audit(db, None, ACTOR, started, {"email": email})
    # the mail and the undo need nothing from the database after the commit,
    # so no transaction can be open while the mail server is talked to
    user_id = user.id
    hours = setup.RECOVERY_HOURS if recovery else links.TTL_HOURS[m.LinkPurpose.setup]
    mail = written(lambda: templates.setup_confirmation(email, link=links.url(token), expires_hours=hours),
                   what=WHAT, undone="Nothing was created.")
    db.commit()                          # saved first: no transaction while mail is sent

    def undo(db: Session) -> bool:       # never once the account is set up
        gone = (db.query(m.User)
                .filter(m.User.id == user_id, m.User.status == m.UserStatus.invited,
                        m.User.password_hash.is_(None))
                .delete(synchronize_session=False))
        if gone:
            _audit(db, None, ACTOR, "setup_mail_failed", {"email": email})
        return bool(gone)
    undone = "Nothing was created." + (
        " The earlier setup email no longer works - send the code again." if replaced else "")
    where = send_or_undo(db, mail, undo, what=WHAT, undone=undone,
                         ref=f"account {user_id}")
    return {"sent_to": email, "expires_hours": hours, "outbox": where != "smtp"}
