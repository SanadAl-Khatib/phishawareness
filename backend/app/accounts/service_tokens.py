"""Service tokens: what the organisation's scripts sign in with (Phase 6a-1;
Gate 1 Q4; decision "Sessions": scripts use service tokens, never a
person's session - which would also sign that person out, the newest
sign-in wins).

* An organisation admin makes one for named SCOPES; it opens only the
  endpoints of those scopes, only for its own organisation
  (app/api/security.py require_roles_or_scope) - never anything meant for
  people.
* The raw token - "pa_svc_" + 256 random bits - is shown once. The database
  keeps its SHA-256 (no key: a new SECRET_KEY must not stop the scripts), so
  a copy of the database opens nothing.
* It expires (DEFAULT_DAYS, at most MAX_DAYS) and can be revoked; its last
  use is noted at most once per TOUCH_EVERY, committed at once on the
  request's own connection (app.db.base.side_write).
* Every way a token can be unusable is the same Refused, so an answer never
  says which.
"""
from __future__ import annotations

import hashlib
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

from app.db import models as m
from app.logging_config import get_logger
from app.timeutil import as_utc

log = get_logger(__name__)

PREFIX = "pa_svc_"
SCOPES = ("events:write", "campaigns:link", "scores:recompute")
DEFAULT_DAYS, MAX_DAYS = 365, 365
TOUCH_EVERY = timedelta(minutes=1)
TOUCH_WAIT_MS = 500
_TOKEN = re.compile(r"pa_svc_[A-Za-z0-9_-]{43}")      # PREFIX + secrets.token_urlsafe(32)


class Refused(Exception):
    """The one answer for every service token that cannot be used."""

    def __init__(self):
        super().__init__("This service token is not valid - it may have expired or been "
                         "revoked. An organisation administrator can make a new one.")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def looks_like(value) -> bool:
    """A service token by its prefix (well-formed or not)."""
    return isinstance(value, str) and value.startswith(PREFIX)


def issue(db: Session, tenant_id: str, name: str, scopes: list[str], *, created_by: str,
          days: int = DEFAULT_DAYS, now: datetime | None = None) -> tuple[str, m.ServiceToken]:
    """A new token; returns (raw token, row), flushed in the caller's
    transaction. The raw token goes to the admin once - never log or store it."""
    if not 1 <= days <= MAX_DAYS or not scopes or set(scopes) - set(SCOPES):
        raise ValueError("a service token needs known scopes and 1 to 365 days")
    now = now or _now()
    token = PREFIX + secrets.token_urlsafe(32)
    row = m.ServiceToken(id=str(uuid.uuid4()), tenant_id=tenant_id, name=name,
                         token_hash=hash_token(token), scopes=list(scopes),
                         created_by=created_by, created_at=now,
                         expires_at=now + timedelta(days=days))
    db.add(row)
    db.flush()
    return token, row


def find(db: Session, token, *, now: datetime | None = None) -> m.ServiceToken:
    """The usable token row; Refused otherwise."""
    if not isinstance(token, str) or not _TOKEN.fullmatch(token):
        raise Refused()
    row = db.execute(select(m.ServiceToken)
                     .where(m.ServiceToken.token_hash == hash_token(token))
                     .execution_options(populate_existing=True)).scalar_one_or_none()
    if row is None or status(row, now=now) != "active":
        raise Refused()
    return row


def status(row: m.ServiceToken, *, now: datetime | None = None) -> str:
    """The token's state: revoked, expired (AT its end) or active - the one
    rule for the door (find) and the list the console shows (review FX16)."""
    if row.revoked_at is not None:
        return "revoked"
    return "expired" if (now or _now()) >= as_utc(row.expires_at) else "active"


def touch(db: Session, row: m.ServiceToken, *, now: datetime | None = None) -> bool:
    """Note the token's use - at most once per TOUCH_EVERY - on the request's
    own connection, committed at once (base.side_write, review FX2). A busy
    or failing database is logged, never raised."""
    from app.db import base
    now = now or _now()
    if row.last_used_at is not None and now - as_utc(row.last_used_at) < TOUCH_EVERY:
        return False
    try:
        base.side_write(db, lambda conn: conn.execute(
            update(m.ServiceToken).where(m.ServiceToken.id == row.id).values(last_used_at=now)),
            TOUCH_WAIT_MS)
    except SQLAlchemyError as exc:
        log.warning("service token %s: its last use could not be written (%s: %s) - the "
                    "request goes on", row.id, type(exc).__name__, getattr(exc, "orig", exc))
        return False
    set_committed_value(row, "last_used_at", now)
    return True


def listing(db: Session, tenant_id: str) -> list[m.ServiceToken]:
    return list(db.execute(select(m.ServiceToken).where(m.ServiceToken.tenant_id == tenant_id)
                           .order_by(m.ServiceToken.created_at.desc())).scalars())


def revoke(db: Session, tenant_id: str, token_id: str, *,
           now: datetime | None = None) -> tuple[m.ServiceToken | None, bool]:
    """(the organisation's token, whether this call revoked it) - (None,
    False) when it has no such token. In the caller's transaction."""
    row = db.execute(select(m.ServiceToken).where(m.ServiceToken.id == token_id,
                                                  m.ServiceToken.tenant_id == tenant_id)
                     ).scalar_one_or_none()
    if row is None:
        return None, False
    # one UPDATE that only an unrevoked token matches: of two revokes at once,
    # exactly one counts (and is audited) - a read-then-write let both (FX17)
    now = now or _now()
    done = db.execute(update(m.ServiceToken)
                      .where(m.ServiceToken.id == row.id,          # the organisation's (read above)
                             m.ServiceToken.revoked_at.is_(None))
                      .values(revoked_at=now)
                      .execution_options(synchronize_session=False)).rowcount == 1
    if done:
        set_committed_value(row, "revoked_at", now)
    return row, done
