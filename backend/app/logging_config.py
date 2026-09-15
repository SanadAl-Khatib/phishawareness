"""Application logging.

Until now the platform's entire observable surface was the `AuditLog` table
and the HTTP response body - there was no `logging` call anywhere in `app/`.
That is adequate for anything an operator should see in the console, but it
leaves no trace of the things an operator needs when a campaign is *mis*
configured. The clearest case is an `unmapped` ingestion result: the public
response deliberately withholds the campaign ref and email that failed to
resolve (they would make the endpoint a roster-enumeration oracle), so
without a log those identifiers previously went nowhere at all and the
operator had no way to find out which recipient was missing.

Uvicorn owns the root logger for its own access/error output, so this
attaches a handler to the application's own namespace instead and disables
propagation - otherwise every record would be printed twice.
"""

from __future__ import annotations

import logging
import os
import sys

LOGGER_NAME = "phishawareness"
_FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"


def configure_logging() -> logging.Logger:
    """Install the app's log handler. Idempotent - the test suite imports the
    application repeatedly in one process, and a second handler would double
    every line."""
    logger = logging.getLogger(LOGGER_NAME)
    if logger.handlers:
        return logger

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(_FORMAT))
    logger.addHandler(handler)
    logger.setLevel(
        getattr(logging, os.getenv("LOG_LEVEL", "INFO").upper(), logging.INFO))
    logger.propagate = False
    return logger


def get_logger(name: str) -> logging.Logger:
    """Child logger under the app namespace. Call as `get_logger(__name__)`."""
    return logging.getLogger(LOGGER_NAME).getChild(name.rsplit(".", 1)[-1])
