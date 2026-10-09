"""Console accounts for tests, made directly in the database.

Tests used to sign in with the demo logins /seed/synthetic created. Phase 5
removed those (no demo logins, audit L8): a test makes the account it
needs here - in whatever database the app is bound to right now
(`base.SessionLocal`) - and signs in through the real login route. When
sign-in gains a second step (Phase 6), this module changes, plus the tests
that are about signing in itself (test_security's cookie/CSRF tests, the
Manage user tests that log a created user in).
"""
from __future__ import annotations

import re
import secrets
from contextlib import contextmanager
from datetime import datetime, timezone
from itertools import count

import app.db.base as base
from app.api.security import hash_password
from app.db import models as m

PASSWORD = "test-account-password-0123"
_hash: str | None = None  # PBKDF2 is slow on purpose: hash the shared password once
_n = count(1)
# unique per test run: a kept database (the Postgres tests, rerun against the
# same scratch database) still holds the accounts an earlier run made
_RUN = secrets.token_hex(3)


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
    email = email or f"{role}.{_RUN}{next(_n)}.{(tenant_id or 'global')[:8]}@accounts.test"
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


def session_for(client, email: str, password: str) -> str:
    """Sign in through the real POST /auth/login; returns the credential a test
    sends as `Authorization: Bearer`. The ONE place the tests know what a
    sign-in hands back: since Phase 6a-1 a server-side session, whose token
    only the httpOnly session cookie carries (a test client can read it).
    The response also sets the session cookies on `client`."""
    from app.api.security import SESSION_COOKIE, cookie_name
    r = client.post("/api/v1/auth/login", data={"username": email, "password": password})
    assert r.status_code == 200, r.text
    return r.cookies[cookie_name(SESSION_COOKIE)]       # __Host- in production


def login(client, user: dict) -> str:
    """Sign `user` in: the bearer token (see session_for)."""
    return session_for(client, user["email"], user["password"])


def login_with(client, email: str, password: str) -> str:
    return session_for(client, email, password)


def token_for(client, tenant_id: str | None, role: str = "org_admin", **kw) -> str:
    """Make a user and sign it in: the bearer token."""
    return login(client, make_user(tenant_id, role, **kw))


def headers_for(client, tenant_id: str | None, role: str = "org_admin", **kw) -> dict:
    """Make a user and sign it in: an Authorization header."""
    return {"Authorization": f"Bearer {token_for(client, tenant_id, role, **kw)}"}


def old_jwt(claims: dict, key: str | None = None) -> str:
    """An HS256 JWT as the console's sign-in made them before Phase 6 (12
    hours, never revocable), signed with `key` (default: this server's
    SECRET_KEY) - built with the standard library: nothing depends on PyJWT
    any more (Phase 6a-2)."""
    import base64
    import hashlib
    import hmac
    import json

    from app.config import settings

    def b64(raw: bytes) -> str:
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
    head = b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = b64(json.dumps(claims).encode())
    sig = hmac.new((key or settings.SECRET_KEY).encode(), f"{head}.{body}".encode(),
                   hashlib.sha256)
    return f"{head}.{body}.{b64(sig.digest())}"


def sent_mail(to: str | None = None) -> list[dict]:
    """The dev outbox's messages, newest first (all, or those to `to`):
    id, to, subject, date, from, body. Needs the dev_mail fixture."""
    from app.mail import outbox
    found = [outbox.read(item["id"]) for item in outbox.list_messages()]
    return [msg for msg in found if to is None or msg["to"] == to]


def link_token(message: dict) -> str:
    """The one account-link token in an email (setup, invite or reset)."""
    found = re.findall(r"#link=([A-Za-z0-9_-]{43})", message["body"])
    assert len(found) == 1, message["body"]
    return found[0]


def seed_headers() -> dict:
    """An Authorization header for the dev-only sample-data seed, which only a
    super administrator may use (Phase 5b-1). Signed in on a throwaway client,
    so no session cookie is left on anyone's test client."""
    from fastapi.testclient import TestClient

    from app.main import app
    return {"Authorization": f"Bearer {login(TestClient(app), make_user(None, 'super_admin'))}"}


@contextmanager
def taken_meanwhile(email: str, *, tenant_id: str | None = None, role: str = "operator"):
    """Another request creates an account for `email` just before this app's
    next database flush - the race a route's own "is it taken?" check cannot
    see (review DB-M4). The account is written on a second connection."""
    from sqlalchemy import event
    from sqlalchemy.orm import Session
    done = []

    def insert(session, *_):
        if done:
            return
        done.append(email)
        with Session(base.engine) as other:
            other.add(m.User(tenant_id=tenant_id, email=email, role=m.UserRole(role),
                             status=m.UserStatus.invited))
            other.commit()
    event.listen(base.SessionLocal, "before_flush", insert)
    try:
        yield done
    finally:
        event.remove(base.SessionLocal, "before_flush", insert)


def forgot_at_once(email: str, n: int = 6) -> list[int]:
    """`n` "Forgot password?" requests for one address at the same moment,
    each on its own client; returns their status codes."""
    from concurrent.futures import ThreadPoolExecutor

    from fastapi.testclient import TestClient

    from app.main import app

    def one(_):
        return TestClient(app).post("/api/v1/account/forgot", json={"email": email}).status_code
    with ThreadPoolExecutor(max_workers=n) as pool:
        return list(pool.map(one, range(n)))


def sign_in_at_once(user: dict, monkeypatch, n: int = 2, seconds: float = 0.4) -> list[int]:
    """`n` sign-ins of one person at the same moment, each on its own client;
    returns their status codes. Each one, once it has ended the person's
    earlier sessions, waits `seconds` - inside the person lock, before its own
    session is written - so the others reach the lock while it is held."""
    import time
    from concurrent.futures import ThreadPoolExecutor

    from fastapi.testclient import TestClient

    from app.accounts import sessions
    from app.main import app
    real = sessions._end_earlier

    def slow(*args, **kwargs):
        real(*args, **kwargs)
        time.sleep(seconds)
    monkeypatch.setattr(sessions, "_end_earlier", slow)

    def one(_):
        return TestClient(app, raise_server_exceptions=False).post(
            "/api/v1/auth/login",
            data={"username": user["email"], "password": user["password"]}).status_code
    with ThreadPoolExecutor(max_workers=n) as pool:
        return list(pool.map(one, range(n)))


def slow_link_issue(monkeypatch, seconds: float = 0.3) -> None:
    """A slow disk between counting an account's links and writing a new one:
    holds the race window open for every request that is not kept waiting."""
    import time

    from app.accounts import links
    real = links.issue

    def slow(*args, **kwargs):
        time.sleep(seconds)
        return real(*args, **kwargs)
    monkeypatch.setattr(links, "issue", slow)
