"""
Portal auth. Two principals, each with a server-side session (app/sessions.py,
Phase 6a-2) and its own pair of cookies:
  * employees - native accounts here (PBKDF2 password hash);
  * admins    - NOT stored here: PhishAwareness's /auth/verify checks their
                password and starts a portal admin session THERE, whose token
                only this server keeps (encrypted, on the admin's portal
                session). The portal asks PhishAwareness again at most once a
                minute (/auth/portal-session): ended there -> ended here; who
                they are (role, organisation) comes from that answer; no
                answer for 5 minutes -> refused until there is one (Gate 1 Q5 A).

A sign-in starts a session; the browser holds only its random token, in an
httpOnly cookie no script can read (audit M15's cookie half).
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
import logging
import os
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta
from functools import partial
from time import sleep
from typing import NoReturn

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import update
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

from app import models as m
from app import pa_client as pa
from app import sessions
from app.accounts import devices
from app.config import settings
from app.crypto import CryptoError
from app.db import get_db, short_lock_wait, side_write
from app.timeutil import as_utc

log = logging.getLogger(__name__)
_ROUNDS = 200_000


def hash_password(pw: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, _ROUNDS)
    return "pbkdf2$%d$%s$%s" % (
        _ROUNDS, base64.b64encode(salt).decode(), base64.b64encode(dk).decode())


# the password of an account whose owner said a sign-in wasn't them (Phase 7a,
# N9 - the backend's marker): it opens nothing until the owner sets a new one
# with a reset link
RESET_BY_OWNER = "!reset-by-owner"


def is_password_hash(stored) -> bool:
    """A real password hash (not None, not a marker such as RESET_BY_OWNER)."""
    return isinstance(stored, str) and stored.startswith("pbkdf2$")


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


# --- the device cookie (Phase 7a, N1): which browser signed in before -------------
DEVICE_COOKIE = "portal_device"              # one for both kinds; the console's is `pa_device`
_DEVICE_MAX_AGE = int(devices.LIFE.total_seconds())


def device_value(request: Request) -> str | None:
    """This browser's device cookie - None when it has none, or one that is
    not ours (app/accounts/devices.py: then it is a new device). In
    production only the __Host- cookie counts: one without the prefix could
    have been set by another subdomain."""
    return devices.well_formed(request.cookies.get(cookie_name(DEVICE_COOKIE)))


def set_device_cookie(response: Response, value) -> None:
    """Set (or renew) the device cookie - at a completed sign-in. httpOnly,
    SameSite=Lax (N1), kept devices.LIFE. Signing out keeps it
    (clear_session_cookies leaves it alone): it opens nothing. A value that
    is no device cookie of ours - None: none was looked at - sets nothing."""
    value = devices.well_formed(value)
    if value is None:
        return
    response.set_cookie(cookie_name(DEVICE_COOKIE), value, max_age=_DEVICE_MAX_AGE, httponly=True,
                        secure=settings.is_production(), samesite="lax", path="/")


def presented_token(request: Request, kind: str) -> tuple[str | None, bool]:
    """(token, came by cookie): an Authorization header wins (explicit
    intent); otherwise this kind's session cookie."""
    scheme, _, value = (request.headers.get("authorization") or "").partition(" ")
    if scheme.lower() == "bearer" and value.strip():
        return value.strip(), False
    return request.cookies.get(cookie_name(_COOKIES[kind][0])), True


def may_send_a_file(request: Request) -> bool:
    """Does the request come from an administrator whose session can be used
    now (N3767)? Asked before a policy's file is taken (body_limit.py), so an
    outsider's is never written; the route's own check still decides what
    they may do, and says why not. When the database cannot say right now,
    the route answers for itself."""
    from app import db as dbm
    token, _ = presented_token(request, sessions.ADMIN)
    if not token:
        return False
    try:
        with dbm.SessionLocal() as db:
            sessions.find(db, token, sessions.ADMIN)
    except sessions.Ended:
        return False
    except SQLAlchemyError:
        pass
    return True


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
    sessions.TWO_STEP_REQUIRED: "You were signed out because two-step sign-in is now required for "
                                "every account - sign in again to set it up.",
    sessions.DIFFERENT_BROWSER: "You were signed out because this sign-in was used from another "
                                "browser. If that wasn't you, sign in again and look at the "
                                "portal's Security page.",
    sessions.NETWORK_CODE_FAILED: "You were signed out because wrong codes were typed for this "
                                  "sign-in from a network it had not used. If that wasn't you, "
                                  "sign in again and look at the portal's Security page.",
    sessions.ENDED_BY_OWNER: "You were signed out because this sign-in was ended from the "
                             "account's Security page.",
    sessions.REPORTED: "You were signed out because this account's owner said a sign-in wasn't "
                       "them. Check your email for the link to choose a new password.",
    # not an end - the session waits for the owner's code (Phase 7a, N19)
    sessions.CONFIRM_AGAIN: "This sign-in is being used from a network it has not used before. "
                            "Type the code from your authenticator app to go on.",
    # not an end either - Block refuses the request; the session goes on from a trusted network
    # (Phase 7b, N192 - the backend's words)
    sessions.OUTSIDE_COUNTRY: "This network is outside the countries your organisation trusts. An "
                              "administrator must approve it. Your administrators have been told.",
}
# An administrator's account is a PhishAwareness account: their Security is in the
# console, not on this portal (Gate 2, G2-F 1 - the backend's words for where it is:
# the side menu since Phase 8's layout, S14 / item 11, N1507).
WHERE_SECURITY = ("In the console, open Account in the side menu (on a phone: Menu, then Account). "
                  "Security is on that page.")
