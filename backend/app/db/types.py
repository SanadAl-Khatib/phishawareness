"""Column types shared by the models."""

from __future__ import annotations

from sqlalchemy import DateTime
from sqlalchemy.types import TypeDecorator

from app.timeutil import as_utc


class TZDateTime(TypeDecorator):
    """A timestamp that is written as UTC and always read back aware UTC,
    on every database (audit M8).

    Postgres stores `timestamptz` and returns aware values, but SQLite has
    no time-zone type: it returned naive values, and it stored an aware one
    by dropping its offset - so 11:30+02:00 was kept as 11:30 instead of
    09:30 UTC. The column is still DateTime(timezone=True), so the schema
    and the migrations are unchanged."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return as_utc(value)

    def process_result_value(self, value, dialect):
        return as_utc(value)
