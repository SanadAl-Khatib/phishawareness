"""One call to Claude, and its bound (Phase 9c, K5 - PLAN_PHASE9C_BUILD.md 5.4's call; SR-03, SR-09, N3128).

`draft(key, model=, system=, user=, schema=)`: one draft - the request `draft_request` builds, exactly the
plan's:

    client.beta.messages.with_raw_response.create(model=<chosen>, max_tokens=8000, system=<the fixed
        prompt>, messages=[<one user message: the data block>],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": <the answer's schema>}},
        betas=["server-side-fallback-2026-07-01"], fallbacks="default")

- no `thinking` (Claude Opus 5.5 and both 5.6 models always think; `disabled` is a 400), no sampling
  parameter (a 400 on API version 2026-10-21, which 2.x sends), no prefill (one user message, by
  construction), no tool choice;
- the raw answer's `retries_taken` - whether the SDK's one retry ran - goes to K6's settle (SR-03);
- the stop reason is read BEFORE the text (`read`): `refusal` - refused, `stop_details.category` kept (a
  short word, else "other") and logged; `max_tokens` - failed; `end_turn` - the last text block parsed as
  JSON (N3542: on the 5.6 models an earlier one may hold unfinished JSON) and returned as it is: the output
  gate is K-e's, nothing is gated here; any other stop - the 5.6 models' `schema_enforcement_failed`, an
  answer that never matched the schema, among them -, an answer with no text, a text that is not JSON -
  failed (N3308). A body that is no message at all is the kind `answer`, its reservation kept - also a JSON
  object that is none (`{}`, an error object), of which the SDK builds a message unchecked, and a message
  whose tokens cannot be counted (cost.countable): never a draft, nor a Test's "ok", that cost nothing
  (N3687);
- `response.model` is the model that served; a `fallback_message` entry in `usage.iterations` marks a rescued
  draft (unless the whole chain refused); the cost is cost.py's sum over the iterations.

`call(key, request)`: the same call for any request (K7's Test call: a few max_tokens, no beta) - the answer
as the SDK parsed it, with its retries and its time.

THE PERMIT (N3436, K-h1 - the fifth adversarial check's caps-4): a call is sent only as the caps' reservation
covers it. caps.guarded - the one entry point - runs its work inside `permitted(max_tokens=, fallback=,
size=)`, what it reserved for; `call` refuses before anything is sent (Unreserved - a fault of the code, never
an answer: nothing is noted and the breaker is told nothing) a request made outside a permit, a second send
under one (the SDK's own retry is the same send), a send after it (a sender kept and called after the work
returned: the permit is the work's alone - a context variable, set for it and reset after; a thread started
inside the work has none), and a request that asks for more than was reserved: more max_tokens, a fallback
(`fallbacks`) when none was reserved, texts and numbers (`request_bytes`) past the prompt's bytes reserved and
REQUEST_OVERHEAD (the request's own words - its keys, the model's name, the beta's), or an SDK option that
could send more (`extra_body`, `extra_query`, `extra_headers`). And (N3483, K-h2 - the seventh adversarial
check's caps-1) a client is built only for the send `call` claimed: the claim keeps its request, `_send` sends
only that one, and client.built builds one client for it (`one_client`) - `_send` or client.built called on
their own (in a work, say: their sends would pass no claim), a send of another request than the one claimed, a
second client under one claim are refused the same way, nothing built. The claimed permit goes to the pool's
worker with its send (`_send`'s `permit`): the worker has no context of its own.

THE BOUND (SR-09, N3128): the whole call - the client's build, both attempts and the name lookup, which has
no timeout of its own (accounts/breach.py) - runs in a worker of this module's own pool (WORKERS, twice the
calls K6 lets run at once) under one overall deadline, DEADLINE_S (two attempts of 60 s, their connects and
a margin), as breach.py's pwned_count does. Past it the caller gets the kind `timeout` (its reservation
kept) while the worker is left to end; `on_end` - K6's in-flight slot - runs when the worker ends, whatever
the outcome, never before. Nothing more is sent for it by then (N3685, H-a - the final review's AI-1): the
permit carries until when the caller waits (`until`) and that it has gone (`over` - set as `call` ends,
however it ends), and client.built holds every attempt to it - no retry whose wait and whole attempt do not
fit in what is left (the caller is told what Anthropic answered instead), no attempt once the caller is
gone. So a late worker only waits for the attempt it had sent. A call still waiting for a worker at its
deadline is cancelled, never sent: the kind `busy` (N3307). Every failure is an AIError of its kind
(errors.py), noted once a day with the key scrubbed; the SDK's own exception never leaves this module.

No database session is used here: K6 reads the key (client.key_for_call) and reserves, and gives its
connection back before calling (K-e's no-transaction rule).
"""
from __future__ import annotations

