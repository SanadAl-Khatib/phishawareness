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
* An employee's are the portal's: one row per employee and cookie (N2) -
  the same browser may be another employee's device too (a shared
  computer) - written only at a completed sign-in, under the person's lock
  the sign-in already holds. The database keeps the value's plain SHA-256,
  not an HMAC with the secret key: a new key must not make every device new
  (128 random bits need no pepper, like the recovery codes).
"""
from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m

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


def find(db: Session, user_id: str, value) -> m.PortalDevice | None:
    """The employee's device that carries this cookie - None when it is no
    device cookie, or not one of theirs."""
    value = well_formed(value)
    if value is None:
        return None
    return db.execute(select(m.PortalDevice).where(
        m.PortalDevice.user_id == user_id,
        m.PortalDevice.cookie_hash == hash_value(value))).scalar_one_or_none()


def of_browser(db: Session, user_id: str, value, family: str | None) -> m.PortalDevice | None:
    """The employee's device that carries this cookie AND was first seen as
    this browser (sessions.same_browser) - a cookie copied into another
    browser is no device of it (Phase 7b, N311, N313)."""
    from app import sessions
    row = find(db, user_id, value)
    return row if row is not None and sessions.same_browser(row.ua_family, family) else None


def trust(db: Session, user_id: str, value, until: datetime, *, family: str | None) -> bool:
    """The day trust (Phase 7b, N188): the employee's device of this browser
    that carries this cookie is trusted until `until`; whether it was. In the
    caller's transaction. No device row is made."""
    row = of_browser(db, user_id, value, family)
    if row is None:
        return False
    row.trusted_until = until
    db.flush()
    return True


def untrust(db: Session, user_id: str, value, given: datetime) -> None:
    """The day trust `given` to the employee's device with this cookie is
    cleared - the lookup's late answer put that sign-in's network outside
    (Phase 7b, N207). A trust given since (another value) stays."""
    from app.timeutil import as_utc
    row = find(db, user_id, value)
    if row is not None and row.trusted_until is not None and as_utc(row.trusted_until) == as_utc(given):
        row.trusted_until = None
        db.flush()


def any_for(db: Session, user_id: str) -> bool:
    """Has the employee any device (yet)?"""
    return db.execute(select(m.PortalDevice.id).where(
        m.PortalDevice.user_id == user_id).limit(1)).first() is not None


def remember(db: Session, user_id: str, value: str, *, family: str | None, network: str | None,
             now: datetime) -> None:
    """A completed sign-in from the device with this cookie: its latest
    sign-in and network; a new row the first time. The browser it was first
    seen as stays (N25). In the caller's transaction, under the person's
    lock. ValueError for anything that is no device cookie."""
    if well_formed(value) is None:
        raise ValueError("not a device cookie")
    row = find(db, user_id, value)
    if row is not None:
        row.last_seen_at, row.ip_prefix = now, network
    else:
        db.add(m.PortalDevice(user_id=user_id, cookie_hash=hash_value(value), ua_family=family,
                              ip_prefix=network, first_seen_at=now, last_seen_at=now))
    db.flush()
