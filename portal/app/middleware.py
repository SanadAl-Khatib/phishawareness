"""
Portal middleware: security response headers + small rate limits on sign-in
(per address - an IPv6 caller by its network, address_budgets; an employee's
second step per person) and on lesson heartbeats / exam answers (per person).

A crash's 500 is made by Starlette's ServerErrorMiddleware, OUTSIDE every
middleware: crashed() gives it the same headers from the same list (secure),
and `no-store` (Phase 8, N1006).
"""
from __future__ import annotations

import ipaddress
import re
import time
from collections import defaultdict

from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, PlainTextResponse

from app import sessions
from app.config import settings
from app.sanitize import video_hosts
from app.security import PENDING_COOKIE, cookie_name, presented_token


# The SPA's clicks go through one delegated listener (no inline handlers), so
# script-src forbids inline script (audit M15); inline style attributes remain,
# so style-src still allows them. frame-src lists the video hosts (L2).
def _csp() -> str:
    # frame-src: only the video hosts a lesson may embed (audit L2)
    frames = " ".join(f"https://{h}" for h in video_hosts())
    return ("default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; "
            f"frame-src {frames}; "
            "connect-src 'self'; "
            "frame-ancestors 'none'; object-src 'none'; base-uri 'self'; "
            "form-action 'none'")

_DOCS = ("/docs", "/redoc", "/openapi.json")

# The page's own text files carry no version in their address: a browser that keeps them by its own guess can
# pair a new index.html with old scripts. `no-cache` makes it ask first at every use - an unchanged file is a
# short 304 by its ETag. Fonts and images are left to the browser (Phase 8, item 1 - by the file's kind, so a
# new script is never missed).
_REVALIDATE = (".html", ".js", ".css", ".webmanifest")


def _revalidate(path: str) -> bool:
    return path == "/" or path.endswith(_REVALIDATE)


def secure(path: str, headers) -> None:
    """The security headers of an answer at `path` - the ONE list: the middleware puts them on every
    answer on its way out, crashed() on a crash's 500 (Phase 8, N1006). A header the answer set itself
    is kept."""
    headers.setdefault("X-Content-Type-Options", "nosniff")
    headers.setdefault("X-Frame-Options", "DENY")
    headers.setdefault("Referrer-Policy", "no-referrer")
    headers.setdefault("Permissions-Policy",
                       "geolocation=(), microphone=(), camera=()")
    if path.startswith(("/api/", "/dev/")):
        # the portal's own API answers are never stored - not by the browser, not on the way: a
        # person's training, sign-ins and lists stay off a shared computer's disk (Phase 8, item 1c);
        # nor are the development outbox's pages, which hold live account links (RS4)
        headers.setdefault("Cache-Control", "no-store")
    elif _revalidate(path):
        headers.setdefault("Cache-Control", "no-cache")
    if not path.startswith(_DOCS):
        headers.setdefault("Content-Security-Policy", _csp())
    if settings.is_production():
        headers.setdefault("Strict-Transport-Security",
                           "max-age=63072000; includeSubDomains")


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        resp = await call_next(request)
        secure(request.url.path, resp.headers)
        return resp


async def crashed(request, exc) -> PlainTextResponse:
    """A crash's answer (Phase 8, N1006): main.py makes this the 500 handler, which Starlette's
    ServerErrorMiddleware calls outside every middleware. The framework's own status and body (500,
    "Internal Server Error" - nothing of the error), `no-store` wherever it is (the page's own address
    too), and the security headers from secure(), the middleware's own list. Starlette raises the
    exception on after this answer, so the server logs the traceback as before."""
    resp = PlainTextResponse("Internal Server Error", status_code=500)
    resp.headers["Cache-Control"] = "no-store"
    secure(request.url.path, resp.headers)
    return resp


# Sign-in is limited per address. Lesson heartbeats and exam answers are
# signed in, so they are counted per person (the session's) - employees behind
# one office NAT address would otherwise share a single budget (audit M14).
_LOGIN = {"/api/portal/auth/login", "/api/portal/auth/register",
          "/api/portal/auth/forgot", "/api/portal/admin/auth/login",
          # the account link page shares the sign-in budget (as in the backend)
          "/api/portal/account/link/inspect", "/api/portal/account/link/complete"}
# The second step of an employee's sign-in (6c) is counted per PERSON as well:
# the subject of the unfinished sign-in its own cookie names (review S5). In the
# address's budget it cost 2-4 more hits per sign-in, and the 6c upgrade signs
# every employee out at once - an office behind one NAT address met 429s at the
# code it had just been asked for, and one person there could spend everyone's.
# Per person, signing in again still buys a guesser no fresh budget (the same
# subject); the guessing itself is bounded by the tries per sign-in and the
# account's lock, not by this. A request whose cookie opens no unfinished
# sign-in (none, made up, ended) pays from the address's sign-in budget, as
# before; the password step stays the address's.
_SECOND_STEP = {"/api/portal/auth/login/code", "/api/portal/auth/totp/start",
                "/api/portal/auth/totp/confirm"}
