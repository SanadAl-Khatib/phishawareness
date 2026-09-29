"""The one "make it UTC" rule (audit M8, as in PhishAwareness).

A naive datetime means UTC - that is how the portal writes them - and an
aware one is converted to UTC. Database timestamps already arrive this way
(app.db.TZDateTime).
"""

from __future__ import annotations

from datetime import datetime, timezone


def as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)
