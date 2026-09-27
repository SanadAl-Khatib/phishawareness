"""Console accounts for tests, made directly in the database.

Tests used to sign in with the demo logins /seed/synthetic creates. Phase 5
removes those (no demo logins, audit L8), so a test makes the account it
needs here - in whatever database the app is bound to right now
(`base.SessionLocal`) - and signs in through the real login route. When
sign-in gains a second step (Phase 6), this module changes, plus the tests
that are about signing in itself (test_security's cookie/CSRF tests, the
Manage user tests that log a created user in).
"""
from __future__ import annotations

from datetime import datetime, timezone
from itertools import count

import app.db.base as base
from app.api.security import hash_password
from app.db import models as m

PASSWORD = "test-account-password-0123"
_hash: str | None = None  # PBKDF2 is slow on purpose: hash the shared password once
_n = count(1)


def make_user(tenant_id: str | None, role: str = "org_admin", *,
              department_scope: str | None = None, email: str | None = None) -> dict:
    """A console user of `role` in `tenant_id` (None for a super_admin).
    A department viewer gets the seed's "Finance" unless told otherwise.
    Returns the fields tests read: email, password, role, department_scope, id."""
    global _hash
    if _hash is None:
        _hash = hash_password(PASSWORD)
    if role == "dept_viewer" and department_scope is None:
        department_scope = "Finance"
    email = email or f"{role}.{next(_n)}.{(tenant_id or 'global')[:8]}@accounts.test"
    s = base.SessionLocal()
    try:
        user = m.User(tenant_id=tenant_id, email=email, password_hash=_hash,
                      role=m.UserRole(role), department_scope=department_scope,
                      status=m.UserStatus.active, confirmed_at=datetime.now(timezone.utc))
        s.add(user)
        s.commit()
        uid = user.id
    finally:
        s.close()
    return {"id": uid, "email": email, "password": PASSWORD, "role": role,
            "department_scope": department_scope}


def login(client, user: dict) -> str:
    """Sign `user` in through POST /auth/login; returns the bearer token.
    (The response also sets the session cookies on `client`, as before.)"""
    return login_with(client, user["email"], user["password"])


def login_with(client, email: str, password: str) -> str:
    r = client.post("/api/v1/auth/login", data={"username": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def token_for(client, tenant_id: str | None, role: str = "org_admin", **kw) -> str:
    """Make a user and sign it in: the bearer token."""
    return login(client, make_user(tenant_id, role, **kw))


def headers_for(client, tenant_id: str | None, role: str = "org_admin", **kw) -> dict:
    """Make a user and sign it in: an Authorization header."""
    return {"Authorization": f"Bearer {token_for(client, tenant_id, role, **kw)}"}
