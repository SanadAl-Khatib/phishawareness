"""
CSRF protection for the cookie-based browser session.

Deliberately NOT a blanket middleware: verify_csrf() is called from
app/api/security.py's auth dependency only at the moment a request is about
to be authenticated via the session cookie on a state-changing method. A
route with no auth dependency at all (the public seed/webhook/beacon
endpoints) never triggers this check, no matter what cookies happen to be
present on the request - a middleware keyed on "cookie present" rather than
"cookie about to authenticate this request" would incorrectly reject those
routes too whenever a stale cookie from an earlier session happened to still
be attached (this is exactly what broke every test that seeds a tenant
after an earlier test in the same client session had already logged in).

A request carrying its own Authorization header (see app/api/security.py's
module docstring) is never subject to this check - a malicious third-party
page cannot forge a custom header on a cross-origin request without a CORS
grant, which is exactly the protection this exists to provide for the cookie
case, where the browser attaches the cookie automatically regardless of
origin.

Bound to the session (Phase 6a-1): the expected value is HMAC(SECRET_KEY,
"csrf:" + session id), recomputed by the server - not merely "whatever the
CSRF cookie says". The login hands it to the console in a JS-readable cookie;
an attacker's page can make the browser SEND that cookie but cannot READ it
cross-origin, and cannot compute it, so it cannot produce the header. A value
planted in the cookie (or another session's) does not pass either.
"""
from __future__ import annotations

import hmac

from fastapi import HTTPException, Request, status

CSRF_HEADER_NAME = "x-csrf-token"
SAFE_METHODS = ("GET", "HEAD", "OPTIONS", "TRACE")


def verify_csrf(request: Request, expected: str) -> None:
    """Raises 403 unless this state-changing request's X-CSRF-Token header is
    `expected` - the value bound to the session that authenticates it. Call
    only once you've decided the request IS being authenticated via the
    session cookie. Compared as bytes: any header value (non-ASCII included)
    gets the 403, never an error."""
    if request.method in SAFE_METHODS:
        return
    sent = request.headers.get(CSRF_HEADER_NAME)
    if not sent or not hmac.compare_digest(sent.encode("utf-8", "surrogateescape"),
                                           expected.encode("utf-8")):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "missing or invalid CSRF token")
