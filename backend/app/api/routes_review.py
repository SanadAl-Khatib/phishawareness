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
* Remove (N191, N214): any administrator who reviews the person's entries
  removes an active allowance - from the next sign-in or request it lets
  nothing through; the owner is told. Each entry carries its active
  allowances in every state, and `state=allowed` lists the entries an
  allowance is active on - reviewed or not, whatever their age (the 90-day
  cleanup keeps such an entry while it is: accounts/upkeep.py).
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
from app.countries import NAMES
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
# an administrator's act, not the person's own (FX34, W3): no "If this was you"
ALLOWED_CLOSING = ("An administrator gave you this permission: there is nothing to do. If you did not ask "
                   "for it, tell an administrator of your organisation - they can remove it.")
WIDER_ADMIN = "An account may sign in from more countries than it was stopped from"
# what to do, and where: once allowed, the entry is on the Allowed list (FX34, W5) - no reset text
WIDER_FACT = ("What to do", "if it should not be, remove it: in the console, open To review, then "
                            "Allowed - it is on the account's stopped sign-in.")
# ... for a reader whose own lists do not show the account - a super administrator, when the account's
# organisation has its own administrators (_theirs): who can act (FX116, N632)
WIDER_FACT_ASK = ("What to do", "if it should not be, ask the administrators of the account's organisation "
                                "to remove it - they find it in the console under To review, then Allowed. "
                                "Your own lists do not show it.")
WIDER_CLOSING = ("The account's owner was told too. If you do not know why it was given, ask the "
                 "administrator who gave it. Open PhishAwareness yourself - type its address or use your "
                 "own bookmark, not a link in an email.")
# Remove (N191, N214)
NO_ALLOWANCE = "No such allowance is active for an account you review."
WITHDRAWN = "Your permission to sign in from outside the countries your organisation trusts was withdrawn"
WITHDRAWN_CLOSING = ("An administrator withdrew it: there is nothing to do. If you still need to sign in "
                     "from there, ask an administrator of your organisation.")
_ALLOW_REFUSALS = {
    **s.refusals(401, 404, 503),
    403: {"model": s.ErrorOrStepRefused,
          "description": "Not allowed - your own entry (nobody approves themselves) - or, for `any`, the "
                         "code is not right (`wrong_code`): nothing was kept."},
    429: {"model": s.ErrorOrStepRefused,
          "description": "Too many wrong codes for YOUR account (`locked`, with `until`)."},
}


def _supers_review():
    """The accounts whose entries a super administrator reviews - every
    super administrator alike: the organisation administrators', and every
    account of an organisation with no other active organisation
    administrator; never a super administrator's own."""
    u, other = m.User, aliased(m.User)
    administered = exists(select(other.id).where(
        other.tenant_id == u.tenant_id, other.role == m.UserRole.org_admin,
        other.status == m.UserStatus.active, other.id != u.id))
    return and_(u.role != m.UserRole.super_admin, or_(u.role == m.UserRole.org_admin, ~administered))


def _theirs(user: CurrentUser):
    """The accounts whose entries `user` reviews."""
    u = m.User
    if user.role == m.UserRole.super_admin.value:
        return _supers_review()
    return and_(u.tenant_id == user.tenant_id, u.id != user.id)


def _active(now: datetime):
    """An allowance still in force: not removed, `until` still to come."""
    a = m.SignInAllowance
    return and_(a.removed_at.is_(None), a.until > now)


def _allowance(row: m.SignInAllowance) -> dict:
    return {"id": row.id, "scope": m.AllowanceScope(row.scope).value, "countries": row.countries,
            "until": row.until, "granted_by": row.granted_by}


def _allowances(db: Session, entry_ids: list[str], now: datetime) -> dict[str, list[dict]]:
    """Each entry's active allowances, newest first (as the entries) - one
    read for the page."""
    a = m.SignInAllowance
    given: dict[str, list[dict]] = {}
    for row in db.execute(select(a).where(a.event_id.in_(entry_ids), _active(now))
                          .order_by(a.created_at.desc(), a.id)).scalars():
        given.setdefault(row.event_id, []).append(_allowance(row))
    return given


