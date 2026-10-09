"""
Auth routes: sign in, sign out, and "am I still signed in?" - for the
console, and for the portal's administrators (verify).

A console sign-in starts a server-side session (app/accounts/sessions.py);
its token travels only in the httpOnly session cookie - the answer carries
the profile and the time the session ends at the latest, never the token.
Signing out ends the session on the server. See app/api/security.py's module
docstring.

The portal's admin sign-in (Phase 6a-1, Gate 1 Q5 A) never touches the
console session: /verify checks the password exactly as /login does and
starts a PORTAL ADMIN session, whose token goes to the portal server only;
the portal re-checks it (/portal-session) and ends it (/portal-session/logout).
"""

from __future__ import annotations

import secrets
from contextlib import contextmanager
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.accounts import sessions
from app.accounts.passwords import MAX_LENGTH, normalise
from app.api import schemas as s
from app.api.csrf import verify_csrf
from app.api.security import (
    CurrentUser,
    bearer_token,
    clear_session_cookies,
    client_ip,
    csrf_value,
    get_portal_admin,
    get_session_user,
    get_staying_user,
    hash_password,
    is_password_hash,
    portal_forwarded,
    presented_token,
    set_session_cookies,
    verify_password,
)
from app.db import base
from app.db import models as m
from app.db.base import get_db
from app.timeutil import as_utc

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

_UNKNOWN_USER_HASH = hash_password(secrets.token_urlsafe(16))


def _profile(role, tenant_id, email, department_scope, session: m.AuthSession) -> dict:
    return {"role": role.value if hasattr(role, "value") else role, "tenant_id": tenant_id,
            "email": email, "department_scope": department_scope,
            "signed_in_until": as_utc(session.expires_at).isoformat()}


def _check_password(db: Session, form: OAuth2PasswordRequestForm) -> m.User:
    """The account these credentials open, or 401. `username` is the user's
    email (any case)."""
    email = form.username.strip().lower()
    user = db.query(m.User).filter(func.lower(m.User.email) == email).first()
    # Only an ACTIVE account with a password can sign in. Every other case -
    # unknown address, invited (no password yet), disabled, wrong password -
    # costs exactly one password hash and gets the same answer, so neither the
    # timing nor the text says which accounts exist or what state they are in
    # (audit M14, Phase 5b-1). Passwords are checked in their stored form.
    usable = (user is not None and user.status == m.UserStatus.active
              and is_password_hash(user.password_hash))      # a lock costs a hash too (FX19)
    stored = user.password_hash if usable else _UNKNOWN_USER_HASH
    typed = normalise(form.password) if len(form.password) <= 4 * MAX_LENGTH else ""
    if not verify_password(typed, stored) or not usable or not typed:
        raise HTTPException(401, "incorrect email or password")
    return user


SIGN_IN_WAIT_MS = 5000          # sign-in / sign-out wait at most this for the write lock
BUSY = "The server is busy - try again in a moment."


@contextmanager
def _short_wait(db: Session):
    """At most SIGN_IN_WAIT_MS for the database's write lock: a sign-in or a
    sign-out must not hang behind a directory sync or a roster import (they
    hold it for their whole run) and then fail with a 500 - busy is a 503
    with Retry-After, nothing written (review FX3). Postgres: a lock wait or
    a deadlock alike."""
    try:
        restore = base.short_lock_wait(db.connection(), SIGN_IN_WAIT_MS)
        try:
            yield
        finally:
            restore()
    except OperationalError:
        raise HTTPException(503, BUSY, headers={"Retry-After": "5"}) from None


def _start_session(db: Session, user: m.User, app: m.SessionApp, *, ip: str | None,
                   ua: str | None) -> tuple[m.User, str, m.AuthSession]:
    """The session of a checked sign-in, signed in from `ip` with browser `ua`:
    the person lock first, then the account read again under it - a reset, a
    disabling or a removal written while the password was being checked
    (~180 ms) refuses this sign-in like a wrong password. Else a sign-in that
    checked the OLD password would outlive the reset that ended every other
    session (review FX1). Returns the account as it is now (a new role applies
    at once)."""
    checked = user.password_hash
    with _short_wait(db):
        sessions.lock_person(db, user.id)
        now = db.execute(select(m.User).where(m.User.id == user.id)
                         .execution_options(populate_existing=True)).scalar_one_or_none()
        if now is None or now.status != m.UserStatus.active or now.password_hash != checked:
            raise HTTPException(401, "incorrect email or password")     # get_db rolls the lock back
        token, session = sessions.issue(db, now.id, app, ip=ip, ua=ua)
    return now, token, session


@router.post("/login", response_model=s.ProfileOut, responses=s.SIGN_IN_REFUSALS)
def login(request: Request, response: Response, form: OAuth2PasswordRequestForm = Depends(),
          db: Session = Depends(get_db)):
    """OAuth2 password form - the console's sign-in."""
    user, token, session = _start_session(db, _check_password(db, form), m.SessionApp.console,
                                          ip=client_ip(request),
                                          ua=request.headers.get("user-agent"))
    db.commit()
    set_session_cookies(response, token, session)
    return _profile(user.role, user.tenant_id, user.email, user.department_scope, session)


