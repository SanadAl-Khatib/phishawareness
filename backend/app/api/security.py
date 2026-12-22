"""
Authentication & authorization for the dashboard API.

This is the *platform's own* admin auth - hashed operator logins for the
console. It has nothing to do with phishing credential capture; no target
credential is ever involved.

Passwords are hashed with PBKDF2-HMAC-SHA256 (stdlib, no native deps).

Sessions live on the server (Phase 6a-1, audit H1 - app/accounts/sessions.py).
A sign-in starts one; the browser holds only its random token, in an
httpOnly cookie no script can read. Signing out - or a newer sign-in, half an
hour without a request, 8 hours, a password or access change - ends it on
the server, wherever the token was copied to. A JS-readable CSRF cookie
carries HMAC(SECRET_KEY, "csrf:" + session id): a state-changing request made
with the cookie must echo exactly that value (app/api/csrf.py) - bound to the
session, so no other value, and no other session's, passes.

The same session token is accepted as `Authorization: Bearer` (the tests; a
client holding its own session): such a request is never subject to the
CSRF check - a page on another site cannot set that header without a CORS
grant. Scripts use service tokens (app/accounts/service_tokens.py), never a
person's session: a service token opens only the endpoints of its scopes
(require_roles_or_scope), and anything meant for people refuses it (403). An
ended session answers 401 {"detail": <one sentence>, "code": <why>} (main.py).

The console names the account its tab shows in X-Console-As (the address,
percent-encoded as UTF-8): when the browser's session is now another
account's (signed in again in another tab), the request is refused before
anything happens - 409 {"code": "other_account"} (Phase 8, N1005; the
portal's own rule, X-Portal-As).
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import os
import re
import threading
from base64 import urlsafe_b64decode, urlsafe_b64encode
from datetime import datetime
from functools import partial
from time import sleep
from typing import NoReturn, Optional
from urllib.parse import unquote

from fastapi import Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.security.utils import get_authorization_scheme_param
from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.accounts import devices, service_tokens, sessions
from app.api import audit_context
from app.api.csrf import verify_csrf
from app.config import settings
from app.db import models as m
from app.db.base import get_db
from app.db.maintenance import normalise_email
from app.logging_config import get_logger
from app.mail.templates import WHERE_SECURITY
from app.timeutil import as_utc

log = get_logger(__name__)      # the app's own log stream (review RS2) - not Python's last-resort handler

_PBKDF2_ROUNDS = 200_000

SESSION_COOKIE = "pa_session"
CSRF_COOKIE = "pa_csrf"
# the 12-hour JWT sign-in's cookies (before Phase 6): cleared at every sign-in and sign-out
LEGACY_COOKIES = ("access_token", "csrf_token")
# one idle period longer than a session can last: the browser still sends the
# cookie after the end, so the server can say WHY it ended ("expired", not a
# bare "signed out" - review FX4); the server's own expiry decides
_COOKIE_MAX_AGE = int((sessions.ABSOLUTE + sessions.IDLE).total_seconds())

# "Authorization: Bearer <token>" - a session token (pas_...) or a service
# token (pa_svc_...). Described as HTTP Bearer, not an OAuth2 password flow:
# sign-in answers with cookies, never a token to paste (review FX21). The
# console's own requests carry the session cookie instead.
_bearer = HTTPBearer(auto_error=False, description="A session token (pas_...) or a service token "
                                                   "(pa_svc_...). The console uses its session cookie, and "
                                                   "names the account its tab shows in X-Console-As: "
                                                   "another account's session answers 409 `other_account`.")


def bearer_token(credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer)) -> Optional[str]:
    """The Bearer token of the request, if it has one."""
    return credentials.credentials if credentials else None

_IDLE_MIN = int(sessions.IDLE.total_seconds() // 60)
_ABSOLUTE_H = int(sessions.ABSOLUTE.total_seconds() // 3600)
# why a session ended, in the words the console shows (the 401's "detail")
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
    sessions.REMOVED: "You were signed out because this account was disabled or removed.",
    sessions.DIFFERENT_BROWSER: "You were signed out because this sign-in was used from another "
                                "browser. If that wasn't you, sign in again and go to Security. "
                                + WHERE_SECURITY,
    sessions.REPORTED: "You were signed out because this account's owner said a sign-in wasn't "
                       "them. Check your email for the link to choose a new password.",
    sessions.ENDED_BY_OWNER: "You were signed out because this sign-in was ended from the "
                             "account's Security page.",
    sessions.NETWORK_CODE_FAILED: "You were signed out because wrong codes were typed for this "
                                  "sign-in from a network it had not used. If that wasn't you, "
                                  "sign in again and go to Security. " + WHERE_SECURITY,
    # not an end - the session waits for the owner's code (Phase 7a, N19)
    sessions.CONFIRM_AGAIN: "This sign-in is being used from a network it has not used before. "
                            "Type the code from your authenticator app to go on.",
    # not an end either - Block refuses the request; the session goes on from a trusted network (N192)
    sessions.OUTSIDE_COUNTRY: "This network is outside the countries your organisation trusts. An "
                              "administrator must approve it. Your administrators have been told.",
}


SERVICE_TOKEN_REFUSED = ("A service token cannot be used here - it opens only the endpoints "
                         "of its scopes.")


class SessionEnded(HTTPException):
    """401 for a request without a usable session; main.py answers it as
    {"detail": sentence, "code": why[, "where": the newer sign-in]} - in the
    BODY, since CORS exposes only Retry-After to a console on another origin."""

    def __init__(self, code: str, where: dict | None = None):
        code = code if code in ENDED_SENTENCES else sessions.SIGNED_OUT
        super().__init__(status.HTTP_401_UNAUTHORIZED, ENDED_SENTENCES[code],
                         headers={"WWW-Authenticate": "Bearer"})
        self.code = code
        self.where = where


# The account a console tab shows (Phase 8, N1005 - the portal's own rule, X-Portal-As): its address,
# percent-encoded as UTF-8 (the page's encodeURIComponent), so any address fits a header (check_tab).
AS_HEADER = "X-Console-As"
OTHER_ACCOUNT = "This browser is now signed in to another account."
_BROKEN_ESCAPE = re.compile(r"%(?![0-9A-Fa-f]{2})")       # a "%" that is not "%" and two hex digits


class OtherAccount(HTTPException):
    """409: the tab names another account (X-Console-As) than the one whose
    session the browser holds now - nothing was done (check_tab); main.py
    answers {"detail", "code": "other_account"}."""

    def __init__(self):
        super().__init__(status.HTTP_409_CONFLICT, OTHER_ACCOUNT)


# --- password hashing ----------------------------------------------------
def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _PBKDF2_ROUNDS)
    return f"pbkdf2${_PBKDF2_ROUNDS}${urlsafe_b64encode(salt).decode()}${urlsafe_b64encode(dk).decode()}"


# the password of an account whose owner said a sign-in wasn't them (Phase 7a,
# N9): it opens nothing until the owner sets a new one with a reset link
RESET_BY_OWNER = "!reset-by-owner"


def is_password_hash(stored: str | None) -> bool:
    """A real password hash (not None, not a lock such as the downgrade's
    "!locked-by-downgrade")."""
    return isinstance(stored, str) and stored.startswith("pbkdf2$")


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


# --- the session's cookies (browser) ---------------------------------------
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


# The portal's admin sign-in (/auth/verify) comes from the portal SERVER, so
# its own address and browser say nothing about the admin (review S5). The
# portal forwards the admin's, and proves it is the organisation's portal
# with that organisation's portal service token.
PORTAL_TOKEN_HEADER = "X-Portal-Token"
PORTAL_TENANT_HEADER = "X-Portal-Tenant"
PORTAL_CLIENT_IP_HEADER = "X-Portal-Client-IP"
PORTAL_CLIENT_UA_HEADER = "X-Portal-Client-UA"
PORTAL_CLIENT_DEVICE_HEADER = "X-Portal-Client-Device"


def forwarded_device(headers) -> str | None:
    """The admin's device cookie as the portal forwards it with a sign-in
    (Phase 7a, N5): its value, "" when the admin's browser has none yet -
    None when the portal sends no such header (one older than Phase 7: no
    device is looked at, only the network). Trust it only for a sign-in
    whose forwarding portal_forwarded proved."""
    return headers.get(PORTAL_CLIENT_DEVICE_HEADER)


def portal_forwarded(headers, db: Session) -> tuple[str, str | None, str] | None:
    """(the admin's address, their browser's User-Agent, the organisation)
    as the portal forwards them with a sign-in - or None, and then the
    caller's own count: only a request carrying the organisation's own portal
    service token may name them (anyone can call /verify), with a real IP
    address. The token is compared as bytes (any header value, non-ASCII
    included, is simply no match). A forwarding dropped for its token is
    logged (review SF3): the portal's stale token - rotated in the console
    before the portal's Settings, or none left - which N124 makes a sign-in
    with no network; the organisation it named and why, never a token or the
    address it forwarded. A token this server cannot read is said as that,
    with the CryptoError's own words (the second review's R2)."""
    claim = forwarded_claim(headers)
    if claim is None:
        return None
    ip, ua, tenant_id, token = claim
    stored, unreadable = _portal_token_read(db, tenant_id)
    if not stored or not hmac.compare_digest(token.encode("utf-8", "surrogateescape"),
                                             stored.encode("utf-8")):
        log.warning("a sign-in forwarded by a portal for the organisation %r was not proved: %s - the "
                    "caller's own address is recorded, with no network", tenant_id[:64],
                    "its token is not the organisation's portal service token" if stored
                    else f"its portal service token cannot be read ({unreadable})" if unreadable
                    else "there is no portal service token for that organisation (or no such organisation)")
        return None
    return ip, ua, tenant_id


def forwarded_claim(headers) -> tuple[str, str | None, str, str] | None:
    """What a forwarded sign-in claims - (address, User-Agent, organisation,
    portal token) - read from the headers alone, not yet proved. None when it
    claims nothing usable (no token or organisation, no real IP address)."""
    token, tenant_id = headers.get(PORTAL_TOKEN_HEADER), headers.get(PORTAL_TENANT_HEADER)
    if not token or not tenant_id:
        return None
    try:
        ip = str(ipaddress.ip_address((headers.get(PORTAL_CLIENT_IP_HEADER) or "").strip()))
    except ValueError:
        return None
    return ip, (headers.get(PORTAL_CLIENT_UA_HEADER) or "")[:512] or None, tenant_id, token


def portal_service_token(db: Session, tenant_id: str) -> str | None:
    """The organisation's portal service token (a database read and a
    decryption) - None: no such organisation, no token, or unreadable under
    this server's key (no proof). The token column alone is read (N2984)."""
    return _portal_token_read(db, tenant_id)[0]


