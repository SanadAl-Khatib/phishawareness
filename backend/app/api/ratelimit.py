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

import hashlib
import hmac
import time
from collections import defaultdict

from starlette.concurrency import run_in_threadpool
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
# The portal's admin sign-ins all come from the portal server's address: the
# organisation's own portal (proved by its portal service token) names each
# admin's address instead, which is what pays (review S5) - on a count of that
# portal's own: naming an address never spends that address's console sign-in
# budget (review PY-M1: anyone with any organisation's portal token could
# otherwise lock another office out of the console). All of one organisation's
# forwarded sign-ins also share PORTAL_FACTOR times the sign-in budget, so a
# stolen portal token buys no unlimited guessing by naming new addresses.
VERIFY = "/api/v1/auth/verify"
PORTAL_FACTOR = 10
# Proving a forwarded sign-in reads the organisation's portal token (a
# database read and a decryption, in the threadpool) - BEFORE any budget is
# charged. So each organisation's token is remembered (as its SHA-256; an
# organisation without one too) for PROOF_TTL seconds: junk calls with made-up
# tokens cost no read each (review SEC-L5). A rotated token is believed
# PROOF_TTL seconds later; until then those sign-ins pay on the portal
# server's own address.
PROOF_TTL = 30.0
_PROOF_MAX = 1_000                     # remembered organisations before all are forgotten
_proofs: dict[str, tuple[float, bytes | None]] = {}     # tenant id -> (read at, sha256 or None)
_clock = time.monotonic
_PRUNE_AT = 10_000                     # tracked addresses before idle ones are dropped
_PRUNE_EVERY = 5.0                     # seconds; a flood can't make every request scan
_last_prune = 0.0

_hits: dict[tuple[str, ...], list[float]] = defaultdict(list)


def _reset() -> None:
    """Clear the in-memory counters and remembered proofs (used by tests)."""
    _hits.clear()
    _proofs.clear()


def _prune(now: float) -> None:
    """Forget addresses with no hit in the last minute, so the table can't
    grow without bound (e.g. rotating IPv6 source addresses)."""
    cutoff = now - 60.0
    for key in [k for k, window in _hits.items() if not window or window[-1] <= cutoff]:
        del _hits[key]


def _digest(token: str) -> bytes:
    return hashlib.sha256(token.encode("utf-8", "surrogateescape")).digest()


def _stored_digest(tenant_id: str) -> bytes | None:
    """The organisation's portal token as SHA-256, read on a database session
    of its own (None: no proof possible)."""
    from app.api.security import portal_service_token
    from app.db import base
    db = base.SessionLocal()
    try:
        stored = portal_service_token(db, tenant_id)
    finally:
        db.close()
    return _digest(stored) if stored else None


def _remember(tenant_id: str, digest: bytes | None) -> tuple[float, bytes | None]:
    if len(_proofs) >= _PROOF_MAX:       # many made-up organisations: start again
        _proofs.clear()
    _proofs[tenant_id] = hit = (_clock(), digest)
    return hit


def _full(key, limit: int, now: float) -> bool:
    """Whether that budget is spent for this minute (nothing recorded)."""
    window = _hits.get(key)
    return bool(window) and sum(1 for t in window if t > now - 60.0) >= limit


async def _forwarded(headers, *, read: bool = True):
    """security.portal_forwarded, with the organisation's token remembered.
    `read=False` (the caller is already over its own budget): an organisation
    not remembered at all is not read - no proof. Made-up organisations, one
    per call, would each cost a read (re-review RR-3); a known one's proof is
    still refreshed (a rotated token is believed after PROOF_TTL)."""
    from app.api.security import forwarded_claim
    claim = forwarded_claim(headers)
    if claim is None:
        return None
    ip, ua, tenant_id, token = claim
    hit = _proofs.get(tenant_id)
    if hit is None or _clock() - hit[0] >= PROOF_TTL:
        if hit is None and not read:
            return None
        hit = _remember(tenant_id, await run_in_threadpool(_stored_digest, tenant_id))
    if hit[1] is None or not hmac.compare_digest(_digest(token), hit[1]):
        return None
    return ip, ua, tenant_id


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
            budgets = [((name, ip), base * factor)]
            if request.url.path == VERIFY and request.headers.get("x-portal-token"):
                own_full = _full(budgets[0][0], budgets[0][1], time.time())
                forwarded = await _forwarded(request.headers, read=not own_full)
                if forwarded:
                    ip, _ua, tenant = forwarded
                    budgets = [(("portal-login", tenant, ip), base * factor),
                               (("portal", tenant), base * PORTAL_FACTOR)]
            now = time.time()
            global _last_prune
            if len(_hits) > _PRUNE_AT and now - _last_prune >= _PRUNE_EVERY:
                _last_prune = now
                _prune(now)
            cutoff = now - 60.0
            windows = []
            for key, limit in budgets:
                window = _hits[key]
                window[:] = [t for t in window if t > cutoff]
                if len(window) >= limit:
                    return JSONResponse(
                        {"detail": "rate limit exceeded - try again shortly"},
                        status_code=429,
                    )
                windows.append(window)
            for window in windows:               # every budget pays, or none
                window.append(now)
        return await call_next(request)
