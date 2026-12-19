"""Claude's failures, each one KIND (Phase 9c, K5 - PLAN_PHASE9C_BUILD.md 5.4's errors).

A failure of the SDK is told apart by its typed exception, its HTTP status and the API's error code
(`error.details.error_code`) - never by the message text, whose wording the API may change and which may
quote the request (the claude-api reference, shared/error-codes.md): 400 (an invalid request, or a spend
limit set in the Console), 401, 402, 403, 404, 429 - with the code `enforced_spend_limit_reached`, the
usage tier's monthly cap, or `contract_spend_limit_reached`, a spend limit too (N3304) -, 5xx, 529, a
redirect (never followed, client.py), any other status, a timeout, a network failure, an answer the SDK
cannot read. Four kinds are this PC's own, before anything is sent: no key, a key this server cannot read,
the environment (ANTHROPIC_CUSTOM_HEADERS, client.py), every worker busy (claude.py).

Each kind (an AIError carries it):
- `message`: the sentence the console shows - our own words, never the API's text and never the key;
- `sent`: whether anything may have reached Anthropic - False for this PC's own kinds: nothing was sent, and
  nothing is reserved for them (the key is read before the reservation - CP-13);
- `keeps_reservation`: whether the call may have been billed with no answer to count it by - a timeout, the
  network, the overall deadline, a 5xx or 529 (conservative - N3304), an answer that cannot be read: K6 keeps
  its whole reservation; a refusal before any work (a redirect, a 4xx) releases it (N3107);
- `counts_in_breaker`: whether the breaker (K6) counts it - every kind that was sent.
On every kind the labelled simulated draft is offered (K-e). The AIError keeps only what is named here - the
kind, the status, the API's error type and code, its request id and the retries the SDK ran before it (from
the failed request's own `x-stainless-retry-count`) - never the SDK's exception, its request or its message.

`note(error)`: one log line a day at most for each kind - the UTC day, as the day counts' (N3108); the ones
left out are counted and said with the next line (N3305) - with the key scrubbed from it, as the country
lookup's `_scrub` does (countries/lookup.py), and every `sk-ant-` value with it; nothing of the API's but its
codes, each cut short and kept to printable ASCII (no line break of its own).
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from datetime import date, datetime, timezone

from app.ai.sdk import anthropic
from app.logging_config import get_logger

log = get_logger(__name__)


@dataclass(frozen=True)
class Kind:
    sentence: str            # what the console shows
    logged: str              # what the log line says
    sent: bool = True        # whether anything may have reached Anthropic
    keeps: bool = False      # whether K6 keeps the call's whole reservation


NO_KEY = "no_key"
KEY_UNREADABLE = "key_unreadable"
ENVIRONMENT = "environment"
BUSY = "busy"
BAD_REQUEST = "bad_request"
AUTHENTICATION = "authentication"
BILLING = "billing"
PERMISSION = "permission"
NOT_FOUND = "not_found"
RATE_LIMITED = "rate_limited"
SPEND_LIMIT = "spend_limit"
REDIRECT = "redirect"
HTTP = "http"
SERVER = "server"
OVERLOADED = "overloaded"
TIMEOUT = "timeout"
NETWORK = "network"
ANSWER = "answer"

KINDS: dict[str, Kind] = {
    NO_KEY: Kind("No Claude key is set - a super administrator enters one on the AI provider screen.",
                 "no Claude key is set", sent=False),
    KEY_UNREADABLE: Kind("The saved Claude key cannot be read with this server's key - enter it again.",
                         "the saved key cannot be read with this server's ENCRYPTION_KEY", sent=False),
    ENVIRONMENT: Kind("This server's environment sets ANTHROPIC_CUSTOM_HEADERS, which would add headers to "
                      "every request to Claude - unset it and start the server again.",
                      "ANTHROPIC_CUSTOM_HEADERS is set in this server's environment - no call is made",
                      sent=False),
    BUSY: Kind("Every worker that calls Claude is busy - try again in a few minutes.",
               "every worker was busy until the call's deadline - it was never sent", sent=False),
    BAD_REQUEST: Kind("Claude refused the request (an invalid request, or a spend limit set in the Console).",
                      "the request was refused as invalid"),
    AUTHENTICATION: Kind("Claude refused the key - check it in the Console and enter it again.",
                         "the key was refused"),
    BILLING: Kind("Claude refused the request for billing - check the account's credit in the Console.",
                  "the request was refused for billing"),
    PERMISSION: Kind("The key may not make this request - check its workspace and its models in the Console.",
                     "the key may not make this request"),
    NOT_FOUND: Kind("Claude does not offer this model to the key's organisation.",
                    "the model or the address was not found"),
    RATE_LIMITED: Kind("Claude's rate limit is reached - try again in a minute.",
                       "the rate limit is reached"),
    SPEND_LIMIT: Kind("The account's spend limit is reached - raise it in the Console, or wait until it "
                      "resets.", "the account's spend limit is reached"),
    REDIRECT: Kind("Claude's address answered with a redirect, which is never followed - nothing was sent "
                   "anywhere else.", "the address answered with a redirect - not followed"),
    HTTP: Kind("Claude answered with an error.", "the API answered with an error"),
    SERVER: Kind("Claude's service had an error - try again later.", "the service had an error", keeps=True),
    OVERLOADED: Kind("Claude is overloaded - try again in a few minutes.", "the service is overloaded",
                     keeps=True),
    TIMEOUT: Kind("Claude did not answer in time.", "no answer in time", keeps=True),
    NETWORK: Kind("Claude could not be reached - check this PC's internet connection.",
                  "the service could not be reached", keeps=True),
    ANSWER: Kind("Claude's answer could not be read.", "the answer could not be read", keeps=True),
}

SPEND_CODES = ("enforced_spend_limit_reached", "contract_spend_limit_reached")
_SPEND_CLASSES = (anthropic.EnforcedSpendLimitReachedError, anthropic.ContractSpendLimitReachedError)
_RETRY_COUNT = "x-stainless-retry-count"          # the SDK numbers each attempt it sends (0 = the first)


class AIError(Exception):
    """A call to Claude that failed, as one kind (KINDS) - nothing of the SDK's exception kept."""

    def __init__(self, kind: str, *, status: int | None = None, code: str | None = None,
                 error_type: str | None = None, request_id: str | None = None, retries_taken: int = 0,
                 why: str | None = None):
        if kind not in KINDS:
            raise ValueError(f"not a kind of Claude's failures: {kind!r}")
        self.kind = kind
        self.status = status
        self.code = code
        self.error_type = error_type
        self.request_id = request_id
        self.retries_taken = retries_taken
        self.why = why                       # our own few words on it, for the log (the deadline, ...)
        super().__init__(KINDS[kind].sentence)

    @property
    def message(self) -> str:
        return KINDS[self.kind].sentence

    @property
    def sent(self) -> bool:
        return KINDS[self.kind].sent

    @property
    def keeps_reservation(self) -> bool:
        return KINDS[self.kind].keeps

    @property
    def counts_in_breaker(self) -> bool:
        return self.sent

    def __str__(self) -> str:
        return self.message


