"""The one "make it UTC" rule (audit M8).

A naive datetime means UTC - that is how this application writes them -
and an aware one is converted to UTC. Database timestamps already arrive
this way (app.db.types.TZDateTime); this is for everything else: times
parsed from GoPhish, request bodies, the synthetic generator.
"""

from __future__ import annotations

from datetime import datetime, timezone


def as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)
