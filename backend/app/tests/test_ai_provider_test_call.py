"""Phase 9c, K7 (PLAN_PHASE9C_BUILD.md 5.6; section 12's rows "the Test call and the run's steps audited" and
"the key ... a draft, a sample draft and the Test call under an unreadable key say so"; 4.10 (a); CP-07,
CP-13, SR-10; N3104, N3375, N3377): POST /api/v1/ai-provider/test - one tiny Messages call with the saved
model.

* The super administrator only (every other role 403, no session 401), by cookie with the session's CSRF
  value, as every console write; the body `{}`.
* The request: the saved model, 16 max_tokens, one user message - nothing else (no system prompt, no beta, no
  fallback, no thinking setting: Claude Opus 5.5 always thinks, so the answer may stop at max_tokens). Any
  200 answer passes - an ended one, one stopped at max_tokens, a refusal. Never sent again by the endpoint:
  the SDK's one retry is the only one (decision 13 (1)).
* Through the caps' one entry point (caps.guarded): one draft and the call's worst case reserved (16
  max_tokens, no fallback, two attempts), settled to its measured cost; an install call slot held during it.
* Answers `{ok, ms, model, status}`: ok whether Claude answered, ms how long the call took (the route's
  stopwatch around it), the model asked, the status word - "ok", or the failure's kind (authentication,
  overloaded, timeout, ...) - never the API's text or the key. A call that left this PC is a test: it is
  stored as the last test (the status shows it) and on the record, `ai_key_tested` with the model, ok, ms and
  the status word (tenant_id NULL; CP-07).
* A call refused before anything left this PC is no test - nothing sent, reserved, stored or recorded: the
  switch (AI_DRAFTS off: 503), the breaker (503 with Retry-After), the caps (429), two calls in flight (429),
  no key (409), a key this server cannot read (409, "cannot be read with this server's key - enter it again",
  CP-13), ANTHROPIC_CUSTOM_HEADERS (503).
* The corrected key's Test after a wrong key's three 401s (K-f-4): the new key's save started the breaker
  again.

Every key is a made-up value built in the test; Claude is the tests' mock HTTP client (K2's guard).
"""
from __future__ import annotations

import json
import logging
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect

import app.db.base as base
from app.ai import breaker, caps, errors
from app.config import settings
from app.logging_config import LOGGER_NAME
from app.main import app
from app.tests import ai_provider_cases as cases
from app.tests import ai_smoke_cases as smoke_cases
from app.tests.accounts import sign_in
from app.tests.ai_provider_cases import NOW, OPUS, SONNET, TEST, Console, audit, holds_any, made_up_key
from app.tests.ai_smoke_cases import (
    MEASURED,
    MS,
    day_row,
    drafts_stored,
    failure,
    last_test,
    message,
    set_day,
    set_provider,
    timeout,
    worst,
)

own_key, clock, install = cases.own_key, cases.clock, cases.install                 # the shared fixtures
claude, same_clock, stopwatch, keyed = (smoke_cases.claude, smoke_cases.same_clock, smoke_cases.stopwatch,
                                        smoke_cases.keyed)

ASKED = "Reply with the single word OK."


def _request(model: str = SONNET) -> dict:
    """The Test call's request, by the rule: the model, 16 max_tokens, one user message - nothing else."""
    return {"model": model, "max_tokens": 16, "messages": [{"role": "user", "content": ASKED}]}


def _worst(model: str = SONNET) -> int:
    size = len(json.dumps(_request(model), ensure_ascii=False).encode("utf-8"))
    return worst(size, max_tokens=16, fallback=False)


def _tested() -> list:
    return audit("ai_key_tested")


# --- who may test -------------------------------------------------------------------------------------------
@pytest.mark.parametrize("who", ["boss", "op", "viewer"])
def test_every_role_but_the_super_administrator_is_refused(keyed, claude, who):
    r = Console(keyed[who]).key_test()
    assert r.status_code == 403 and set(r.json()) == {"detail"}, r.text
    assert claude.requests == [] and day_row() is None and _tested() == []


def test_a_request_with_no_session_is_refused_as_signed_out(keyed):
    r = TestClient(app).post(TEST, json={})
    assert (r.status_code, r.json()["code"]) == (401, "signed_out")
    assert day_row() is None


