"""
Lightweight per-IP rate limiting for login (with first-run setup and the
account pages), the public landing-page beacon and the GoPhish webhook, each
with its own budget. Fixed 60-second window,
in-memory, dependency-free. On by default in production (login 60/min,
audit M14), off elsewhere unless RATE_LIMIT_PER_MINUTE is set. Behind a
reverse proxy, uvicorn must trust its X-Forwarded-For (FORWARDED_ALLOW_IPS),
or every client shares the proxy's address. For multi-node deployments swap
the in-memory store for Redis - the middleware boundary stays the same.
"""
from __future__ import annotations

import time
from collections import defaultdict

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.config import settings

# Limited endpoint groups and their budget as a multiple of the login one.
# The authenticated dashboard/manage API is protected by sessions + RBAC and used
# interactively. A landing page fires several beacons per visit, often from
# employees sharing one NAT address; GoPhish posts every webhook event from
# its single address - so those budgets are far larger, but still bounded.
# First-run setup and the account pages (links, "Forgot password?") share the
# login budget: guessing a setup code, trying links and asking for resets all
# count against the same per-address allowance as signing in (Phase 5b-1).
GROUPS = (("/api/v1/auth/login", "login", 1),
          # the portal's admin sign-in (exactly this path: the portal's re-checks of
          # its admins' sessions, all from one address, must never spend this budget)
          ("/api/v1/auth/verify", "login", 1),
          ("/api/v1/setup", "login", 1),
          ("/api/v1/account/", "login", 1),
          ("/api/v1/integrations/beacon/", "beacon", 10),
          ("/api/v1/integrations/gophish/", "webhook", 50))
_PRUNE_AT = 10_000                     # tracked addresses before idle ones are dropped
_PRUNE_EVERY = 5.0                     # seconds; a flood can't make every request scan
_last_prune = 0.0

_hits: dict[tuple[str, str], list[float]] = defaultdict(list)


def _reset() -> None:
    """Clear the in-memory counters (used by tests)."""
    _hits.clear()


def _prune(now: float) -> None:
    """Forget addresses with no hit in the last minute, so the table can't
    grow without bound (e.g. rotating IPv6 source addresses)."""
    cutoff = now - 60.0
    for key in [k for k, window in _hits.items() if not window or window[-1] <= cutoff]:
        del _hits[key]


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        if request.method == "OPTIONS":      # a CORS preflight is not an attempt
            return await call_next(request)
        base = settings.rate_limit()
        group = next(((name, factor) for prefix, name, factor in GROUPS
                      if request.url.path.startswith(prefix)), None)
        if base and group:
            name, factor = group
            ip = request.client.host if request.client else "unknown"
            now = time.time()
            global _last_prune
            if len(_hits) > _PRUNE_AT and now - _last_prune >= _PRUNE_EVERY:
                _last_prune = now
                _prune(now)
            window = _hits[(name, ip)]
            cutoff = now - 60.0
            window[:] = [t for t in window if t > cutoff]
            if len(window) >= base * factor:
                return JSONResponse(
                    {"detail": "rate limit exceeded - try again shortly"},
                    status_code=429,
                )
            window.append(now)
        return await call_next(request)
