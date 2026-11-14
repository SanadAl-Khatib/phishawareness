"""What app/countries takes from this app: its settings and its log (the one
file of the package that differs from the other app's)."""
import logging

from app.config import settings

log = logging.getLogger("app.countries")

__all__ = ["log", "settings"]
