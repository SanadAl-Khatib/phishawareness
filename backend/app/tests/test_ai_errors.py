"""Phase 9c, K5 (PLAN_PHASE9C_BUILD.md 5.4's errors; section 12's row "the stop reason first; refusals by
category; the fallback; the simulated provider offered" - each error kind): Claude's failures.

- Each kind told apart by the SDK's typed exception, its HTTP status and the API's error code - never by the
  message text: 400, 401, 402, 403, 404, 429, 429 with `enforced_spend_limit_reached` (and the contract's
  spend limit), 5xx, 529, a redirect, any other status, a timeout, a network failure.
- Each kind says whether anything may have reached Anthropic, whether its reservation is kept (a call with no
  answer we can count) or released (a refusal before any work - N3107), and whether the breaker counts it.
- How many retries the SDK ran before the failure, read from the failed request itself.
- One log line a day (the UTC day) at most for each kind, the key scrubbed from it, never the API's text.
- The SDK's loggers held at WARNING right after its import (ANTHROPIC_LOG=debug would log every request).

Every SDK error here is the SDK's own: a client on the tests' mock HTTP client (K2's guard) answers with the
status, or its transport raises the error - so a kind is told apart exactly as a real failure would be. Every
key is a made-up value of the right form built in the test.
"""
from __future__ import annotations

import importlib
import logging
from datetime import datetime, timedelta, timezone

import anthropic
import httpx2
import pytest

from app.ai import errors, sdk
from app.logging_config import LOGGER_NAME
from app.tests.ai_provider_cases import holds_any, made_up_key
from eval import claude_guard

ASK = {"model": "claude-opus-5-5", "max_tokens": 16, "messages": [{"role": "user", "content": "Hello"}]}
DAY = datetime(2026, 12, 19, 9, 30, tzinfo=timezone.utc)
NEVER_SAID = "the-api-text-7f3a91"     # a marker in the API's message text: never in a sentence or a line


def _body(type_: str, message: str = "x", code: str | None = None) -> dict:
    error = {"type": type_, "message": message}
    if code is not None:
        error["details"] = {"error_code": code}
    return {"type": "error", "error": error}


def answered(status: int, body: dict | None = None, headers: dict | None = None):
    def answer(request):
        if body is None:
            return httpx2.Response(status, headers=headers or {})
        return httpx2.Response(status, json=body, headers=headers or {})
    return answer


def raised(cls):
    def answer(request):
        raise cls("the transport's own failure", request=request)
    return answer


def sdk_error(answer, *, retries: int = 0, key: str | None = None) -> anthropic.APIError:
    """What the SDK raises when the mock answers every request with `answer(request)` - redirects not
    followed, as the client factory has it (client.py)."""
    client = anthropic.Anthropic(api_key=key or made_up_key(), base_url="https://api.anthropic.com",
                                 max_retries=retries,
                                 http_client=claude_guard.mock_http_client(answer, follow_redirects=False))
    with client, pytest.raises(anthropic.APIError) as caught:
        client.messages.create(**ASK)
    return caught.value


@pytest.fixture
def lines(monkeypatch, caplog):
    """The log lines of app.ai.errors (its kinds said afresh in this test)."""
    monkeypatch.setattr(errors, "_said", {})
    monkeypatch.setattr(logging.getLogger(LOGGER_NAME), "propagate", True)
    caplog.set_level(logging.DEBUG)

    def said() -> list[str]:
        return [r.getMessage() for r in caplog.records if r.name.endswith(".errors")]
    return said