def _portal_token_read(db: Session, tenant_id: str) -> tuple[str | None, str | None]:
    """(the organisation's portal service token - None: no such
    organisation, no token, or unreadable -, why it cannot be read - None
    when it could): portal_service_token's read, with the CryptoError's own
    message kept for portal_forwarded's line (the second review's R2) -
    crypto's messages name a setting, never a value."""
    from app.crypto import CryptoError
    try:
        token = db.execute(select(m.Tenant.portal_service_token).where(m.Tenant.id == tenant_id)).scalar()
    except CryptoError as unreadable:
        return None, str(unreadable)
    return token, None


def set_session_cookies(response: Response, token: str, session: m.AuthSession) -> None:
    """The httpOnly session cookie plus its JS-readable CSRF companion; the
    old sign-in's cookies go. Called on login.

    SameSite=Lax everywhere (review FX18): the console is served on the API's
    own host (the built files behind the same server or reverse proxy, as
    Vite's proxy does in development), so its requests are same-site. A
    console on another site could not work anyway - it cannot read the
    host-only CSRF cookie, so every write would be refused. Lax also keeps the
    cookie off a cross-site <img> or fetch GET, so another site cannot make a
    signed-in browser count as active or write a super admin's visit note.
    CSRF is still enforced explicitly (verify_csrf). Secure and the __Host-
    names are production-only (they need HTTPS)."""
    secure = settings.is_production()
    for name, value, httponly in ((SESSION_COOKIE, token, True),
                                  (CSRF_COOKIE, csrf_value(session.id), False)):
        response.set_cookie(cookie_name(name), value, max_age=_COOKIE_MAX_AGE,
                            httponly=httponly, secure=secure, samesite="lax", path="/")
    for name in LEGACY_COOKIES:
        response.delete_cookie(name, path="/")


