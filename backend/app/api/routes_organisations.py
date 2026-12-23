"""Organisations - the super administrator's screen (Phase 5b-1, audit N6,
decision G). Until now only the dev-only sample-data seed could create an
organisation, so a production install had no way in.

* list: every organisation with its active accounts, pending invitations and
  active people;
* create {name, admin_email, code}: the organisation and the invitation of its
  first organisation administrator, as one unit - saved, then the invitation
  is emailed; if it cannot be sent, both are taken back (nothing half-made).
  `code`: the super administrator's own authenticator's, as every invitation
  needs one.
No rename or delete here: removing an organisation destroys its history.
"""
from __future__ import annotations

import unicodedata

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.accounts import links
from app.api import schemas as s
from app.api import two_step
from app.api.addresses import account_address, add_account
from app.api.mail_errors import require_mail, send_or_undo, written
from app.api.manage.common import _audit
from app.api.security import CurrentUser, require_roles
from app.db import models as m
from app.db.base import get_db
from app.mail import mailer, templates

router = APIRouter(prefix="/api/v1/organisations", tags=["organisations"])

_SUPER_ADMIN = require_roles()        # super_admin only


def _counts(db: Session) -> dict[str, dict[str, int]]:
    """Per organisation: active accounts, pending invitations, active people."""
    def accounts(status):
        return dict(db.query(m.User.tenant_id, func.count(m.User.id))
                    .filter(m.User.status == status).group_by(m.User.tenant_id).all())
    people = dict(db.query(m.Employee.tenant_id, func.count(m.Employee.id))
                  .filter(m.Employee.active.is_(True)).group_by(m.Employee.tenant_id).all())
    return {"users": accounts(m.UserStatus.active), "invited": accounts(m.UserStatus.invited),
            "employees": people}


def _name_key(name: str) -> str:
    """How organisation names are compared: NFKC, case-folded, runs of spaces
    as one - in Python, because SQLite's lower() folds only ASCII (review
    CR-L3: the same non-English name could be created twice)."""
    return " ".join(unicodedata.normalize("NFKC", name).casefold().split())


def _out(tenant: m.Tenant, counts: dict) -> dict:
    return {"id": tenant.id, "name": tenant.name, "created_at": tenant.created_at,
            **{key: counts[key].get(tenant.id, 0) for key in ("users", "invited", "employees")}}


@router.get("", response_model=list[s.OrganisationOut], responses=s.refusals(401, 403))
def list_organisations(db: Session = Depends(get_db), user: CurrentUser = Depends(_SUPER_ADMIN)):
    counts = _counts(db)
    return [_out(t, counts) for t in db.query(m.Tenant).order_by(func.lower(m.Tenant.name))]


@router.post("", response_model=s.OrganisationCreated, status_code=201,
             responses=s.own_code_refusals(409, 500, 502))
def create_organisation(body: s.OrganisationCreate, db: Session = Depends(get_db),
                        user: CurrentUser = Depends(_SUPER_ADMIN)):
    """Make an organisation and invite its first administrator. `code`: the
    code YOUR authenticator shows now (a wrong one counts on your account);
    refused for anything else, it is not used."""
    try:
        email = account_address(body.admin_email)
    except mailer.InvalidMail:
        raise HTTPException(422, "Enter a valid email address for the administrator.") from None
    key = _name_key(body.name)
    detail = {"name": body.name, "admin_email": email}
    said = {"what": "The administrator's invitation", "undone": "Nothing was created."}
    require_mail(**said)
    with two_step.own_code(db, user) as ask:
        if any(_name_key(name) == key for (name,) in db.query(m.Tenant.name)):
            raise HTTPException(409, "An organisation with that name already exists.")
        if db.query(m.User.id).filter(func.lower(m.User.email) == email).first():
            raise HTTPException(409, "That address already has an account.")
        ask(body.code, "create_organisation", **detail)
        tenant = m.Tenant(name=body.name)
        db.add(tenant)
        db.flush()
        admin = m.User(tenant_id=tenant.id, email=email, role=m.UserRole.org_admin,
                       status=m.UserStatus.invited)
        add_account(db, admin)           # taken meanwhile: 409 (the organisation goes too)
        token, _link = links.issue(db, admin, m.LinkPurpose.invite, created_by=user.email)
        _audit(db, tenant.id, user.email, "create_organisation", detail)
        # the mail and the undo need nothing from the database after the commit
        tenant_id, admin_id = tenant.id, admin.id
        mail = written(lambda: templates.invite(
            email, org_name=body.name, role="org_admin", link=links.url(token),
            expires_hours=links.TTL_HOURS[m.LinkPurpose.invite]), **said)
    # committed (own_code): saved first, no transaction while mail is sent

    def undo(db: Session) -> bool:       # never once its administrator has set up
        gone = (db.query(m.User)
                .filter(m.User.id == admin_id, m.User.status == m.UserStatus.invited,
                        m.User.password_hash.is_(None))
                .delete(synchronize_session=False))
        if not gone:
            return False
        db.query(m.AuditLog).filter_by(tenant_id=tenant_id).delete(synchronize_session=False)
        db.query(m.Tenant).filter_by(id=tenant_id).delete(synchronize_session=False)
        _audit(db, None, user.email, "organisation_mail_failed", detail)
        return True
    where = send_or_undo(db, mail, undo, **said, ref=f"organisation {tenant_id}, account {admin_id}")
    return {**_out(db.get(m.Tenant, tenant_id), _counts(db)), "outbox": where != "smtp"}