ADMIN_ENDED_SENTENCES = {
    sessions.DIFFERENT_BROWSER: "You were signed out because this sign-in was used from another "
                                "browser. If that wasn't you, go to Security in the PhishAwareness "
                                "console. " + WHERE_SECURITY,
    sessions.NETWORK_CODE_FAILED: "You were signed out because wrong codes were typed for this "
                                  "sign-in from a network it had not used. If that wasn't you, go to "
                                  "Security in the PhishAwareness console. " + WHERE_SECURITY,
}
# The reasons a session ENDS - `confirm_again` is none: it is this portal's own
# pause (Phase 7a, FX13); nor is `outside_country` (Phase 7b, N192). Another
# reason PhishAwareness gives is kept as signed_out (review S4 / PY4): the
# session ends here, and its 401 says so.
END_REASONS = frozenset(ENDED_SENTENCES) - {sessions.CONFIRM_AGAIN, sessions.OUTSIDE_COUNTRY}


def end_reason(code: str) -> str:
    return code if code in END_REASONS else sessions.SIGNED_OUT


OTHER_ACCOUNT = ("This browser is now signed in to another account. Reload the page to "
                 "continue as that account.")


class SessionEnded(HTTPException):
    """401 for a request without a usable session; main.py answers it as
    {"detail": sentence, "code": why[, "where": the newer sign-in]}."""

    def __init__(self, code: str, where: dict | None = None, *, admin: bool = False):
        code = code if code in ENDED_SENTENCES else sessions.SIGNED_OUT
        sentence = ADMIN_ENDED_SENTENCES.get(code) if admin else None    # `admin`: an admin session's 401
        super().__init__(401, sentence or ENDED_SENTENCES[code], headers={"WWW-Authenticate": "Bearer"})
        self.code = code
        self.where = where


class OtherAccount(HTTPException):
    """409: the tab shows one account, the browser's session is another's."""

    def __init__(self):
        super().__init__(409, OTHER_ACCOUNT)


# --- an employee's unfinished sign-in (Phase 6c): the password was right, the
# second step - the authenticator's code, or setting two-step sign-in up - is
# still to come. Its OWN cookie pair: a sign-in begun in one tab leaves the
# session another tab is using alone until it is finished.
PENDING_COOKIE = "portal_pending"
PENDING_CSRF_COOKIE = "portal_pending_csrf"
START_AGAIN = "This sign-in has ended - sign in again with your password."
NOT_THIS_SIGN_IN = ("This is not the sign-in this browser is in the middle of (missing or invalid "
                    "CSRF token) - nothing was changed.")
WRONG_STEP = "This sign-in is at another step - it goes on there."
FROM_ANOTHER_SITE = ("This sign-in did not come from the portal's own page - open the portal and "
                     "sign in there.")


class StepRefused(HTTPException):
    """A refusal of a sign-in's second step, answered {"detail", "code"} plus
    what the page needs (main.py). Never the 401 of an ended SESSION - there
    is none yet: the page must not say "you were signed out". `forget`: the
    sign-in is over, its cookies go with the answer. `notices`: the emails the
    refusal causes (a lock, too many wrong codes - Phase 7a), for the caller
    to send once it has committed (two_step.refuse)."""

    def __init__(self, status_code: int, detail: str, code: str, *,
                 headers: dict | None = None, forget: bool = False, notices=(), **more):
        super().__init__(status_code, detail, headers=headers)
        self.code = code
        self.forget = forget
        self.notices = tuple(notices)
        self.more = more


def start_again() -> StepRefused:
    return StepRefused(401, START_AGAIN, "start_again", forget=True)


def from_another_site(request: Request) -> bool:
    """A browser request that another site's page made (the browser says so
    in Sec-Fetch-Site): the portal's pages are its own origin. No
    Sec-Fetch-Site: not a browser, or one too old to say - the portal's own
    page still sends the proof of the sign-in it began at every second step."""
    return request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none")


