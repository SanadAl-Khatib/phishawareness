"""Single-use, expiring account links for the portal (Phase 5c): activation
(roster-only sign-up, audit H3), address confirmation (accounts made before
5c, Gate 1 Q1) and password reset. The portal's own copy of the backend's
design (backend app/accounts/links.py), with the lessons of its reviews:

* The raw token (256 random bits) exists only in the emailed link; the
  database keeps its SHA-256, so a copy of the database opens no account.
* Links point at the portal (settings.PORTAL_URL) with the token in the URL
  FRAGMENT (#link=...), which a browser never sends to a server or in a
  Referer header; the portal page reads it and removes it from the address
  bar at once.
* A link belongs to the ADDRESS it was sent to: an activation link exists
  before its account does (the account is made when the link is used).
* Issuing a link ends no other link - anyone may ask for a sign-up or reset
  link, so asking must never cancel one already in the person's mailbox.
  Using a link is what ends the address's other unused links (the routes
  call revoke() after a successful use).
* Using one is a single UPDATE guarded by "unused, not revoked, not
  expired": when two requests race for the same link exactly one wins.
* Every way a link can be unusable - malformed, unknown, another purpose,
  expired, used, revoked - is the same LinkInvalid, so an answer never says
  which (or whether the link ever existed).
"""
from __future__ import annotations

import hashlib
import re
import secrets
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app import models as m
from app.config import settings
from app.timeutil import AHEAD

TTL_HOURS = {                        # decision C (activation = the invitation's 72 h)
    m.LINK_ACTIVATION: 72,
    m.LINK_CONFIRM: 24,
    m.LINK_RESET: 1,
}
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")      # secrets.token_urlsafe(32)


class LinkInvalid(Exception):
    """The one answer for every link that cannot be used."""

    def __init__(self):
        super().__init__("This link is not valid any more - it may have expired or "
                         "already been used. Ask for a new one.")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _address(email: str) -> str:
    return email.strip().lower()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def _checked_hash(token) -> str:
    # before any database work: a malformed token is refused as it is
    if not isinstance(token, str) or not _TOKEN.fullmatch(token):
        raise LinkInvalid()
    return hash_token(token)


def _usable(h: str, purposes: Iterable[str], now: datetime):
    link = m.AccountLink
    return (link.token_hash == h, link.purpose.in_(list(purposes)),
            link.used_at.is_(None), link.revoked_at.is_(None), link.expires_at > now)


def url(token: str) -> str:
    """The portal address that opens this link."""
    return f"{settings.PORTAL_URL.rstrip('/')}/#link={token}"


def issue(db: Session, email: str, purpose: str, *, user_id: str | None = None,
          now: datetime | None = None) -> tuple[str, m.AccountLink]:
    """A new link for `email` (and, for confirm/reset, its account); returns
    (raw token, row). The raw token goes into the email and nowhere else -
    never log it or return it in a response."""
    if purpose not in TTL_HOURS:
        raise ValueError(f"unknown link purpose {purpose!r}")
    now = now or _now()
    token = secrets.token_urlsafe(32)
    link = m.AccountLink(email=_address(email), purpose=purpose, user_id=user_id,
                         token_hash=hash_token(token), created_at=now,
                         expires_at=now + timedelta(hours=TTL_HOURS[purpose]))
    db.add(link)
    db.flush()
    return token, link


def revoke(db: Session, email: str, purpose: str | None = None, *,
           now: datetime | None = None, older_than: datetime | None = None) -> int:
    """End the address's unused links (of one purpose, or all; with
    `older_than` only those made strictly before it); returns how many."""
    now = now or _now()
    stmt = (update(m.AccountLink)
            .where(m.AccountLink.email == _address(email), m.AccountLink.used_at.is_(None),
                   m.AccountLink.revoked_at.is_(None)))
    if purpose is not None:
        stmt = stmt.where(m.AccountLink.purpose == purpose)
    if older_than is not None:
        stmt = stmt.where(m.AccountLink.created_at < older_than)
    result = db.execute(stmt.values(revoked_at=now).execution_options(synchronize_session=False))
    return result.rowcount


def recent(db: Session, email: str, *, since: datetime) -> int:
    """How many links (any purpose) the address was sent since `since` - the
    per-address limit on self-service requests."""
    return db.execute(select(func.count()).select_from(m.AccountLink).where(
        m.AccountLink.email == _address(email),
        m.AccountLink.created_at >= since,
        m.AccountLink.created_at <= _now() + AHEAD)).scalar_one()  # not of a clock that was ahead (N3784)


def find(db: Session, token, purposes: Iterable[str] = m.LINK_PURPOSES, *,
         now: datetime | None = None) -> m.AccountLink:
    """The usable link for `token`, without using it (the link page shows
    whose link it is before a password is chosen)."""
    h = _checked_hash(token)
    link = db.execute(select(m.AccountLink).where(*_usable(h, purposes, now or _now()))
                      ).scalar_one_or_none()
    if link is None:
        raise LinkInvalid()
    return link


def consume(db: Session, token, purposes: Iterable[str] = m.LINK_PURPOSES, *,
            now: datetime | None = None) -> m.AccountLink:
    """Use the link: marks it used in the caller's transaction (a rollback
    makes it usable again) and returns it."""
    h = _checked_hash(token)
    now = now or _now()
    result = db.execute(update(m.AccountLink).where(*_usable(h, purposes, now))
                        .values(used_at=now).execution_options(synchronize_session=False))
    if result.rowcount != 1:
        raise LinkInvalid()
    return db.execute(select(m.AccountLink).where(m.AccountLink.token_hash == h)
                      .execution_options(populate_existing=True)).scalar_one()
