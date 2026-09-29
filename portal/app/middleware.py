"""
Portal middleware: security response headers + small rate limits on sign-in
(per address) and on lesson heartbeats / exam answers (per person).
"""
from __future__ import annotations

import re
import time
from collections import defaultdict

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.config import settings
from app.sanitize import video_hosts
from app.security import _decode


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


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        resp = await call_next(request)
        h = resp.headers
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("X-Frame-Options", "DENY")
        h.setdefault("Referrer-Policy", "no-referrer")
        h.setdefault("Permissions-Policy",
                     "geolocation=(), microphone=(), camera=()")
        if not request.url.path.startswith(_DOCS):
            h.setdefault("Content-Security-Policy", _csp())
        if settings.is_production():
            h.setdefault("Strict-Transport-Security",
                         "max-age=63072000; includeSubDomains")
        return resp


# Sign-in is limited per address. Lesson heartbeats and exam answers are
# signed in, so they are counted per person (the token) - employees behind
# one office NAT address would otherwise share a single budget (audit M14).
_LOGIN = {"/api/portal/auth/login", "/api/portal/auth/register",
          "/api/portal/auth/forgot", "/api/portal/admin/auth/login",
          # the account link page shares the sign-in budget (as in the backend)
          "/api/portal/account/link/inspect", "/api/portal/account/link/complete"}
_TRAINING = re.compile(r"^/api/portal/assignments/[^/]+/(heartbeat|exam)$")
_PRUNE_AT = 10_000
_PRUNE_EVERY = 5.0
_last_prune = 0.0

_hits: dict[tuple[str, str], list[float]] = defaultdict(list)


def _reset() -> None:
    _hits.clear()


def _prune(now: float) -> None:
    """Forget keys with no hit in the last minute."""
    cutoff = now - 60.0
    for key in [k for k, w in _hits.items() if not w or w[-1] <= cutoff]:
        del _hits[key]


def _bucket(request) -> tuple[str, str] | None:
    path = request.url.path
    ip = request.client.host if request.client else "unknown"
    if path in _LOGIN:
        return "login", ip
    if _TRAINING.match(path):
        return "training", _person(request) or ip
    return None


def _person(request) -> str | None:
    """The signed-in person (the verified token's subject): varying the
    token string or signing in again must not buy a fresh budget. An
    invalid token counts against the caller's address instead."""
    scheme, _, token = (request.headers.get("authorization") or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    try:
        return "user:" + str(_decode(token.strip()).get("sub"))
    except Exception:
        return None


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        global _last_prune
        limit = settings.rate_limit()
        key = _bucket(request) if limit else None
        if key:
            now = time.time()
            if len(_hits) > _PRUNE_AT and now - _last_prune >= _PRUNE_EVERY:
                _last_prune = now
                _prune(now)
            w = _hits[key]
            w[:] = [t for t in w if t > now - 60.0]
            if len(w) >= limit:
                return JSONResponse(
                    {"detail": "rate limit exceeded - try again shortly"},
                    status_code=429)
            w.append(now)
        return await call_next(request)