@router.post("/logout", responses=s.refusals(403, 503))
def logout(request: Request, response: Response,
           header_token: Optional[str] = Depends(bearer_token), db: Session = Depends(get_db)):
    """Ends this browser's session on the server (audit H1) and clears its
    cookies. By cookie it needs the session's CSRF value - another site
    cannot sign anyone out. Without a usable session it only clears the
    cookies (idempotent)."""
    token, by_cookie = presented_token(request, header_token)
    try:
        session = sessions.find(db, token, m.SessionApp.console)
    except sessions.Ended:
        session = None
    if session is not None:
        if by_cookie:
            verify_csrf(request, csrf_value(session.id))
        with _short_wait(db):            # busy: 503, the session and its cookies stay - try again
            sessions.revoke(db, session.id, sessions.SIGNED_OUT)
        db.commit()
    clear_session_cookies(response)
    return {"status": "logged_out"}


def _session_answer(user: CurrentUser) -> dict:
    out = _profile(user.role, user.tenant_id, user.email, user.department_scope, user.session)
    out["idle_until"] = (as_utc(user.session.last_seen_at) + sessions.IDLE).isoformat()
    # the server's clock: the console times its "Still there?" warning on it,
    # so a browser clock that is minutes off cannot let the session end unwarned
    out["now"] = sessions._now().isoformat()
    return out


@router.get("/session", response_model=s.SessionOut, responses=s.refusals(401))
def current_session(user: CurrentUser = Depends(get_session_user)):
    """Who is signed in and until when - without counting as activity, so
    asking never keeps a session alive. 401 with why when it has ended."""
    return _session_answer(user)


@router.post("/session/keepalive", response_model=s.SessionOut, responses=s.refusals(401, 503))
def keepalive(user: CurrentUser = Depends(get_staying_user)):
    """"Still there?" - yes: the request counts as activity (the idle half
    hour starts again); the 8-hour end stays where it is. When that could not
    be written (the database busy) it says so - a 503, never a 200 with the
    old idle end that would let "Stay signed in" seem to work (review FX9)."""
    if sessions.touch_due(user.session):
        raise HTTPException(503, BUSY, headers={"Retry-After": "5"})
    return _session_answer(user)


# --- the portal's administrators (called by the portal SERVER) ----------------
def _portal_answer(user_id, role, tenant_id, email, department_scope,
                   session: m.AuthSession) -> dict:
    return {"user_id": user_id, **_profile(role, tenant_id, email, department_scope, session)}


@router.post("/verify", response_model=s.VerifyOut, responses=s.SIGN_IN_REFUSALS)
def verify(request: Request, form: OAuth2PasswordRequestForm = Depends(),
           db: Session = Depends(get_db)):
    """The portal's admin sign-in: the same check (and answer, and cost) as
    /login, then a PORTAL ADMIN session - never a console one, so it never
    signs anyone out of the console. Its token is in the answer for the
    portal server to keep; no cookie is set. The session records the admin's
    own address and browser when the organisation's portal forwards them
    (security.portal_forwarded - review S5); else the caller's."""
    user = _check_password(db, form)
    forwarded = portal_forwarded(request.headers, db)
    ip, ua = ((forwarded[0], forwarded[1]) if forwarded
              else (client_ip(request), request.headers.get("user-agent")))
    user, token, session = _start_session(db, user, m.SessionApp.portal_admin, ip=ip, ua=ua)
    db.commit()
    return {**_portal_answer(user.id, user.role, user.tenant_id, user.email,
                             user.department_scope, session), "session_token": token}


@router.get("/portal-session", response_model=s.PortalSessionOut, responses=s.refusals(401))
def portal_session(user: CurrentUser = Depends(get_portal_admin)):
    """The portal re-checks its admin's session (Bearer = that session's
    token): who, and until when; 401 with why once it has ended. Counts as
    the admin's activity."""
    out = _portal_answer(user.id, user.role, user.tenant_id, user.email,
                         user.department_scope, user.session)
    out["idle_until"] = (as_utc(user.session.last_seen_at) + sessions.IDLE).isoformat()
    return out


@router.post("/portal-session/logout", responses=s.refusals(503))
def portal_logout(header_token: Optional[str] = Depends(bearer_token),
                  db: Session = Depends(get_db)):
    """The portal signs its admin out here too. Idempotent."""
    try:
        session = sessions.find(db, header_token, m.SessionApp.portal_admin)
    except sessions.Ended:
        session = None
    if session is not None:
        with _short_wait(db):
            sessions.revoke(db, session.id, sessions.SIGNED_OUT)
        db.commit()
    return {"status": "logged_out"}