def _by_status(exc: anthropic.APIStatusError) -> str:
    if isinstance(exc, _SPEND_CLASSES) or (exc.status_code == 429 and exc.error_code in SPEND_CODES):
        return SPEND_LIMIT
    if isinstance(exc, anthropic.RateLimitError):
        return RATE_LIMITED
    if isinstance(exc, anthropic.BadRequestError):
        return BAD_REQUEST
    if isinstance(exc, anthropic.AuthenticationError):
        return AUTHENTICATION
    if isinstance(exc, anthropic.PaymentRequiredError):
        return BILLING
    if isinstance(exc, anthropic.PermissionDeniedError):
        return PERMISSION
    if isinstance(exc, anthropic.NotFoundError):
        return NOT_FOUND
    if isinstance(exc, anthropic.OverloadedError):
        return OVERLOADED
    if isinstance(exc, anthropic.InternalServerError):
        return SERVER
    if 300 <= exc.status_code < 400:
        return REDIRECT
    return HTTP


def _retries_before(exc: anthropic.APIError) -> int:
    """How many retries the SDK ran before this failure: the failed request's own count."""
    request = getattr(exc, "request", None)
    count = request.headers.get(_RETRY_COUNT, "") if request is not None else ""
    return int(count) if count.isdigit() else 0


