"""What app/countries takes from this app: its settings, its log and - for
lookup.py - its two tables and a database session (the one file of the
package that differs from the other app's)."""
import logging

from app.config import settings

log = logging.getLogger("app.countries")


def tables():
    """(the remembered answers, the days' counts) - this app's models."""
    from app import models as m
    return m.PortalNetworkCountry, m.PortalCountryLookupDay


def session():
    """A new database session of this app (short, the caller closes it)."""
    from app import db
    return db.SessionLocal()


__all__ = ["log", "session", "settings", "tables"]
