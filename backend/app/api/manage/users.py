"""Manage -> Users: console accounts. Admins only.

Accounts are INVITED (Phase 5b-1, decision H): the person chooses their own
password through the emailed link - nothing here sets, shows or returns a
password. Who may manage whom (audit N7): an organisation administrator
invites, changes and removes operators and department viewers; organisation
administrators are the super administrator's (so an organisation
administrator cannot demote or remove themselves either; the super
administrator belongs to no organisation and is never listed here).
Every invitation is saved first and emailed after (no transaction while the
mail server is talked to); if it cannot be sent, it is taken back
(app/api/mail_errors.py send_or_undo). A new one needs a code of the
administrator's own authenticator, as a reset of two-step sign-in does: a
stolen session must not make itself an account, nor raise one it has - a
higher role needs the code too (N4000), a lower one or a department does not.
An invitation sent AGAIN needs none, nor does a password reset: both go to an
address the account already has.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.accounts import links, mfa, sessions
from app.api import schemas as s
from app.api import two_step
from app.api.addresses import account_address, add_account
from app.api.mail_errors import require_mail, send_or_undo, written
from app.api.manage.common import _ADMIN, _audit, _require_tenant
from app.api.security import RESET_BY_OWNER, CurrentUser, enforce_tenant, served_department
from app.db import models as m
from app.db.base import get_db
from app.mail import mailer, templates

router = APIRouter()

_ORG_ADMINS_ARE_THE_SUPER_ADMINS = (
    "Only the super administrator can invite, change or remove organisation administrators.")
_RAISE_NEEDS_A_CODE = ("A higher role needs the code your own authenticator app shows now. "
                       "Nothing was changed.")


# ============================================================
# Users (console accounts)
# ============================================================
def _user_out(u, two_step: bool = False) -> s.UserOut:
    return s.UserOut(id=u.id, email=u.email, two_step=two_step,
                     role=u.role.value if hasattr(u.role, "value") else u.role,
                     department_scope=u.department_scope, created_at=u.created_at,
                     status=u.status.value, confirmed=u.confirmed_at is not None)


def _may_manage(actor: CurrentUser, target: m.User) -> None:
    """N7: an organisation administrator's account is the super administrator's."""
    if target.role == m.UserRole.org_admin and not actor.is_super_admin:
        raise HTTPException(403, _ORG_ADMINS_ARE_THE_SUPER_ADMINS)


def _may_grant(actor: CurrentUser, role: str) -> None:
    if role == "super_admin":
        raise HTTPException(403, "super_admin accounts cannot be created or granted here")
    if role == "org_admin" and not actor.is_super_admin:
        raise HTTPException(403, _ORG_ADMINS_ARE_THE_SUPER_ADMINS)


def _department(value: str | None) -> str | None:
    """A department name as stored: no stray spaces; blank means none (a
    department viewer must have one - blank would mean "every department")."""
    return (value or "").strip() or None


def _target(db: Session, tenant_id: str, user_id: str) -> m.User:
    u = db.query(m.User).filter_by(tenant_id=tenant_id, id=user_id).first()
    if not u:
        raise HTTPException(404, "user not found")
    return u


def _lock_both(db: Session, actor: CurrentUser, target: m.User) -> None:
    """The rows of who changes an account and of the account, always in this
    order: two administrators changing each other cannot deadlock."""
    for person in sorted({actor.id, target.id}):
        sessions.lock_person(db, person)


def _link_taker(link_id: str, tenant_id: str, actor: str, action: str, email: str):
    """The undo of a new link whose email failed: the link goes (unless it was
    used meanwhile - the email arrived after all) and the failure is on the
    record (review CR-L5)."""
    def undo(db: Session) -> bool:
        gone = (db.query(m.AccountLink)
                .filter(m.AccountLink.id == link_id, m.AccountLink.used_at.is_(None))
                .delete(synchronize_session=False))
        if gone:
            _audit(db, tenant_id, actor, action, {"email": email})
        return bool(gone)
    return undo


def _invitation(db: Session, u: m.User, token: str) -> mailer.Mail:
    tenant = db.get(m.Tenant, u.tenant_id)
    return templates.invite(u.email, org_name=tenant.name, role=u.role.value,
                            link=links.url(token),
                            expires_hours=links.TTL_HOURS[m.LinkPurpose.invite])


@router.get("/users", response_model=list[s.UserOut], responses=s.refusals(401, 403, 404))
def list_users(tenant_id: str, db: Session = Depends(get_db),
               user: CurrentUser = Depends(_ADMIN)):
    enforce_tenant(user, tenant_id)
    _require_tenant(db, tenant_id)
    users = db.query(m.User).filter_by(tenant_id=tenant_id).order_by(m.User.email).all()
    set_up = mfa.set_up_ids(db, [u.id for u in users])      # the one definition (review C4)
    return [_user_out(u, u.id in set_up) for u in users]


@router.post("/users", response_model=s.UserInvited, status_code=201,
             responses=s.own_code_refusals(404, 409, 500, 502))
def invite_user(tenant_id: str, body: s.UserInvite,
                db: Session = Depends(get_db), user: CurrentUser = Depends(_ADMIN)):
    """Invite somebody. `code`: the code YOUR authenticator shows now (a wrong
    one counts on your account); refused for anything else, it is not used."""
    enforce_tenant(user, tenant_id)
    _require_tenant(db, tenant_id)
    _may_grant(user, body.role)
    scope = _department(body.department_scope)
    if body.role == "dept_viewer" and not scope:
        raise HTTPException(422, "dept_viewer requires a department_scope")
    try:
        email = account_address(body.email)
    except mailer.InvalidMail:
        raise HTTPException(422, "Enter a valid email address.") from None
    said = {"what": "The invitation", "undone": "Nothing was created."}
    require_mail(**said)
    with two_step.own_code(db, user) as ask:
        if db.query(m.User.id).filter(func.lower(m.User.email) == email).first():
            raise HTTPException(409, "That address already has an account.")
        ask(body.code, "invite_user", organisation=tenant_id, email=email)
        u = m.User(tenant_id=tenant_id, email=email, role=m.UserRole(body.role),
                   department_scope=scope, status=m.UserStatus.invited)
        add_account(db, u)               # taken meanwhile: 409
        token, _link = links.issue(db, u, m.LinkPurpose.invite, created_by=user.email)
        _audit(db, tenant_id, user.email, "invite_user", {"email": email, "role": body.role})
        # the mail and the undo need nothing from the database after the commit,
        # so no transaction can be open while the mail server is talked to
        mail, user_id = written(lambda: _invitation(db, u, token), **said), u.id
    # committed (own_code): saved first, no transaction while mail is sent

    def undo(db: Session) -> bool:       # never an account someone has set up meanwhile
        gone = (db.query(m.User)
                .filter(m.User.id == user_id, m.User.status == m.UserStatus.invited,
                        m.User.password_hash.is_(None))
                .delete(synchronize_session=False))
        if gone:
            _audit(db, tenant_id, user.email, "invite_mail_failed", {"email": email})
        return bool(gone)
    where = send_or_undo(db, mail, undo, **said, ref=f"account {user_id}")
    db.refresh(u)
    return s.UserInvited(**_user_out(u).model_dump(), outbox=where != "smtp")


@router.post("/users/{user_id}/resend-invite", response_model=s.LinkSent,
             responses=s.refusals(401, 403, 404, 409, 500, 502, 503))
def resend_invite(tenant_id: str, user_id: str,
                  db: Session = Depends(get_db), user: CurrentUser = Depends(_ADMIN)):
    """A new invitation link. The earlier one keeps working until the new one
    has been sent - a failed resend leaves the person's first email usable."""
    enforce_tenant(user, tenant_id)
    u = _target(db, tenant_id, user_id)
    _may_manage(user, u)
    if u.status != m.UserStatus.invited:
        raise HTTPException(409, "This account is already set up - send a password reset instead.")
    token, link = links.issue(db, u, m.LinkPurpose.invite, created_by=user.email,
                              revoke_earlier=False)
    link_id, link_at, email, user_ref = link.id, link.created_at, u.email, u.id
    said = {"what": "The invitation", "undone": "The earlier invitation still works."}
    mail = written(lambda: _invitation(db, u, token), **said)
    _audit(db, tenant_id, user.email, "resend_invite", {"email": email})
    db.commit()                          # saved first: no transaction while mail is sent
    where = send_or_undo(db, mail, _link_taker(link_id, tenant_id, user.email,
                                               "resend_invite_mail_failed", email),
                         **said, ref=f"account {user_ref}, link {link_id}")
    links.revoke(db, user_ref, m.LinkPurpose.invite, older_than=link_at)
    db.commit()
    return {"sent_to": email, "outbox": where != "smtp"}