# --- the device cookie (Phase 7a, N1): which browser signed in before ----------
DEVICE_COOKIE = "pa_device"
_DEVICE_MAX_AGE = int(devices.LIFE.total_seconds())


def device_value(request: Request) -> str | None:
    """This browser's device cookie - None when it has none, or one that is
    not ours (app/accounts/devices.py: then it is a new device). In
    production only the __Host- cookie counts: one without the prefix could
    have been set by another subdomain."""
    return devices.well_formed(request.cookies.get(cookie_name(DEVICE_COOKIE)))


def set_device_cookie(response: Response, value: str | None) -> None:
    """Set (or renew) the device cookie - at a completed sign-in. httpOnly,
    SameSite=Lax like the session's; kept devices.LIFE. Signing out keeps it
    (clear_session_cookies leaves it alone): it opens nothing. None: no
    device was looked at - nothing is set."""
    if value is None:
        return
    response.set_cookie(cookie_name(DEVICE_COOKIE), value, max_age=_DEVICE_MAX_AGE, httponly=True,
                        secure=settings.is_production(), samesite="lax", path="/")


def clear_session_cookies(request: Request, response: Response) -> None:
    """Called on logout. Only a server round-trip can clear an httpOnly
    cookie - JS cannot delete it itself, which is the point of httpOnly. (A
    __Host- cookie is replaced only by one with the same attributes.) Only
    cookies the request presented are removed (see presented): another
    site's form cannot sign anyone out."""
    if not (presented(request, SESSION_COOKIE, CSRF_COOKIE)
            or any(request.cookies.get(name) for name in LEGACY_COOKIES)):
        return
    secure = settings.is_production()
    for name, httponly in ((SESSION_COOKIE, True), (CSRF_COOKIE, False)):
        response.delete_cookie(cookie_name(name), path="/", secure=secure, httponly=httponly,
                               samesite="lax")
    for name in LEGACY_COOKIES:
        response.delete_cookie(name, path="/")


# --- an unfinished sign-in (Phase 6b): the password was right, the second step
# - the authenticator's code, or setting two-step sign-in up - is still to come
PENDING_COOKIE = "pa_pending"
PENDING_CSRF_COOKIE = "pa_pending_csrf"
START_AGAIN = "This sign-in has ended - sign in again with your password."
NOT_THIS_SIGN_IN = ("This is not the sign-in this browser is in the middle of (missing or invalid CSRF "
                    "token) - nothing was changed.")
WRONG_STEP = "This sign-in is at another step - it goes on there."


class StepRefused(HTTPException):
    """A refusal of a sign-in's second step, answered {"detail", "code"} plus
    what the page needs (main.py). Never the 401 of an ended SESSION: there
    is none yet - the console must not say "you were signed out". `forget`:
    the sign-in is over, its cookies go with the answer. `notices`: the
    emails the refusal causes (a lock, too many wrong codes - Phase 7a), for
    the caller to send once it has committed (two_step.refuse)."""

    def __init__(self, status_code: int, detail: str, code: str, *,
                 headers: dict | None = None, forget: bool = False, notices=(), **more):
        super().__init__(status_code, detail, headers=headers)
        self.code = code
        self.forget = forget
        self.notices = tuple(notices)
        self.more = more


def start_again() -> StepRefused:
    return StepRefused(status.HTTP_401_UNAUTHORIZED, START_AGAIN, "start_again", forget=True)


def set_pending_cookies(response: Response, token: str, session: m.AuthSession) -> None:
    """The unfinished sign-in's OWN two cookies - never the session's: a
    sign-in begun in one tab leaves the session another tab is using alone
    until it is finished. They live as long as the sign-in may, and are
    SameSite=Strict: only the console's own pages continue a sign-in."""
    life = int((as_utc(session.expires_at) - as_utc(session.created_at)).total_seconds())
    secure = settings.is_production()
    for name, value, httponly in ((PENDING_COOKIE, token, True),
                                  (PENDING_CSRF_COOKIE, csrf_value(session.id), False)):
        response.set_cookie(cookie_name(name), value, max_age=life, httponly=httponly,
                            secure=secure, samesite="strict", path="/")


def presented(request: Request, *names: str) -> bool:
    """Did the request bring one of these cookies? An answer removes a cookie
    pair only then: another site's link or form arrives WITHOUT them (they
    are SameSite) - its answer must not end the sign-in this browser is in
    the middle of, nor sign anyone out (review S3)."""
    return any(request.cookies.get(cookie_name(name)) for name in names)


def clear_pending_cookies(request: Request, response: Response) -> None:
    """Removes the unfinished sign-in's two cookies - if the request
    presented them (see presented)."""
    if not presented(request, PENDING_COOKIE, PENDING_CSRF_COOKIE):
        return
    secure = settings.is_production()
    for name, httponly in ((PENDING_COOKIE, True), (PENDING_CSRF_COOKIE, False)):
        response.delete_cookie(cookie_name(name), path="/", secure=secure, httponly=httponly,
                               samesite="strict")


