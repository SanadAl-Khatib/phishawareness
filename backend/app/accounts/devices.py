"""The devices a person signs in from (Phase 7a; design calls N1-N3).

* A device is a browser that carries a device cookie: "pad_" + 128 random
  bits, in a strict format - anything else (a malformed or foreign value) is
  no device cookie at all. It says which browser signed in before, never who
  is signed in: it opens nothing, and signing out keeps it
  (app/api/security.py sets it).
* The database keeps the value's plain SHA-256, not an HMAC with SECRET_KEY:
  a new key must not make every device new (128 random bits need no pepper,
  like the recovery codes).
"""
from __future__ import annotations

import hashlib
import re
import secrets
from datetime import timedelta

PREFIX = "pad_"
LIFE = timedelta(days=365)                    # the cookie's; renewed at every completed sign-in
_VALUE = re.compile(r"pad_[A-Za-z0-9_-]{22}")   # PREFIX + secrets.token_urlsafe(16)


def new_value() -> str:
    """A new device cookie value."""
    return PREFIX + secrets.token_urlsafe(16)


def well_formed(value) -> str | None:
    """`value` when it can be a device cookie of ours - else None (no device)."""
    return value if isinstance(value, str) and _VALUE.fullmatch(value) else None


def hash_value(value: str) -> str:
    """What the database keeps of a device cookie."""
    return hashlib.sha256(value.encode("ascii")).hexdigest()