@router.patch("/users/{user_id}", response_model=s.UserOut,
              responses=s.own_code_refusals(404))
def update_user(tenant_id: str, user_id: str, body: s.UserUpdate,
                db: Session = Depends(get_db), user: CurrentUser = Depends(_ADMIN)):
    """Change an account's role or its department. `code`: the code YOUR
    authenticator shows now, for a role that ranks above the account's present
    one (a wrong one counts on your account). For a lower or the same role, or
    a department alone, none is needed and none is looked at."""
    enforce_tenant(user, tenant_id)
    u = _target(db, tenant_id, user_id)
    with two_step.short_wait(db):
        _lock_both(db, user, u)
    with two_step.own_code(db, user) as ask:
        db.expire(u)                         # read again under its row: another administrator may just
        u = _target(db, tenant_id, user_id)  # have changed it, and what counts is the role it has now
        _may_manage(user, u)
        # the RESULT decides (review CR-M2): a viewer never ends up without a department
        role = body.role if body.role is not None else u.role.value
        scope = (_department(body.department_scope) if body.department_scope is not None
                 else u.department_scope)
        if role != u.role.value:
            _may_grant(user, role)
        if role == "dept_viewer" and not _department(scope):
            raise HTTPException(422, "dept_viewer requires a department_scope")
        detail = {"id": user_id, "email": u.email}       # who, and what changed from -> to
        if role != u.role.value:
            detail["role"] = [u.role.value, role]
            if s.ROLES_BY_RANK.index(role) > s.ROLES_BY_RANK.index(u.role.value):
                if body.code is None:
                    raise HTTPException(422, _RAISE_NEEDS_A_CODE)
                ask(body.code, "raise_role", organisation=tenant_id, **detail)
            # signed out everywhere: the next sign-in carries the new role (decision
            # "Sessions"); a new department applies at once without it
            sessions.revoke_all(db, u.id, sessions.ACCESS_CHANGED)
        if scope != u.department_scope:
            detail["department_scope"] = [u.department_scope, scope]
        if served_department(role, scope) != served_department(u.role.value, u.department_scope):
            # Campaign alerts' "seen" was of figures it is no longer served (N1504): its next look counts
            # all as new. The person's row first - a mark of theirs running now is stored before, or sees
            # the change
            sessions.lock_person(db, u.id)
            db.query(m.CampaignAlertsSeen).filter_by(user_id=u.id).delete(synchronize_session=False)
        u.role, u.department_scope = m.UserRole(role), scope
        _audit(db, tenant_id, user.email, "update_user", detail)
    db.refresh(u)                            # committed (own_code)
    return _user_out(u, mfa.is_set_up(db, u.id))