@router.get("", response_model=s.ReviewList, responses=s.refusals(401, 403))
def review_list(state: Literal["open", "reviewed", "allowed"] = "open", user: CurrentUser = Depends(_ADMINS),
                db: Session = Depends(get_db)):
    """The entries that wait for review - or those reviewed, or those an
    allowance is active on (N214) - newest first, each with its active
    allowances and its organisation's time zone as its setting holds it
    (FX66, N507: null - none, its days are UTC's; per entry, as a super
    administrator's list spans organisations)."""
    e, u, t, a, sc = m.SignInEvent, m.User, m.Tenant, m.SignInAllowance, m.SignInCountries
    now = sessions._now()
    # `allowed`: by the active allowances (a few rows), not by the 90 days - Remove stays in reach
    which = ((e.id.in_(select(a.event_id).where(_active(now))),)
             if state == "allowed" else
             (e.created_at >= now - sign_in_watch.LOOK_BACK,
              e.reviewed_at.is_(None) if state == "open" else e.reviewed_at.is_not(None)))
    q = (select(e, u.email, u.role, t.name, sc.time_zone).join(u, u.id == e.user_id)
         .outerjoin(t, t.id == u.tenant_id).outerjoin(sc, sc.tenant_id == u.tenant_id)
         .where(e.listed_at.is_not(None), _theirs(user), *which)
         .order_by(e.created_at.desc()).limit(LIST_MAX))
    rows = db.execute(q).all()
    given = _allowances(db, [row.id for row, *_ in rows], now)
    return {"entries": [
        {"id": row.id, "account": email, "role": role.value, "organisation": organisation,
         "kind": row.kind.value, "high": row.kind in sign_in_watch.HIGH_RISK, "app": row.app.value,
         "browser": row.ua_family, "network": row.ip_prefix, "at": row.created_at, "count": row.count,
         "reviewed_at": row.reviewed_at, "reviewed_by": row.reviewed_by, "note": row.review_note,
         "country": sign_in_watch.where_from(row), "allowances": given.get(row.id, []), "time_zone": zone,
         "how": sign_in_watch.how(row)}                                    # W1 (N508)
        for row, email, role, organisation, zone in rows]}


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