def test_by_cookie_a_test_needs_the_sessions_csrf_value(keyed, claude):
    browser = TestClient(app)
    sign_in(browser, keyed["root"]["email"], keyed["root"]["password"])
    r = browser.post(TEST, json={})
    assert r.status_code == 403 and "csrf" in r.json()["detail"].lower()
    assert claude.requests == [] and day_row() is None
    r = browser.post(TEST, json={}, headers={"X-CSRF-Token": browser.cookies["pa_csrf"]})
    assert r.status_code == 200 and r.json()["ok"] is True, r.text


@pytest.mark.parametrize("body", [{"model": OPUS}, {"x": 1}, []],
                         ids=["a model", "another field", "a list"])
def test_the_body_is_an_empty_object(keyed, claude, body):
    r = Console(keyed["root"]).key_test(body)
    assert r.status_code == 422, r.text
    assert claude.requests == [] and day_row() is None


# --- the call -----------------------------------------------------------------------------------------------
def test_one_tiny_call_with_the_saved_model_and_its_answer(keyed, claude):
    set_provider(model=OPUS)
    claude.answers = [message(model=OPUS)]
    r = Console(keyed["root"]).key_test()
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "ms": MS, "model": OPUS, "status": "ok"}
    assert [type(r.json()[k]) for k in ("ok", "ms", "model", "status")] == [bool, int, str, str]
    assert claude.bodies == [_request(OPUS)]                       # nothing else: no system, beta, fallback
    sent = claude.requests[0]
    assert sent.url == "https://api.anthropic.com/v1/messages"
    assert (sent.headers["authorization"], "x-api-key" in sent.headers) == (f"Bearer {keyed['key']}", False)
    assert "anthropic-beta" not in sent.headers


@pytest.mark.parametrize("answer", [
    message(stop="max_tokens"),
    message(stop="refusal", stop_details={"type": "refusal", "category": "cyber"}),
    {**message(), "content": []}], ids=["stopped at max_tokens", "a refusal", "no text"])
def test_any_200_answer_passes(keyed, claude, answer):
    claude.answers = [answer]
    r = Console(keyed["root"]).key_test()
    assert r.json() == {"ok": True, "ms": MS, "model": SONNET, "status": "ok"}


@pytest.mark.parametrize("body", [
    {}, {"type": "error", "error": {"type": "api_error", "message": "x"}},
    {k: v for k, v in message().items() if k != "usage"}],
    ids=["an empty object", "an error object", "no usage"])
def test_a_200_that_is_no_message_is_never_ok(keyed, claude, body):
    """The final review's AI-2: a Test that says "ok" of these would say the key works on an answer that is
    not Claude's."""
    claude.answers = [body]
    r = Console(keyed["root"]).key_test()
    assert (r.status_code, r.json()) == (200, {"ok": False, "ms": MS, "model": SONNET, "status": "answer"})
    assert last_test() == (NOW, False, MS, SONNET, "answer")
    assert day_row() == (1, _worst(), 0)                               # its reservation kept


def test_it_is_counted_in_the_caps_like_a_draft_at_its_own_worst_case(keyed, claude):
    seen = []
    claude.during = lambda: seen.append((day_row(), smoke_cases.call_slots()))
    assert Console(keyed["root"]).key_test().json()["ok"] is True
    assert seen == [((1, 0, _worst()), (NOW, None))]                  # reserved, an install slot held
    assert day_row() == (1, MEASURED[SONNET], 0)                       # settled to its measured cost
    assert smoke_cases.call_slots() == (None, None)


@pytest.mark.parametrize(("answers", "requests", "status"), [
    ([failure(529, "overloaded_error")], 2, errors.OVERLOADED),
    ([timeout], 2, errors.TIMEOUT),
    ([timeout, message()], 2, "ok"),
    ([failure(401, "authentication_error", retry=False)], 1, errors.AUTHENTICATION),
], ids=["overloaded", "timeouts", "a timeout then an answer", "a refused key"])
def test_never_sent_again_beyond_the_sdks_one_retry(keyed, claude, answers, requests, status):
    claude.answers = answers
    r = Console(keyed["root"]).key_test()
    assert r.status_code == 200 and r.json()["status"] == status, r.text
    assert len(claude.requests) == requests


def test_a_failed_call_says_its_kind_and_is_stored_and_recorded(keyed, claude):
    claude.answers = [failure(401, "authentication_error")]
    r = Console(keyed["root"]).key_test()
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": False, "ms": MS, "model": SONNET, "status": "authentication"}
    assert last_test() == (NOW, False, MS, SONNET, "authentication")
    assert _tested() == [(None, keyed["root"]["email"], "ai_key_tested",
                          {"model": SONNET, "ok": False, "ms": MS, "status": "authentication"})]
    assert day_row() == (1, 0, 0)                                    # a refusal before any work keeps nothing