def unfinished_sign_in(request: Request, db: Session,
                       stages=sessions.UNFINISHED) -> m.AuthSession:
    """The unfinished sign-in this browser is in the middle of (its cookie),
    at one of `stages` - read fresh from the database; StepRefused
    "start_again" when there is none (any more). A state change must carry
    that sign-in's own CSRF value - else 403 "not_this_sign_in": the page
    that asks shows an earlier sign-in (another tab began a new one since: a
    browser has one cookie pair), or it is not the console's page at all. A
    sign-in that is live at another step: 409 "wrong_step". Neither of the
    two ends, checks or counts anything (review FX14)."""
    try:
        row = sessions.find(db, request.cookies.get(cookie_name(PENDING_COOKIE)),
                            m.SessionApp.console, stages=sessions.UNFINISHED)
    except sessions.Ended:
        raise start_again() from None
    try:
        verify_csrf(request, csrf_value(row.id))
    except HTTPException as refused:
        raise StepRefused(refused.status_code, NOT_THIS_SIGN_IN, "not_this_sign_in") from None
    if row.stage not in stages:
        raise StepRefused(status.HTTP_409_CONFLICT, WRONG_STEP, "wrong_step")
    return row


def presented_token(request: Request, header_token: Optional[str]) -> tuple[Optional[str], bool]:
    """(token, came by cookie): an Authorization header wins (explicit
    intent); otherwise the session cookie."""
    if header_token:
        return header_token, False
    return request.cookies.get(cookie_name(SESSION_COOKIE)), True


def may_send_a_file(request: Request) -> bool:
    """Does the request come from somebody - a console session or a script's
    service token that can be used now (N3767)? Asked before a large body is
    taken (body_limit.py), so an outsider's file is never written; the
    route's own check still decides what they may do, and says why not. When
    the database cannot say right now, the route answers for itself."""
    from app.db import base
    scheme, value = get_authorization_scheme_param(request.headers.get("authorization"))
    token, by_cookie = presented_token(request, value if scheme.lower() == "bearer" else None)
    if not token:
        return False
    try:
        with base.SessionLocal() as db:
            if not by_cookie and service_tokens.looks_like(token):
                service_tokens.find(db, token)
            else:
                sessions.find(db, token, m.SessionApp.console)
    except (service_tokens.Refused, sessions.Ended):
        return False
    except SQLAlchemyError:
        pass
    return True


# --- dependencies --------------------------------------------------------
class CurrentUser:
    def __init__(self, claims: dict, session: m.AuthSession | None = None):
        self.id = claims.get("sub")
        self.email = claims.get("email")
        self.role = claims.get("role")
        self.tenant_id = claims.get("tenant_id")
        self.department_scope = claims.get("dept")
        self.session = session

    @property
    def is_super_admin(self) -> bool:
        return self.role == "super_admin"


def _authenticate(request: Request, header_token: Optional[str], db: Session, *,
                  touch: bool, stay: bool = False, network: bool = True) -> CurrentUser:
    """The request's console session, checked (audit H1): unusable -> 401
    with why. Used from another browser than the one that signed in, it
    ends (require_same_browser); from a tab that names another account it
    is refused next, before anything happens (check_tab: 409, N1005); from
    a network it has not used, it waits
    for the owner's code (require_known_network - unless `network` is False:
    the request that brings that code). By cookie, a state change must carry
    the session's CSRF value. The account is re-read every time: missing or not active -> 401; role,
    organisation and department come from the database, so disabling,
    removing or demoting someone takes effect at once. A super administrator
    opening an organisation's data is noted in that organisation's audit log
    (app/accounts/oversight.py, Gate 1 Q1)."""
    token, by_cookie = presented_token(request, header_token)
    if not token:
        raise SessionEnded(sessions.SIGNED_OUT)
    if not by_cookie and service_tokens.looks_like(token):
        raise HTTPException(status.HTTP_403_FORBIDDEN, SERVICE_TOKEN_REFUSED)
    try:
        row = sessions.find(db, token, m.SessionApp.console)
    except sessions.Ended as ended:
        if ended.session is not None:         # another account's ENDED session: refused as a live one (N1127)
            check_tab(request, db, ended.session)
        raise SessionEnded(ended.code, sessions.where_signed_in(db, ended.session)) from None
    audit_context.note_session(row.id)        # the audit rows this request writes say so
    require_same_browser(request, db, row)
    check_tab(request, db, row)               # not another account's tab (N1005): before anything else
    if by_cookie:
        verify_csrf(request, csrf_value(row.id))
    account = db.get(m.User, row.user_id)
    if account is None or account.status != m.UserStatus.active:
        raise SessionEnded(sessions.REMOVED)
    if account.role == m.UserRole.dept_viewer and not (account.department_scope or "").strip():
        # fail closed: a blank department would mean "every department"
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account has no department yet - "
                                                       "ask your administrator to set one.")
    if network:
        require_known_network(request, db, row, account)
    tenant_id = request.path_params.get("tenant_id")
    if account.role == m.UserRole.super_admin and isinstance(tenant_id, str):
        from app.accounts import oversight
        try:
            oversight.note_opened(account.id, account.email, tenant_id, row.id, db=db,
                                  ip=client_ip(request), user_agent=request.headers.get("user-agent"))
        except oversight.NoteNotWritten:     # fail closed: no data without the record
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                                "The server is busy - try again in a moment.",
                                headers={"Retry-After": str(int(
                                    oversight.RETRY_AFTER.total_seconds()))}) from None
    if touch:
        sessions.touch(db, row, stay=stay)
    return CurrentUser({"sub": account.id, "email": account.email, "role": account.role.value,
                        "tenant_id": account.tenant_id, "dept": account.department_scope},
                       session=row)


