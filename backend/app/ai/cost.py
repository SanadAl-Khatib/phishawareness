"""A call's estimated cost, in millionths of a US dollar (Phase 9c, K5 - PLAN_PHASE9C_BUILD.md 5.4's cost).

`PRICES`: the price table, in code - US dollars per million tokens, input and output: the models offered
(Claude Opus 5.5 and 5.6 $4 / $20, Claude Sonnet 5.5 and 5.6 $2 / $10) and the other models a "default"
fallback may serve (Claude Opus 4.8 and Claude Opus 5 $5 / $25, Claude Sonnet 5 $2 / $10; a 5.6 model's may
serve its 5.5 too - N3541). $X per million tokens is X millionths of a
dollar a token, so every cost is a whole number. Thinking is billed as output: it is in `output_tokens`.

`price(model)`: a model's rates; a model not in the table at the table's HIGHEST rates (the dearest input and
the dearest output) - said once a UTC day for each such model, as the errors are (N3305).

`attempts(usage, model_asked=, model_served=)`: a call's attempts from its `usage.iterations` - each at its
own model: a `message` entry at the model it names, else the model asked; a `fallback_message` entry at the
model that served it; any other entry (a compaction, ...) the same way. The top-level `usage` covers only
the attempt that served, so it is used only when the answer has no iterations - at the model that served.
`attempt_cost(attempt)`, `total(attempts)`: input and cache reads at the input rate, cache writes at twice it
(the dearer of the two write rates - never under the bill), output at the output rate (N3306).

`countable(usage)`: whether an answer's tokens can be counted at all - asked by claude.py before the answer
is taken for one (N3687, H-a - the final review's AI-2): the SDK builds its objects unchecked, and `attempts`
would count a missing number, or one that is no number, as nought. The input and output tokens of the usage
and of each of its iterations are whole numbers, nought or more; the cache's too, or null where there are
none.

`worst_case(size, max_tokens=, attempts=, fallback=)`: K6's worst case of a call, reserved before it is sent
(PLAN_PHASE9C_BUILD.md 5.5; SR-03, N3107). The prompt's tokens are bounded by `size`, its UTF-8 bytes (a token
covers at least one byte), plus FRAMING_TOKENS for the API's own framing of the request (the schema's grammar,
the turns' markers); every run of a model on the request at the table's HIGHEST rates - `max_tokens` at the
dearest output price (thinking is output too), the prompt at the dearest input price. One attempt (the request
sent once) is the first model's run, plus - when a fallback may run - the fallback model's run on the same
request, whose input holds the declined partial too (at most `max_tokens` - the skill's "the partial's text
blocks are passed to the fallback model as continuation context"; N3341); the call is every attempt (the
first and the SDK's one retry).
"""
from __future__ import annotations

import re
import threading
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone

from app.logging_config import get_logger

log = get_logger(__name__)


@dataclass(frozen=True)
class Price:
    input: int               # US dollars per million input tokens = millionths of a dollar per token
    output: int              # ... per output token


PRICES: dict[str, Price] = {
    "claude-opus-5-5": Price(4, 20),
    "claude-sonnet-5-5": Price(2, 10),
    "claude-opus-5-6": Price(4, 20),
    "claude-sonnet-5-6": Price(2, 10),
    "claude-opus-4-8": Price(5, 25),          # the other models a "default" fallback may serve
    "claude-opus-5": Price(5, 25),
    "claude-sonnet-5": Price(2, 10),
}
HIGHEST = Price(max(p.input for p in PRICES.values()), max(p.output for p in PRICES.values()))
CACHE_WRITE_TIMES = 2                       # a cache write at twice the input rate (the 1-hour write's)
FRAMING_TOKENS = 2_000                      # the API's own framing of a request, beyond the prompt's bytes


@dataclass(frozen=True)
class Worst:
    """A call's worst case, in millionths of a US dollar: the first model's run on the request (`first`),
    the fallback's run on it (`rescue`; 0 when no fallback may run), one attempt (`attempt` - both) and the
    whole call (`call` - every attempt)."""
    first: int
    rescue: int
    attempt: int
    call: int