import contextvars
import json
import math
import re
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial
from typing import Any, TypeVar

from app.ai import client, cost, errors
from app.ai.sdk import anthropic, httpx2
from app.db import models as m
from app.logging_config import get_logger

log = get_logger(__name__)

DRAFT_MAX_TOKENS = 8000
EFFORT = "low"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
FALLBACKS = "default"
DEADLINE_S = 150.0             # the whole call: two attempts of 60 s, their connects and a margin
WORKERS = 4                    # twice the calls K6 lets run at once
_POOL = ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="claude")

READY, REFUSED, FAILED = m.DraftStatus.ready.value, m.DraftStatus.refused.value, m.DraftStatus.failed.value
MAX_TOKENS, OTHER_STOP, NO_TEXT, NOT_JSON = "max_tokens", "stop_reason", "no_text", "not_json"   # why failed
_CATEGORY = re.compile(r"[a-z][a-z0-9_]{0,39}")
_SAFE = re.compile(r"[^A-Za-z0-9._:@/-]")
REQUEST_OVERHEAD = 512         # a request's own words past its prompt's bytes (N3436)
_MORE = ("extra_body", "extra_query", "extra_headers")      # SDK options that could send more than reserved

T = TypeVar("T")


def draft_request(*, model: str, system: str, user: str, schema: dict) -> dict:
    """The draft's request, as `create` takes it."""
    return {"model": model, "max_tokens": DRAFT_MAX_TOKENS, "system": system,
            "messages": [{"role": "user", "content": user}],
            "output_config": {"effort": EFFORT, "format": {"type": "json_schema", "schema": schema}},
            "betas": [FALLBACK_BETA], "fallbacks": FALLBACKS}


@dataclass(frozen=True)
class Called:
    """A call's answer: the message as the SDK parsed it, the retries the SDK ran, the time it took."""
    message: Any
    retries_taken: int
    elapsed_ms: int


@dataclass(frozen=True)
class Drafted:
    """A draft as Claude's answer gives it - for K-e's gate and store; nothing gated yet."""
    status: str                          # ready, refused or failed (models.DraftStatus)
    content: Any                         # the parsed JSON of a ready draft, as it is; else None
    stop_reason: str | None
    refusal_category: str | None
    failure: str | None                  # why it failed: max_tokens, stop_reason, no_text, not_json
    model_asked: str
    model_served: str | None
    rescued: bool                        # a fallback model served it
    attempts: tuple[cost.Attempt, ...]
    cost_micro_usd: int
    retries_taken: int
    elapsed_ms: int


class Unreserved(RuntimeError):
    """A send the caps' reservation does not cover - refused before anything is sent (N3436)."""


@dataclass
class Permit:
    """What one reservation covers (N3436): max_tokens at most, a fallback or not, the prompt's bytes - and
    one send: the request claimed for it, the one client it is sent with (N3483), and until when its caller
    waits for it (N3685)."""
    max_tokens: int
    fallback: bool
    size: int
    sent: bool = False
    request: Any = None
    built: bool = False
    until: float = math.inf        # time.monotonic() at which its caller gives up (call's deadline - N3685)
    over: bool = False             # its caller has its answer, or has given up

    def left(self) -> float:
        """The seconds its caller still waits - nought or less once it has gone."""
        return 0.0 if self.over else self.until - time.monotonic()


