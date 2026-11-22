"""What app/countries takes from this app: its settings, its log and - for
lookup.py - its two tables and a database session (the one file of the
package that differs from the other app's)."""
from app.config import settings
from app.logging_config import get_logger

log = get_logger("app.countries")


def tables():
    """(the remembered answers, the days' counts) - this app's models."""
    from app.db import models as m
    return m.NetworkCountry, m.CountryLookupDay


def session():
    """A new database session of this app (short, the caller closes it)."""
    from app.db import base
    return base.SessionLocal()


__all__ = ["log", "session", "settings", "tables"]
