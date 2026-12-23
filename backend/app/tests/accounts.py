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
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from itertools import count

from sqlalchemy import func

import app.db.base as base
from app.accounts import sessions, totp
from app.api.security import hash_password
from app.db import models as m

LOGIN = "/api/v1/auth/login"
LOGIN_CODE = "/api/v1/auth/login/code"
TOTP_START = "/api/v1/auth/totp/start"
TOTP_CONFIRM = "/api/v1/auth/totp/confirm"
PASSWORD = "test-account-password-0123"
_hash: str | None = None  # PBKDF2 is slow on purpose: hash the shared password once
_n = count(1)
# unique per test run: a kept database (the Postgres tests, rerun against the
# same scratch database) still holds the accounts an earlier run made
_RUN = secrets.token_hex(3)


class _AuthenticatorClock:
    """What app.accounts.totp reads as the time in tests (conftest.py puts it
    in): the real time, plus one more 30-second step for every code a helper
    has made. A code works once - and tests sign the same account in many
    times within one step. Only the authenticator's clock moves; sessions and
    the wrong-code lock keep their own."""
    ahead = 0

    def __call__(self) -> float:
        return time.time() + self.ahead * totp.STEP


CLOCK = _AuthenticatorClock()


def code_for(secret: str) -> str:
    """What the authenticator app shows for `secret` - a code no earlier call
    returned (the authenticator's clock moves on one step)."""
    CLOCK.ahead += 1
    return totp.code_at(secret, totp.step_at())


def own_code(headers: dict) -> str:
    """The next code of the authenticator of whoever `headers` (Authorization,
    as login() and headers_for() give them) are signed in as: for a request
    that asks for one - an invitation, a new organisation, a service token,
    a new secret, a higher role."""
    return code_for(_secret_by(headers))


def _secret_by(headers: dict) -> str:
    token = headers["Authorization"].removeprefix("Bearer ")
    with base.SessionLocal() as s:
        email = (s.query(m.User.email).join(m.AuthSession, m.AuthSession.user_id == m.User.id)
                 .filter(m.AuthSession.token_hash == sessions.hash_token(token)).scalar())
    return secret_of(email)


def make_user(tenant_id: str | None, role: str = "org_admin", *,
              department_scope: str | None = None, email: str | None = None,
              two_step: bool = True) -> dict:
    """A console user of `role` in `tenant_id` (None for a super_admin), with
    two-step sign-in set up unless `two_step` is False (then its first
    sign-in has to set it up). A department viewer gets the seed's "Finance"
    unless told otherwise. Returns the fields tests read: email, password,
    role, department_scope, id, totp_secret."""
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
        s.flush()
        secret = totp.new_secret() if two_step else None
        if two_step:
            s.add(m.UserTotp(user_id=user.id, secret=secret,
                             confirmed_at=datetime.now(timezone.utc)))
        s.commit()
        uid = user.id
    finally:
        s.close()
    return {"id": uid, "email": email, "password": PASSWORD, "role": role,
            "department_scope": department_scope, "totp_secret": secret}


def secret_of(email: str) -> str | None:
    """The authenticator secret of the account `email` (any case), if it has
    one - read from the database, as only a test can."""
    with base.SessionLocal() as s:
        row = (s.query(m.UserTotp).join(m.User, m.User.id == m.UserTotp.user_id)
               .filter(func.lower(m.User.email) == email.strip().lower()).one_or_none())
        return row.secret if row is not None else None


def recovery_codes_for(user: dict, n: int = 10) -> list[str]:
    """`n` new recovery codes for `user` (in place of any it had), as shown."""
    from app.accounts import mfa
    codes = ["".join(secrets.choice(mfa.ALPHABET) for _ in range(mfa.LENGTH)) for _ in range(n)]
    with base.SessionLocal() as s:
        s.query(m.RecoveryCode).filter_by(user_id=user["id"]).delete()
        s.add_all(m.RecoveryCode(user_id=user["id"], code_hash=mfa._hash(c)) for c in codes)
        s.commit()
    return [mfa._shown(c) for c in codes]


def password_step(client, email: str, password: str):
    """The sign-in's first step, through the real POST /auth/login."""
    return client.post(LOGIN, data={"username": email, "password": password})


def step_headers(response) -> dict:
    """What an unfinished sign-in's next request carries: the two cookies the
    password step set, and the CSRF value as a header. Sent explicitly - a
    test client keeps no Secure cookie for http://testserver (production
    mode), and must not send another sign-in's."""
    from app.api.security import PENDING_CSRF_COOKIE, cookie_name
    return {"Cookie": "; ".join(f"{name}={value}" for name, value in response.cookies.items()),
            "X-CSRF-Token": response.cookies[cookie_name(PENDING_CSRF_COOKIE)]}


