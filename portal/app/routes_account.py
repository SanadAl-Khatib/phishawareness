"""Employee account routes (Phase 5c): roster-only sign-up (audit H3) and the
account link page (activation, address confirmation, reset) - the backend's
link design and answers (backend app/api/routes_account.py):

  POST /api/portal/auth/register            {email} -> 202, always one answer
  POST /api/portal/auth/forgot              {email} -> 202, always one answer
  POST /api/portal/account/link/inspect     {token} -> {purpose, email, expires_at}
  POST /api/portal/account/link/complete    {token, password} -> {email, purpose}

Every unusable link is one 400 (checked BEFORE the password); a password
that breaks rules is a 422 {"detail": {"password": [...]}}; no password is
ever set unchecked (503 while the list cannot be used). Activation and
confirmation ask the roster again when the link is used - only an ACTIVE
person on it gets an account - with no database session open meanwhile.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError

from app import models as m
from app import pa_client as pa
from app import remediation as rem
from app import sessions
from app.accounts import links, signup
from app.accounts import passwords as policy
from app.db import SessionLocal
from app.mail.mailer import mask
from app.security import hash_password

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/portal", tags=["account"])

# The one answer to every sign-up, whoever the address belongs to (H3).
# It names no link lifetime: a sign-up may send an activation link (72 h) or,
# to an account made before 5c, a confirmation link (24 h) - review RF5.
SIGNUP_ANSWER = ("If this address belongs to someone on your organisation's staff list, an "
                 "email with a link to set up your account is on its way - check your inbox.")
FORGOT_ANSWER = ("If an account uses this address, an email with a link to choose a new "
                 "password is on its way - check your inbox. The link works for 1 hour.")
LEFT = ("This address is no longer on your organisation's staff list, so this link cannot be "
        "used. Ask your administrator.")
ROSTER_DOWN = ("The staff list cannot be checked right now - try again in a few minutes. "
               "Your link still works.")
LIST_DOWN = ("The password check is unavailable right now, so no password can be set - the "
             "server log says why.")


class SignUpIn(BaseModel):
    # generous (a real address is <= 200) but bounded; anything else is
    # decided in the background, never in the answer
    email: str = Field(max_length=320)


class LinkToken(BaseModel):
    token: str = Field(max_length=100)


class LinkComplete(LinkToken):
    password: str = Field(max_length=1024)      # the rules say more (128) - as a message


@router.post("/auth/register", status_code=202)
def register(body: SignUpIn):
    """Roster-only sign-up: queue the address and answer at once - the same
    answer, known address or not (app/accounts/signup.py does the rest)."""
    signup.request(body.email)
    return {"message": SIGNUP_ANSWER}


@router.post("/auth/forgot", status_code=202)
def forgot_password(body: SignUpIn):
    """"Forgot password?": queue the address and answer at once - the same
    answer whether or not an account uses it (app/accounts/signup.py)."""
    signup.forgot(body.email)
    return {"message": FORGOT_ANSWER}


def _invalid() -> HTTPException:
    return HTTPException(400, str(links.LinkInvalid()))


@router.post("/account/link/inspect")
def inspect_link(body: LinkToken):
    """Whose link it is, before a password is chosen (the link page)."""
    with SessionLocal() as db:
        try:
            link = links.find(db, body.token)
        except links.LinkInvalid:
            raise _invalid() from None
        return {"purpose": link.purpose, "email": link.email,
                "expires_at": link.expires_at.isoformat()}


def _roster_person(conn: pa.PAConn, email: str) -> dict:
    """The ACTIVE roster record for `email`, or the refusal to answer with."""
    try:
        person = pa.get_by_email(conn, email)
    except pa.PAError as exc:
        if pa.not_on_roster(exc):
            raise HTTPException(403, LEFT) from None
        log.warning("account link: PhishAwareness could not be asked about %s (%s) - the "
                    "link was left for later", mask(email), pa.describe(exc))
        raise HTTPException(503, ROSTER_DOWN) from None
    if person.get("active") is not True:     # only a clear yes (review CR L1)
        raise HTTPException(403, LEFT)
    return person


@router.post("/account/link/complete")
def complete_link(body: LinkComplete):
    with SessionLocal() as db:
        try:
            found = links.find(db, body.token)
        except links.LinkInvalid:
            raise _invalid() from None
        purpose, email, user_id = found.purpose, found.email, found.user_id
        account = db.get(m.PortalUser, user_id) if user_id else None
        names = account.full_name if account is not None else ""
        conn = pa.resolve_conn(db)
    # no session open from here while the roster (and Have I Been Pwned) are asked.
    # Every purpose asks - a reset too - so the rules always know the person's
    # name and their organisation's (review RF15; C6 extended)
    person = _roster_person(conn, email)
    names = person.get("full_name") or names
    try:
        problems = policy.problems(body.password, email=email,
                                   org_name=person.get("organisation"),
                                   extra_words=tuple(names.split()))
    except policy.ListUnavailable:     # logged at startup; never set a password unchecked
        raise HTTPException(503, LIST_DOWN) from None
    if problems:
        raise HTTPException(422, {"password": problems})
    # PBKDF2 takes a while: before the write, not while it holds the lock
    password_hash = hash_password(policy.normalise(body.password))
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        try:
            links.consume(db, body.token, now=now)   # the row `find` read: same purpose
        except links.LinkInvalid:
            raise _invalid() from None
        if purpose == m.LINK_ACTIVATION:
            user = m.PortalUser(
                email=email, full_name=person.get("full_name") or email,
                department=person.get("department") or "Unassigned",
                job_title=person.get("job_title") or "Employee",
                seniority_level=person.get("seniority_level"),
                password_hash=password_hash, confirmed_at=now)
            db.add(user)
            try:
                db.flush()
            except IntegrityError:     # an account for this address appeared meanwhile
                db.rollback()
                log.warning("account link: %s already has an account - the activation link "
                            "was refused", mask(email))
                raise _invalid() from None
            rem.on_activated(db, user, person)
        else:
            user = db.get(m.PortalUser, user_id)
            if user is None:           # cannot happen: its links go with the account
                db.rollback()
                log.error("account link: the %s link of %s names an account that no longer "
                          "exists - refused", purpose, mask(email))
                raise _invalid()
            user.password_hash = password_hash
            if user.confirmed_at is None:
                user.confirmed_at = now          # the mailbox is proven (Gate 1 Q1)
            rem.on_confirmed(user, person)       # M1: linked to its roster record
            # N9: every browser signed in with the old password is signed out,
            # in the same transaction as the new one
            sessions.revoke_all(db, sessions.EMPLOYEE, user.id, sessions.PASSWORD_CHANGED,
                                now=now)
        links.revoke(db, email, now=now)         # the address's other unused links
        db.commit()
    log.info("account link: %s used by %s", purpose, mask(email))
    return {"email": email, "purpose": purpose}
