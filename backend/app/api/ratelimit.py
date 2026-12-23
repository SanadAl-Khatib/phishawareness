"""
Lightweight rate limiting per address for login (with first-run setup and the
account pages), the public landing-page beacon, the GoPhish webhook and the
local runs' landing route, each with its own budget - an IPv6 caller by its
network, not its address (address_budgets). Fixed 60-second window,
in-memory, dependency-free. On by default (login 60/min, audit M14),
off in development alone (N3768) unless RATE_LIMIT_PER_MINUTE is set. Behind a
reverse proxy, uvicorn must trust its X-Forwarded-For (FORWARDED_ALLOW_IPS),
or every client shares the proxy's address. For multi-node deployments swap
the in-memory store for Redis - the middleware boundary stays the same.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import time
from collections import defaultdict

from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.accounts import sessions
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
          # setting two-step sign-in up (the code step is under /auth/login/)
          ("/api/v1/auth/totp/", "login", 1),
          # a signed-in person changing their own two-step sign-in (a code is typed)
          ("/api/v1/auth/two-step/", "login", 1),
          ("/api/v1/setup", "login", 1),
          ("/api/v1/account/", "login", 1),
          ("/api/v1/integrations/beacon/", "beacon", 10),
          # a local run's landing page's signals (sim_landing.SIGNALS - N3742): the beacon's own budget
          ("/sim/seen", "beacon", 10),
          # that page and its form (Phase 9c, R4 - N3111): ten times the sign-in budget, as the beacon's.
          # All of /sim/ is for this PC only: off it they are unknown addresses, never limited (N3543: a 429
          # there would tell that they exist)
          ("/sim/", "landing", 10),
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
# charged. So each organisation's token is remembered (as its SHA-256) for
# PROOF_TTL seconds: junk calls with made-up tokens cost no read each (review
# SEC-L5). A rotated token is believed PROOF_TTL seconds later; until then
# those sign-ins pay on the portal server's own address. Names without a token
# (made up, or no such organisation) are remembered apart, so they never push
# a real organisation's proof out; looking up a name not remembered at all is
# limited per caller address - LOOKUP_FACTOR x the sign-in budget a minute -
# on a count of its own: never the caller's sign-in budget, which a busy
# address (one host, a NAT) may have spent (re-review RR-3, final review LOW-1).
PROOF_TTL = 30.0
LOOKUP_FACTOR = PORTAL_FACTOR
_PROOF_MAX = 1_000                     # organisations with a portal token (real ones: few)
_proofs: dict[str, tuple[float, bytes]] = {}       # tenant id -> (read at, sha256 of its token)
_NO_PROOF_MAX = 1_000                  # names without one before they are all forgotten
_no_proof: dict[str, float] = {}       # tenant id -> read at
_clock = time.monotonic        # never set back: a try counts for a minute, whatever the clock does (N3867)
_PRUNE_AT = 10_000                     # tracked addresses before idle ones are dropped
_PRUNE_EVERY = 5.0                     # seconds; a flood can't make every request scan
_last_prune = 0.0

_hits: dict[tuple[str, ...], list[float]] = defaultdict(list)

# Whoever has one IPv6 address has its whole /64 - 2^64 of them, one for each
# try -, and a customer's line or a rented server often a whole /48. So an IPv6
# caller pays as its /64, and all of a /48 together have WIDE_FACTOR times
# that (N3762, the final security review's be-auth-3): an office's /64 is to
# the limit what an IPv4 office behind one address is.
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


def _reset() -> None:
    """Clear the in-memory counters and remembered proofs (used by tests)."""
    _hits.clear()
    _proofs.clear()
    _no_proof.clear()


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


def _remember(tenant_id: str, digest: bytes | None) -> bytes | None:
    """Note what was read: a token's digest among the real proofs, or "no
    proof" among the names without one (each store bounded on its own)."""
    if digest is None:
        if len(_no_proof) >= _NO_PROOF_MAX:      # many made-up names: forget them
            _no_proof.clear()
        _no_proof[tenant_id] = _clock()
        _proofs.pop(tenant_id, None)             # its token was removed
    else:
        if len(_proofs) >= _PROOF_MAX:
            _proofs.clear()
        _proofs[tenant_id] = (_clock(), digest)
        _no_proof.pop(tenant_id, None)
    return digest


def _may_look_up(caller: str, limit: int) -> bool:
    """A lookup of a name not remembered: at most `limit` a minute per caller
    address (address_budgets), counted on its own."""
    return _spend(address_budgets("proof-lookup", caller, limit), _clock())


async def _forwarded(headers, caller: str, lookups: int):
    """security.portal_forwarded, with the organisation's token remembered.
    A known organisation's proof is read again after PROOF_TTL; a name not
    remembered is looked up only within the caller's `lookups` a minute."""
    from app.api.security import forwarded_claim
    claim = forwarded_claim(headers)
    if claim is None:
        return None
    ip, ua, tenant_id, token = claim
    now = _clock()
    hit = _proofs.get(tenant_id)
    if hit is not None and now - hit[0] < PROOF_TTL:
        digest = hit[1]
    else:
        if hit is None:
            seen = _no_proof.get(tenant_id)
            if seen is not None and now - seen < PROOF_TTL:
                return None
            if not _may_look_up(caller, lookups):
                return None
        digest = _remember(tenant_id, await run_in_threadpool(_stored_digest, tenant_id))
    if digest is None or not hmac.compare_digest(_digest(token), digest):
        return None
    return ip, ua, tenant_id


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        if request.method == "OPTIONS":      # a CORS preflight is not an attempt
            return await call_next(request)
        base = settings.rate_limit()
        group = next(((name, factor) for prefix, name, factor in GROUPS
                      if request.url.path.startswith(prefix)), None)
        if base and group and request.url.path.startswith("/sim/"):
            from app.api.sim_landing import on_this_pc
            group = group if on_this_pc(request) else None
        if base and group:
            name, factor = group
            ip = request.client.host if request.client else "unknown"
            budgets = address_budgets(name, ip, base * factor)
            if request.url.path == VERIFY and request.headers.get("x-portal-token"):
                forwarded = await _forwarded(request.headers, ip, base * LOOKUP_FACTOR)
                if forwarded:
                    ip, _ua, tenant = forwarded
                    # the /48 of one too: all of a portal's sign-ins share no more than that
                    own = [((*key, tenant), limit)
                           for key, limit in address_budgets("portal-login", ip, base * factor)]
                    budgets = [*own, (("portal", tenant), base * PORTAL_FACTOR)]
            now = _clock()
            global _last_prune
            if len(_hits) > _PRUNE_AT and now - _last_prune >= _PRUNE_EVERY:
                _last_prune = now
                _prune(now)
            if not _spend(budgets, now):
                return JSONResponse(
                    {"detail": "rate limit exceeded - try again shortly"},
                    status_code=429,
                )
        return await call_next(request)