def require_same_browser(request: Request, db: Session, row: m.AuthSession) -> None:
    """A console session used from another browser than the one it signed in
    with (Phase 7a, N6 (i); sessions.same_browser) - its token was copied -
    ends at once, before the request does anything (CSRF included), for the
    owner too: 401 `different_browser`. The person and their administrators
    are told once - by the request that ended it - and only after the
    commit. Not for the portal's admin sessions: the backend sees only the
    portal server, the portal checks its admins' browsers itself."""
    family = sessions.ua_family(request.headers.get("user-agent"))
    if sessions.same_browser(row.ua_family, family):
        return
    _end_in_another_browser(db, row, family, client_ip(request))


def check_tab(request: Request, db: Session, row: m.AuthSession) -> None:
    """409 when the tab names another account (X-Console-As) than the one
    whose console session this is (Phase 8, N1005 - review RS1; the
    portal's check_tab) - BEFORE anything happens: after the same-browser
    check, before CSRF, the account's, country and network checks, the
    super administrator's note and the activity write; the sign-out too.
    Compared as a sign-in compares addresses (normalise_email). A value that
    cannot be decoded names no account: 409 too. A request without the
    header is not refused (a script, an older page). A session whose account
    is gone (a removal mid-request) is not compared - nobody knows its
    address any more: the checks after this say it has ended. An ENDED
    session is compared too (N1127): that account's end, and where it signed
    in again, are told only to a tab that names it or names none. Not for the
    portal's admin sessions nor an unfinished sign-in."""
    shown = request.headers.get(AS_HEADER)
    if shown is None:
        return
    account = db.get(m.User, row.user_id)
    if account is None:          # gone (a removal mid-request): the checks after say so - 401 removed
        return
    named = _named(shown)
    if named is None or normalise_email(named) != normalise_email(account.email):
        raise OtherAccount()


def _named(value: str) -> str | None:
    """The address X-Console-As names: percent-encoded UTF-8 decoded (the
    inverse of the page's encodeURIComponent - a "+" stays a "+"); None
    when it cannot be decoded - a "%" without two hex digits after it, or
    bytes that are not UTF-8."""
    if _BROKEN_ESCAPE.search(value):
        return None
    try:
        return unquote(value, errors="strict")
    except UnicodeDecodeError:
        return None


def require_known_network(request: Request, db: Session, row: m.AuthSession, account: m.User) -> None:
    """A console session used from a network it does not know (Phase 7a,
    N19; accounts/networks.py) waits for the owner's code: 401
    `confirm_again` - not an end - before the request does anything, and it
    is no activity. The network is noted for the session. Every request
    waits - End, Forget and "This wasn't me" too (the user's Gate 2 answer
    A2 withdrew N126) - but the sign-out, and the portal's admin sessions
    (the portal checks those). FIRST the country check
    (require_inside_country): a network outside the trusted countries is
    refused under Block even when it is otherwise known (N192)."""
    from app.accounts import networks
    network = sessions.ip_prefix(client_ip(request))
    require_inside_country(request, db, row, account, network)
    if networks.known(db, row, network, tenant_id=account.tenant_id, device=device_value(request),
                      family=sessions.ua_family(request.headers.get("user-agent"))):
        return
    networks.note_pause(db, row, network)
    raise SessionEnded(sessions.CONFIRM_AGAIN)


def require_inside_country(request: Request, db: Session, row: m.AuthSession, account: m.User,
                           network: str | None) -> tuple:
    """The country check of a running console session (Phase 7b, N192, N205,
    N207): where `network` stands NOW - the files and, with the lookup
    ticked, its REMEMBERED answer (trusted_countries.where_now: it never
    waits and sends nothing). Off, no data, no address, inside: nothing.
    Outside: put on record (_outside_on_record); under Block without an
    allowance that covers it the request is refused - 401 `outside_country`,
    NOT an end: the session is not revoked, the request does nothing else
    and is no activity, and it goes on from a trusted network. Alert, or an
    allowance: on to N19's check. Every request of the session asks it
    (require_known_network), and so does the code to go on
    (routes_auth.confirm_network) before it looks at a code. Inside by the
    files with nothing remembered yet, the lookup's question goes out in the
    background (ask_for_session). Returns (the setting, where the network
    stands) - what the code to go on's day trust asks (N188)."""
    from app.accounts import sign_in_watch, trusted_countries
    setting, where = trusted_countries.where_now(db, account.tenant_id, network)
    if where.where != trusted_countries.OUTSIDE:
        ask_for_session(row, account.id, network, where,
                        family=sessions.ua_family(request.headers.get("user-agent")))
        return setting, where
    block = setting.mode == m.CountryMode.block.value
    allowed = block and trusted_countries.covered(db, account.id, where.outside, sessions._now())
    outside = sign_in_watch.Outside(where, setting.countries, setting.mode, allowed)
    _outside_on_record(request, db, row, account, network, outside)
    if outside.kind == m.SignInEventKind.blocked_country:
        raise SessionEnded(sessions.OUTSIDE_COUNTRY)
    return setting, where


def _outside_on_record(request: Request, db: Session, row: m.AuthSession, account: m.User,
                       network: str | None, outside) -> None:
    """The ONE writer (sign_in_watch.outside_country, running=True) puts the
    session's use of `network` on record - once per session, network and
    kind (N303). First plain reads in the request's own session: when the
    event is there already, or the session is past S4's cap
    (sign_in_watch.past_the_cap - FX6, N427), nothing is written - no write
    lock for every request. Else a short write of its own beside the request
    (base.side_write, as networks.note_pause), waiting at most
    sessions.TOUCH_WAIT_MS; the emails after ITS commit. A busy database:
    skipped and logged - the next request tries again."""

    from app.accounts import sign_in_watch
    from app.api import two_step
    from app.db import base
    if sign_in_watch.on_record(db, account.id, row.id, network, outside.kind):
        return
    if sign_in_watch.past_the_cap(db, account.id, row.id):     # its line is said; nothing to write
        return
    family = sessions.ua_family(request.headers.get("user-agent"))

    def write(conn) -> list:
        notices = sign_in_watch.outside_country(db, account, app=m.SessionApp(row.app), session_id=row.id,
                                                family=family, network=network, outside=outside,
                                                running=True)
        db.flush()
        return notices
    try:
        notices = base.side_write(db, write, sessions.TOUCH_WAIT_MS)
    except SQLAlchemyError as exc:
        log.warning("session %s: its use of a network outside the trusted countries was not put on record "
                    "(%s) - the next request tries again", row.id, type(exc).__name__)
        return
    two_step.notify(*notices)