def from_exception(exc: BaseException) -> AIError | None:
    """The kind of the SDK's failure `exc`; None when it is not one (a bug - the caller lets it rise)."""
    if isinstance(exc, anthropic.APITimeoutError):
        return AIError(TIMEOUT, retries_taken=_retries_before(exc))
    if isinstance(exc, anthropic.APIConnectionError):
        return AIError(NETWORK, retries_taken=_retries_before(exc))
    if isinstance(exc, anthropic.APIStatusError):
        return AIError(_by_status(exc), status=exc.status_code, code=exc.error_code, error_type=exc.type,
                       request_id=exc.request_id, retries_taken=_retries_before(exc))
    if isinstance(exc, anthropic.APIResponseValidationError):
        return AIError(ANSWER, status=exc.status_code, retries_taken=_retries_before(exc))
    return None


# --- one line a day at most for each kind -------------------------------------------------------------------
_ANY_KEY = re.compile(r"sk-ant-[A-Za-z0-9_-]+")
_NOT_PRINTABLE = re.compile(r"[^\x20-\x7e]")
FIELD_MAX = 80                     # each value of the API's in a line, at most
_log_lock = threading.Lock()
_said: dict[str, list] = {}        # the kind -> [the UTC day it was last said, how many left out since]


def scrub(text: str, key: str | None = None) -> str:
    """`text` without the key - nor what follows its kind, nor any other `sk-ant-` value."""
    if key:
        text = text.replace(key, "<the key>")
        body = key.split("-", 3)[3] if key.count("-") >= 3 else ""
        if len(body) >= 8:
            text = text.replace(body, "<the key>")
    return _ANY_KEY.sub("<a key>", text)


def _field(value: object, key: str | None) -> str:
    return _NOT_PRINTABLE.sub("?", scrub(str(value), key))[:FIELD_MAX]


def _details(error: AIError, key: str | None) -> str:
    parts = []
    if error.status is not None:
        parts.append(f"HTTP {error.status}")
    for label, value in (("", error.error_type), ("code ", error.code), ("request ", error.request_id)):
        if value:
            parts.append(label + _field(value, key))
    if error.retries_taken:
        parts.append(f"after {error.retries_taken} {'retry' if error.retries_taken == 1 else 'retries'}")
    if error.why:
        parts.append(_field(error.why, key))
    return f" ({', '.join(parts)})" if parts else ""


def note(error: AIError, *, key: str | None = None, now: datetime | None = None) -> None:
    """Say `error` in the log - unless its kind was said already this UTC day (then it is counted, and the
    count said with the kind's next line)."""
    now = now or datetime.now(timezone.utc)
    today: date = now.astimezone(timezone.utc).date()
    with _log_lock:
        seen = _said.get(error.kind)
        if seen is not None and seen[0] == today:
            seen[1] += 1
            return
        left_out = seen[1] if seen is not None else 0
        _said[error.kind] = [today, 0]
    more = (f" - {left_out} more such {'failure' if left_out == 1 else 'failures'} since the last such line"
            if left_out else "")
    log.warning("Claude: %s%s - the simulated draft is offered%s",
                KINDS[error.kind].logged, _details(error, key), more)
