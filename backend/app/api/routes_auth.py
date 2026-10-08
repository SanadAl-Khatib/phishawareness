"""
Auth routes: sign in, sign out, and "am I still signed in?".

A sign-in starts a server-side session (app/accounts/sessions.py); its token
travels only in the httpOnly session cookie - the answer carries the profile
and the time the session ends at the latest, never the token. Signing out
ends the session on the server. See app/api/security.py's module docstring.
"""

from __future__ import annotations

import secrets
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.accounts import sessions
from app.accounts.passwords import MAX_LENGTH, normalise
from app.api.csrf import verify_csrf
from app.api.security import (
    CurrentUser,
    clear_session_cookies,
    client_ip,
    csrf_value,
    get_current_user,
    get_session_user,
    hash_password,
    oauth2_scheme,
    presented_token,
    set_session_cookies,
    verify_password,
)
from app.db import models as m
from app.db.base import get_db
from app.timeutil import as_utc

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

_UNKNOWN_USER_HASH = hash_password(secrets.token_urlsafe(16))


def _profile(role, tenant_id, email, department_scope, session: m.AuthSession) -> dict:
    return {"role": role.value if hasattr(role, "value") else role, "tenant_id": tenant_id,
            "email": email, "department_scope": department_scope,
            "signed_in_until": as_utc(session.expires_at).isoformat()}


@router.post("/login")
def login(request: Request, response: Response, form: OAuth2PasswordRequestForm = Depends(),
          db: Session = Depends(get_db)):
    """OAuth2 password form. `username` is the user's email (any case)."""
    email = form.username.strip().lower()
    user = db.query(m.User).filter(func.lower(m.User.email) == email).first()
    # Only an ACTIVE account with a password can sign in. Every other case -
    # unknown address, invited (no password yet), disabled, wrong password -
    # costs exactly one password hash and gets the same answer, so neither the
    # timing nor the text says which accounts exist or what state they are in
    # (audit M14, Phase 5b-1). Passwords are checked in their stored form.
    usable = (user is not None and user.status == m.UserStatus.active
              and user.password_hash is not None)
    stored = user.password_hash if usable else _UNKNOWN_USER_HASH
    typed = normalise(form.password) if len(form.password) <= 4 * MAX_LENGTH else ""
    if not verify_password(typed, stored) or not usable or not typed:
        raise HTTPException(401, "incorrect email or password")
    token, session = sessions.issue(db, user.id, m.SessionApp.console, ip=client_ip(request),
                                    ua=request.headers.get("user-agent"))
    db.commit()
    set_session_cookies(response, token, session)
    return _profile(user.role, user.tenant_id, user.email, user.department_scope, session)


@router.post("/logout")
def logout(request: Request, response: Response,
           header_token: Optional[str] = Depends(oauth2_scheme), db: Session = Depends(get_db)):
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
        sessions.revoke(db, session.id, sessions.SIGNED_OUT)
        db.commit()
    clear_session_cookies(response)
    return {"status": "logged_out"}


def _session_answer(user: CurrentUser) -> dict:
    out = _profile(user.role, user.tenant_id, user.email, user.department_scope, user.session)
    out["idle_until"] = (as_utc(user.session.last_seen_at) + sessions.IDLE).isoformat()
    return out


@router.get("/session")
def current_session(user: CurrentUser = Depends(get_session_user)):
    """Who is signed in and until when - without counting as activity, so
    asking never keeps a session alive. 401 with why when it has ended."""
    return _session_answer(user)


@router.post("/session/keepalive")
def keepalive(user: CurrentUser = Depends(get_current_user)):
    """"Still there?" - yes: the request counts as activity (the idle half
    hour starts again); the 8-hour end stays where it is."""
    return _session_answer(user)