@router.delete("/users/{user_id}", responses=s.refusals(400, 401, 403, 404))
def delete_user(tenant_id: str, user_id: str,
                db: Session = Depends(get_db), user: CurrentUser = Depends(_ADMIN)):
    """Removes the account; its unused links go with it."""
    enforce_tenant(user, tenant_id)
    u = _target(db, tenant_id, user_id)
    if u.id == user.id:
        raise HTTPException(400, "you cannot delete your own account")
    _may_manage(user, u)
    gone = {"id": user_id, "email": u.email, "role": u.role.value, "status": u.status.value}
    db.delete(u)
    _audit(db, tenant_id, user.email, "delete_user", gone)     # whose account it was
    db.commit()
    return {"deleted": user_id}


@router.post("/users/{user_id}/reset-password", response_model=s.LinkSent,
             responses=s.refusals(401, 403, 404, 409, 500, 502, 503))
def reset_password(tenant_id: str, user_id: str,
                   db: Session = Depends(get_db), user: CurrentUser = Depends(_ADMIN)):
    """Email the account a 1-hour reset link; its password keeps working until
    the link is used (an account whose owner said "This wasn't me" has none:
    its email says so, N120). An earlier reset link keeps working until this
    one has been sent. A completed reset ends the account's sessions (every app)."""
    enforce_tenant(user, tenant_id)
    u = _target(db, tenant_id, user_id)
    _may_manage(user, u)
    if u.status != m.UserStatus.active:
        raise HTTPException(409, "Only an active account can reset its password - "
                                 "an invited one gets its invitation resent instead.")
    token, link = links.issue(db, u, m.LinkPurpose.reset, created_by=user.email,
                              revoke_earlier=False)
    link_id, link_at, email, user_ref = link.id, link.created_at, u.email, u.id
    said = {"what": "The reset email", "undone": "Any earlier reset link still works."}
    mail = written(lambda: templates.password_reset(
        email, link=links.url(token), expires_hours=links.TTL_HOURS[m.LinkPurpose.reset],
        set_aside=u.password_hash == RESET_BY_OWNER,   # N120
        reason="admin"), **said)                       # G2-F 4
    _audit(db, tenant_id, user.email, "send_reset_link", {"email": email})
    db.commit()                          # saved first: no transaction while mail is sent
    where = send_or_undo(db, mail, _link_taker(link_id, tenant_id, user.email,
                                               "reset_mail_failed", email),
                         **said, ref=f"account {user_ref}, link {link_id}")
    links.revoke(db, user_ref, m.LinkPurpose.reset, older_than=link_at)
    db.commit()
    return {"sent_to": email, "outbox": where != "smtp"}