# --- each kind, told apart --------------------------------------------------------------------------------
@pytest.mark.parametrize("status, type_, code, kind", [
    (400, "invalid_request_error", None, errors.BAD_REQUEST),
    (401, "authentication_error", None, errors.AUTHENTICATION),
    (402, "billing_error", None, errors.BILLING),
    (403, "permission_error", None, errors.PERMISSION),
    (404, "not_found_error", None, errors.NOT_FOUND),
    (429, "rate_limit_error", None, errors.RATE_LIMITED),
    (429, "rate_limit_error", "enforced_spend_limit_reached", errors.SPEND_LIMIT),   # the monthly cap
    (429, "rate_limit_error", "contract_spend_limit_reached", errors.SPEND_LIMIT),
    (429, "rate_limit_error", "a_code_not_known_yet", errors.RATE_LIMITED),          # an unknown code
    (400, "invalid_request_error", "enforced_spend_limit_reached", errors.BAD_REQUEST),   # the code on a 400
    (500, "api_error", None, errors.SERVER),
    (503, "api_error", None, errors.SERVER),
    (504, "timeout_error", None, errors.SERVER),
    (529, "overloaded_error", None, errors.OVERLOADED),
    (409, "conflict_error", None, errors.HTTP),
    (413, "request_too_large", None, errors.HTTP),
])
def test_each_status_is_its_kind(status, type_, code, kind):
    error = errors.from_exception(sdk_error(answered(status, _body(type_, code=code),
                                                     {"request-id": "req_test_1"})))
    assert (error.kind, error.status, error.code, error.error_type, error.request_id) == (
        kind, status, code, type_, "req_test_1")


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_a_redirect_is_its_own_kind(status):
    error = errors.from_exception(sdk_error(answered(status, None, {"location": "https://elsewhere.invalid/"})))
    assert (error.kind, error.status) == (errors.REDIRECT, status)


@pytest.mark.parametrize("cls, kind", [
    (httpx2.ReadTimeout, errors.TIMEOUT), (httpx2.ConnectTimeout, errors.TIMEOUT),
    (httpx2.WriteTimeout, errors.TIMEOUT), (httpx2.PoolTimeout, errors.TIMEOUT),
    (httpx2.ConnectError, errors.NETWORK), (httpx2.RemoteProtocolError, errors.NETWORK),
    (httpx2.ReadError, errors.NETWORK),
])
def test_a_timeout_and_a_network_failure_are_their_kinds(cls, kind):
    error = errors.from_exception(sdk_error(raised(cls)))
    assert (error.kind, error.status, error.code) == (kind, None, None)


def test_an_answer_the_sdk_cannot_read_is_its_kind():
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    exc = anthropic.APIResponseValidationError(httpx2.Response(200, request=request), body=None)
    assert errors.from_exception(exc).kind == errors.ANSWER


def test_what_is_not_the_sdks_failure_is_no_kind():
    assert errors.from_exception(ValueError("a bug")) is None
    assert errors.from_exception(anthropic.AnthropicError("not an API error")) is None


@pytest.mark.parametrize("status, type_, message, code, kind", [
    (400, "invalid_request_error", "overloaded - rate limit - enforced_spend_limit_reached - 529",
     None, errors.BAD_REQUEST),
    (429, "rate_limit_error", "enforced_spend_limit_reached: the monthly spend limit", None,
     errors.RATE_LIMITED),
    (529, "overloaded_error", "invalid request: authentication failed", None, errors.OVERLOADED),
    (401, "authentication_error", "not found", None, errors.AUTHENTICATION),
])
def test_never_by_the_message_text(status, type_, message, code, kind):
    error = errors.from_exception(sdk_error(answered(status, _body(type_, message + NEVER_SAID, code))))
    assert error.kind == kind
    assert NEVER_SAID not in str(error) and NEVER_SAID not in error.message
    assert NEVER_SAID not in repr(vars(error))


def test_the_retries_the_sdk_ran_are_read_from_the_failed_request():
    again = {"retry-after-ms": "1"}
    assert errors.from_exception(sdk_error(answered(529, _body("overloaded_error"),
                                                    again))).retries_taken == 0
    assert errors.from_exception(sdk_error(answered(529, _body("overloaded_error"), again),
                                           retries=1)).retries_taken == 1
    assert errors.from_exception(sdk_error(answered(401, _body("authentication_error"), again),
                                           retries=1)).retries_taken == 0           # a 401 is not retried
    assert errors.from_exception(sdk_error(raised(httpx2.ConnectError), retries=1)).retries_taken == 1