def test_a_call_with_no_answer_keeps_its_whole_reservation(keyed, claude):
    claude.answers = [failure(529, "overloaded_error")]
    assert Console(keyed["root"]).key_test().json()["ok"] is False
    assert day_row() == (1, _worst(), 0)


# --- stored, on the record ----------------------------------------------------------------------------------
def test_the_last_test_is_stored_and_the_status_shows_it(keyed, claude, clock):
    clock[0] = NOW + timedelta(minutes=7)
    root = Console(keyed["root"])
    assert root.key_test().status_code == 200
    assert last_test() == (NOW + timedelta(minutes=7), True, MS, SONNET, "ok")
    shown = root.get().json()["last_test"]
    assert {**shown, "at": smoke_cases.at(shown["at"])} == {
        "at": NOW + timedelta(minutes=7), "ok": True, "ms": MS, "model": SONNET, "status": "ok"}


def test_each_test_is_on_the_record_with_the_model_ok_ms_and_status_word(keyed, claude):
    root = Console(keyed["root"])
    root.key_test()
    claude.answers = [failure(529, "overloaded_error")]
    root.key_test()
    who = keyed["root"]["email"]
    assert _tested() == [
        (None, who, "ai_key_tested", {"model": SONNET, "ok": True, "ms": MS, "status": "ok"}),
        (None, who, "ai_key_tested", {"model": SONNET, "ok": False, "ms": MS, "status": "overloaded"})]
    assert drafts_stored() == 0


# --- refused before anything left this PC: no test ----------------------------------------------------------
def _nothing_happened(claude, before_day, before_test) -> None:
    assert claude.requests == []
    assert day_row() == before_day and last_test() == before_test and _tested() == []
    assert smoke_cases.call_slots() == (None, None)


def test_the_switch_off_refuses_it(keyed, claude, monkeypatch):
    monkeypatch.setattr(settings, "AI_DRAFTS", False)
    before = last_test()
    r = Console(keyed["root"]).key_test()
    assert (r.status_code, r.json(), "retry-after" in r.headers) == (
        503, {"detail": caps.REFUSALS[caps.OFF].sentence}, False)
    _nothing_happened(claude, None, before)


def test_an_open_breaker_refuses_it_with_its_seconds_left(keyed, claude, clock):
    clock[0] = NOW - timedelta(minutes=1)
    for _ in range(breaker.AFTER):
        breaker.failed(clock[0])
    clock[0] = NOW
    before = last_test()
    r = Console(keyed["root"]).key_test()
    assert (r.status_code, r.headers["retry-after"], r.json()["detail"]) == (
        503, "240", caps.REFUSALS[caps.BREAKER].sentence)
    _nothing_happened(claude, None, before)


def test_the_daily_draft_cap_refuses_it(keyed, claude):
    set_day(drafts=50, cost_=1_000)
    before = last_test()
    r = Console(keyed["root"]).key_test()
    assert (r.status_code, r.json()["detail"]) == (429, caps.REFUSALS[caps.DRAFTS_CAP].sentence)
    assert int(r.headers["retry-after"]) > 0
    _nothing_happened(claude, (50, 1_000, 0), before)


def test_two_calls_in_flight_refuse_a_third(keyed, claude):
    set_provider(call_slot_a_at=NOW, call_slot_b_at=NOW)
    before = last_test()
    r = Console(keyed["root"]).key_test()
    assert (r.status_code, r.headers["retry-after"], r.json()["detail"]) == (
        429, "30", caps.REFUSALS[caps.CALLS_BUSY].sentence)
    assert claude.requests == [] and day_row() is None and _tested() == [] and last_test() == before


def test_no_key_refuses_it(keyed, claude):
    set_provider(api_key=None)
    r = Console(keyed["root"]).key_test()
    assert (r.status_code, r.json()) == (409, {"detail": errors.KINDS[errors.NO_KEY].sentence})
    _nothing_happened(claude, None, (None,) * 5)


def test_a_key_that_cannot_be_read_refuses_it_and_reserves_nothing(keyed, claude):
    """CP-13: "cannot be read with this server's key - enter it again", nothing sent, the day's counts as
    before."""
    cases.under_another_key(made_up_key())
    set_day(drafts=7, cost_=70_000)
    r = Console(keyed["root"]).key_test()
    assert r.status_code == 409, r.text
    assert "cannot be read with this server's key - enter it again" in r.json()["detail"]
    _nothing_happened(claude, (7, 70_000, 0), (None,) * 5)