# --- the lookup service for a running session (Phase 7b, N207) ------------------------------------------
ASKED_MAX = 4096         # (session, network) pairs a request asked about, kept in this process at most
_asked: dict[tuple[str, str], tuple | None] = {}    # oldest first; (time, why): refused unsent (FX16, FX76)
_carried: dict[tuple[str, str], tuple] = {}   # what a refused first ask carried: (device, trusted, sign_in)
_asked_lock = threading.Lock()


def _first_time(session_id: str, network: str, now: datetime) -> bool:
    """True the first time a request of `session_id` asks about `network` in
    this process - and again once a question the lookup refused unsent has
    waited its time (_again: FX16); a small memo; past ASKED_MAX the oldest
    pair is forgotten."""
    key = (session_id, network)
    with _asked_lock:
        if key in _asked:
            refused = _asked.pop(key)
            if refused is None or not _again(*refused, now):
                _asked[key] = refused
                return False
        while len(_asked) >= ASKED_MAX:
            del _asked[next(iter(_asked))]
        _asked[key] = None
        return True


def refused_unsent(session_id: str, network: str, now: datetime, *, why: str | None = None,
                   device: str | None = None, trusted: datetime | None = None,
                   sign_in: bool = False) -> None:
    """The lookup sent no question about `network` for this session - the
    breaker, the cap, too many waiting, the account's quota (the
    silent-failure review's F3, N433): kept with its time and `why` (the
    lookup's NotAsked - FX76), so a later request asks again (_again) - for
    a sign-in's question, about the session's own network too. What the
    first ask carried - the device and the day trust its sign-in or code to
    go on gave - is kept with it, so the later ask's answer clears that
    trust as a first answer would (the re-review's RS5, FX82)."""
    key = (session_id, network)
    with _asked_lock:
        _asked.pop(key, None)
        _carried.pop(key, None)
        while len(_asked) >= ASKED_MAX:
            del _asked[next(iter(_asked))]
        _asked[key] = (now, why)
        if trusted is not None:
            while len(_carried) >= ASKED_MAX:
                del _carried[next(iter(_carried))]
            _carried[key] = (device, trusted, sign_in)


def _carried_by(session_id: str, network: str) -> tuple | None:
    """What a refused first ask carried (device, trusted, sign_in) - taken: once."""
    with _asked_lock:
        return _carried.pop((session_id, network), None)


def _refused_unsent(session_id: str, network: str) -> bool:
    with _asked_lock:
        return _asked.get((session_id, network)) is not None


def _refused_today(session_id: str, network: str, now: datetime) -> bool:
    """Was this pair's question refused unsent earlier this UTC day (in this
    process)? That refusal was counted as not asked: a refusal of the
    question asked again is not counted again that day - each refused pair
    counts once a day (FX76, N620)."""
    with _asked_lock:
        refused = _asked.get((session_id, network))
    return refused is not None and refused[0].date() == now.date()


def _again(refused: datetime, why: str | None, now: datetime) -> bool:
    """A question refused unsent is asked again after BREAKER_FOR - or once
    the UTC day has changed, as the caps' day does; one refused for the
    day's cap or the account's quota only then: neither frees before
    midnight (FX76, N620)."""
    from app.countries import lookup
    if now.date() != refused.date():
        return True
    return why not in lookup.DAILY_REFUSALS and now - refused >= lookup.BREAKER_FOR


def ask_for_session(row: m.AuthSession, user_id: str, network: str | None, where, *, family: str | None,
                    device: str | None = None, trusted: datetime | None = None) -> None:
    """The lookup's question about a network a RUNNING session uses (N207):
    only when it is not the session's own (its sign-in asked), the files put
    it inside by a country's code, the tick is on and a service is there
    (`where.ask`), and nothing is remembered for it yet (`where.second`) - in
    the background, with late_answer as its callback; nothing waits for it.
    A request asks once per session and network in this process (the memo):
    never a question or a callback per request. The code to go on that gave a
    day trust asks with a callback of its own (`device`, `trusted`) that
    clears that trust when the answer puts the network outside - once: the
    network is known from then on. A question the lookup refused unsent is
    asked again once it has waited (refused_unsent, FX16; a daily refusal
    the next UTC day - FX76) - the session's own network too, when its
    sign-in's question was refused so; refused again the same day, it is
    not counted again (N620)."""
    if not where.ask or where.second is not None:
        return
    if network == row.ip_prefix and not _refused_unsent(row.id, network):
        return
    from app.countries import lookup
    now = lookup._now()
    counted = _refused_today(row.id, network, now)      # read before _first_time forgets the refusal
    if trusted is None and not _first_time(row.id, network, now):
        return
    sign_in = False
    carried = _carried_by(row.id, network) if trusted is None else None
    if carried is not None:                # asked again: what its first ask carried (FX82)
        device, trusted, sign_in = carried
    asked = lookup.ask(network, partial(late_answer, user_id=user_id, app=m.SessionApp(row.app),
                                        session_id=row.id, judged=network, network=network, family=family,
                                        device=device, trusted=trusted, sign_in=sign_in), account=user_id,
                       counted=counted)
    if not asked:                          # its text says why (FX76)
        refused_unsent(row.id, network, now, why=asked, device=device, trusted=trusted, sign_in=sign_in)


LATE_TRIES = 3          # the late answer's transaction: tried this often on a busy database (FX23, N441),
LATE_PAUSE_S = 2.0      # this long apart - each try waits at most SIGN_IN_WAIT_MS for the write lock