# --- what each kind says ----------------------------------------------------------------------------------
LOCAL = {errors.NO_KEY, errors.KEY_UNREADABLE, errors.ENVIRONMENT, errors.BUSY}          # nothing sent
KEEPS = {errors.TIMEOUT, errors.NETWORK, errors.SERVER, errors.OVERLOADED, errors.ANSWER}  # no answer counted
RELEASES = {errors.BAD_REQUEST, errors.AUTHENTICATION, errors.BILLING, errors.PERMISSION, errors.NOT_FOUND,
            errors.RATE_LIMITED, errors.SPEND_LIMIT, errors.REDIRECT, errors.HTTP}       # refused before work


def test_every_kind_is_listed_once():
    assert set(errors.KINDS) == LOCAL | KEEPS | RELEASES
    assert len(LOCAL) + len(KEEPS) + len(RELEASES) == len(errors.KINDS)


@pytest.mark.parametrize("kind", sorted(LOCAL | KEEPS | RELEASES))
def test_each_kind_says_what_was_sent_what_is_kept_and_what_the_breaker_counts(kind):
    error = errors.AIError(kind)
    assert error.sent is (kind not in LOCAL)
    assert error.keeps_reservation is (kind in KEEPS)
    assert error.counts_in_breaker is error.sent
    assert len(kind) <= 40                              # ai_drafts.error_kind is String(40)
    assert error.message and str(error) == error.message


def test_each_kind_has_a_sentence_of_its_own():
    sentences = [errors.AIError(kind).message for kind in errors.KINDS]
    assert len(set(sentences)) == len(sentences)


def test_a_key_this_server_cannot_read_says_to_enter_it_again():
    sentence = errors.AIError(errors.KEY_UNREADABLE).message
    assert "cannot be read with this server's key - enter it again" in sentence


def test_a_kind_not_known_is_refused():
    with pytest.raises(ValueError):
        errors.AIError("not_a_kind")


# --- one line a day at most for each kind, the key scrubbed -----------------------------------------------
def test_each_kind_is_said_once_a_day(lines):
    errors.note(errors.AIError(errors.RATE_LIMITED, status=429), now=DAY)
    errors.note(errors.AIError(errors.RATE_LIMITED, status=429), now=DAY + timedelta(hours=1))
    errors.note(errors.AIError(errors.RATE_LIMITED, status=429), now=DAY + timedelta(hours=2))
    assert len(lines()) == 1 and "429" in lines()[0]
    errors.note(errors.AIError(errors.TIMEOUT), now=DAY + timedelta(hours=3))      # another kind: its own
    assert len(lines()) == 2
    errors.note(errors.AIError(errors.RATE_LIMITED, status=429), now=DAY + timedelta(days=1))
    assert len(lines()) == 3 and "2 more" in lines()[2]                                  # the two left out


def test_a_day_is_the_utc_day(lines):
    late = datetime(2026, 12, 19, 23, 59, tzinfo=timezone.utc)
    errors.note(errors.AIError(errors.SERVER, status=500), now=late)
    errors.note(errors.AIError(errors.SERVER, status=500), now=late + timedelta(minutes=2))   # the next day
    assert len(lines()) == 2
    local = timezone(timedelta(hours=3))      # this PC's zone: one local day, two UTC days
    errors.note(errors.AIError(errors.NETWORK), now=datetime(2026, 12, 20, 2, 30, tzinfo=local))  # the 19th
    errors.note(errors.AIError(errors.NETWORK), now=datetime(2026, 12, 20, 3, 30, tzinfo=local))  # the 20th
    assert len(lines()) == 4
    errors.note(errors.AIError(errors.NETWORK), now=datetime(2026, 12, 21, 2, 0, tzinfo=local))   # the 20th
    assert len(lines()) == 4