def sign_in(client, email: str, password: str):
    """Sign in through the real routes, both steps: the password, then the
    authenticator's code - or, for an account without one yet, setting
    two-step sign-in up. Returns the LAST response: the profile and the
    session cookies (also kept on `client`)."""
    r = password_step(client, email, password)
    assert r.status_code == 200, r.text
    step = step_headers(r)
    if r.json()["next"] == "set_up":
        begun = client.post(TOTP_START, headers=step)
        assert begun.status_code == 200, begun.text
        code = code_for(begun.json()["secret"].replace(" ", ""))
        r = client.post(TOTP_CONFIRM, json={"code": code}, headers=step)
    else:
        r = client.post(LOGIN_CODE, json={"code": code_for(secret_of(email))}, headers=step)
    assert r.status_code == 200, r.text
    return r


def session_for(client, email: str, password: str) -> str:
    """Sign in through the real routes (sign_in); returns the credential a
    test sends as `Authorization: Bearer`. The ONE place the tests know what a
    sign-in hands back: a server-side session, whose token only the httpOnly
    session cookie carries (a test client can read it). The last response
    also sets the session cookies on `client`."""
    from app.api.security import SESSION_COOKIE, cookie_name
    return sign_in(client, email, password).cookies[cookie_name(SESSION_COOKIE)]   # __Host- in production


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
def taken_meanwhile(email: str, *, tenant_id: str | None = None, role: str = "operator",
                    inside: bool = False):
    """Another request creates an account for `email` just before this app's
    next database flush - the race a route's own "is it taken?" check cannot
    see (review DB-M4). The account is written on a second connection -
    or, `inside`, in the request's own transaction, for a route that holds the
    write lock by then: on SQLite nobody else can write then, on Postgres they
    can. That account goes with the request's rollback."""
    from sqlalchemy import event
    from sqlalchemy.orm import Session
    done = []

    def insert(session, *_):
        if done:
            return
        done.append(email)
        with Session(session.connection() if inside else base.engine) as other:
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


def invited_at_once(tid: str, askers: list[tuple[dict, str]], monkeypatch) -> list[tuple[int, str]]:
    """Each of `askers` - (an Authorization header, the address to invite) -
    invites at the same moment, on a client and with a code of their own.
    Whoever writes first is slow (slow_link_issue), so the others arrive
    meanwhile. Returns each one's (status code, code typed)."""
    from concurrent.futures import ThreadPoolExecutor

    from fastapi.testclient import TestClient

    from app.main import app
    slow_link_issue(monkeypatch)
    CLOCK.ahead += 1                      # one step for all: each code is of its own authenticator
    codes = [totp.code_at(_secret_by(headers), totp.step_at()) for headers, _ in askers]

    def one(i):
        headers, email = askers[i]
        return TestClient(app, raise_server_exceptions=False).post(
            f"/api/v1/tenants/{tid}/manage/users", headers=headers,
            json={"email": email, "role": "operator", "code": codes[i]}).status_code
    with ThreadPoolExecutor(max_workers=len(askers)) as pool:
        return list(zip(pool.map(one, range(len(askers))), codes, strict=True))


def sign_in_at_once(user: dict, monkeypatch, n: int = 2, seconds: float = 0.4) -> list[int]:
    """`n` sign-ins of one person completed at the same moment, each on its
    own client; returns the status codes of their last step. Each has passed
    the password step and types a recovery code of its own (an authenticator
    code works once - two requests cannot both use it). Each one, once it has
    ended the person's earlier sessions, waits `seconds` - inside the person
    lock, before its own session is written - so the others reach the lock
    while it is held."""
    import time
    from concurrent.futures import ThreadPoolExecutor

    from fastapi.testclient import TestClient

    from app.main import app
    codes = recovery_codes_for(user, n)
    clients = [TestClient(app, raise_server_exceptions=False) for _ in range(n)]
    steps = []
    for client in clients:
        r = password_step(client, user["email"], user["password"])
        assert r.status_code == 200, r.text
        steps.append(step_headers(r))
    real = sessions._end_earlier

    def slow(*args, **kwargs):
        real(*args, **kwargs)
        time.sleep(seconds)
    monkeypatch.setattr(sessions, "_end_earlier", slow)

    def one(i):
        return clients[i].post(LOGIN_CODE, json={"code": codes[i]}, headers=steps[i]).status_code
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