def late_answer(answer, *, user_id: str, app: m.SessionApp, session_id: str, judged: str,
                network: str | None, family: str | None, device: str | None,
                trusted: datetime | None, sign_in: bool = False) -> None:
    """The lookup's LATE answer (N207), in a worker's thread - ONE function
    for a sign-in that went on by the files (routes_auth._ask_late:
    `sign_in`) and for a running session's request or code to go on
    (ask_for_session). When it puts `judged` outside under the setting as it
    is NOW (Off meanwhile, the tick taken off, an account disabled
    meanwhile: nothing), the ONE writer puts it on record for that session
    and network - once per session, network and kind, whoever comes first (a
    request of that session) - in a short transaction of its own, with the
    emails after its commit; the day trust given with the question (on
    `device`, until `trusted`) is cleared. The words are a signed-in
    session's (N304) - a sign-in's own under Alert. From then on Block
    refuses that session's next request from there (require_inside_country
    reads the remembered answer). An answer that agrees, the service's "no
    country", or none: nothing.
    A busy database - its write lock held past two_step.SIGN_IN_WAIT_MS (a
    roster import), on Postgres a lock wait or a deadlock: the transaction
    is tried again, LATE_TRIES times in all, LATE_PAUSE_S apart (FX23 - the
    late reviews' Q2, N441) - under Alert it is the only writer of the event
    and its emails when no request follows (N207). Still busy: an error line
    that names the session."""
    from sqlalchemy.exc import OperationalError

    from app.api import two_step
    for tried in range(1, LATE_TRIES + 1):
        try:
            notices = _late_answer_written(answer, user_id=user_id, app=app, session_id=session_id,
                                           judged=judged, network=network, family=family, device=device,
                                           trusted=trusted, sign_in=sign_in)
            break
        except OperationalError as exc:
            if tried == LATE_TRIES:
                log.error("session %s: the lookup's late answer could not be put on record - the database "
                          "was still busy after %d tries (%s); nobody was told of it, and a day trust given "
                          "with the question stays", session_id, LATE_TRIES, type(exc).__name__)
                return
            sleep(LATE_PAUSE_S)
    two_step.notify(*notices)


def _late_answer_written(answer, *, user_id: str, app: m.SessionApp, session_id: str, judged: str,
                         network: str | None, family: str | None, device: str | None,
                         trusted: datetime | None, sign_in: bool) -> list:
    """late_answer's one transaction: the emails to send once it has
    committed (none: nothing to put on record). Its writes wait at most
    two_step.SIGN_IN_WAIT_MS for the database's write lock."""
    from app.accounts import sign_in_watch, trusted_countries
    from app.api import two_step
    from app.countries import standing
    from app.db import base
    with base.SessionLocal() as db:
        user = db.get(m.User, user_id)
        if user is None or user.status != m.UserStatus.active:
            return []
        setting = trusted_countries.effective(db, user.tenant_id)
        where = standing.stand(setting.on, setting.countries, judged, second_source=setting.second_source,
                               available=True, answer=answer)
        if where.where != standing.OUTSIDE:
            return []
        restore = base.short_lock_wait(db.connection(), two_step.SIGN_IN_WAIT_MS)   # each try
        try:
            allowed = trusted_countries.covered(db, user.id, where.outside, sessions._now())   # Block only
            notices = sign_in_watch.outside_country(
                db, user, app=app, session_id=session_id, family=family, network=network,
                outside=sign_in_watch.Outside(where, setting.countries, setting.mode, allowed),
                running=not sign_in or setting.mode == m.CountryMode.block.value, late=True)
            if trusted is not None and device is not None:
                devices.untrust(db, user.id, app, device, trusted)
        finally:
            restore()
        db.commit()
    return notices


def _end_in_another_browser(db: Session, row: m.AuthSession, family: str | None,
                            ip: str | None) -> NoReturn:
    from app.accounts import sign_in_watch
    from app.api import two_step
    notices = []
    if sessions.revoke(db, row.id, sessions.DIFFERENT_BROWSER):
        account = db.get(m.User, row.user_id)
        if account is not None:
            notices = sign_in_watch.different_browser(db, account, row, family=family,
                                                      network=sessions.ip_prefix(ip))
    db.commit()
    two_step.notify(*notices)
    raise SessionEnded(sessions.DIFFERENT_BROWSER)


def get_current_user(request: Request, header_token: Optional[str] = Depends(bearer_token),
                     db: Session = Depends(get_db)) -> CurrentUser:
    """The signed-in console user; the request counts as activity."""
    return _authenticate(request, header_token, db, touch=True)


def get_staying_user(request: Request, header_token: Optional[str] = Depends(bearer_token),
                     db: Session = Depends(get_db)) -> CurrentUser:
    """The keepalive ("Stay signed in"): activity that is ASKED for - the
    last-seen write is tried even while a failed one pauses the session's
    ordinary requests (re-review L1)."""
    return _authenticate(request, header_token, db, touch=True, stay=True)


def get_session_user(request: Request, header_token: Optional[str] = Depends(bearer_token),
                     db: Session = Depends(get_db)) -> CurrentUser:
    """The same check WITHOUT counting as activity: asking "am I still signed
    in?" must not keep a session alive (GET /auth/session)."""
    return _authenticate(request, header_token, db, touch=False)


def get_confirming_user(request: Request, header_token: Optional[str] = Depends(bearer_token),
                        db: Session = Depends(get_db)) -> CurrentUser:
    """The session that brings the owner's code for a network it has not used
    (POST /auth/session/confirm, N19): every check but that one, and no
    activity. The country check (require_inside_country) is the route's own
    first step - it needs the answer for the day trust (Phase 7b, N188)."""
    return _authenticate(request, header_token, db, touch=False, network=False)


