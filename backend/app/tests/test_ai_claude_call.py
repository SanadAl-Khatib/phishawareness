"""Phase 9c, K5 (PLAN_PHASE9C_BUILD.md 5.4's call and its bound; section 12's rows "the stop reason first;
refusals by category; the fallback" and "one overall deadline"; SR-03, SR-09, N3128): one call to Claude.

- The request carries exactly the plan's parameters: the model, max_tokens 8000, the fixed system prompt, ONE
  user message (no prefill), `output_config` {effort low, the answer's JSON schema}, the beta
  `server-side-fallback-2026-07-01` and `fallbacks: "default"` - no thinking, no sampling parameter, no tool
  choice.
- The raw answer's `retries_taken` says whether the SDK's one retry ran (SR-03).
- The stop reason before the text: `refusal` - refused, its category kept and logged; `max_tokens` - failed;
  `end_turn` - the last text block parsed as JSON and returned as it is (the output gate is K-e's); any other
  stop, no text, a text that is not JSON - failed. An answer that is no message at all, or whose tokens cannot
  be counted: the kind `answer` (the final review's AI-2).
- The model that served; a `fallback_message` iteration marks a rescued draft, priced over both attempts.
- Each error kind raised as an AIError (never the SDK's own), noted once; a timeout.
- The overall deadline: the whole call in a worker of its own; past it the caller gets `timeout` while the
  worker is left to end, and `on_end` (K6's slot) runs only when it does; a call still queued at its deadline
  is never sent (`busy`). The tests' deadlines are fractions of a second, never 150.
- The key in no log line.

Every client is built on the tests' mock HTTP client (K2's guard); every key is a made-up value of the right
form built in the test.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx2
import pytest

from app.ai import claude, cost, errors, schema
from app.db import models as m
from app.logging_config import LOGGER_NAME
from app.tests.ai_provider_cases import holds_any, made_up_key
from eval import claude_guard

OPUS, SONNET = "claude-opus-5-5", "claude-sonnet-5-5"
OPUS_56, SONNET_56 = "claude-opus-5-6", "claude-sonnet-5-6"      # offered since F-a (N3541)
SYSTEM = "The fixed system prompt (K-e's)."
USER = '<data>{"organisation": "Example Org"}</data>'
SCHEMA = {"type": "object", "properties": {"subject": {"type": "string"}}, "required": ["subject"],
          "additionalProperties": False}
DRAFT = {"subject": "Your parcel is waiting", "paragraphs": ["One.", "Two."]}
BOUND = 5.0                    # every wait in these tests ends within this many seconds


def message(*, stop="end_turn", content=None, model=OPUS, usage=None, stop_details=None) -> dict:
    if content is None:
        content = [{"type": "thinking", "thinking": "", "signature": "sig"},
                   {"type": "text", "text": json.dumps(DRAFT)}]
    return {"id": "msg_test", "type": "message", "role": "assistant", "model": model, "content": content,
            "stop_reason": stop, "stop_sequence": None, "stop_details": stop_details,
            "usage": usage or {"input_tokens": 1_000, "output_tokens": 500}}


class Mock:
    """The tests' mock HTTP client (K2's guard): answers each request in turn from `answers` (a dict - a
    message's JSON -, an httpx2.Response, or a function of the request), the last one again after the end."""

    def __init__(self, *answers):
        self.answers = list(answers) or [message()]
        self.requests: list[httpx2.Request] = []
        self.http = claude_guard.mock_http_client(self._handle)

    def _handle(self, request):
        self.requests.append(request)
        answer = self.answers[min(len(self.requests), len(self.answers)) - 1]
        if callable(answer):
            answer = answer(request)
        return answer if isinstance(answer, httpx2.Response) else httpx2.Response(200, json=answer)

    def body(self, n: int = 0) -> dict:
        return json.loads(self.requests[n].content)


def permit(request_or_size=None):
    """One send as caps.guarded permits it (N3436) - the client's own tests call claude.py directly: a draft's
    max_tokens and fallback, the prompt's bytes (or a request's own)."""
    size = (len(SYSTEM.encode()) + len(USER.encode()) + len(json.dumps(SCHEMA)) if request_or_size is None
            else claude.request_bytes(request_or_size))
    return claude.permitted(max_tokens=claude.DRAFT_MAX_TOKENS, fallback=True, size=size)


def draft(mock: Mock, key: str | None = None, **options) -> claude.Drafted:
    with permit():
        return claude.draft(key or made_up_key(), model=options.pop("model", OPUS), system=SYSTEM, user=USER,
                            schema=SCHEMA, http_client=mock.http, **options)


def overloaded() -> httpx2.Response:
    return httpx2.Response(529, json={"type": "error", "error": {"type": "overloaded_error", "message": "x"}},
                           headers={"retry-after-ms": "1"})


@pytest.fixture
def heard(monkeypatch, caplog):
    """Every log line, the kinds said afresh in this test."""
    monkeypatch.setattr(errors, "_said", {})
    monkeypatch.setattr(logging.getLogger(LOGGER_NAME), "propagate", True)
    caplog.set_level(logging.DEBUG)
    return caplog


# --- the request ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("model", [SONNET, OPUS, SONNET_56, OPUS_56])
def test_the_request_carries_exactly_the_plans_parameters(model):
    """The same for every model offered: nothing any of them refuses (their migration guides' "Request
    requirements": no thinking off or budget, no sampling parameter, no prefill, no forced tool choice)."""
    mock = Mock()
    draft(mock, model=model)
    (request,) = mock.requests
    assert mock.body() == {
        "model": model, "max_tokens": 8000, "system": SYSTEM,
        "messages": [{"role": "user", "content": USER}],
        "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        "fallbacks": "default"}
    assert request.headers.get_list("anthropic-beta") == ["server-side-fallback-2026-07-01"]


def test_the_answers_schema_has_only_json_schemas_own_keywords():
    """A keyword that is not JSON Schema's (`nullable`, `x-order`) is a 400 on the 5.6 models."""
    def keywords(node):
        yield from node
        for one in [*node.get("properties", {}).values(), *([node["items"]] if "items" in node else [])]:
            yield from keywords(one)
    assert set(keywords(schema.SCHEMA)) == {"type", "properties", "required", "additionalProperties", "items"}


def test_the_request_as_built():
    assert claude.draft_request(model=OPUS, system=SYSTEM, user=USER, schema=SCHEMA) == {
        "model": OPUS, "max_tokens": 8000, "system": SYSTEM, "messages": [{"role": "user", "content": USER}],
        "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        "betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    assert (claude.DRAFT_MAX_TOKENS, claude.DEADLINE_S, claude.WORKERS) == (8000, 150.0, 4)


def test_a_call_sends_the_request_it_is_given():
    mock = Mock({**message(), "content": [{"type": "text", "text": "ok"}]})
    asked = {"model": OPUS, "max_tokens": 16, "messages": [{"role": "user", "content": "Hello"}]}
    with permit(asked):
        called = claude.call(made_up_key(), asked, http_client=mock.http)
    assert mock.body() == asked and "anthropic-beta" not in mock.requests[0].headers
    assert (called.message.stop_reason, called.retries_taken) == ("end_turn", 0)
    assert isinstance(called.elapsed_ms, int) and called.elapsed_ms >= 0


# --- retries_taken ------------------------------------------------------------------------------------------
def test_the_raw_answer_says_whether_the_sdks_retry_ran():
    assert draft(Mock()).retries_taken == 0
    retried = Mock(overloaded(), message())
    assert draft(retried).retries_taken == 1 and len(retried.requests) == 2


# --- the stop reason first ----------------------------------------------------------------------------------
def test_end_turn_the_last_text_block_parsed_as_json_and_returned_as_it_is():
    """The last one (F-a, N3542 - the 5.6 models' migration guides: "Read JSON from the last text block. An
    earlier block can hold unfinished JSON"); an answer without tools of an earlier model has one."""
    drafted = draft(Mock())
    assert (drafted.status, drafted.content, drafted.stop_reason, drafted.failure) == (
        m.DraftStatus.ready.value, DRAFT, "end_turn", None)
    later = Mock(message(content=[{"type": "text", "text": json.dumps({"first": 1})},
                                  {"type": "text", "text": json.dumps({"second": 2})}]))
    assert draft(later).content == {"second": 2}
    cut = Mock(message(model=SONNET_56, content=[
        {"type": "thinking", "thinking": "", "signature": "sig"},
        {"type": "text", "text": '{"subject": "Your pa'},
        {"type": "text", "text": json.dumps(DRAFT)}]))
    assert draft(cut, model=SONNET_56).content == DRAFT
    odd = Mock(message(content=[{"type": "text", "text": json.dumps([1, "two", {"subject": 3}])}]))
    assert draft(odd).content == [1, "two", {"subject": 3}]            # as it is: the gate is K-e's


def test_a_refusal_is_refused_with_its_category_logged(heard):
    drafted = draft(Mock(message(stop="refusal", content=[],
                                 stop_details={"type": "refusal", "category": "cyber", "explanation": "x"})))
    assert (drafted.status, drafted.content, drafted.stop_reason, drafted.refusal_category) == (
        m.DraftStatus.refused.value, None, "refusal", "cyber")
    assert any("cyber" in r.getMessage() and "declined" in r.getMessage() for r in heard.records)


def test_a_refusal_without_a_category():
    drafted = draft(Mock(message(stop="refusal", content=[], stop_details=None)))
    assert (drafted.status, drafted.refusal_category) == (m.DraftStatus.refused.value, None)


@pytest.mark.parametrize("stop, content, failure", [
    ("max_tokens", None, "max_tokens"),
    ("pause_turn", None, "stop_reason"),
    ("tool_use", None, "stop_reason"),
    ("model_context_window_exceeded", None, "stop_reason"),
    ("schema_enforcement_failed", None, "stop_reason"),              # the 5.6 models' (N3542): never used
    ("schema_enforcement_failed", [], "stop_reason"),
    ("schema_enforcement_failed", [{"type": "text", "text": '{"subject": "Your pa'}], "stop_reason"),
    (None, None, "stop_reason"),
    ("end_turn", [{"type": "thinking", "thinking": "", "signature": "s"}], "no_text"),
    ("end_turn", [], "no_text"),
    ("end_turn", [{"type": "text", "text": "Here is your draft: {not json"}], "not_json"),
    ("end_turn", [{"type": "text", "text": "[" * 100_000 + "]" * 100_000}], "not_json"),     # too deep
])
def test_every_other_ending_fails(stop, content, failure):
    drafted = draft(Mock(message(stop=stop, content=content)))
    assert (drafted.status, drafted.content, drafted.stop_reason, drafted.failure) == (
        m.DraftStatus.failed.value, None, stop, failure)


def test_an_answer_that_never_matched_the_schema_is_billed_as_its_usage_says():
    """It is billed and reports its usage: 1,000 x 4 + 3,000 x 20 on Claude Opus 5.6."""
    drafted = draft(Mock(message(stop="schema_enforcement_failed", model=OPUS_56, content=[],
                                 usage={"input_tokens": 1_000, "output_tokens": 3_000})), model=OPUS_56)
    assert (drafted.status, drafted.stop_reason, drafted.cost_micro_usd, drafted.model_served) == (
        m.DraftStatus.failed.value, "schema_enforcement_failed", 64_000, OPUS_56)


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_the_stop_reason_before_the_text(stop):
    drafted = draft(Mock(message(stop=stop)))          # a text block of valid JSON all the same
    assert drafted.status != m.DraftStatus.ready.value and drafted.content is None


@pytest.mark.parametrize("body, ctype", [(b"garbage", "application/json"), (b"garbage", "text/plain"),
                                         (b"[1, 2]", "application/json")])
def test_an_answer_that_is_no_message_is_the_kind_answer(body, ctype):
    mock = Mock(httpx2.Response(200, content=body, headers={"content-type": ctype}))
    with pytest.raises(errors.AIError) as failed:
        draft(mock)
    assert failed.value.kind == errors.ANSWER and failed.value.keeps_reservation


ITERATION = {"type": "message", "input_tokens": 1_000, "output_tokens": 500, "cache_creation_input_tokens": 0,
             "cache_read_input_tokens": 0}
NO_MESSAGE = {                 # a 200 whose JSON is an object, but no message whose cost can be counted
    "an empty object": {},
    "an error object": {"type": "error", "error": {"type": "api_error", "message": "x"}, "request_id": "r1"},
    "a message's fields, another type": {**message(), "type": "completion"},
    "no type": {k: v for k, v in message().items() if k != "type"},
    "no usage": {k: v for k, v in message().items() if k != "usage"},
    "a null usage": {**message(), "usage": None},
    "a usage that is a text": {**message(), "usage": "1000"},
    "an empty usage": {**message(), "usage": {}},
    "no output tokens": message(usage={"input_tokens": 1_000}),
    "null input tokens": message(usage={"input_tokens": None, "output_tokens": 500}),
    "tokens in a text": message(usage={"input_tokens": "1000", "output_tokens": 500}),
    "a part of a token": message(usage={"input_tokens": 1_000, "output_tokens": 500.5}),
    "true tokens": message(usage={"input_tokens": 1_000, "output_tokens": True}),
    "fewer than none": message(usage={"input_tokens": 1_000, "output_tokens": -500}),
    "cache writes in words": message(usage={"input_tokens": 1, "output_tokens": 1,
                                            "cache_creation_input_tokens": "many"}),
    "cache reads in a list": message(usage={"input_tokens": 1, "output_tokens": 1,
                                            "cache_read_input_tokens": [9000]}),
    "an iteration with no tokens": message(usage={"input_tokens": 1, "output_tokens": 1, "iterations": [
        ITERATION, {"type": "fallback_message", "model": "claude-opus-4-8"}]}),
    "an iteration's tokens in words": message(usage={"input_tokens": 1, "output_tokens": 1, "iterations": [
        {**ITERATION, "output_tokens": "many"}]}),
    "iterations that are no list": message(usage={"input_tokens": 1, "output_tokens": 1, "iterations": 2}),
}


@pytest.mark.parametrize("body", NO_MESSAGE.values(), ids=NO_MESSAGE)
def test_a_200_that_is_no_message_that_can_be_counted_is_the_kind_answer(body):
    """The SDK builds its message from any JSON object, unchecked: `{}` was a draft that cost nothing."""
    mock = Mock(httpx2.Response(200, json=body))
    with pytest.raises(errors.AIError) as failed:
        draft(mock)
    assert (failed.value.kind, failed.value.status) == (errors.ANSWER, 200)
    assert failed.value.keeps_reservation and not failed.value.keeps_by_attempt
    assert len(mock.requests) == 1


@pytest.mark.parametrize("usage", [
    {"input_tokens": 1_000, "output_tokens": 500, "cache_creation_input_tokens": None,
     "cache_read_input_tokens": None, "iterations": None},
    {"input_tokens": 1_000, "output_tokens": 500, "iterations": []},
    {"input_tokens": 9, "output_tokens": 9, "iterations": [ITERATION], "a_field_of_tomorrow": {"x": 1}},
], ids=["nulls where the API allows them", "no iterations", "a field we do not know"])
def test_a_message_whose_tokens_can_be_counted_is_an_answer(usage):
    drafted = draft(Mock({**message(usage=usage), "a_field_of_tomorrow": "x"}))
    assert (drafted.status, drafted.cost_micro_usd) == ("ready", 14_000)              # 1,000 x 4 + 500 x 20


# --- the model that served, the rescue, the cost ------------------------------------------------------------
def test_a_rescued_draft_its_model_and_its_cost_over_both_attempts():
    usage = {"input_tokens": 1_200, "output_tokens": 900, "iterations": [
        {"type": "message", "input_tokens": 1_200, "output_tokens": 0,
         "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0},
        {"type": "fallback_message", "model": "claude-opus-4-8", "input_tokens": 1_200, "output_tokens": 900,
         "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}]}
    content = [{"type": "fallback", "from": {"model": OPUS}, "to": {"model": "claude-opus-4-8"}},
               {"type": "text", "text": json.dumps(DRAFT)}]
    drafted = draft(Mock(message(model="claude-opus-4-8", usage=usage, content=content)))
    assert (drafted.status, drafted.content, drafted.model_asked, drafted.model_served, drafted.rescued) == (
        m.DraftStatus.ready.value, DRAFT, OPUS, "claude-opus-4-8", True)
    assert drafted.attempts == (cost.Attempt("message", OPUS, 1_200, 0),
                                cost.Attempt("fallback_message", "claude-opus-4-8", 1_200, 900))
    assert drafted.cost_micro_usd == 33_300           # 1,200 x 4 + (1,200 x 5 + 900 x 25)


def test_a_draft_its_own_model_served_is_not_rescued():
    drafted = draft(Mock(message(model=SONNET)), model=SONNET)
    assert (drafted.model_served, drafted.rescued) == (SONNET, False)
    assert drafted.cost_micro_usd == 7_000              # 1,000 x 2 + 500 x 10, the top level (no iterations)


# --- the errors ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("status, type_, code, kind", [
    (401, "authentication_error", None, errors.AUTHENTICATION),
    (429, "rate_limit_error", "enforced_spend_limit_reached", errors.SPEND_LIMIT),
    (400, "invalid_request_error", None, errors.BAD_REQUEST),
    (529, "overloaded_error", None, errors.OVERLOADED),
])
def test_each_error_is_raised_as_its_kind_and_noted_once(status, type_, code, kind, heard):
    error = {"type": type_, "message": "the API's own words"}
    if code:
        error["details"] = {"error_code": code}
    answer = httpx2.Response(status, json={"type": "error", "error": error}, headers={"retry-after-ms": "1"})
    for _ in range(2):
        with pytest.raises(errors.AIError) as failed:
            draft(Mock(answer))
        assert failed.value.kind == kind and failed.value.__cause__ is None
    lines = [r.getMessage() for r in heard.records if r.name.endswith(".errors")]
    assert len(lines) == 1 and errors.KINDS[kind].logged in lines[0]


def test_a_timeout_keeps_the_reservation_and_offers_the_simulated_draft(heard):
    def slow(request):
        raise httpx2.ReadTimeout("timed out", request=request)
    mock = Mock(slow)
    with pytest.raises(errors.AIError) as failed:
        draft(mock)
    assert (failed.value.kind, failed.value.keeps_reservation, failed.value.retries_taken) == (
        errors.TIMEOUT, True, 1)
    assert len(mock.requests) == 2                      # the attempt and the SDK's one retry
    assert any("simulated draft is offered" in r.getMessage() for r in heard.records)


def test_the_environment_refuses_inside_the_call_and_nothing_is_sent(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_CUSTOM_HEADERS", "x-api-key: dummy")
    mock = Mock()
    with pytest.raises(errors.AIError) as refused:
        draft(mock)
    assert refused.value.kind == errors.ENVIRONMENT and mock.requests == []


# --- the overall deadline -----------------------------------------------------------------------------------
def test_past_the_deadline_the_caller_gets_timeout_and_the_worker_is_left_to_end(heard):
    release, ended = threading.Event(), threading.Event()

    def blocked(request):
        release.wait(BOUND)
        return httpx2.Response(200, json=message())

    mock = Mock(blocked)
    started = time.monotonic()
    with pytest.raises(errors.AIError) as failed:
        draft(mock, deadline_s=0.3, on_end=ended.set)
    waited = time.monotonic() - started
    assert failed.value.kind == errors.TIMEOUT and failed.value.sent and failed.value.keeps_reservation
    assert 0.25 <= waited < BOUND                      # the deadline (the clock ticks in ~15 ms here)
    assert len(mock.requests) == 1 and not ended.is_set()        # the worker still runs: its slot held
    release.set()
    assert ended.wait(BOUND)                                       # ... until it ends
    assert any("0.3 s" in r.getMessage() for r in heard.records if r.name.endswith(".errors"))


def test_a_call_still_queued_at_its_deadline_is_never_sent(monkeypatch):
    pool = ThreadPoolExecutor(max_workers=1)
    monkeypatch.setattr(claude, "_POOL", pool)
    release, ended = threading.Event(), threading.Event()
    pool.submit(release.wait, BOUND)                   # the one worker busy
    mock = Mock()
    try:
        with pytest.raises(errors.AIError) as failed:
            draft(mock, deadline_s=0.2, on_end=ended.set)
        assert (failed.value.kind, failed.value.sent, failed.value.keeps_reservation) == (
            errors.BUSY, False, False)
        assert ended.is_set()                          # cancelled: its slot free at once
    finally:
        release.set()
        pool.shutdown(wait=True)
    assert mock.requests == []                         # never sent, also once the worker was free


@pytest.mark.parametrize("answer", [message(), overloaded()])
def test_on_end_runs_once_when_the_worker_ends(answer):
    ended = []
    done = threading.Event()

    def on_end():
        ended.append(threading.current_thread().name)
        done.set()

    try:
        draft(Mock(answer), on_end=on_end)
    except errors.AIError:
        pass
    assert done.wait(BOUND) and len(ended) == 1


def test_the_worker_pool_is_claudes_own():
    assert claude._POOL._max_workers == claude.WORKERS == 4
    assert claude._POOL._thread_name_prefix == "claude"


# --- the key in no log line ---------------------------------------------------------------------------------
def test_the_key_is_in_no_log_line(heard):
    key = made_up_key()
    draft(Mock(), key=key)
    refused = message(stop="refusal", content=[], stop_details={"type": "refusal", "category": key})
    assert draft(Mock(refused), key=key).refusal_category == "other"       # never the value: a short word
    for answer in (httpx2.Response(401, json={"type": "error", "error": {"type": key, "message": key}},
                                   headers={"request-id": key}), overloaded()):
        with pytest.raises(errors.AIError):
            draft(Mock(answer), key=key)
    release = threading.Event()
    with pytest.raises(errors.AIError):
        draft(Mock(lambda request: release.wait(BOUND) and httpx2.Response(200, json=message())), key=key,
              deadline_s=0.2)
    release.set()
    text = "\n".join([*(f"{r.name} {r.getMessage()} {r.exc_text or ''}" for r in heard.records), heard.text])
    assert len(heard.records) >= 4 and not holds_any(text, key)