def test_anthropic_custom_headers_refuse_it(keyed, claude, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_CUSTOM_HEADERS", "x-made-up: 1")
    r = Console(keyed["root"]).key_test()
    assert (r.status_code, r.json()) == (503, {"detail": errors.KINDS[errors.ENVIRONMENT].sentence})
    _nothing_happened(claude, None, (None,) * 5)


def test_every_worker_busy_is_no_test(keyed, claude, monkeypatch):
    """Every worker of claude.py's pool busy until the call's deadline (the kind `busy`, never sent): no test,
    and its draft given back."""
    def never_sent(key, request, **kwargs):
        on_end = kwargs.get("on_end")
        if on_end is not None:
            on_end()
        raise errors.AIError(errors.BUSY)
    from app.ai import claude as claude_call
    monkeypatch.setattr(claude_call, "call", never_sent)
    r = Console(keyed["root"]).key_test()
    assert (r.status_code, r.json()) == (503, {"detail": errors.KINDS[errors.BUSY].sentence})
    assert day_row() == (0, 0, 0) and _tested() == [] and last_test() == (None,) * 5


# --- the corrected key after a wrong one (K-f-4) ------------------------------------------------------------
def test_the_corrected_keys_test_is_not_refused_by_the_wrong_keys_failures(keyed, claude):
    root = Console(keyed["root"])
    claude.answers = [failure(401, "authentication_error")]
    for _ in range(breaker.AFTER):
        assert root.key_test().json()["status"] == "authentication"
    assert root.key_test().status_code == 503                        # the breaker: open
    assert root.put(key=made_up_key(), code=root.code()).status_code == 200
    claude.answers = [message()]
    assert root.key_test().json() == {"ok": True, "ms": MS, "model": SONNET, "status": "ok"}


def test_the_saved_models_test_is_not_refused_by_the_old_models_failures(keyed, claude):
    """K-g-3 (D/c69_adv3_findings.md, N3409): three 404s for a model the key's organisation is not offered;
    the administrator does as the status says and saves another model - its Test is made, not refused 503."""
    root = Console(keyed["root"])
    claude.answers = [failure(404, "not_found_error")]
    for _ in range(breaker.AFTER):
        assert root.key_test().json()["status"] == "not_found"
    assert root.key_test().status_code == 503                        # the breaker: open
    assert root.put(model=OPUS).json()["breaker_open"] is False
    claude.answers = [message(model=OPUS)]
    assert root.key_test().json() == {"ok": True, "ms": MS, "model": OPUS, "status": "ok"}


# --- the key in nothing it writes ---------------------------------------------------------------------------
def test_the_key_is_in_no_answer_audit_detail_or_log_line(keyed, claude, monkeypatch, caplog):
    monkeypatch.setattr(logging.getLogger(LOGGER_NAME), "propagate", True)
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(errors, "_said", {})
    root = Console(keyed["root"])
    for answers in ([message()], [failure(401, "authentication_error")], [timeout],
                    [failure(529, "overloaded_error")]):
        claude.answers = answers
        assert root.key_test().status_code == 200
    cases.under_another_key(keyed["key"])
    assert root.key_test().status_code == 409
    assert root.get().status_code == 200
    answers = "\n".join(f"{r.status_code} {dict(r.headers)} {r.text}" for r in root.answers)
    logged = "\n".join([*(f"{r.name} {r.getMessage()} {r.exc_text or ''}" for r in caplog.records),
                        caplog.text])
    details = repr(audit())
    with base.engine.connect() as c:
        tables = "\n".join(repr(row) for table in inspect(c).get_table_names()
                           for row in c.exec_driver_sql(f'SELECT * FROM "{table}"').all())
    assert caplog.records and len(_tested()) == 4
    assert {name: holds_any(blob, keyed["key"]) for name, blob in (
        ("answers", answers), ("the log", logged), ("the record", details), ("the database", tables))} == {
        "answers": [], "the log": [], "the record": [], "the database": []}


# --- the description ----------------------------------------------------------------------------------------
def test_the_test_call_is_described_with_its_answer_and_refusals():
    spec = app.openapi()
    op = spec["paths"][TEST]["post"]
    out = op["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].rsplit("/", 1)[1]
    schema = spec["components"]["schemas"][out]
    assert set(schema["properties"]) == set(schema["required"]) == {"ok", "ms", "model", "status"}
    assert {"401", "403", "409", "422", "429", "503"} <= set(op["responses"])
