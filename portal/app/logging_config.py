"""Portal logging (audit H12).

The portal's modules log under the "app" package namespace. Uvicorn owns the
root logger for its own access/error output, so the handler goes on "app"
with propagation off - otherwise every record would be printed twice.
"""
from __future__ import annotations

import logging
import os
import sys

LOGGER_NAME = "app"
_FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"


def one_line(text, limit: int = 200) -> str:
    """Text from outside (a server's answer, a webhook's body) made safe for a
    log line: printable characters only - a line break cannot forge the next
    line - and at most `limit` of them (re-review RR3)."""
    return "".join(c if c.isprintable() else "?" for c in str(text))[:limit]


def configure_logging() -> logging.Logger:
    """Install the portal's log handler. Idempotent: the test suite imports
    the app repeatedly in one process."""
    logger = logging.getLogger(LOGGER_NAME)
    if logger.handlers:
        return logger
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(_FORMAT))
    logger.addHandler(handler)
    logger.setLevel(getattr(logging, os.getenv("PORTAL_LOG_LEVEL", "INFO").upper(),
                            logging.INFO))
    logger.propagate = False
    return logger
