"""
Authentication & authorization for the dashboard API.

This is the *platform's own* admin auth - hashed operator logins for the
console. It has nothing to do with phishing credential capture; no target
credential is ever involved.

Passwords are hashed with PBKDF2-HMAC-SHA256 (stdlib, no native deps).
Sessions are stateless JWTs (HS256).
"""

from __future__ import annotations

import hashlib
import hmac
import os
from base64 import urlsafe_b64encode, urlsafe_b64decode
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.config import settings
from app.db.base import get_db
from app.db import models as m

_PBKDF2_ROUNDS = 200_000
_ALGO = "HS256"
_TOKEN_TTL_HOURS = 12

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)


# --- password hashing ----------------------------------------------------
def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _PBKDF2_ROUNDS)
    return f"pbkdf2${_PBKDF2_ROUNDS}${urlsafe_b64encode(salt).decode()}${urlsafe_b64encode(dk).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, rounds, salt_b64, dk_b64 = stored.split("$")
        assert scheme == "pbkdf2"
        salt = urlsafe_b64decode(salt_b64)
        expected = urlsafe_b64decode(dk_b64)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, int(rounds))
        return hmac.compare_digest(dk, expected)
    except Exception:
        return False


def generate_temp_password(nbytes: int = 9) -> str:
    """A readable one-time password for newly provisioned / reset accounts."""
    import secrets
    return secrets.token_urlsafe(nbytes)


# --- tokens --------------------------------------------------------------
def create_access_token(user: "m.User") -> str:
    payload = {
        "sub": user.id,
        "email": user.email,
        "role": user.role.value if hasattr(user.role, "value") else user.role,
        "tenant_id": user.tenant_id,
        "dept": user.department_scope,
        "exp": datetime.now(timezone.utc) + timedelta(hours=_TOKEN_TTL_HOURS),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=_ALGO)


def _decode(token: str) -> dict:
    # Pin the algorithm and require an expiry so a token with no/stale exp,
    # or one forged under a different alg, is rejected.
    return jwt.decode(token, settings.SECRET_KEY, algorithms=[_ALGO],
                      options={"require": ["exp"]})


# --- dependencies --------------------------------------------------------
class CurrentUser:
    def __init__(self, claims: dict):
        self.id = claims.get("sub")
        self.email = claims.get("email")
        self.role = claims.get("role")
        self.tenant_id = claims.get("tenant_id")
        self.department_scope = claims.get("dept")

    @property
    def is_super_admin(self) -> bool:
        return self.role == "super_admin"


def get_current_user(token: Optional[str] = Depends(oauth2_scheme)) -> CurrentUser:
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "not authenticated")
    try:
        claims = _decode(token)
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid or expired token")
    return CurrentUser(claims)


def require_roles(*roles: str):
    """Dependency factory: allow only the given roles (super_admin always ok)."""
    allowed = set(roles) | {"super_admin"}

    def _dep(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                f"role '{user.role}' not permitted here")
        return user

    return _dep


def enforce_tenant(user: CurrentUser, tenant_id: str):
    """A non-super-admin may only touch their own tenant."""
    if user.is_super_admin:
        return
    if user.tenant_id != tenant_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "not permitted for this tenant")


def dept_filter_for(user: CurrentUser) -> Optional[str]:
    """A departmental viewer is scoped to their own department; others see all."""
    if user.role == "dept_viewer":
        return user.department_scope
    return None