def set_pending_cookies(response: Response, token: str, session: m.PortalSession) -> None:
    """The unfinished sign-in's two cookies - never the session's. They live
    as long as the sign-in may, and are SameSite=Strict: only the portal's own
    pages continue a sign-in."""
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
    the middle of (G48)."""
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
                       stages=sessions.UNFINISHED) -> m.PortalSession:
    """The employee's unfinished sign-in this browser is in the middle of (its
    cookie), at one of `stages` - read fresh from the database; StepRefused
    "start_again" when there is none (any more). A state change must carry
    that sign-in's own CSRF value - else 403 "not_this_sign_in": the page that
    asks shows an earlier sign-in (another tab began a new one since: a
    browser has one cookie pair), or it is not the portal's page at all. A
    sign-in that is live at another step: 409 "wrong_step". Neither of the two
    ends, checks or counts anything (the backend's review FX14)."""
    try:
        row = sessions.find(db, request.cookies.get(cookie_name(PENDING_COOKIE)),
                            sessions.EMPLOYEE, stages=sessions.UNFINISHED)
    except sessions.Ended:
        raise start_again() from None
    try:
        verify_csrf(request, csrf_value(row.id))
    except HTTPException as refused:
        raise StepRefused(refused.status_code, NOT_THIS_SIGN_IN, "not_this_sign_in") from None
    if row.stage not in stages:
        raise StepRefused(409, WRONG_STEP, "wrong_step")
    return row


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
def from_this_page(request: Request) -> bool:
    """Sent by this portal's own page: it carries X-CSRF-Token (a form on
    another site cannot add a header) or the browser says same-origin - what
    a sign-out without a usable session needs to touch the cookies."""
    return (request.headers.get(CSRF_HEADER) is not None
            or request.headers.get("sec-fetch-site") == "same-origin")


def check_tab(request: Request, row: m.PortalSession) -> None:
    """409 when the tab names another account (X-Portal-As) than the one the
    browser's session is now - before anything happens, a sign-out included
    (review CR-L2). A request without the header is not refused. An ENDED
    session is compared too (_session - the console's N1127): that account's
    end, and where it signed in again, are told only to a tab that names it
    or names none."""
    shown = request.headers.get(AS_HEADER)
    if shown is not None and shown != row.subject:
        raise OtherAccount()


def _session(request: Request, db: Session, kind: str) -> m.PortalSession:
    """The request's session of `kind`, checked: unusable -> 401 with why;
    used from another browser it ends (require_same_browser) - before
    anything else; another account than the tab shows -> 409; by cookie, a
    state change must carry the session's CSRF value."""
    token, by_cookie = presented_token(request, kind)
    if not token:
        raise SessionEnded(sessions.SIGNED_OUT, admin=kind == sessions.ADMIN)
    try:
        row = sessions.find(db, token, kind)
    except sessions.Ended as ended:
        if ended.session is not None:         # another account's ENDED session: refused as a live one
            check_tab(request, ended.session)
        raise SessionEnded(ended.code, sessions.where_signed_in(db, ended.session),
                           admin=kind == sessions.ADMIN) from None
    require_same_browser(request, db, row)
    check_tab(request, row)
    if by_cookie:
        verify_csrf(request, csrf_value(row.id))
    return row


def require_same_browser(request: Request, db: Session, row: m.PortalSession) -> None:
    """A session used from another browser than the one it signed in with
    (Phase 7a, N6 (i); sessions.same_browser) - its token was copied - ends
    at once, before the request does anything (the tab check, the CSRF check,
    an administrator's re-check with PhishAwareness and the activity write
    included), for the owner too: 401 `different_browser`. By Bearer as
    well: a session token is the session, whoever presents it. Told once - by
    the request that ended it - and only after the commit: an employee (and
    their administrators through PhishAwareness - the outbox, N12); for an
    administrator PhishAwareness is told why (it sees only this server) and
    tells them. A busy database: 503, nothing ended - the next request tries
    again."""
    family = sessions.ua_family(request.headers.get("user-agent"))
    if sessions.same_browser(row.ua_family, family):
        return
    if row.kind == sessions.ADMIN:
        _end_admin_in_another_browser(db, row, family, client_ip(request))
    _end_in_another_browser(db, row, family, client_ip(request))


def _end_admin_in_another_browser(db: Session, row: m.PortalSession, family: str | None,
                                  ip: str | None) -> NoReturn:
    """The administrator's session ends here; then - only when this request
    ended it - PhishAwareness's portal sign-out with the reason, the browser
    and the network: it ends its session too and tells the admin and their
    administrators. When it cannot be told - unreachable, its token unreadable
    (another PORTAL_ENCRYPTION_KEY) or missing, no PhishAwareness address -
    its session ends on its own (idle) and nobody is told - logged, whichever
    the reason (review SF5, N77)."""
    unreadable = False
    try:
        backend = row.backend_token          # read before the end clears it
    except CryptoError:
        backend, unreadable = None, True
    came_from = row.pa_base_url              # told there only - never a new address (SEC-L2)
    with short_wait(db):
        ended = sessions.revoke(db, row.id, sessions.DIFFERENT_BROWSER)
    db.commit()
    if ended and not (backend and came_from):
        why = ("its PhishAwareness token cannot be read (another PORTAL_ENCRYPTION_KEY?)" if unreadable
               else "it holds no PhishAwareness token" if not backend else "it has no PhishAwareness address")
        log.warning("admin session %s was used from another browser and ended - %s, so nobody was told; "
                    "its session there ends on its own", row.id, why)
    if ended and backend and came_from:
        try:
            pa.portal_logout(came_from, backend, settings.PA_VERIFY_TLS, why=sessions.DIFFERENT_BROWSER,
                             browser=family, network=sessions.ip_prefix(ip))
        except pa.PAError as exc:
            log.warning("admin session %s was used from another browser and ended - PhishAwareness "
                        "could not be told (%s), so nobody was told; its session there ends on its own",
                        row.id, pa.describe(exc))
    raise SessionEnded(sessions.DIFFERENT_BROWSER, admin=True)


def _end_in_another_browser(db: Session, row: m.PortalSession, family: str | None,
                            ip: str | None) -> NoReturn:
    from app import two_step
    from app.accounts import sign_in_watch
    notices = []
    with short_wait(db):
        if sessions.revoke(db, row.id, sessions.DIFFERENT_BROWSER):
            user = db.get(m.PortalUser, row.subject)
            if user is not None:
                notices = sign_in_watch.different_browser(db, user, row, family=family,
                                                          network=sessions.ip_prefix(ip))
    db.commit()
    two_step.notify(*notices)
    raise SessionEnded(sessions.DIFFERENT_BROWSER)


def _employee(request: Request, db: Session, *, touch: bool, stay: bool = False,
              network: bool = True) -> tuple[m.PortalUser, m.PortalSession]:
    """The signed-in employee and their session. The account is read on
    every request: gone -> 401 removed; never confirmed -> 401; left the
    organisation -> 403 (a sync that marks someone departed also ends their
    sessions). From a network the session has not used it waits for the
    employee's code (require_known_network - unless `network` is False: the
    request that brings that code). `touch`: the request counts as
    activity."""
    row = _session(request, db, sessions.EMPLOYEE)
    user = db.get(m.PortalUser, row.subject)
    if user is None:
        raise SessionEnded(sessions.REMOVED)
    if user.confirmed_at is None:        # made before 5c, never confirmed (Q1)
        raise SessionEnded(sessions.SIGNED_OUT)
    if user.status == m.STATUS_DEPARTED:  # left the organisation (M6)
        raise HTTPException(403, "this account is closed")
    if network:
        require_known_network(request, db, row, user)
    if touch:
        sessions.touch(db, row, stay=stay)
    return user, row


LATE_TRIES = 3          # the late answer's transaction: tried this often on a busy database (FX23, N441),
LATE_PAUSE_S = 2.0      # this long apart - each try waits at most SIGN_IN_WAIT_MS for the write lock


def late_answer(answer, *, user_id: str, session_id: str, judged: str, network: str | None,
                family: str | None, device: str | None, trusted: datetime | None,
                sign_in: bool = False) -> None:
    """The lookup's LATE answer about an employee's network (Phase 7b, N207),
    in a worker's thread - ONE function (security.late_answer of the backend,
    for the portal): a sign-in that went on by the files
    (routes_employee._ask_late: `sign_in`), and a running session's request
    or code to go on (ask_for_session). When it puts `judged` outside
    under the setting as it is NOW (Off meanwhile, the tick taken off, an
    account gone meanwhile: nothing), the ONE writer puts it on record for
    that session and network - once per session, network and kind - in a
    short transaction of its own, with the emails after its commit; the day
    trust given with the question (on `device`, until `trusted`) is
    cleared. Under Block the words are a signed-in session's (N304); under
    Alert a sign-in's own. An answer that agrees, the service's "no
    country", or none: nothing.
    A busy database - its write lock held past SIGN_IN_WAIT_MS (a roster
    import): the transaction is tried again, LATE_TRIES times in all,
    LATE_PAUSE_S apart (FX23 - the late reviews' Q2, N441) - under Alert it
    is the only writer of the event and its emails when no request follows
    (N207). Still busy: an error line that names the session."""
    from app import two_step
    for tried in range(1, LATE_TRIES + 1):
        try:
            notices = _late_answer_written(answer, user_id=user_id, session_id=session_id, judged=judged,
                                           network=network, family=family, device=device, trusted=trusted,
                                           sign_in=sign_in)
            break
        except OperationalError as exc:
            if tried == LATE_TRIES:
                log.error("session %s: the lookup's late answer could not be put on record - the database "
                          "was still busy after %d tries (%s); nobody was told of it, and a day trust given "
                          "with the question stays", session_id, LATE_TRIES, type(exc).__name__)
                return
            sleep(LATE_PAUSE_S)
    two_step.notify(*notices)


def _late_answer_written(answer, *, user_id: str, session_id: str, judged: str, network: str | None,
                         family: str | None, device: str | None, trusted: datetime | None,
                         sign_in: bool) -> list:
    """late_answer's one transaction: the emails to send once it has
    committed (none: nothing to put on record). Its writes wait at most
    SIGN_IN_WAIT_MS for the database's write lock."""
    from app.accounts import devices, sign_in_watch, trusted_countries
    from app.countries import standing
    from app.db import SessionLocal
    with SessionLocal() as db:
        user = db.get(m.PortalUser, user_id)
        if user is None or user.status == m.STATUS_DEPARTED:
            return []
        setting = trusted_countries.effective(db)
        where = standing.stand(setting.on, setting.countries, judged, second_source=setting.second_source,
                               available=True, answer=answer)
        if where.where != standing.OUTSIDE:
            return []
        restore = short_lock_wait(db.connection(), SIGN_IN_WAIT_MS)       # each try waits this at most
        try:
            allowed = trusted_countries.covered(db, user.id, where.outside, sessions._now())   # Block only
            notices = sign_in_watch.outside_country(
                db, user, session_id=session_id, family=family, network=network,
                outside=sign_in_watch.Outside(where, setting.countries, setting.mode, allowed),
                running=not sign_in or setting.mode == "block", late=True)
            if trusted is not None and device is not None:
                devices.untrust(db, user.id, device, trusted)
        finally:
            restore()
        db.commit()
    return notices


def require_known_network(request: Request, db: Session, row: m.PortalSession,
                          user: m.PortalUser | None = None, *, ask: bool = True) -> None:
    """A session used from a network it does not know (Phase 7a, N19;
    app/accounts/networks.py) waits for the owner's code: 401
    `confirm_again` - not an end - before the request does anything, and it
    is no activity. The network is noted for the session. Every request
    waits - End, Forget and "This wasn't me" too (the user's Gate 2 answer
    A2 withdrew N126) - but the sign-out. FIRST an employee's country check
    (require_inside_country, Phase 7b): a network outside the trusted
    countries is refused under Block even when it is otherwise known (N192).
    A device trusted for the day knows every network inside them (N188).
    An administrator's session is checked by country too (N193 - `user`
    None; `ask`: PhishAwareness may be asked for their allowances)."""
    from app.accounts import networks
    network = sessions.ip_prefix(client_ip(request))
    if user is not None or row.kind == sessions.ADMIN:
        require_inside_country(request, db, row, user, network, ask=ask)
    if networks.known(db, row, network, device=device_value(request),
                      family=sessions.ua_family(request.headers.get("user-agent"))):
        return
    networks.note_pause(db, row, network)
    raise SessionEnded(sessions.CONFIRM_AGAIN)


def require_inside_country(request: Request, db: Session, row: m.PortalSession, user: m.PortalUser | None,
                           network: str | None, *, ask: bool = True) -> tuple:
    """The country check of an employee's running session (Phase 7b, N192,
    N205, N207 - the backend's security.require_inside_country): where
    `network` stands NOW - the files and, with the lookup ticked, its
    REMEMBERED answer (trusted_countries.where_now: it never waits and sends
    nothing). Off, no data, no address, inside: nothing. Outside: put on
    record (_outside_on_record); under Block without an allowance that covers
    it the request is refused - 401 `outside_country`, NOT an end: the session
    is not revoked, the request does nothing else and is no activity, and it
    goes on from a trusted network. Alert, or an allowance: on to N19's
    check. Every request of the session asks it (require_known_network), and
    so does the code to go on (routes_employee.confirm_network) before it
    looks at a code. Inside by the files with nothing remembered yet, the
    lookup's question goes out in the background (ask_for_session). Returns
    (the setting, where the network stands) - what the code to go on's day
    trust asks (N188).
    An ADMINISTRATOR's session (`user` None - N193): the same check, by this
    portal's own country data and its copy of the setting - the super
    administrator never (no organisation, N185); the admin's allowances are
    PhishAwareness's (_admin_covered - `ask`: it may be asked for them now);
    PhishAwareness puts it on record and tells (_tell_phishawareness) - the
    portal has no events of its own for its administrators."""
    from app.accounts import sign_in_watch, trusted_countries
    from app.countries import standing
    admin = row.kind == sessions.ADMIN
    if admin and row.role == "super_admin":
        return trusted_countries.OFF, standing.Standing(standing.INSIDE)
    setting, where = trusted_countries.where_now(db, network)
    family = sessions.ua_family(request.headers.get("user-agent"))
    if where.where != trusted_countries.OUTSIDE:
        ask_for_session(row, network, where, family=family)
        return setting, where
    block = setting.mode == "block"
    if admin:
        allowed = block and _admin_covered(db, row, where.outside, ask=ask)
    else:
        allowed = block and trusted_countries.covered(db, user.id, where.outside, sessions._now())
    outside = sign_in_watch.Outside(where, setting.countries, setting.mode, allowed)
    if admin:
        _tell_phishawareness(db, row, network, outside, family)
    else:
        _outside_on_record(db, row, user, network, outside, family)
    if outside.kind == sign_in_watch.BLOCKED_KIND:
        raise SessionEnded(sessions.OUTSIDE_COUNTRY, admin=admin)
    return setting, where


def _covers(allowed, outside, now: datetime) -> bool:
    """Does one of the administrator's allowances (pa_client.allowed's
    shape) let `outside` through Block now - "any", or a list holding every
    country that is outside (N212)?"""
    wanted = set(outside)
    for a in allowed or ():
        try:
            until = as_utc(datetime.fromisoformat(a["until"]))
        except (KeyError, TypeError, ValueError):
            continue
        if until > now and (a.get("scope") == m.ALLOW_ANY or wanted <= set(a.get("countries") or ())):
            return True
    return False


def _admin_covered(db: Session, row: m.PortalSession, outside, *, ask: bool) -> bool:
    """Does an active allowance of the administrator's let their request
    from outside through Block (N212)? Their allowances are PhishAwareness's
    (`allowed` in the minute's check, N342, kept on the session by _recheck).
    When the ones kept do not cover it, PhishAwareness is asked (when
    `ask`) as _recheck asks - at most once per RECHECK_EVERY - or at once
    when they were never read (the sign-in's answer has none): an allowance
    given meanwhile counts from the next minute. A check that got no answer
    within CHECK_PAUSE forces none (the late python review's P4, N428): what
    is kept decides then - never read, nothing is covered."""
    now = sessions._now()
    if _covers(row.allowed, outside, now):
        return True
    if not ask:
        return False
    _recheck(db, row, force=row.allowed is None and not _failed_lately(row.id, now))
    return _covers(row.allowed, outside, now)


_told: dict[tuple, datetime | None] = {}   # (session, network, kind) -> None: told; a time: not told then
_told_lock = threading.Lock()


def _note_told(key: tuple, value: datetime | None) -> None:
    with _told_lock:
        _told.pop(key, None)
        while len(_told) >= ASKED_MAX:
            del _told[next(iter(_told))]
        _told[key] = value


def _tell_phishawareness(db: Session, row: m.PortalSession, network: str | None, outside,
                         family: str | None) -> None:
    """An administrator's request from a network outside the trusted
    countries (N193): PhishAwareness puts it on record and tells - the
    portal has no events of its own for its administrators (N5) - through
    the session's own token (pa.portal_outside), once per session, network
    and kind in this process. Not told (PhishAwareness away, an error):
    logged, and a later request of the session tries again, at most every
    CHECK_PAUSE (each would wait for the timeout - review CR-M3). The
    request's database connection goes back to the pool while it is asked
    (SEC-M1). A session PhishAwareness says has ended ends here too."""
    from app.countries.lookup import NO_COUNTRY
    key, now = (row.id, network, outside.kind), sessions._now()
    with _told_lock:
        if key in _told and (_told[key] is None or abs(now - _told[key]) < CHECK_PAUSE):
            return
    try:
        token = row.backend_token            # deferred: read only when asked
    except CryptoError:
        token = None
    came_from, where, session_id = row.pa_base_url, outside.standing, row.id
    if not token or not came_from:           # nothing to tell it with: its next check ends it (_recheck)
        return
    db.rollback()
    try:
        pa.portal_outside(came_from, token, settings.PA_VERIFY_TLS, network=network, browser=family,
                          country=where.files,
                          second=None if where.second in (None, NO_COUNTRY) else where.second)
    except pa.PASessionEnded as ended:
        raise admin_session_ended(db, row, ended.code, ended.where) from None
    except pa.PAError as exc:
        _note_told(key, now)
        log.warning("admin session %s: its use of a network outside the trusted countries could not be told "
                    "to PhishAwareness (%s) - a later request tries again", session_id, pa.describe(exc))
        return
    _note_told(key, None)


def _outside_on_record(db: Session, row: m.PortalSession, user: m.PortalUser, network: str | None,
                       outside, family: str | None) -> None:
    """The ONE writer (sign_in_watch.outside_country, running=True) puts the
    session's use of `network` on record - once per session, network and
    kind (N303). First plain reads in the request's own session: when the
    event is there already, or the session is past S4's cap
    (sign_in_watch.past_the_cap - FX6, N427), nothing is written - no write
    lock for every request (the events' (user_id, kind, created_at) index
    finds the employee's rows of those kinds). Else a short write of its own
    beside the request (db.side_write, as networks.note_pause), waiting at
    most sessions.TOUCH_WAIT_MS; the emails after ITS commit. A busy
    database: skipped and logged - the next request tries again."""
    from app import two_step
    from app.accounts import sign_in_watch
    if sign_in_watch.on_record(db, user.id, row.id, network, outside.kind):
        return
    if sign_in_watch.past_the_cap(db, user.id, row.id):        # its line is said; nothing to write
        return

    def write(conn) -> list:
        notices = sign_in_watch.outside_country(db, user, session_id=row.id, family=family, network=network,
                                                outside=outside, running=True)
        db.flush()
        return notices
    try:
        notices = side_write(db, write, sessions.TOUCH_WAIT_MS)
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


def ask_for_session(row: m.PortalSession, network: str | None, where, *, family: str | None,
                    device: str | None = None, trusted: datetime | None = None) -> None:
    """The lookup's question about a network an employee's RUNNING session
    uses (N207): only when it is not the session's own (its sign-in asked),
    the files put it inside by a country's code, the tick is on and this
    portal has a service (`where.ask`), and nothing is remembered for it yet
    (`where.second`) - in the background, with late_answer as its callback;
    nothing waits for it. A request asks once per session and network in
    this process (the memo): never a question or a callback per request. The
    code to go on that gave a day trust asks with a callback of its own
    (`device`, `trusted`) that clears that trust when the answer puts the
    network outside - once: the network is known from then on.
    An administrator's network is asked about too - the session's own as
    well: their sign-in asked PhishAwareness's lookup, not this portal's -
    with no callback: the portal has no events for them, and from the
    answer on their next request from there is checked by it (N369). A
    question the lookup refused unsent is asked again once it has waited
    (refused_unsent, FX16; a daily refusal the next UTC day - FX76) - an
    employee session's own network too, when its sign-in's question was
    refused so; refused again the same day, it is not counted again (N620)."""
    if not where.ask or where.second is not None:
        return
    own = network == row.ip_prefix and row.kind == sessions.EMPLOYEE
    if own and not _refused_unsent(row.id, network):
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
    if row.kind == sessions.ADMIN:           # no callback: the next request reads the answer (N369)
        asked = lookup.ask(network, account=row.subject, counted=counted)
    else:
        asked = lookup.ask(network, partial(late_answer, user_id=row.subject, session_id=row.id,
                                            judged=network, network=network, family=family, device=device,
                                            trusted=trusted, sign_in=sign_in), account=row.subject,
                           counted=counted)
    if not asked:                          # its text says why (FX76)
        refused_unsent(row.id, network, now, why=asked, device=device, trusted=trusted, sign_in=sign_in)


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


def signed_employee(request: Request, db: Session = Depends(get_db)):
    """(employee, session), counting as activity - for a change the person
    makes to their own two-step sign-in (6c): a key waits for THIS session,
    and the notice names its browser and network."""
    return _employee(request, db, touch=True)


def staying_employee(request: Request, db: Session = Depends(get_db)):
    """(employee, session) for "Stay signed in": activity that is ASKED for -
    the last-seen write is tried even while a failed one pauses the session's
    ordinary requests."""
    return _employee(request, db, touch=True, stay=True)


def confirming_employee(request: Request, db: Session = Depends(get_db)):
    """(employee, session) for the request that brings the employee's code
    for a network the session has not used (N19): every check but that one,
    and no activity."""
    return _employee(request, db, touch=False, network=False)


# --- dependencies: the administrator (Gate 1 Q5 A) ------------------------------
ADMIN_ROLES = ("super_admin", "org_admin", "operator")
RECHECK_EVERY = timedelta(seconds=60)       # PhishAwareness is asked at most this often
TRUST_UNREACHABLE = timedelta(minutes=5)    # after the last good answer, then fail closed
CHECK_PAUSE = timedelta(seconds=15)         # after a check got no answer, that session waits this
# each of the three is a distance, backwards too: a check made while the clock was ahead is as far off as one
# long past, and is no reason to wait for that day (N3850)
_check_failed: dict[str, datetime] = {}     # session id -> when its last check got no answer
UNREACHABLE = ("PhishAwareness cannot confirm your sign-in right now - try again in a "
               "moment.")


def admin_access(role, tenant_id, bound: str | None) -> str | None:
    """Why this PhishAwareness account may NOT administer this portal (None:
    it may): "role" (not an administrator or operator), "no_organisation",
    "other_organisation" (the portal serves the `bound` one). A super admin
    is platform-wide. An unbound portal is claimed at the first sign-in."""
    if role not in ADMIN_ROLES:
        return "role"
    if role == "super_admin":
        return None
    if not isinstance(tenant_id, str) or not tenant_id:
        return "no_organisation"
    if bound is not None and tenant_id != bound:
        return "other_organisation"
    return None


def _end(db: Session, session_id: str, code: str) -> None:
    """End an administrator's portal session at once, in its own short write
    (a database that is busy just leaves it to the next request's check)."""
    try:
        with short_wait(db):
            sessions.revoke(db, session_id, code)
        db.commit()
    except (HTTPException, SQLAlchemyError) as exc:
        db.rollback()
        log.warning("admin session %s: ending it (%s) could not be written now: %s",
                    session_id, code, getattr(exc, "detail", type(exc).__name__))


def admin_session_ended(db: Session, row: m.PortalSession, code: str,
                        where: dict | None = None) -> SessionEnded:
    """PhishAwareness says the administrator's session there has ended (it
    answered a request made with it - 6c's step-up): it ends here too, in its
    own short write; returns the 401 for the caller to raise. A reason this
    portal does not know is kept as signed_out, as _recheck keeps it (review
    S4 / PY4) - and `confirm_again`, no end (FX13)."""
    code = end_reason(code)
    _end(db, row.id, code)
    return SessionEnded(code, where, admin=True)


def _unanswered(last, now) -> None:
    """PhishAwareness gave no answer: carry on until TRUST_UNREACHABLE after
    the last good one, then 503 (fail closed - the session is kept for when
    PhishAwareness is back)."""
    if last is not None and abs(now - last) < TRUST_UNREACHABLE:
        return
    raise HTTPException(503, UNREACHABLE, headers={"Retry-After": "30"}) from None


def _failed_lately(session_id: str, now: datetime) -> bool:
    """Did a check of this session get no answer within CHECK_PAUSE (review CR-M3)?"""
    failed = _check_failed.get(session_id)
    return failed is not None and abs(now - failed) < CHECK_PAUSE


def _recheck(db: Session, row: m.PortalSession, *, force: bool, change: bool = False) -> None:
    """Ask PhishAwareness whether the admin's session there still stands - at
    most once per RECHECK_EVERY (`force`: now; `change`: now too, but inside
    CHECK_PAUSE it is answered as below - Gate 2 G2-F 5, N175). Ended there -> ended here with
    its reason (401). Not an administrator of this portal any more -> 401
    access_changed. No answer -> _unanswered, and that session's requests do
    not ask again for CHECK_PAUSE (`force` does): each would wait for the
    timeout on a worker every request shares (review CR-M3). The request's
    database connection goes back to the pool while PhishAwareness is asked
    - a slow answer must not hold one per waiting request (SEC-M1). A good
    answer is noted on the session: who the admin is (role, organisation)
    always comes from it - and when they last said "This wasn't me" there
    (Phase 7a, N129: require_known_network sets aside the networks of their
    sign-ins before it)."""
    now = sessions._now()
    last = as_utc(row.backend_checked_at)
    if not (force or change) and last is not None and abs(now - last) < RECHECK_EVERY:
        return
    session_id, subject = row.id, row.subject
    conn = pa.resolve_conn(db)
    if row.pa_base_url is None or row.pa_base_url != conn.base_url:     # both without the "/"
        # Settings now name another PhishAwareness: this session's token is
        # not sent there - the session ends (review SEC-L2)
        _end(db, session_id, sessions.ACCESS_CHANGED)
        raise SessionEnded(sessions.ACCESS_CHANGED, admin=True)
    if not force and _failed_lately(session_id, now):
        _unanswered(last, now)
        return
    try:
        token = row.backend_token            # deferred: read only when asked
    except CryptoError:                      # another PORTAL_ENCRYPTION_KEY
        token = None
    if not token:
        _end(db, session_id, sessions.SIGNED_OUT)
        raise SessionEnded(sessions.SIGNED_OUT, admin=True)
    db.rollback()                            # nothing written yet; read again after
    try:
        info = pa.portal_session(conn.base_url, token, conn.verify_tls)
    except pa.PASessionEnded as ended:
        code = end_reason(ended.code)
        _end(db, session_id, code)
        raise SessionEnded(code, ended.where, admin=True) from None
    except pa.PAError:
        # requests run on many threads: walk a copy (as sessions.touch does)
        for key, at in list(_check_failed.items()):
            if abs(now - at) >= CHECK_PAUSE:
                _check_failed.pop(key, None)
        _check_failed[session_id] = now
        _unanswered(last, now)
        return
    role, tenant_id = info.get("role"), info.get("tenant_id")
    # an answer about another account is no answer about this one (SEC-L2)
    if info.get("user_id") != subject or admin_access(role, tenant_id, conn.tenant_id or None):
        _end(db, session_id, sessions.ACCESS_CHANGED)
        raise SessionEnded(sessions.ACCESS_CHANGED, admin=True)
    email = info.get("email") if isinstance(info.get("email"), str) else row.email
    # ... and when the admin last said "This wasn't me" there, by this portal's clock (N129)
    noted = {"backend_checked_at": now, "role": role, "tenant_id": tenant_id, "email": email,
             "reported_at": pa.reported_at(info, sessions._now()),
             "allowed": pa.allowed(info)}            # Phase 7b (N342): their "Allow until"s
    try:
        side_write(db, lambda conn: conn.execute(
            update(m.PortalSession).where(m.PortalSession.id == row.id).values(**noted)),
            sessions.TOUCH_WAIT_MS)
    except SQLAlchemyError as exc:           # the next request asks again
        log.warning("admin session %s: its check could not be noted (%s)", row.id,
                    type(exc).__name__)
    for name, value in noted.items():
        set_committed_value(row, name, value)


def _admin(request: Request, db: Session, *, touch: bool, recheck: bool = True,
           stay: bool = False, force: bool = False, network: bool = True) -> tuple[m.PortalSession, dict]:
    """(session, who the admin is). Who is taken right after the check, before
    the activity write: a write the busy database refuses rolls the request's
    database session back, which would forget the check's fresh answer.
    `force`: PhishAwareness is asked now, whenever it was last asked. From a
    network the session has not used it waits for the admin's code (Phase
    7a, N19 - require_known_network, unless `network` is False: the request
    that brings that code) - before PhishAwareness is asked about the
    session and before the activity write: a paused request does nothing.
    A request that CHANGES something (any method but GET, HEAD, OPTIONS)
    asks PhishAwareness now (Gate 2 G2-F 5, N175): a sign-in ended there
    changes nothing here from that moment; reading keeps the minute."""
    row = _session(request, db, sessions.ADMIN)
    if network:
        require_known_network(request, db, row, ask=recheck)
    if recheck:
        _recheck(db, row, force=stay or force, change=request.method not in _SAFE_METHODS)
    who = admin_view(row)
    if touch:
        sessions.touch(db, row, stay=stay)
    return row, who


def admin_view(row: m.PortalSession) -> dict:
    """Who the signed-in administrator is - as PhishAwareness said at the
    last check, never from the cookie."""
    return {"id": row.subject, "email": row.email, "role": row.role,
            "tenant_id": row.tenant_id}


def current_admin(request: Request, db: Session = Depends(get_db)) -> dict:
    """The signed-in administrator (re-checked with PhishAwareness at most
    once a minute); the request counts as activity."""
    return _admin(request, db, touch=True)[1]


def admin_session(request: Request, db: Session = Depends(get_db)) -> m.PortalSession:
    """"Am I still signed in?" - this portal's own answer: no activity, no
    question to PhishAwareness (asking must keep neither session alive)."""
    return _admin(request, db, touch=False, recheck=False)[0]


def staying_admin(request: Request, db: Session = Depends(get_db)
                  ) -> tuple[m.PortalSession, dict]:
    """"Stay signed in": PhishAwareness is asked at once (so its session is
    kept alive too) and the request counts as activity, tried even inside
    the back-off (when that write fails the answer is a 503 anyway).
    (session, who) - who as that check said, taken before the activity
    write, as for current_admin (review PY-L4)."""
    return _admin(request, db, touch=True, stay=True)


def confirming_admin(request: Request, db: Session = Depends(get_db)) -> m.PortalSession:
    """The administrator's session for the request that brings their code for
    a network the session has not used (N19): every check but that one; no
    activity, and PhishAwareness is not asked about the session (the code's
    own check there answers for it)."""
    return _admin(request, db, touch=False, recheck=False, network=False)[0]


_ORG_ADMIN_ROLES = ("super_admin", "org_admin")


def current_org_admin(admin: dict = Depends(current_admin)) -> dict:
    """Portal configuration (the backend connection and its service token,
    the ticketing webhook) and publishing content are for organisation
    admins, as in PhishAwareness itself - an operator runs remediation but
    does not configure the portal (audit H6)."""
    if admin.get("role") not in _ORG_ADMIN_ROLES:
        raise HTTPException(403, "organisation administrators only")
    return admin


def acting_org_admin(request: Request, db: Session = Depends(get_db)
                     ) -> tuple[m.PortalSession, dict]:
    """(session, who) for a change only an organisation administrator may
    make and PhishAwareness must vouch for (6c: an employee's two-step reset
    - the session carries the token PhishAwareness is asked with). Checked
    with PhishAwareness NOW, not within the minute (review S1 / PY1): its role
    as it is this moment, and a PhishAwareness configured since ends the
    session before its token goes anywhere (SEC-L2). Counts as activity; an
    operator gets 403 (P3)."""
    row, who = _admin(request, db, touch=True, force=True)
    if who.get("role") not in _ORG_ADMIN_ROLES:
        raise HTTPException(403, "organisation administrators only")
    return row, who
