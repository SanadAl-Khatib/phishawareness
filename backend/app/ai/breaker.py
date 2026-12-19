"""The breaker of Claude's calls (Phase 9c, K6 - PLAN_PHASE9C_BUILD.md 5.5): three failures in a row stop the
calls for five minutes, as the country lookup's breaker does (countries/lookup.py `_broke`, `_held`,
`_refusal`). The AI provider's status says whether it is open (K3: `breaker_open`) through `is_open` alone.

Until K6 builds it (batch K-f), nothing opens it: `is_open` answers False. K6 fills this module in - the
failures counted, the time it opens until - and keeps `is_open(now)` as the one question asked of it.
"""
from __future__ import annotations

from datetime import datetime


def is_open(now: datetime | None = None) -> bool:
    """Whether the breaker stops Claude's calls at `now` (the present when None). Never, until K6."""
    return False
