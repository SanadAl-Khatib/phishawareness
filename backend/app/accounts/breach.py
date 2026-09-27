"""Have I Been Pwned "Pwned Passwords" check (k-anonymity range API).

Only the first 5 hex characters of the password's SHA-1 leave the server; the
service answers with every known suffix under that prefix, padded with fake
rows whose count is 0 (Add-Padding), so neither the password nor whether it
matched is visible to the service or on the wire. No API key is needed.

This is one of two breach checks: the bundled list (app/data) always runs.
When the service cannot be reached - offline install, firewall, outage, a
captive portal answering instead - pwned_count() returns None, a warning is
logged and the bundled list alone decides (fail-open, decided by the user
2026-09-27). PASSWORD_BREACH_CHECK=local never calls out.
"""
from __future__ import annotations

import hashlib
import ssl
import urllib.error
import urllib.request

from app.config import settings
from app.logging_config import get_logger

log = get_logger(__name__)

API = "https://api.pwnedpasswords.com/range/"
TIMEOUT_S = 3
MAX_BODY = 1 << 20          # a padded answer is ~30 KB
_HEADERS = {"Add-Padding": "true", "User-Agent": "PhishAwareness-password-check"}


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


def pwned_count(password: str) -> int | None:
    """How often the password appears in known breaches (0 = never), or None
    when the service could not be asked."""
    digest = hashlib.sha1(password.encode("utf-8")).hexdigest().upper()
    req = urllib.request.Request(API + digest[:5], headers=_HEADERS, method="GET")
    try:
        with _OPENER.open(req, timeout=TIMEOUT_S) as resp:
            if resp.status != 200:
                raise ValueError(f"HTTP {resp.status}")
            body = resp.read(MAX_BODY + 1)
        if len(body) > MAX_BODY:
            raise ValueError("answer too large")
        rows = _suffix_counts(body)
    except Exception as exc:     # every failure is the same: the bundled list decides
        log.warning("Have I Been Pwned could not be asked (%s) - this password was "
                    "checked against the bundled list only", type(exc).__name__)
        return None
    return rows.get(digest[5:], 0)
