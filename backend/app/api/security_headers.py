"""
Security response headers.

The backend serves a JSON API only (the console SPA is served separately), so
we can lock the Content-Security-Policy right down to `default-src 'none'`.
The interactive API docs (/docs, /redoc) load their assets from a CDN, so they
are exempted from the strict CSP in development - and disabled entirely in
production (see main.py). HSTS is emitted only in production, where the app is
assumed to sit behind TLS.

A crash's 500 is made by Starlette's ServerErrorMiddleware, OUTSIDE every
middleware: crashed() gives it the same headers from the same list (secure),
and `no-store` (Phase 8, N1006).
"""
from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import PlainTextResponse

from app.config import settings

# Paths whose responses must not get the strict `default-src 'none'` CSP,
# because they legitimately load scripts/styles (Swagger UI / ReDoc).
_CSP_EXEMPT_PREFIXES = ("/docs", "/redoc", "/openapi.json")


def secure(path: str, headers) -> None:
    """The security headers of an answer at `path` - the ONE list: the
    middleware puts them on every answer on its way out, crashed() on a
    crash's 500. A header the answer set itself is kept."""
    headers.setdefault("X-Content-Type-Options", "nosniff")
    headers.setdefault("X-Frame-Options", "DENY")
    headers.setdefault("Referrer-Policy", "no-referrer")
    headers.setdefault("Permissions-Policy",
                       "geolocation=(), microphone=(), camera=(), interest-cohort=()")
    headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    if not any(path.startswith(p) for p in _CSP_EXEMPT_PREFIXES):
        headers.setdefault("Content-Security-Policy",
                           "default-src 'none'; frame-ancestors 'none'; base-uri 'none'")
        # API payloads can carry risk data; keep them out of shared caches.
        headers.setdefault("Cache-Control", "no-store")
    if settings.is_production():
        headers.setdefault("Strict-Transport-Security",
                           "max-age=63072000; includeSubDomains")


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        resp = await call_next(request)
        secure(request.url.path, resp.headers)
        return resp


async def crashed(request, exc) -> PlainTextResponse:
    """A crash's answer (Phase 8, N1006): main.py makes this the 500 handler,
    which Starlette's ServerErrorMiddleware calls outside every middleware.
    The framework's own status and body (500, "Internal Server Error" -
    nothing of the error), `no-store` whatever the address, and the security
    headers from secure(), the middleware's own list. Starlette raises the
    exception on after this answer, so the server logs the traceback as
    before."""
    resp = PlainTextResponse("Internal Server Error", status_code=500)
    resp.headers["Cache-Control"] = "no-store"
    secure(request.url.path, resp.headers)
    return resp
