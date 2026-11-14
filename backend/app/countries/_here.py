"""What app/countries takes from this app: its settings and its log (the one
file of the package that differs from the other app's)."""
from app.config import settings
from app.logging_config import get_logger

log = get_logger("app.countries")

__all__ = ["log", "settings"]
