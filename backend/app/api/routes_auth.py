"""
Auth routes: login, logout.

Login both returns the JWT in the JSON body (for API/script clients, per
the documented curl examples in docs/GoPhish_Integration.md) and sets it as
an httpOnly session cookie (for the browser console) - see
app/api/security.py's module docstring for why both exist side by side.
"""

from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.accounts.passwords import MAX_LENGTH, normalise
from app.api.security import (
    clear_auth_cookies,
    create_access_token,
    hash_password,
    set_auth_cookies,
    verify_password,
)
from app.db import models as m
from app.db.base import get_db

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

_UNKNOWN_USER_HASH = hash_password(secrets.token_urlsafe(16))


@router.post("/login")
def login(response: Response, form: OAuth2PasswordRequestForm = Depends(),
          db: Session = Depends(get_db)):
    """OAuth2 password flow. `username` is the user's email (any case)."""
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
    token = create_access_token(user)
    set_auth_cookies(response, token)
    return {
        "access_token": token,
        "token_type": "bearer",
        "role": user.role.value if hasattr(user.role, "value") else user.role,
        "tenant_id": user.tenant_id,
        "email": user.email,
        "department_scope": user.department_scope,
    }


@router.post("/logout")
def logout(response: Response):
    """Clears the session + CSRF cookies. Idempotent and unauthenticated by
    design (there is no server-side session to invalidate - JWTs are
    stateless - so this is just cookie cleanup; it works even if the cookie
    already expired or was never set)."""
    clear_auth_cookies(response)
    return {"status": "logged_out"}
