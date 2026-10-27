"""The devices a person signs in from (Phase 7a; design calls N1-N3, N5, N23) -
the backend's rules (backend app/accounts/devices.py), copied: both packages
are `app`.

* A device is a browser that carries a device cookie: "pad_" + 128 random
  bits, in a strict format - anything else (a malformed or foreign value) is
  no device cookie at all. It says which browser signed in before, never who
  is signed in: it opens nothing, and signing out keeps it (app/security.py
  sets it). The portal has ONE such cookie, `portal_device`, for both kinds
  of sign-in here (N1).
* An administrator's devices are PhishAwareness's (its app portal_admin):
  the portal forwards the cookie's value with the sign-in and sets exactly
  the value PhishAwareness answers (N23) - pa_client.forwarded_client.
"""
from __future__ import annotations

import re
from datetime import timedelta

LIFE = timedelta(days=365)                    # the cookie's; renewed at every completed sign-in
_VALUE = re.compile(r"pad_[A-Za-z0-9_-]{22}")   # "pad_" + secrets.token_urlsafe(16)


def well_formed(value) -> str | None:
    """`value` when it can be a device cookie of ours - else None (no device)."""
    return value if isinstance(value, str) and _VALUE.fullmatch(value) else None
