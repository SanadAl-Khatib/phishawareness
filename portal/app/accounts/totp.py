# A deliberate copy of backend/app/accounts/totp.py - test_two_step_copy.py keeps the two the same.
"""Time-based one-time codes for two-step sign-in (Phase 6b; decision "2FA";
Phase 6 Gate 1 Q2: the standard library, no dependency).

RFC 6238 (TOTP) over RFC 4226 (HOTP), with the settings every authenticator
app assumes: HMAC-SHA-1, 6 digits, a new code every 30 seconds.

* A secret is 160 random bits (RFC 4226 section 4, R6), written in base32 -
  what the QR code carries and what a person can type instead.
* A code counts for the step it was made in and WINDOW steps either side: a
  phone's clock a little off, or a code typed just as it changed.
* This module is pure - no database, and one clock seam (_time). That each
  code is accepted only ONCE, and how many wrong ones are allowed, is
  app/accounts/mfa.py's: both need the database.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
import unicodedata
from urllib.parse import quote

STEP = 30                 # seconds one code is shown for
DIGITS = 6
WINDOW = 1                # steps before and after the current one that still count
SECRET_BYTES = 20         # 160 bits
ISSUER = "Awareness Portal"  # the name the account is listed under in the app (P8)


def _time() -> float:
    """The clock - nothing else in this module reads the time."""
    return time.time()


def new_secret() -> str:
    """A new random secret, in base32 (32 characters, no padding)."""
    return base64.b32encode(secrets.token_bytes(SECRET_BYTES)).decode("ascii")


def step_at(at: float | None = None) -> int:
    """The step (the 30-second period since 1970) that `at` falls in - now's
    when not given."""
    return int((_time() if at is None else at) // STEP)


def code_at(secret: str, step: int, digits: int = DIGITS) -> str:
    """The code of `step` (RFC 4226: HMAC-SHA-1 of the counter, dynamic
    truncation to 31 bits, the last `digits` decimal digits)."""
    mac = hmac.new(base64.b32decode(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    number = struct.unpack(">I", mac[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10 ** digits).zfill(digits)


def normalise(typed) -> str | None:
    """What the person typed as six ASCII digits - spaces dropped (apps show
    "123 456"), any script's decimal digits read as digits (a keyboard set
    to Arabic or Hindi types its own) - or None when it cannot be a code."""
    if not isinstance(typed, str) or len(typed) > 64:
        return None
    digits = "".join(typed.split())
    if len(digits) != DIGITS:
        return None
    try:
        return "".join(str(unicodedata.decimal(c)) for c in digits)
    except ValueError:
        return None


def matching_step(secret: str, typed, *, now: float | None = None) -> int | None:
    """The step whose code `typed` is, among the current one and WINDOW either
    side - None when it is none of them. Every candidate is computed and
    compared in constant time, whichever matches."""
    code = normalise(typed)
    if code is None:
        return None
    current = step_at(now)
    found = None
    for step in range(max(0, current - WINDOW), current + WINDOW + 1):
        if hmac.compare_digest(code_at(secret, step), code):
            found = step
    return found


def uri(secret: str, account: str) -> str:
    """The otpauth:// address an authenticator app reads from the QR code:
    the account is listed as "Awareness Portal (account)". The account's own
    characters are percent-encoded - an address can add no parameter."""
    label = f"{quote(ISSUER, safe='')}:{quote(account, safe='')}"
    return (f"otpauth://totp/{label}?secret={secret}&issuer={quote(ISSUER, safe='')}"
            f"&algorithm=SHA1&digits={DIGITS}&period={STEP}")


def grouped(secret: str) -> str:
    """The secret as shown for typing: groups of four."""
    return " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))