_TRAINING = re.compile(r"^/api/portal/assignments/[^/]+/(heartbeat|exam)$")
_PRUNE_AT = 10_000
_PRUNE_EVERY = 5.0
_last_prune = 0.0
_clock = time.monotonic        # never set back: a try counts for a minute, whatever the clock does (N3850)

_hits: dict[tuple[str, str], list[float]] = defaultdict(list)


def _reset() -> None:
    _hits.clear()


def _prune(now: float) -> None:
    """Forget keys with no hit in the last minute."""
    cutoff = now - 60.0
    for key in [k for k, w in _hits.items() if not w or w[-1] <= cutoff]:
        del _hits[key]


# Whoever has one IPv6 address has its whole /64 - 2^64 of them, one for each
# try -, and a customer's line or a rented server often a whole /48. So an IPv6
# caller pays as its /64, and all of a /48 together have WIDE_FACTOR times
# that (N3762, the final security review's po-auth-2; as the backend's
# api/ratelimit.py): an office's /64 is to the limit what an IPv4 office
# behind one address is.
WIDE_FACTOR = 10


def address_budgets(name: str, host: str, limit: int) -> list[tuple[tuple[str, str], int]]:
    """What a request from `host` pays in the group `name`, each (key, its
    limit a minute): an IPv4 address its own budget - one written as IPv6
    (::ffff:192.0.2.1) the same one -; an IPv6 address its /64's and its /48's;
    a host that is no address ("unknown") its own, as it is."""
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return [((name, host), limit)]
    if addr.version == 6 and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    if addr.version == 4:
        return [((name, str(addr)), limit)]
    own = ipaddress.ip_network((addr.packed[:8] + bytes(8), 64))
    return [((name, str(own)), limit), ((name, sessions.ip_prefix(host)), limit * WIDE_FACTOR)]


def _spend(budgets, now: float) -> bool:
    """One request paid from every one of `budgets` - or, when one of them is
    used up, from none: a refused request never uses up what its neighbours
    in the wider network share."""
    windows = []
    for key, limit in budgets:
        window = _hits[key]
        window[:] = [t for t in window if t > now - 60.0]
        if len(window) >= limit:
            return False
        windows.append(window)
    for window in windows:
        window.append(now)
    return True


async def _budgets(request, limit: int) -> list[tuple[tuple[str, str], int]]:
    """What this request pays; nothing for an address that is not limited."""
    path = request.url.path
    ip = request.client.host if request.client else "unknown"
    if path in _LOGIN:
        return address_budgets("login", ip, limit)
    if path in _SECOND_STEP:
        # a database read: off the event loop
        who = await run_in_threadpool(_signing_in, request)
        return [(("second_step", who), limit)] if who else address_budgets("login", ip, limit)
    if _TRAINING.match(path):
        # a database read: off the event loop
        who = await run_in_threadpool(_person, request)
        return [(("training", who), limit)] if who else address_budgets("training", ip, limit)
    return []


def _person(request) -> str | None:
    """The signed-in person (their live session's subject): signing in again
    must not buy a fresh budget. A token that opens no session counts
    against the caller's address instead."""
    from app import db as dbm
    token, _ = presented_token(request, sessions.EMPLOYEE)
    if not token:
        return None
    db = dbm.SessionLocal()
    try:
        return "user:" + sessions.find(db, token, sessions.EMPLOYEE).subject
    except sessions.Ended:
        return None
    finally:
        db.close()


def _signing_in(request) -> str | None:
    """The person whose unfinished sign-in the request goes on with - from
    the sign-in's own cookie, as the route reads it (never a bearer token,
    never the session's). None when it opens no unfinished sign-in, or when
    the database cannot say right now: the address pays then, as before, and
    the route answers for itself (busy is its 503, not this middleware's 500)."""
    from app import db as dbm
    token = request.cookies.get(cookie_name(PENDING_COOKIE))
    if not token:
        return None
    db = dbm.SessionLocal()
    try:
        return "user:" + sessions.find(db, token, sessions.EMPLOYEE, stages=sessions.UNFINISHED).subject
    except (sessions.Ended, SQLAlchemyError):
        return None
    finally:
        db.close()


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        global _last_prune
        limit = settings.rate_limit()
        budgets = await _budgets(request, limit) if limit else []
        if budgets:
            now = _clock()
            if len(_hits) > _PRUNE_AT and now - _last_prune >= _PRUNE_EVERY:
                _last_prune = now
                _prune(now)
            if not _spend(budgets, now):
                return JSONResponse(
                    {"detail": "rate limit exceeded - try again shortly"},
                    status_code=429)
        return await call_next(request)