def worst_case(size: int, *, max_tokens: int, attempts: int, fallback: bool) -> Worst:
    """The worst case of a call whose prompt is `size` UTF-8 bytes (module docstring)."""
    prompt_tokens = size + FRAMING_TOKENS
    first = max_tokens * HIGHEST.output + prompt_tokens * HIGHEST.input
    rescue = max_tokens * HIGHEST.output + (prompt_tokens + max_tokens) * HIGHEST.input if fallback else 0
    attempt = first + rescue
    return Worst(first, rescue, attempt, attempt * attempts)


@dataclass(frozen=True)
class Attempt:
    """One attempt of a call, as `usage.iterations` reports it (what ai_drafts.usage stores)."""
    type: str
    model: str
    input_tokens: int
    output_tokens: int
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0

    def as_dict(self) -> dict:
        return asdict(self)


_SAFE = re.compile(r"[^A-Za-z0-9._:@/-]")
NAME_MAX = 64                               # a model's name in a line, at most
_unknown_lock = threading.Lock()
_unknown_said: dict[str, date] = {}         # a model not in the table -> the UTC day it was last said


def price(model: str, now: datetime | None = None) -> Price:
    """`model`'s rates - the table's HIGHEST for a model not in it (said once a UTC day)."""
    known = PRICES.get(model)
    if known is not None:
        return known
    today = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).date()
    with _unknown_lock:
        if _unknown_said.get(model) == today:
            return HIGHEST
        if len(_unknown_said) > 100:            # names of other days, forgotten
            _unknown_said.clear()
        _unknown_said[model] = today
    log.warning("Claude: the model %r is not in the price table - its cost is estimated at the table's "
                "highest rates ($%d / $%d per million tokens)",
                _SAFE.sub("?", str(model))[:NAME_MAX], HIGHEST.input, HIGHEST.output)
    return HIGHEST


def attempt_cost(attempt: Attempt, now: datetime | None = None) -> int:
    rates = price(attempt.model, now)
    return (attempt.input_tokens * rates.input + attempt.cache_read_input_tokens * rates.input
            + attempt.cache_creation_input_tokens * rates.input * CACHE_WRITE_TIMES
            + attempt.output_tokens * rates.output)


def total(attempts, now: datetime | None = None) -> int:
    return sum(attempt_cost(attempt, now) for attempt in attempts)


def _count(source, name: str) -> int:
    value = getattr(source, name, None)
    return value if isinstance(value, int) else 0


def _attempt(source, type_: str, model: str) -> Attempt:
    return Attempt(type_, model, _count(source, "input_tokens"), _count(source, "output_tokens"),
                   _count(source, "cache_creation_input_tokens"), _count(source, "cache_read_input_tokens"))


def _whole(source, name: str, *, none_is_nought: bool = False) -> bool:
    value = getattr(source, name, None)
    if value is None:
        return none_is_nought
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def countable(usage) -> bool:
    """Whether the tokens of an answer whose usage is `usage` can be counted (module docstring)."""
    iterations = getattr(usage, "iterations", None) or []
    return isinstance(iterations, list) and all(
        _whole(source, "input_tokens") and _whole(source, "output_tokens")
        and _whole(source, "cache_creation_input_tokens", none_is_nought=True)
        and _whole(source, "cache_read_input_tokens", none_is_nought=True)
        for source in (usage, *iterations))


def attempts(usage, *, model_asked: str, model_served: str | None) -> tuple[Attempt, ...]:
    """The attempts of a call whose answer's usage is `usage` (the SDK's BetaUsage)."""
    iterations = getattr(usage, "iterations", None) or []
    if not iterations:
        return (_attempt(usage, "message", model_served or model_asked),)
    found = []
    for item in iterations:
        type_ = str(getattr(item, "type", None) or "message")
        named = getattr(item, "model", None)
        if not named:
            named = model_served if type_ == "fallback_message" and model_served else model_asked
        found.append(_attempt(item, type_, str(named)))
    return tuple(found)