SELF_RESET = "You cannot reset your own two-step sign-in."
NOTHING_TO_RESET = "This account has not set up two-step sign-in - there is nothing to reset."


@router.post("/users/{user_id}/reset-two-step", response_model=s.TwoStepReset,
             responses={**s.refusals(400, 401, 404, 409),
                        403: {"model": s.ErrorOrStepRefused,
                              "description": "Not allowed - or the code is not right "
                                             "(`wrong_code`): nothing was reset."},
                        429: {"model": s.ErrorOrStepRefused,
                              "description": "Too many wrong codes for YOUR account "
                                             "(`locked`, with `until`)."}})
def reset_two_step(tenant_id: str, user_id: str, body: s.CodeIn,
                   db: Session = Depends(get_db), user: CurrentUser = Depends(_ADMIN)):
    """Someone lost their authenticator and their recovery codes: their
    two-step sign-in is reset - the authenticator and the codes go, every
    sign-in of the account ends, its next sign-in sets it up again - and the
    account is told. `code`: the code YOUR authenticator shows now (a
    step-up: a session alone, left open or stolen, resets nobody); a wrong
    one counts on your account. Nobody resets themselves."""
    enforce_tenant(user, tenant_id)
    u = _target(db, tenant_id, user_id)
    if u.id == user.id:
        raise HTTPException(400, SELF_RESET)
    _may_manage(user, u)
    notice = None
    with two_step.short_wait(db):                # a busy database: 503, nothing done (review P2)
        _lock_both(db, user, u)
        if not mfa.is_set_up(db, u.id):
            raise HTTPException(409, NOTHING_TO_RESET)
        refusal, _ = two_step.step_up(db, user, body.code, "reset_two_step", id=u.id, email=u.email)
        if refusal is None:
            mfa.reset(db, u.id)
            sessions.revoke_all(db, u.id, sessions.ACCESS_CHANGED)
            _audit(db, tenant_id, user.email, "reset_two_step", {"id": u.id, "email": u.email})
            notice = two_step.reset_notice(u.email, user.email)
    db.commit()                                  # a counted miss stays counted
    if refusal is not None:
        raise two_step.refuse(refusal)
    two_step.notify(notice)
    return {"reset": user_id}