def _others(db: Session, tenant_id: str | None, giver_id: str, person_id: str) -> list[tuple[str, bool]]:
    """N213: the organisation's other active administrators and the super
    administrator - never the one who gave it, and never the person it is for
    (an organisation administrator's own entry, allowed by the super
    administrator: they have the owner's notice - N333). Each with whether
    their own lists show the person's entries (FX116, N632): an organisation
    administrator's always do; a super administrator's when the person is
    theirs to review (_supers_review)."""
    u = m.User
    admins = [] if tenant_id is None else db.execute(select(u.email).where(
        u.tenant_id == tenant_id, u.role == m.UserRole.org_admin, u.status == m.UserStatus.active,
        u.id != giver_id, u.id != person_id).order_by(u.email)).scalars().all()
    supers = db.execute(select(u.email).where(
        u.role == m.UserRole.super_admin, u.status == m.UserStatus.active, u.id != giver_id)
        .order_by(u.email)).scalars().all()
    theirs = db.execute(select(u.id).where(u.id == person_id, _supers_review())).first() is not None
    return [*((to, True) for to in admins), *((to, theirs) for to in supers)]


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
    otherwise - also when the 90-day cleanup deletes it meanwhile, or the
    account is deleted with it: the person's row and then the entry are held
    before anything is kept, FX30, FX112); nobody approves themselves
    (403)."""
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
    if body.scope == "chosen":
        foreign = [c for c in body.countries if c not in NAMES and c not in outside]     # N424
        if foreign:
            raise HTTPException(422, f"not a country code: {', '.join(foreign[:5])}")
    scope = m.AllowanceScope.any if body.scope == "any" else m.AllowanceScope.listed
    codes = None if body.scope == "any" else outside if body.scope == "these" else list(body.countries)
    until = trusted_countries.end_of_day(zone, datetime.combine(body.until, time(12), tzinfo=ZoneInfo(zone)))
    wider = codes is None or not set(codes) <= set(outside)
    note = (body.note or "").strip() or None
    allowance_id, refusal, mails = str(uuid.uuid4()), None, []
    with two_step.short_wait(db):
        sessions.lock_person(db, user.id)                  # the giver's row: a step-up counts there
        # the person's row, held before their entry (FX112, N633) - the order a deletion of their account
        # takes them in (the row, then its entries): the deletion waits for this transaction, or this one
        # for the deletion, and then finds the entry gone with the account (the hold below: 404). FOR KEY
        # SHARE - what the allowance's foreign key takes at the commit anyway - keeps nothing else waiting
        db.execute(select(u.id).where(u.id == person.id).with_for_update(read=True, key_share=True)).all()
        # the entry, held (FX30): the 90-day cleanup may have deleted it since it was read - then nothing
        # is kept; while it is held, the cleanup waits for this transaction and then sees the allowance
        if db.execute(select(e.id).where(e.id == entry.id).with_for_update(key_share=True)).scalar() is None:
            raise HTTPException(404, NOT_FOUND)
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
                ("Allowed", f"from {where} until the end of {day}"), ("Allowed by", user.email)],
                closing=ALLOWED_CLOSING)]
            if wider:
                said = f"{user.email} allowed {person.email} to sign in from {where} until the end of {day}"
                # what to do, as true for each reader (FX116, N632): only the lists that show it remove it
                mails += [templates.admin_alert(to, headline=WIDER_ADMIN, facts=[
                    ("Account", person.email), ("What", said),
                    ("Stopped from", trusted_countries.names(outside)),
                    WIDER_FACT if sees else WIDER_FACT_ASK], closing=WIDER_CLOSING)
                    for to, sees in _others(db, person.tenant_id, user.id, person.id)]
    db.commit()                                            # a counted miss stays counted
    if refusal is not None:
        raise two_step.refuse(refusal)
    two_step.notify(*mails)
    return {"status": "allowed", "allowance": {"id": allowance_id, "scope": scope.value, "countries": codes,
                                               "until": until, "granted_by": user.email}}


def _last_day(until: datetime, zone: str) -> date:
    """The organisation's day an allowance lasts to the end of: its `until`
    is the next midnight there (N330)."""
    return (until - timedelta(microseconds=1)).astimezone(ZoneInfo(zone)).date()


@router.post("/allowances/{allowance_id}/remove", response_model=s.AllowanceRemoved,
             responses=s.refusals(401, 403, 404, 503))
def remove_allowance(allowance_id: str, user: CurrentUser = Depends(_ADMINS), db: Session = Depends(get_db)):
    """Remove an active allowance of an account whose entries you review -
    whoever gave it: from the next sign-in or request it lets nothing
    through. On the record; its owner is told (N338). 404 when it is not
    active any more (removed, run out), or not of an account you review -
    your own included."""
    a, u = m.SignInAllowance, m.User
    now = sessions._now()
    with two_step.short_wait(db):
        found = db.execute(select(a, u).join(u, u.id == a.user_id).where(
            a.id == allowance_id, _theirs(user))).first()
        done = found is not None and db.execute(
            update(a).where(a.id == allowance_id, _active(now)).values(removed_at=now, removed_by=user.email)
            .execution_options(synchronize_session=False)).rowcount == 1        # one of two at once
        if not done:
            raise HTTPException(404, NO_ALLOWANCE)
        allowance, person = found
        day = _last_day(allowance.until, trusted_countries.stored(db, person.tenant_id).time_zone or "UTC")
        any_country = m.AllowanceScope(allowance.scope) == m.AllowanceScope.any
        db.add(m.AuditLog(tenant_id=person.tenant_id, actor=user.email, action="sign_in_allowance_removed",
                          detail={"account": person.email, "scope": m.AllowanceScope(allowance.scope).value,
                                  "countries": allowance.countries, "until": day.isoformat(),
                                  "given_by": allowance.granted_by}))
        where = "any country" if any_country else trusted_countries.names(allowance.countries)
        mail = templates.security_notice(person.email, headline=WITHDRAWN, facts=[
            ("Was allowed", f"from {where} until the end of {_day(day)}"), ("Withdrawn by", user.email)],
            closing=WITHDRAWN_CLOSING)
    db.commit()
    two_step.notify(mail)
    return {"status": "removed"}
