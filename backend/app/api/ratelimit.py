"""
Lightweight per-IP rate limiting for login and the public landing-page
beacon. Fixed 60-second window, in-memory, dependency-free. On by default in
production (60/min, audit M14), off elsewhere unless RATE_LIMIT_PER_MINUTE is
set. For multi-node deployments swap the in-memory store for Redis - the
middleware boundary stays the same.
"""
from __future__ import annotations

import time
from collections import defaultdict

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.config import settings

# Only login and the public beacon are limited; the authenticated
# dashboard/manage API is protected by JWT + RBAC and used interactively. The
# GoPhish webhook is signed and arrives from ONE address - the GoPhish
# server - so a per-IP cap would drop real events in a busy campaign.
LIMITED_PREFIXES = ("/api/v1/auth/login", "/api/v1/integrations/beacon/")

_hits: dict[str, list[float]] = defaultdict(list)


def _reset() -> None:
    """Clear the in-memory counters (used by tests)."""
    _hits.clear()


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        limit = settings.rate_limit()
        if limit and any(request.url.path.startswith(p) for p in LIMITED_PREFIXES):
            ip = request.client.host if request.client else "unknown"
            now = time.time()
            window = _hits[ip]
            cutoff = now - 60.0
            window[:] = [t for t in window if t > cutoff]
            if len(window) >= limit:
                return JSONResponse(
                    {"detail": "rate limit exceeded - try again shortly"},
                    status_code=429,
                )
            window.append(now)
        return await call_next(request)