_PERMIT: contextvars.ContextVar[Permit | None] = contextvars.ContextVar("claude_permit", default=None)
_PERMIT_LOCK = threading.Lock()


@contextmanager
def permitted(*, max_tokens: int, fallback: bool, size: int) -> Iterator[Permit]:
    """One send of what a reservation covers, for the work run inside this block (caps.guarded's alone)."""
    permit = Permit(max_tokens, fallback, size)
    token = _PERMIT.set(permit)
    try:
        yield permit
    finally:
        _PERMIT.reset(token)


def request_bytes(value) -> int:
    """The UTF-8 bytes of a request's texts and numbers, its keys among them - all it can make a prompt of."""
    if isinstance(value, dict):
        return sum(request_bytes(name) + request_bytes(item) for name, item in value.items())
    if isinstance(value, (list, tuple)):
        return sum(map(request_bytes, value))
    return len(str(value).encode("utf-8"))


def _claim(request: dict) -> Permit:
    """The permit's one send taken for `request` (the permit, keeping it) - or Unreserved, nothing sent."""
    permit = _PERMIT.get()
    if permit is None:
        raise Unreserved("a call to Claude outside the caps' one entry point (caps.guarded's work)")
    asked = request.get("max_tokens")
    if not isinstance(asked, int) or isinstance(asked, bool) or asked > permit.max_tokens:
        raise Unreserved(f"max_tokens {asked!r} where {permit.max_tokens} were reserved")
    if request.get("fallbacks") and not permit.fallback:
        raise Unreserved("a fallback where none was reserved")
    if any(option in request for option in _MORE):
        raise Unreserved("an SDK option that could send what was not reserved")
    if request_bytes(request) > permit.size + REQUEST_OVERHEAD:
        raise Unreserved("a prompt larger than the one reserved for")
    with _PERMIT_LOCK:
        if permit.sent:
            raise Unreserved("a second call under one reservation")
        permit.sent, permit.request = True, request
    return permit


def one_client(permit: Permit | None) -> None:
    """The one client of a claimed send taken (client.built's first step) - or Unreserved, nothing built
    (N3483): no permit, a permit no send claimed, one whose client is built already."""
    with _PERMIT_LOCK:
        if permit is None or not permit.sent or permit.built:
            raise Unreserved("a client built outside the one send claude.call claimed")
        permit.built = True


def within_deadline(work: Callable[[], T], *, deadline_s: float = DEADLINE_S,
                    on_end: Callable[[], None] | None = None) -> T:
    """`work()` in a worker of the pool, waited for at most `deadline_s`; `on_end()` when the worker ends."""
    future = _POOL.submit(work)
    if on_end is not None:
        future.add_done_callback(lambda _done: on_end())
    try:
        return future.result(timeout=deadline_s)
    except TimeoutError:
        if future.cancel():
            raise errors.AIError(errors.BUSY, why=f"no worker free within {deadline_s:g} s") from None
        raise errors.AIError(errors.TIMEOUT,
                             why=f"the whole call took longer than {deadline_s:g} s") from None


