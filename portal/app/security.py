"""
Portal auth. Two principals:
  * employees - native accounts here (PBKDF2 password hash) with a
                server-side session (app/sessions.py, Phase 6a-2);
  * admins    - NOT stored here; verified by delegating the login to
                PhishAwareness, then issued a short-lived portal admin JWT.

An employee's sign-in starts a session; the browser holds only its random
token, in an httpOnly cookie no script can read (audit M15's cookie half).
Signing out - or a newer sign-in, half an hour without a request, 8 hours, a
new password, the person leaving - ends it on the server, wherever the token
was copied to (the portal half of audit H1). A JS-readable CSRF cookie carries
HMAC(SECRET_KEY, "csrf:" + session id): a state-changing request made with
the cookie must echo exactly that value in X-CSRF-Token - bound to the
session, so no other value, and no other session's, passes. SameSite=Strict:
the SPA is served by the portal itself.

The token is also accepted as `Authorization: Bearer` (the tests): such a
request is never CSRF-checked - a page on another site cannot set that header.
An ended session answers 401 {"detail": <one sentence>, "code": <why>
[, "where": the newer sign-in]} (main.py).

The SPA names the account its tab shows in X-Portal-As: when the browser's
session now belongs to someone else (signed in again in another tab), the
request is refused before anything happens - 409 {"code": "other_account"}.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, Request, Response
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app import models as m
from app import sessions
from app.config import settings
from app.db import get_db, short_lock_wait

_ALG = "HS256"
_ROUNDS = 200_000


def hash_password(pw: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, _ROUNDS)
    return "pbkdf2$%d$%s$%s" % (
        _ROUNDS, base64.b64encode(salt).decode(), base64.b64encode(dk).decode())


def verify_password(pw: str, stored: str) -> bool:
    try:
        _, rounds, b64salt, b64dk = stored.split("$")
        salt = base64.b64decode(b64salt)
        expected = base64.b64decode(b64dk)
        dk = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, int(rounds))
        return hmac.compare_digest(dk, expected)
    except Exception:
        return False


# --- the sessions' cookies (browser) -------------------------------------------
EMPLOYEE_SESSION_COOKIE = "portal_session"
EMPLOYEE_CSRF_COOKIE = "portal_csrf"
ADMIN_SESSION_COOKIE = "portal_admin_session"
ADMIN_CSRF_COOKIE = "portal_admin_csrf"
_COOKIES = {sessions.EMPLOYEE: (EMPLOYEE_SESSION_COOKIE, EMPLOYEE_CSRF_COOKIE),
            sessions.ADMIN: (ADMIN_SESSION_COOKIE, ADMIN_CSRF_COOKIE)}
CSRF_HEADER = "X-CSRF-Token"
AS_HEADER = "X-Portal-As"
_SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
# one idle period longer than a session can last: the browser still sends the
# cookie after the end, so the server can say WHY it ended ("expired", not a
# bare "signed out" - the backend's review FX4); the server's expiry decides
_COOKIE_MAX_AGE = int((sessions.ABSOLUTE + sessions.IDLE).total_seconds())


def cookie_name(name: str) -> str:
    """In production the __Host- prefix: a browser keeps such a cookie only
    when it is Secure, has Path=/ and no Domain - so no other site or
    subdomain can set or replace it."""
    return f"__Host-{name}" if settings.is_production() else name


def csrf_value(session_id: str) -> str:
    """The CSRF value of one session - only the server can make it."""
    return hmac.new(settings.SECRET_KEY.encode("utf-8"), f"csrf:{session_id}".encode("utf-8"),
                    hashlib.sha256).hexdigest()


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def set_session_cookies(response: Response, kind: str, token: str,
                        session: m.PortalSession) -> None:
    """The httpOnly session cookie plus its JS-readable CSRF companion, for
    one kind of sign-in. Secure and the __Host- names are production-only
    (they need HTTPS)."""
    secure = settings.is_production()
    session_name, csrf_name = _COOKIES[kind]
    for name, value, httponly in ((session_name, token, True),
                                  (csrf_name, csrf_value(session.id), False)):
        response.set_cookie(cookie_name(name), value, max_age=_COOKIE_MAX_AGE,
                            httponly=httponly, secure=secure, samesite="strict", path="/")


def clear_session_cookies(response: Response, kind: str) -> None:
    """Only a server answer can clear an httpOnly cookie - which is the
    point of httpOnly. (A __Host- cookie is replaced only by one with the
    same attributes.)"""
    secure = settings.is_production()
    for name, httponly in zip(_COOKIES[kind], (True, False), strict=True):
        response.delete_cookie(cookie_name(name), path="/", secure=secure, httponly=httponly,
                               samesite="strict")


def presented_token(request: Request, kind: str) -> tuple[str | None, bool]:
    """(token, came by cookie): an Authorization header wins (explicit
    intent); otherwise this kind's session cookie."""
    scheme, _, value = (request.headers.get("authorization") or "").partition(" ")
    if scheme.lower() == "bearer" and value.strip():
        return value.strip(), False
    return request.cookies.get(cookie_name(_COOKIES[kind][0])), True


