"""The devices a person signs in from (Phase 7a; design calls N1-N3).

* A device is a browser that carries a device cookie: "pad_" + 128 random
  bits, in a strict format - anything else (a malformed or foreign value) is
  no device cookie at all. It says which browser signed in before, never who
  is signed in: it opens nothing, and signing out keeps it
  (app/api/security.py sets it).
* The database keeps the value's plain SHA-256, not an HMAC with SECRET_KEY:
  a new key must not make every device new (128 random bits need no pepper,
  like the recovery codes).
* A device is one row per person, app and cookie (N2) - the same browser may
  be another person's device too (a shared computer) - written only at a
  completed sign-in, under the person's lock that the sign-in already holds
  (sessions.issue / promote).
"""
from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.accounts import sessions
from app.db import models as m
from app.timeutil import as_utc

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


def find(db: Session, user_id: str, app: m.SessionApp, value, *, lock: bool = False) -> m.Device | None:
    """The person's device in `app` that carries this cookie - None when it
    is no device cookie, or not one of theirs. `lock`: its row FOR UPDATE
    (remember - N133; SQLite's dialect leaves it out)."""
    value = well_formed(value)
    if value is None:
        return None
    query = select(m.Device).where(
        m.Device.user_id == user_id, m.Device.app == m.SessionApp(app),
        m.Device.cookie_hash == hash_value(value))
    return db.execute(query.with_for_update() if lock else query).scalar_one_or_none()


def any_for(db: Session, user_id: str, app: m.SessionApp) -> bool:
    """Has the person any device in `app` (yet)?"""
    return db.execute(select(m.Device.id).where(
        m.Device.user_id == user_id, m.Device.app == m.SessionApp(app)).limit(1)).first() is not None


def remember(db: Session, user_id: str, app: m.SessionApp, value: str, *, family: str | None,
             network: str | None, now: datetime) -> tuple[m.Device, bool]:
    """A completed sign-in from the device with this cookie: its latest
    sign-in and network; a new row the first time - (row, True). The browser
    it was first seen as stays. In the caller's transaction, under the
    person's lock. ValueError for anything that is no device cookie.
    The row is read FOR UPDATE (N133, review DB3): on Postgres the 90-day
    cleanup's DELETE of a device still 90 days idle then waits for this
    sign-in, re-checks its age and keeps it - or, had it deleted the row
    first, this read waits, finds none and adds the device as new (forgotten
    after 90 days, rightly) - never an UPDATE of a row gone meanwhile
    (StaleDataError, a 500). The cleanup takes device rows only: no cycle."""
    if well_formed(value) is None:
        raise ValueError("not a device cookie")
    row = find(db, user_id, app, value, lock=True)
    if row is not None:
        row.last_seen_at, row.ip_prefix = now, network
        db.flush()
        return row, False
    row = m.Device(user_id=user_id, app=m.SessionApp(app), cookie_hash=hash_value(value),
                   ua_family=family, ip_prefix=network, first_seen_at=now, last_seen_at=now)
    db.add(row)
    db.flush()
    return row, True


def of_browser(db: Session, user_id: str, app: m.SessionApp, value, family: str | None) -> m.Device | None:
    """The person's device in `app` that carries this cookie AND was first
    seen as the browser `family` names (sessions.same_browser) - None
    otherwise: a cookie copied into another browser is no device of this one
    (Phase 7b, N311). What the day trust asks, and what it is given to."""
    row = find(db, user_id, app, value)
    return row if row is not None and sessions.same_browser(row.ua_family, family) else None


def trust(db: Session, user_id: str, app: m.SessionApp, value, until: datetime, *,
          family: str | None) -> bool:
    """The person's device with this cookie, of the browser `family` names
    (of_browser), is trusted until `until` (Phase 7b, N188: a sign-in, or the
    code to go on, from inside the trusted countries trusts it until the end
    of the organisation's day). True when it was; nothing - and no row is
    made - for a cookie that is no device of theirs in this browser. In the
    caller's transaction, under the person's lock."""
    row = of_browser(db, user_id, app, value, family)
    if row is None:
        return False
    row.trusted_until = until
    db.flush()
    return True


def untrust(db: Session, user_id: str, app: m.SessionApp, value, given: datetime) -> None:
    """The day trust `given` to the person's device with this cookie is
    cleared - the lookup's late answer put that sign-in's network outside
    (Phase 7b, N207). A trust given since (another value) stays."""
    row = find(db, user_id, app, value)
    if row is not None and row.trusted_until is not None and as_utc(row.trusted_until) == as_utc(given):
        row.trusted_until = None
        db.flush()