def get_portal_admin(header_token: Optional[str] = Depends(bearer_token),
                     db: Session = Depends(get_db)) -> CurrentUser:
    """The portal admin session the PORTAL SERVER presents (Phase 6a-1, Gate 1
    Q5 A): its own token as Bearer, never a cookie - no browser ever holds it.
    The portal re-checks its admin's session here; that counts as the
    admin's activity. Ended -> 401 with why, as for the console."""
    if not header_token:
        raise SessionEnded(sessions.SIGNED_OUT)
    try:
        row = sessions.find(db, header_token, m.SessionApp.portal_admin)
    except sessions.Ended as ended:
        raise SessionEnded(ended.code, sessions.where_signed_in(db, ended.session)) from None
    audit_context.note_session(row.id)
    account = db.get(m.User, row.user_id)
    if account is None or account.status != m.UserStatus.active:
        raise SessionEnded(sessions.REMOVED)
    sessions.touch(db, row)
    return CurrentUser({"sub": account.id, "email": account.email, "role": account.role.value,
                        "tenant_id": account.tenant_id, "dept": account.department_scope},
                       session=row)


def require_roles(*roles: str):
    """Dependency factory: allow only the given roles (super_admin always ok)."""
    allowed = set(roles) | {"super_admin"}

    def _dep(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                f"role '{user.role}' not permitted here")
        return user

    return _dep

def require_roles_quiet(*roles: str):
    """require_roles WITHOUT counting as activity (Phase 9c, S4 - SR-02): for a page that polls - R9's live
    trace, C2's run explanation - which must never keep a session alive, as asking "am I still signed in?"
    does not (get_session_user: `_authenticate(..., touch=False)`). Every other check is require_roles' own -
    the session's, the same browser, the tab's account, CSRF by cookie, the account read again, a viewer's
    department, the network, the super administrator's note - and its roles (super_admin always ok)."""
    allowed = set(roles) | {"super_admin"}

    def _dep(user: CurrentUser = Depends(get_session_user)) -> CurrentUser:
        if user.role not in allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                f"role '{user.role}' not permitted here")
        return user

    return _dep


def require_roles_or_scope(scope: str, *roles: str):
    """People with `roles` (super_admin always) - or a script's service token
    of the organisation in the path that holds `scope` (Phase 6a-1, Gate 1
    Q4). The audit log names such a request's actor "service:<name>"."""
    if scope not in service_tokens.SCOPES:
        raise ValueError(f"unknown service token scope {scope!r}")
    allowed = set(roles) | {"super_admin"}

    def _dep(request: Request, header_token: Optional[str] = Depends(bearer_token),
             db: Session = Depends(get_db)) -> CurrentUser:
        if service_tokens.looks_like(header_token):
            return _service(request, header_token, db, scope)
        user = _authenticate(request, header_token, db, touch=True)
        if user.role not in allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                f"role '{user.role}' not permitted here")
        return user

    return _dep


def _service(request: Request, token: str, db: Session, scope: str) -> CurrentUser:
    try:
        row = service_tokens.find(db, token)
    except service_tokens.Refused as refused:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(refused),
                            headers={"WWW-Authenticate": "Bearer"}) from None
    if request.path_params.get("tenant_id") != row.tenant_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "This service token belongs to another organisation.")
    if scope not in (row.scopes or []):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            f"This service token may not do this - it needs the {scope} scope.")
    service_tokens.touch(db, row)
    return CurrentUser({"sub": row.id, "email": f"service:{row.name}", "role": "service",
                        "tenant_id": row.tenant_id, "dept": None})


def enforce_tenant(user: CurrentUser, tenant_id: str):
    """A non-super-admin may only touch their own tenant."""
    if user.is_super_admin:
        return
    if user.tenant_id != tenant_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "not permitted for this tenant")


def dept_filter_for(user: CurrentUser) -> Optional[str]:
    """A departmental viewer is scoped to their own department; others see all."""
    return served_department(user.role, user.department_scope)


def served_department(role: str, department: Optional[str]) -> Optional[str]:
    """The department whose figures an account of `role` is served: its own
    for a departmental viewer, None - the whole organisation - for every other
    role (dept_filter_for's rule, for an account as the database holds it:
    Campaign alerts' "seen", N1504)."""
    return department if role == "dept_viewer" else None


def visible_employee_filter(tenant_id: str, user: CurrentUser) -> list:
    """Whom the caller's aggregates cover: the tenant's active people (audit
    M6), only their own department for a departmental viewer."""
    conds = [m.Employee.tenant_id == tenant_id, m.Employee.active.is_(True)]
    dept = dept_filter_for(user)
    if dept:
        conds.append(m.Employee.department == dept)
    return conds


def visible_employee_ids(tenant_id: str, user: CurrentUser):
    """The same people as a subquery, for filtering in the database."""
    return select(m.Employee.id).where(*visible_employee_filter(tenant_id, user))


def visible_campaign_filter(tenant_id: str, user: CurrentUser) -> list:
    """Which campaigns the caller is served: the tenant's, only those that reached their people for a
    departmental viewer (N1139) - someone of `visible_employee_ids` was targeted in it or has an event in it
    (the events API records events without a target row) of a kind this version knows (M3, N3010). A local
    run reached nobody before its send, though its targets are written at its create: until its own row says
    it was sent it is none of theirs, whatever its status says (Phase 9c, N3646). Any other campaign is left
    out of every list and count, as if it did not exist."""
    conds = [m.Campaign.tenant_id == tenant_id]
    if dept_filter_for(user):
        people = visible_employee_ids(tenant_id, user)
        targeted = select(m.CampaignTarget.campaign_id).where(m.CampaignTarget.employee_id.in_(people))
        with_events = select(m.InteractionEvent.campaign_id).where(m.InteractionEvent.employee_id.in_(people),
                                                                   m.known_event_kinds())
        run = m.SimRun
        unsent = select(run.campaign_id).where(run.campaign_id == m.Campaign.id, run.sent_at.is_(None))
        conds += [or_(m.Campaign.id.in_(targeted), m.Campaign.id.in_(with_events)), ~unsent.exists()]
    return conds
