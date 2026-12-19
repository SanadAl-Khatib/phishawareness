"""The install's AI provider as the code knows it, with no call to it (Phase 9c, K3-K4 -
PLAN_PHASE9C_BUILD.md 5.3 and 5.5).

`MODELS`: the models the super administrator may choose (decision 6, the user's "Opus 5.5 + Sonnet 5.5"),
the first the default - the one a new row starts with (models.AI_DEFAULT_MODEL). `DEFAULTS`: the form as it
stands before any save - read from the model's own column defaults, so the two never differ.

`utc_day(now)`: the day the day counts (`ai_days`) are kept by - the UTC day, as the country lookup's (N3108).

`drafts_on()`: the switch AI_DRAFTS (config.py; N3127) - on only when unset or an on word, any other value
off. A value that is neither an on nor an off word is said once, the first time the process reads the
switch (N3167): the AI provider's status reads it, and so does every call (K6).
"""
from __future__ import annotations

import threading
from datetime import date, datetime, timezone

from app.config import settings
from app.db import models as m
from app.logging_config import get_logger

log = get_logger(__name__)

MODELS = (("claude-opus-5-5", "Claude Opus 5.5"),          # the default (decision 13)
          ("claude-sonnet-5-5", "Claude Sonnet 5.5"))
CAPS = ("per_run_cap", "daily_draft_cap", "daily_cost_cap_cents")


def _column_default(name: str):
    return m.AIProvider.__table__.c[name].default.arg


DEFAULTS = {"model": _column_default("model"), **{name: _column_default(name) for name in CAPS}}


def utc_day(now: datetime) -> date:
    """The day `now` counts on: its UTC day (N3108)."""
    return now.astimezone(timezone.utc).date()

_switch_lock = threading.Lock()
_switch_said = False          # whether a value not known has been said in this process


def drafts_on() -> bool:
    """Whether calls to Claude may be made at all (AI_DRAFTS). A value that is neither an on nor an off word
    is off - and said once, as a WARNING, the first time it is read."""
    global _switch_said
    if settings.AI_DRAFTS_NOT_KNOWN is not None and not _switch_said:
        with _switch_lock:
            if not _switch_said:
                _switch_said = True
                log.warning("AI_DRAFTS=%r is neither an on nor an off word - Claude's drafts, its Test call "
                            "and its sample drafts are off (unset, 1, true, yes or on turns them on; 0, "
                            "false, no or off turns them off)", settings.AI_DRAFTS_NOT_KNOWN)
    return settings.AI_DRAFTS
