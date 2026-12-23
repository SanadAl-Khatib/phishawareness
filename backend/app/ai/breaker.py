"""The breaker of Claude's calls (Phase 9c, K6 - PLAN_PHASE9C_BUILD.md 5.5; TR-13): three failures in a row
stop the calls for five minutes, as the country lookup's breaker does (countries/lookup.py `_broke`, `_held`,
`_refusal`) - kept in this process, as the lookup's.

- `failed(now)`: a call failed in a way the breaker counts (errors.AIError.counts_in_breaker - every kind that
  was sent); the AFTER-th in a row opens it for FOR. Past its five minutes the next call is tried: a failure
  opens it again at once (the count is still past AFTER), an answer closes it.
- FOR is told by the process's own stopwatch (time.monotonic), never by the PC's clock (N3688, H-a - the
  final review's SEC-2): opened while the clock was ahead, it stayed open for as long as the clock had been
  ahead once that was put right. `now`, the clock's, only dates the log line.
- `worked()`: a call answered - a draft, a refusal, a stop, an answer the output gate refused: the API
  worked. The count goes back to nought and the breaker closes.
- A kind that never left this PC (no key, a key that cannot be read, the environment, every worker busy) is
  neither: the caller tells the breaker nothing of it (caps.guarded).
- `is_open()`: the one question asked of it - by the AI provider's status (K3: `breaker_open`, "the screen
  says so"); the calls' entry point asks `seconds_left()`, the refusal's Retry-After (caps.guarded: an open
  breaker refuses the call before anything is reserved or sent).
- Its opening is said in the log once a UTC day at most, as each kind of failure is (errors.note, N3305).
"""
from __future__ import annotations

import math
import threading
import time
from datetime import date, datetime, timedelta, timezone

from app.logging_config import get_logger

log = get_logger(__name__)

AFTER = 3                              # failures in a row ...
FOR = timedelta(minutes=5)             # ... and no call is made for this long

_lock = threading.Lock()
_in_row = 0
_open_until: float | None = None        # by _monotonic
_said_on: date | None = None           # the UTC day its opening was last said
_monotonic = time.monotonic            # its stopwatch (the tests' own stands in for it)


def failed(now: datetime) -> None:
    """A call failed at `now` in a way the breaker counts."""
    global _in_row, _open_until, _said_on
    with _lock:
        _in_row += 1
        opened = _in_row >= AFTER
        if opened:
            _open_until = _monotonic() + FOR.total_seconds()
        today = now.astimezone(timezone.utc).date()
        say = opened and _said_on != today
        if say:
            _said_on = today
    if say:
        log.warning("Claude: three calls in a row failed - no call is made for five minutes (the breaker); "
                    "the simulated draft is offered meanwhile")


def worked() -> None:
    """A call answered: the count back to nought, the breaker closed."""
    global _in_row, _open_until
    with _lock:
        _in_row, _open_until = 0, None


def is_open() -> bool:
    """Whether the breaker stops Claude's calls now."""
    return seconds_left() > 0


def seconds_left() -> int:
    """The whole seconds, rounded up, until the breaker lets a call be tried - at least 1 while it is open
    (a part of a second rounds up), 0 when it is closed."""
    with _lock:
        until = _open_until
    # to the microsecond: a sum of two floats may be a hair over the whole second it stands for
    return 0 if until is None else max(math.ceil(round(until - _monotonic(), 6)), 0)


def reset() -> None:
    """Closed, the count and the day said forgotten: a new key saved (routes_ai_provider - K-f-4, N3372: the
    old key's failures are not the new key's), and the tests (the breaker is the process's)."""
    global _in_row, _open_until, _said_on
    with _lock:
        _in_row, _open_until, _said_on = 0, None, None
