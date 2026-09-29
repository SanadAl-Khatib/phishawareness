"""Have I Been Pwned "Pwned Passwords" check (k-anonymity range API).

Only the first 5 hex characters of the password's SHA-1 leave the server; the
service answers with every known suffix under that prefix, padded with fake
rows whose count is 0 (Add-Padding), so neither the password nor whether it
matched is visible to the service or on the wire. No API key is needed.

This is one of two breach checks: the bundled list (app/data) always runs.
When the service cannot be reached - offline install, firewall, outage, a
captive portal answering instead - pwned_count() returns None, a warning is
logged and the bundled list alone decides (fail-open, decided by the user
2026-09-27). PORTAL_PASSWORD_BREACH_CHECK=local never calls out. The
portal's own copy of the backend's module (Phase 5c) - keep the two in step.

The whole question has a DEADLINE_S (TIMEOUT_S is per socket operation - a
name lookup has none, and a trickling answer could hold the request long).
Only network, HTTP and malformed-answer failures count as "could not be
asked"; anything else is a bug and raises (review SF-L1). The warning says
what went wrong - never the address, which holds the hash prefix.
"""
from __future__ import annotations

import hashlib
import http.client
import logging
import ssl
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from app.config import settings

log = logging.getLogger(__name__)

API = "https://api.pwnedpasswords.com/range/"
TIMEOUT_S = 3              # per socket operation
DEADLINE_S = 5             # the whole question, name lookup included
MAX_BODY = 1 << 20          # a padded answer is ~30 KB
# network / TLS / timeouts (OSError), HTTP protocol, a wrong or oversized answer
_UNREACHABLE = (OSError, http.client.HTTPException, ValueError)
# a few workers: a hung lookup ties one up until the resolver gives up
_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="hibp")
_HEADERS = {"Add-Padding": "true", "User-Agent": "PhishAwareness-portal-password-check"}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, "redirect refused", headers, fp)


# the system CAs, hostname checked; proxies from the environment as usual
_OPENER = urllib.request.build_opener(
    _NoRedirect(), urllib.request.HTTPSHandler(context=ssl.create_default_context()))


def mode() -> str:
    """"local" only when set exactly so - a typo keeps the stronger check."""
    return "local" if settings.PASSWORD_BREACH_CHECK == "local" else "hibp"


def _suffix_counts(body: bytes) -> dict[str, int]:
    rows = {}
    for line in body.decode("ascii").splitlines():
        suffix, sep, count = line.strip().partition(":")
        if sep and len(suffix) == 35 and count.isdigit():
            rows[suffix.upper()] = int(count)
    if not rows:                                  # not the service's answer at all
        raise ValueError("no hash rows in the answer")
    return rows


def _ask(prefix: str) -> dict[str, int]:
    req = urllib.request.Request(API + prefix, headers=_HEADERS, method="GET")
    with _OPENER.open(req, timeout=TIMEOUT_S) as resp:
        if resp.status != 200:
            raise ValueError(f"HTTP {resp.status}")
        body = resp.read(MAX_BODY + 1)
    if len(body) > MAX_BODY:
        raise ValueError("answer too large")
    return _suffix_counts(body)


def _why(exc: BaseException) -> str:
    """What went wrong, for the operator - never the address."""
    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTP {exc.code} {exc.reason}"
    if isinstance(exc, urllib.error.URLError):
        return f"{type(exc).__name__}: {exc.reason}"
    return f"{type(exc).__name__}: {exc}"


def pwned_count(password: str) -> int | None:
    """How often the password appears in known breaches (0 = never), or None
    when the service could not be asked (in time)."""
    digest = hashlib.sha1(password.encode("utf-8")).hexdigest().upper()
    future = _POOL.submit(_ask, digest[:5])
    try:
        rows = future.result(timeout=DEADLINE_S)
    except _UNREACHABLE as exc:          # the bundled list decides
        why = (f"it took longer than {DEADLINE_S} s" if not future.done()
               else f"could not be asked ({_why(exc)})")
        log.warning("Have I Been Pwned %s - this password was checked against the "
                    "bundled list only", why)
        return None
    return rows.get(digest[5:], 0)