def verify_csrf(request: Request, expected: str) -> None:
    """403 unless this state-changing request's X-CSRF-Token is `expected` -
    the value bound to the session that authenticates it. Only for a request
    authenticated by the session COOKIE. Compared as bytes: any header value
    (non-ASCII included) gets the 403, never an error."""
    if request.method in _SAFE_METHODS:
        return
    sent = request.headers.get(CSRF_HEADER)
    if not sent or not hmac.compare_digest(sent.encode("utf-8", "surrogateescape"),
                                           expected.encode("utf-8")):
        raise HTTPException(403, "missing or invalid CSRF token")


# --- why a session ended (the 401's "detail") ----------------------------------
_IDLE_MIN = int(sessions.IDLE.total_seconds() // 60)
_ABSOLUTE_H = int(sessions.ABSOLUTE.total_seconds() // 3600)
ENDED_SENTENCES = {
    sessions.SIGNED_OUT: "You are signed out. Sign in to continue.",
    sessions.IDLE_OUT: f"You were signed out after {_IDLE_MIN} minutes without activity. "
                       "Sign in again.",
    sessions.EXPIRED: f"You were signed out because a sign-in lasts at most {_ABSOLUTE_H} "
                      "hours. Sign in again.",
    sessions.SIGNED_IN_ELSEWHERE: "You were signed out because this account signed in "
                                  "somewhere else. If that wasn't you, reset your password.",
    sessions.PASSWORD_CHANGED: "You were signed out because this account's password was "
                               "changed.",
    sessions.ACCESS_CHANGED: "You were signed out because this account's access was changed.",
    sessions.REMOVED: "You were signed out because this account was closed.",
}
OTHER_ACCOUNT = ("This browser is now signed in to another account. Reload the page to "
                 "continue as that account.")


class SessionEnded(HTTPException):
    """401 for a request without a usable session; main.py answers it as
    {"detail": sentence, "code": why[, "where": the newer sign-in]}."""

    def __init__(self, code: str, where: dict | None = None):
        code = code if code in ENDED_SENTENCES else sessions.SIGNED_OUT
        super().__init__(401, ENDED_SENTENCES[code], headers={"WWW-Authenticate": "Bearer"})
        self.code = code
        self.where = where


class OtherAccount(HTTPException):
    """409: the tab shows one account, the browser's session is another's."""

    def __init__(self):
        super().__init__(409, OTHER_ACCOUNT)


# --- signing in and out wait briefly for the database ----------------------------
SIGN_IN_WAIT_MS = 5000          # sign-in / sign-out wait at most this for the write lock
BUSY = "The server is busy - try again in a moment."


@contextmanager
def short_wait(db: Session):
    """At most SIGN_IN_WAIT_MS for the database's write lock: a sign-in or a
    sign-out must not hang behind a sync and then fail with a 500 - busy is
    a 503 with Retry-After, nothing written (the backend's review FX3)."""
    try:
        restore = short_lock_wait(db.connection(), SIGN_IN_WAIT_MS)
        try:
            yield
        finally:
            restore()
    except OperationalError:
        raise HTTPException(503, BUSY, headers={"Retry-After": "5"}) from None


# --- dependencies: the employee ------------------------------------------------
def _session(request: Request, db: Session, kind: str) -> m.PortalSession:
    """The request's session of `kind`, checked: unusable -> 401 with why;
    another account than the tab shows -> 409; by cookie, a state change must
    carry the session's CSRF value."""
    token, by_cookie = presented_token(request, kind)
    if not token:
        raise SessionEnded(sessions.SIGNED_OUT)
    try:
        row = sessions.find(db, token, kind)
    except sessions.Ended as ended:
        raise SessionEnded(ended.code, sessions.where_signed_in(db, ended.session)) from None
    shown = request.headers.get(AS_HEADER)
    if shown is not None and shown != row.subject:
        raise OtherAccount()
    if by_cookie:
        verify_csrf(request, csrf_value(row.id))
    return row


def _employee(request: Request, db: Session, *, touch: bool,
              stay: bool = False) -> tuple[m.PortalUser, m.PortalSession]:
    """The signed-in employee and their session. The account is read on
    every request: gone -> 401 removed; never confirmed -> 401; left the
    organisation -> 403 (a sync that marks someone departed also ends their
    sessions). `touch`: the request counts as activity."""
    row = _session(request, db, sessions.EMPLOYEE)
    user = db.get(m.PortalUser, row.subject)
    if user is None:
        raise SessionEnded(sessions.REMOVED)
    if user.confirmed_at is None:        # made before 5c, never confirmed (Q1)
        raise SessionEnded(sessions.SIGNED_OUT)
    if user.status == m.STATUS_DEPARTED:  # left the organisation (M6)
        raise HTTPException(403, "this account is closed")
    if touch:
        sessions.touch(db, row, stay=stay)
    return user, row


def current_employee(request: Request, db: Session = Depends(get_db)) -> m.PortalUser:
    """The signed-in employee; the request counts as activity."""
    return _employee(request, db, touch=True)[0]


def quiet_employee(request: Request, db: Session = Depends(get_db)) -> m.PortalUser:
    """The same check WITHOUT counting as activity - a lesson's heartbeat
    (Gate 1: a lesson left open in a tab is not the person at the computer)."""
    return _employee(request, db, touch=False)[0]


def employee_session(request: Request, db: Session = Depends(get_db)):
    """(employee, session) without counting as activity: asking "am I still
    signed in?" must not keep a session alive."""
    return _employee(request, db, touch=False)


def staying_employee(request: Request, db: Session = Depends(get_db)):
    """(employee, session) for "Stay signed in": activity that is ASKED for -
    the last-seen write is tried even while a failed one pauses the session's
    ordinary requests."""
    return _employee(request, db, touch=True, stay=True)


# --- admins (a portal JWT until their session lands in this phase) ----------------
def _make_token(sub: str, kind: str, extra: dict | None = None) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": sub, "kind": kind, "iat": now,
        "exp": now + timedelta(minutes=settings.ACCESS_TOKEN_TTL_MIN),
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=_ALG)


def make_admin_token(email: str, tenant_id: str | None, role: str) -> str:
    return _make_token(email, "admin",
                       {"email": email, "tenant_id": tenant_id, "role": role})


def _decode(token: str) -> dict:
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[_ALG],
                          options={"require": ["exp"]})
    except Exception:
        raise HTTPException(401, "invalid or expired token") from None


bearer = OAuth2PasswordBearer(tokenUrl="/api/portal/admin/auth/login", auto_error=False)


def current_admin(token: str = Depends(bearer)) -> dict:
    if not token:
        raise HTTPException(401, "not authenticated")
    data = _decode(token)
    if data.get("kind") != "admin":
        raise HTTPException(403, "admin session required")
    return data


_ORG_ADMIN_ROLES = ("super_admin", "org_admin")


def current_org_admin(admin: dict = Depends(current_admin)) -> dict:
    """Portal configuration (the backend connection and its service token,
    the ticketing webhook) and publishing content are for organisation
    admins, as in PhishAwareness itself - an operator runs remediation but
    does not configure the portal (audit H6)."""
    if admin.get("role") not in _ORG_ADMIN_ROLES:
        raise HTTPException(403, "organisation administrators only")
    return admin
