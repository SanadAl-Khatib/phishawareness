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
from app.api.mail_errors import mail_failure
from app.api.manage.common import _audit
from app.db import models as m
from app.db.base import get_db
from app.mail import mailer, templates

router = APIRouter(prefix="/api/v1/setup", tags=["setup"])

ACTOR = "setup-code"


@router.get("/status", response_model=s.SetupStatus)
def setup_status(db: Session = Depends(get_db)):
    return {"needed": setup.is_needed(db)}


@router.post("", status_code=202, response_model=s.SetupStarted)
def start_setup(body: s.SetupStart, db: Session = Depends(get_db)):
    """The code + the super administrator's address: an invited account and a
    setup link by email. Sending it again replaces the pending address."""
    try:
        code = setup.check(db, body.code)
    except setup.SetupClosed:
        raise HTTPException(404, "Not Found") from None
    except setup.WrongCode:
        raise HTTPException(403, "That code is not right - check the server console.") from None
    try:
        email = mailer.check_address(body.email).lower()
    except mailer.InvalidMail:
        raise HTTPException(422, "Enter a valid email address.") from None
    pending = [u for u in db.query(m.User).filter(m.User.role == m.UserRole.super_admin,
                                                  m.User.status == m.UserStatus.invited)]
    taken = db.query(m.User).filter(func.lower(m.User.email) == email).one_or_none()
    if taken is not None and taken not in pending:
        raise HTTPException(409, "That address already has an account.")
    for user in pending:                 # a typo in the address: start again
        db.delete(user)
    db.flush()
    user = m.User(tenant_id=None, email=email, role=m.UserRole.super_admin,
                  status=m.UserStatus.invited)
    db.add(user)
    db.flush()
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
    mail = templates.setup_confirmation(email, link=links.url(token), expires_hours=hours)
    db.commit()                          # saved first: no transaction while mail is sent
    try:
        where = mailer.send(mail)
    except mailer.MailError as exc:
        db.query(m.User).filter_by(id=user_id).delete(synchronize_session=False)
        _audit(db, None, ACTOR, "setup_mail_failed", {"email": email})
        db.commit()
        raise mail_failure(exc, "The confirmation email", "Nothing was created.") from None
    return {"sent_to": email, "expires_hours": hours, "outbox": where != "smtp"}
