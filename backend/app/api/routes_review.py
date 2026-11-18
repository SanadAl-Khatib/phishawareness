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
* "Allow until" (Phase 7b, N191, N212, N213) - on a blocked entry
  (`blocked_country`) of an account the administrator reviews: the person may
  sign in from outside the trusted countries until a date of the
  organisation's own days. See allow_until.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, exists, or_, select, update
from sqlalchemy.orm import Session, aliased

from app.accounts import sessions, sign_in_watch, trusted_countries
from app.api import schemas as s
from app.api import two_step
from app.api.security import CurrentUser, require_roles
from app.db import models as m
from app.db.base import get_db
from app.mail import templates

router = APIRouter(prefix="/api/v1/review", tags=["review"])

K = m.SignInEventKind
LIST_MAX = 100
NOT_FOUND = "No such entry waits for your review."
_ADMINS = require_roles("org_admin")          # and the super administrator
# "Allow until" (Phase 7b, N191, N212, N213)
ALLOW_DAYS = 30                               # the furthest date, from the organisation's today
AT_ANY = "allow_any"                          # the step-up's `at` for "all countries" (closed)
OWN_ENTRY = "Nobody approves their own sign-in - another administrator must."
BAD_DATE = "Pick a date from today to 30 days from now, by your organisation's own days."
ALLOWED = "You may sign in from outside the countries your organisation trusts"
WIDER_ADMIN = "An account may sign in from more countries than it was stopped from"
_ALLOW_REFUSALS = {
    **s.refusals(401, 404, 503),
    403: {"model": s.ErrorOrStepRefused,
          "description": "Not allowed - your own entry (nobody approves themselves) - or, for `any`, the "
                         "code is not right (`wrong_code`): nothing was kept."},
    429: {"model": s.ErrorOrStepRefused,
          "description": "Too many wrong codes for YOUR account (`locked`, with `until`)."},
}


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
         "kind": row.kind.value, "high": row.kind in sign_in_watch.HIGH_RISK, "app": row.app.value,
         "browser": row.ua_family, "network": row.ip_prefix, "at": row.created_at, "count": row.count,
         "reviewed_at": row.reviewed_at, "reviewed_by": row.reviewed_by, "note": row.review_note}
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


def _day(day: date) -> str:
    return f"{day.day} {day.strftime('%B %Y')}"


def _others(db: Session, tenant_id: str | None, giver_id: str, person_id: str) -> list[str]:
    """N213: the organisation's other active administrators and the super
    administrator - never the one who gave it, and never the person it is for
    (an organisation administrator's own entry, allowed by the super
    administrator: they have the owner's notice - N333)."""
    u = m.User
    admins = [] if tenant_id is None else db.execute(select(u.email).where(
        u.tenant_id == tenant_id, u.role == m.UserRole.org_admin, u.status == m.UserStatus.active,
        u.id != giver_id, u.id != person_id).order_by(u.email)).scalars().all()
    supers = db.execute(select(u.email).where(
        u.role == m.UserRole.super_admin, u.status == m.UserStatus.active, u.id != giver_id)
        .order_by(u.email)).scalars().all()
    return [*admins, *supers]


@router.post("/{entry_id}/allow", response_model=s.AllowDone, responses=_ALLOW_REFUSALS)
def allow_until(entry_id: str, body: s.AllowIn, user: CurrentUser = Depends(_ADMINS),
                db: Session = Depends(get_db)):
    """"Allow until" on a blocked entry: the person may sign in from outside
    the trusted countries - `these` that were outside at the entry, `chosen`
    ones, or `any` (with YOUR code) - until the end of `until` in the
    organisation's time zone. One transaction: the allowance, the entry
    marked reviewed (if it was not: a review given stays), the record; then
    the owner is emailed, and - when it is wider than the entry - the other
    administrators too. Only a blocked entry of an account you review (404
    otherwise); nobody approves themselves (403)."""
    e, u = m.SignInEvent, m.User
    owner = db.execute(select(e.user_id).where(e.id == entry_id, e.listed_at.is_not(None))).scalar()
    if owner is not None and owner == user.id:
        raise HTTPException(403, OWN_ENTRY)
    found = db.execute(select(e, u).join(u, u.id == e.user_id).where(
        e.id == entry_id, e.listed_at.is_not(None), e.kind == K.blocked_country, _theirs(user))).first()
    if found is None:
        raise HTTPException(404, NOT_FOUND)
    entry, person = found
    zone = trusted_countries.stored(db, person.tenant_id).time_zone or "UTC"
    now = sessions._now()
    today = now.astimezone(ZoneInfo(zone)).date()
    if not today <= body.until <= today + timedelta(days=ALLOW_DAYS):
        raise HTTPException(422, BAD_DATE)
    outside = list((entry.detail or {}).get("outside") or ())
    scope = m.AllowanceScope.any if body.scope == "any" else m.AllowanceScope.listed
    codes = None if body.scope == "any" else outside if body.scope == "these" else list(body.countries)
    until = trusted_countries.end_of_day(zone, datetime.combine(body.until, time(12), tzinfo=ZoneInfo(zone)))
    wider = codes is None or not set(codes) <= set(outside)
    note = (body.note or "").strip() or None
    allowance_id, refusal, mails = str(uuid.uuid4()), None, []
    with two_step.short_wait(db):
        sessions.lock_person(db, user.id)                  # the giver's row: a step-up counts there
        if scope == m.AllowanceScope.any:
            refusal, _ = two_step.step_up(db, user, body.code or "", AT_ANY, account=person.email)
        if refusal is None:
            db.add(m.SignInAllowance(id=allowance_id, user_id=person.id, scope=scope, countries=codes,
                                     until=until, granted_by=user.email, created_at=now, event_id=entry.id))
            db.execute(update(e).where(e.id == entry.id, e.reviewed_at.is_(None))
                       .values(reviewed_at=now, reviewed_by=user.email, review_note=note)
                       .execution_options(synchronize_session=False))
            db.add(m.AuditLog(tenant_id=person.tenant_id, actor=user.email, action="sign_in_allowed",
                              detail={"account": person.email, "scope": scope.value, "countries": codes,
                                      "until": body.until.isoformat(), "note": note is not None}))
            where = "any country" if codes is None else trusted_countries.names(codes)
            day = _day(body.until)
            mails = [templates.security_notice(person.email, headline=ALLOWED, facts=[
                ("Allowed", f"from {where} until the end of {day}"), ("Allowed by", user.email)])]
            if wider:
                said = f"{user.email} allowed {person.email} to sign in from {where} until the end of {day}"
                mails += [templates.admin_alert(to, headline=WIDER_ADMIN, facts=[
                    ("Account", person.email), ("What", said),
                    ("Stopped from", trusted_countries.names(outside))])
                    for to in _others(db, person.tenant_id, user.id, person.id)]
    db.commit()                                            # a counted miss stays counted
    if refusal is not None:
        raise two_step.refuse(refusal)
    two_step.notify(*mails)
    return {"status": "allowed", "allowance": {"id": allowance_id, "scope": scope.value, "countries": codes,
                                               "until": until, "granted_by": user.email}}