def test_the_line_names_the_kind_and_the_apis_codes_never_its_text(lines):
    exc = sdk_error(answered(429, _body("rate_limit_error", NEVER_SAID, "enforced_spend_limit_reached"),
                             {"request-id": "req_011"}))
    errors.note(errors.from_exception(exc), now=DAY)
    (line,) = lines()
    for part in ("429", "rate_limit_error", "enforced_spend_limit_reached", "req_011",
                 errors.KINDS[errors.SPEND_LIMIT].logged):
        assert part in line
    assert NEVER_SAID not in line


@pytest.mark.parametrize("kind", [pytest.param("api03", id="the API key"),
                                  pytest.param("usr", id="the user-linked API key")])       # K-h, N3450
def test_the_key_is_scrubbed_from_the_line(lines, kind):
    key = made_up_key(kind=kind)
    exc = sdk_error(answered(401, _body(key, "x", key), {"request-id": key}), key=key)
    errors.note(errors.from_exception(exc), key=key, now=DAY)
    other = made_up_key(kind=kind)                 # a key the caller did not name: its form alone scrubs it
    errors.note(errors.AIError(errors.SERVER, status=500, request_id=other, error_type=other), now=DAY)
    assert len(lines()) == 2
    assert not holds_any(lines()[0], key) and not holds_any(lines()[1], other)
    body = key.split("-", 3)[3]                    # the key without its kind, alone
    errors.note(errors.AIError(errors.HTTP, status=409, request_id=body), key=key, now=DAY)
    assert not holds_any(lines()[2], key)


@pytest.mark.parametrize("kind", [pytest.param("api03", id="the API key"),
                                  pytest.param("usr", id="the user-linked API key")])       # K-h, N3450
def test_the_scrub_cuts_what_follows_the_kind_and_every_other_key(kind):
    """errors.scrub: what follows the key's kind (`sk-ant-api03-` or `sk-ant-usr-`) goes, alone or in the
    whole key - the kind left is then a key's form and goes too - and so does any other key of either kind."""
    key = made_up_key(kind=kind)
    body = key.split("-", 3)[3]
    others = [made_up_key(kind=other) for other in ("api03", "usr")]
    text = f"[{key}] [{body}] [{others[0]}] [{others[1]}]"
    assert errors.scrub(text, key) == "[<a key><the key>] [<the key>] [<a key>] [<a key>]"
    assert errors.scrub(text) == f"[<a key>] [{body}] [<a key>] [<a key>]"      # no key named: its form alone


def test_a_line_holds_no_line_break_from_the_api(lines):
    broken = "req_1" + chr(13) + chr(10) + "INFO forged line" + chr(0)
    errors.note(errors.AIError(errors.SERVER, status=500, request_id=broken), now=DAY)
    (line,) = lines()
    assert chr(10) not in line and chr(13) not in line and chr(0) not in line


# --- the SDK's loggers ------------------------------------------------------------------------------------
def test_the_sdks_loggers_are_held_at_warning_right_after_its_import(monkeypatch):
    names = ("anthropic", "httpx2", "httpcore2")
    saved = {name: logging.getLogger(name).level for name in names}
    try:
        monkeypatch.setenv("ANTHROPIC_LOG", "debug")
        anthropic._utils._logs.setup_logging()       # what the SDK's import does under ANTHROPIC_LOG=debug
        logging.getLogger("httpcore2").setLevel(logging.DEBUG)
        assert logging.getLogger("anthropic").level == logging.DEBUG
        importlib.reload(sdk)                          # app.ai's import of the SDK
        for name in names:
            assert logging.getLogger(name).level == logging.WARNING, name
        assert logging.getLogger("httpcore2.http11").getEffectiveLevel() == logging.WARNING
        assert logging.getLogger("anthropic._base_client").getEffectiveLevel() == logging.WARNING
    finally:
        for name, level in saved.items():
            logging.getLogger(name).setLevel(level)


def test_app_ai_takes_the_sdk_from_its_one_import():
    assert sdk.anthropic is anthropic and sdk.httpx2 is httpx2
    assert errors.anthropic is sdk.anthropic