def _ms_since(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def _is_message(answer) -> bool:
    """Whether a 200's body, as the SDK parsed it, is a message whose cost can be counted (N3687): the SDK's
    class says nothing - it builds one of any JSON object."""
    return getattr(answer, "type", None) == "message" and cost.countable(getattr(answer, "usage", None))


def _send(key: str, request: dict, http_client: httpx2.Client | None, started: float,
          permit: Permit | None = None) -> Called:
    """The call itself, in a worker: the client built for it and closed after it - only for the request
    `call` claimed (`permit`, N3483), else Unreserved, nothing built."""
    if permit is None or permit.request is not request:
        raise Unreserved("a send of a request claude.call did not claim")
    try:
        with client.built(key, http_client, permit=permit) as claude:
            raw = claude.beta.messages.with_raw_response.create(**request)
            try:
                message = raw.parse()
            except ValueError:            # a body that is not JSON
                raise errors.AIError(errors.ANSWER, status=raw.status_code,
                                     retries_taken=raw.retries_taken) from None
    except client.CallerGone:
        raise errors.AIError(errors.TIMEOUT, why="nothing more was sent - its caller had gone") from None
    except anthropic.APIError as exc:
        error = errors.from_exception(exc)
        if error is None:
            raise
        raise error from None
    if not _is_message(message):
        raise errors.AIError(errors.ANSWER, status=raw.status_code, retries_taken=raw.retries_taken)
    return Called(message, raw.retries_taken, _ms_since(started))


def call(key: str, request: dict, *, http_client: httpx2.Client | None = None,
         deadline_s: float = DEADLINE_S, on_end: Callable[[], None] | None = None) -> Called:
    """One call of `request` under the overall deadline - its answer, or an AIError (noted); Unreserved when
    the caps' permit does not cover it (N3436)."""
    permit = _claim(request)
    started = time.monotonic()
    permit.until = started + deadline_s
    try:
        return within_deadline(partial(_send, key, request, http_client, started, permit),
                               deadline_s=deadline_s, on_end=on_end)
    except errors.AIError as error:
        errors.note(error, key=key)
        raise
    finally:
        permit.over = True


def _category(details) -> str | None:
    category = getattr(details, "category", None)
    if category is None:
        return None
    return category if isinstance(category, str) and _CATEGORY.fullmatch(category) else "other"


def read(called: Called, *, model_asked: str) -> Drafted:
    """The draft an answer gives - its stop reason read before its text."""
    message = called.message
    stop = message.stop_reason
    served = message.model
    attempts = cost.attempts(message.usage, model_asked=model_asked, model_served=served)
    fallback_served = any(attempt.type == "fallback_message" for attempt in attempts)
    common = {"stop_reason": stop, "model_asked": model_asked, "model_served": served, "attempts": attempts,
              "cost_micro_usd": cost.total(attempts), "retries_taken": called.retries_taken,
              "elapsed_ms": called.elapsed_ms}
    if stop == "refusal":
        return Drafted(REFUSED, None, refusal_category=_category(message.stop_details), failure=None,
                       rescued=False, **common)
    failed = partial(Drafted, FAILED, None, refusal_category=None, rescued=fallback_served, **common)
    if stop == "max_tokens":
        return failed(failure=MAX_TOKENS)
    if stop != "end_turn":
        return failed(failure=OTHER_STOP)
    texts = [block.text for block in message.content or [] if getattr(block, "type", None) == "text"]
    text = texts[-1] if texts else None
    if not isinstance(text, str):
        return failed(failure=NO_TEXT)
    try:
        content = json.loads(text)
    except (ValueError, RecursionError):
        return failed(failure=NOT_JSON)
    return Drafted(READY, content, refusal_category=None, failure=None, rescued=fallback_served, **common)


def draft(key: str, *, model: str, system: str, user: str, schema: dict,
          http_client: httpx2.Client | None = None, deadline_s: float = DEADLINE_S,
          on_end: Callable[[], None] | None = None) -> Drafted:
    """One draft from Claude (an AIError when the call fails; a refusal and a stop are drafts)."""
    called = call(key, draft_request(model=model, system=system, user=user, schema=schema),
                  http_client=http_client, deadline_s=deadline_s, on_end=on_end)
    drafted = read(called, model_asked=model)
    if drafted.status == REFUSED:
        log.warning("Claude: a draft was declined (category %s, by %s) - stored as refused, the simulated "
                    "draft is offered", drafted.refusal_category or "none",
                    _SAFE.sub("?", errors.scrub(str(drafted.model_served), key))[:64])
    return drafted
