"""Single-use, expiring account links: setup, invite and password reset.

* The raw token (256 random bits) exists only in the emailed link; the
  database keeps its SHA-256, so a copy of the database opens no account.
* Links point at the console (settings.CONSOLE_URL) with the token in the
  URL FRAGMENT (#link=...), which a browser never sends to a server or in a
  Referer header; the console reads it and removes it from the address bar.
* Issuing a link revokes the user's earlier unused links of that purpose.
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

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import settings
from app.db import models as m

TTL_HOURS = {                        # decision C
    m.LinkPurpose.setup: 24,
    m.LinkPurpose.invite: 72,
    m.LinkPurpose.reset: 1,
}
ALL_PURPOSES = tuple(m.LinkPurpose)
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")      # secrets.token_urlsafe(32)


class LinkInvalid(Exception):
    """The one answer for every link that cannot be used."""

    def __init__(self):
        super().__init__("This link is not valid any more - it may have expired or "
                         "already been used. Ask for a new one.")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def _checked_hash(token) -> str:
    # before any database work: a malformed token is refused as it is
    if not isinstance(token, str) or not _TOKEN.fullmatch(token):
        raise LinkInvalid()
    return hash_token(token)


def _usable(h: str, purposes: Iterable, now: datetime):
    link = m.AccountLink
    return (link.token_hash == h,
            link.purpose.in_([m.LinkPurpose(p) for p in purposes]),
            link.used_at.is_(None), link.revoked_at.is_(None), link.expires_at > now)


def url(token: str) -> str:
    """The console address that opens this link."""
    return f"{settings.CONSOLE_URL.rstrip('/')}/#link={token}"


def revoke(db: Session, user_id: str, purpose: m.LinkPurpose | None = None, *,
           now: datetime | None = None, older_than: datetime | None = None) -> int:
    """End the user's unused links (of one purpose, or all; with `older_than`
    only those made strictly before it - a link just sent ends the earlier
    ones, never a newer one another request sent meanwhile); returns how many."""
    now = now or _now()
    stmt = (update(m.AccountLink)
            .where(m.AccountLink.user_id == user_id, m.AccountLink.used_at.is_(None),
                   m.AccountLink.revoked_at.is_(None)))
    if purpose is not None:
        stmt = stmt.where(m.AccountLink.purpose == m.LinkPurpose(purpose))
    if older_than is not None:
        stmt = stmt.where(m.AccountLink.created_at < older_than)
    result = db.execute(stmt.values(revoked_at=now).execution_options(synchronize_session=False))
    return result.rowcount


def issue(db: Session, user: m.User, purpose: m.LinkPurpose, *, created_by: str,
          now: datetime | None = None, revoke_earlier: bool = True,
          not_after: datetime | None = None) -> tuple[str, m.AccountLink]:
    """A new link for `user`; returns (raw token, row). The raw token goes into
    the email and nowhere else - never log it or return it in a response.
    revoke_earlier=False keeps the earlier links working until the caller has
    sent the new one (then revoke(..., older_than=row.created_at)) - so a failed resend
    leaves the invitation already in the person's mailbox usable.
    not_after caps the expiry (a recovery's setup link ends with its code)."""
    purpose = m.LinkPurpose(purpose)
    now = now or _now()
    if revoke_earlier:
        revoke(db, user.id, purpose, now=now)
    token = secrets.token_urlsafe(32)
    expires = now + timedelta(hours=TTL_HOURS[purpose])
    if not_after is not None:
        expires = min(expires, not_after)
    link = m.AccountLink(user_id=user.id, purpose=purpose, token_hash=hash_token(token),
                         created_by=created_by, created_at=now, expires_at=expires)
    db.add(link)
    db.flush()
    return token, link


def find(db: Session, token, purposes: Iterable = ALL_PURPOSES, *,
         now: datetime | None = None) -> m.AccountLink:
    """The usable link for `token`, without using it (the link page shows
    whose link it is before a password is chosen)."""
    h = _checked_hash(token)
    link = db.execute(select(m.AccountLink).where(*_usable(h, purposes, now or _now()))
                      ).scalar_one_or_none()
    if link is None:
        raise LinkInvalid()
    return link


def consume(db: Session, token, purposes: Iterable = ALL_PURPOSES, *,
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
