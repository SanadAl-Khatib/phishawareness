"""The administrators' "To review" list (Phase 7a; design calls N20, N43-N45 and
the user's Gate 1 answers Q2, Q4 (a)): what the sign-in watch put on the list
(listed_at) and nobody has reviewed yet, about the accounts the asking
administrator looks after.

* Who sees an entry: whoever is told of that account's high-risk events
  (sign_in_watch.admins_to_tell, turned around) - an organisation
  administrator: their organisation's accounts but their own; the super
  administrator: the organisation administrators' own, and every account of an
  organisation with no other active organisation administrator. A super
  administrator's own entries are nobody's (there is one).
* GET: the open entries, or (state=reviewed) the reviewed ones, of the last
  sign_in_watch.LOOK_BACK - newest LIST_MAX. `high`: the Q2 kinds.
* Reviewed - with an optional note: off the list, by whom and when, once; on
  the record in the account's organisation.
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, exists, or_, select, update
from sqlalchemy.orm import Session, aliased

from app.accounts import sessions, sign_in_watch
from app.api import schemas as s
from app.api import two_step
from app.api.security import CurrentUser, require_roles
from app.db import models as m
from app.db.base import get_db

router = APIRouter(prefix="/api/v1/review", tags=["review"])

K = m.SignInEventKind
LIST_MAX = 100
HIGH = frozenset({K.copied_device, K.code_lock, K.different_browser, K.network_code_failed, K.wasnt_me})
NOT_FOUND = "No such entry waits for your review."
_ADMINS = require_roles("org_admin")          # and the super administrator


def _theirs(user: CurrentUser):
    """The accounts whose entries `user` reviews."""
    u = m.User
    if user.role == m.UserRole.super_admin.value:
        other = aliased(m.User)
        administered = exists(select(other.id).where(
            other.tenant_id == u.tenant_id, other.role == m.UserRole.org_admin,
            other.status == m.UserStatus.active, other.id != u.id))
        return and_(u.role != m.UserRole.super_admin, or_(u.role == m.UserRole.org_admin, ~administered))
    return and_(u.tenant_id == user.tenant_id, u.id != user.id)


@router.get("", response_model=s.ReviewList, responses=s.refusals(401, 403))
def review_list(state: Literal["open", "reviewed"] = "open", user: CurrentUser = Depends(_ADMINS),
                db: Session = Depends(get_db)):
    """The entries that wait for review - or those reviewed - newest first."""
    e, u, t = m.SignInEvent, m.User, m.Tenant
    q = (select(e, u.email, u.role, t.name).join(u, u.id == e.user_id).outerjoin(t, t.id == u.tenant_id)
         .where(e.listed_at.is_not(None), e.created_at >= sessions._now() - sign_in_watch.LOOK_BACK,
                e.reviewed_at.is_(None) if state == "open" else e.reviewed_at.is_not(None), _theirs(user))
         .order_by(e.created_at.desc()).limit(LIST_MAX))
    return {"entries": [
        {"id": row.id, "account": email, "role": role.value, "organisation": organisation,
         "kind": row.kind.value, "high": row.kind in HIGH, "app": row.app.value, "browser": row.ua_family,
         "network": row.ip_prefix, "at": row.created_at, "count": row.count, "reviewed_at": row.reviewed_at,
         "reviewed_by": row.reviewed_by, "note": row.review_note}
        for row, email, role, organisation in db.execute(q)]}


@router.post("/{entry_id}/reviewed", response_model=s.ReviewDone, responses=s.refusals(401, 403, 404, 503))
def mark_reviewed(entry_id: str, body: s.ReviewIn, user: CurrentUser = Depends(_ADMINS),
                  db: Session = Depends(get_db)):
    """An administrator looked at the entry (and may say what they found)."""
    e, u = m.SignInEvent, m.User
    note = (body.note or "").strip() or None
    with two_step.short_wait(db):
        found = db.execute(select(e.kind, u.email, u.tenant_id).join(u, u.id == e.user_id).where(
            e.id == entry_id, e.listed_at.is_not(None), _theirs(user))).first()
        done = found is not None and db.execute(
            update(e).where(e.id == entry_id, e.reviewed_at.is_(None))
            .values(reviewed_at=sessions._now(), reviewed_by=user.email, review_note=note)
            .execution_options(synchronize_session=False)).rowcount == 1
        if not done:
            raise HTTPException(404, NOT_FOUND)
        kind, email, tenant_id = found
        db.add(m.AuditLog(tenant_id=tenant_id, actor=user.email, action="sign_in_reviewed",
                          detail={"account": email, "kind": K(kind).value, "note": note is not None}))
    db.commit()
    return {"status": "reviewed"}
