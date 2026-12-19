"""Anthropic's SDK for app/ai, imported in this one place (Phase 9c, K5 - PLAN_PHASE9C_BUILD.md 5.4; SR-09).

`import anthropic` runs the SDK's logging set-up, which reads ANTHROPIC_LOG: `debug` (or `info`) turns the
`anthropic` and `httpx2` loggers on, and the SDK then logs each request it sends. So right after the import,
the three loggers the SDK's traffic is told on - `anthropic`, `httpx2` and its transport's `httpcore2` (the
`httpcore2.*` loggers inherit from it) - are held at WARNING, whatever the environment says. Every module of
app/ai takes the SDK and httpx2 from here (N3302), so none can import it before this has run.
"""
from __future__ import annotations

import logging

import anthropic
import httpx2

QUIET = ("anthropic", "httpx2", "httpcore2")


def quiet_loggers() -> None:
    """The SDK's three loggers held at WARNING (what ANTHROPIC_LOG turned on, off again)."""
    for name in QUIET:
        logging.getLogger(name).setLevel(logging.WARNING)


quiet_loggers()

__all__ = ["anthropic", "httpx2", "quiet_loggers", "QUIET"]
