"""Phase 9c, K7 (PLAN_PHASE9C_BUILD.md 5.6; decision 38's smoke call, N3104; section 12's rows "the key ... a
sample draft under an unreadable key says so" and "the Test call and the run's steps audited"; decision 15;
CP-13, SR-10; N3376, N3377): POST /api/v1/ai-provider/sample - one draft through the client's own draft code
on a FIXED made-up context, with the saved model or one named.

* The super administrator only (every other role 403, no session 401), by cookie with the session's
  CSRF value; the body `{model?, use?}` - the model one of those offered, `use` "claude" (the default) or
  "simulated".
* The request: the client's own draft request (claude.draft_request - the system prompt for Tier 2
  credential_harvest, the data block, the answer's schema, effort low, the fallback beta and
  `fallbacks: "default"`) on the fixed context - a fictional organisation and event in the code (every text
  unchanged by the output gate, no digit; nothing of the install's organisations).
* Through the caps' one entry point: one draft and its worst case reserved (8,000 max_tokens, the fallback,
  two attempts), settled to the measured cost.
* Answers 5.6's shape exactly - `{provider, model_asked, model_served?, draft: Draft?, usage: [{type, model,
  input_tokens, output_tokens}], cost_micro_usd, ms, stop_reason?, refusal_category?, error_kind?}`, Draft
  the gated fields with red_flags [] when none - plus `label` (N3376): "Simulated - not written by Claude"
  when the simulated provider wrote it, else null. A refusal, a stop, a draft the gate refused and a failed
  call are answers too (their draft null).
* `use` "simulated": the simulated provider's Tier 2 credential_harvest draft - nothing read, reserved or
  sent, also with AI_DRAFTS off, no key or the breaker open: offered by name, never silently (decision 15).
* Stores nothing but the day's counts and its record - `ai_sample_drafted` with the provider, the models, the
  status, the cost, the time, the kind and the category (tenant_id NULL): no draft row, no last test.
* Refused before anything left this PC, nothing sent, reserved or recorded (N3377): the switch, the breaker,
  the dollar cap, two calls in flight, no key, a key this server cannot read (CP-13), every worker busy.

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
from app.ai import breaker, caps, errors, gate, prompt, schema, simulated, smoke
from app.ai import claude as claude_call
from app.config import settings
from app.logging_config import LOGGER_NAME
from app.main import app
from app.tests import ai_provider_cases as cases
from app.tests import ai_smoke_cases as smoke_cases
from app.tests.accounts import sign_in
from app.tests.ai_provider_cases import (
    NOW,
    OPUS,
    OPUS_56,
    SAMPLE,
    SONNET,
    SONNET_56,
    Console,
    audit,
    holds_any,
    made_up_key,
)
from app.tests.ai_smoke_cases import (
    ANSWER,
    MEASURED,
    MS,
    USAGE,
    day_row,
    drafts_stored,
    failure,
    last_test,
    message,
    set_day,
    set_provider,
    worst,
)

own_key, clock, install = cases.own_key, cases.clock, cases.install                 # the shared fixtures
claude, same_clock, stopwatch, keyed = (smoke_cases.claude, smoke_cases.same_clock, smoke_cases.stopwatch,
                                        smoke_cases.keyed)

FIELDS = {"provider", "model_asked", "model_served", "draft", "usage", "cost_micro_usd", "ms", "stop_reason",
          "refusal_category", "error_kind", "label"}
DRAFT = {"subject", "sender_role", "greeting", "paragraphs", "button_label", "sign_off", "red_flags"}
BETA = "server-side-fallback-2026-07-01"
LABEL = "Simulated - not written by Claude"


def _built() -> prompt.Prompt:
    return prompt.build(smoke.SAMPLE)


def _worst() -> int:
    return worst(_built().size, max_tokens=8000, fallback=True)


def _sampled() -> list:
    return audit("ai_sample_drafted")


def _texts(context: prompt.Context) -> list[str]:
    event_texts = [t for e in context.events for t in (e.title, e.description, *e.tags)]
    return [context.org_name, context.industry, context.language, context.department, *event_texts]


# --- the fixed context --------------------------------------------------------------------------------------
def test_the_fixed_context_is_made_up_and_passes_the_output_gate():
    c = smoke.SAMPLE
    assert (c.org_name, c.industry, c.language, c.department, c.tier, c.vector) == (
        "Example Training Organisation", "Logistics", "en", "Finance", 2, "credential_harvest")
    assert [(e.title, e.description, e.tags, e.day) for e in c.events] == [
        ("Move to a new staff portal",
         "Next month the staff portal moves to a new system, and everyone signs in to it again once.",
         ("staff portal", "change"), None)]
    for text_ in _texts(c):
        assert gate.clean(text_) == text_, text_                        # the gate takes nothing from it
        assert not any(ch.isdigit() for ch in text_), text_              # no number
    assert all(ch.isascii() for t in _texts(c) for ch in t)


# --- who may draw one ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("who", ["boss", "op", "viewer"])
def test_every_role_but_the_super_administrator_is_refused(keyed, claude, who):
    r = Console(keyed[who]).sample()
    assert r.status_code == 403 and set(r.json()) == {"detail"}, r.text
    assert claude.requests == [] and day_row() is None and _sampled() == []


def test_a_request_with_no_session_is_refused_as_signed_out(keyed, claude):
    r = TestClient(app).post(SAMPLE, json={})
    assert (r.status_code, r.json()["code"]) == (401, "signed_out")
    assert claude.requests == []


def test_by_cookie_a_sample_needs_the_sessions_csrf_value(keyed, claude):
    browser = TestClient(app)
    sign_in(browser, keyed["root"]["email"], keyed["root"]["password"])
    r = browser.post(SAMPLE, json={})
    assert r.status_code == 403 and "csrf" in r.json()["detail"].lower()
    assert claude.requests == [] and day_row() is None
    r = browser.post(SAMPLE, json={}, headers={"X-CSRF-Token": browser.cookies["pa_csrf"]})
    assert r.status_code == 200 and r.json()["provider"] == "anthropic", r.text


@pytest.mark.parametrize("body", [{"model": "claude-haiku-5-5"}, {"model": "claude-opus-4-8"},
                                  {"model": ""}, {"use": "kept"}, {"use": None}, {"x": 1}],
                         ids=["haiku", "a fallback's model", "empty", "another use", "a null use", "a field"])
def test_a_body_not_as_described_is_refused(keyed, claude, body):
    r = Console(keyed["root"]).sample(**body)
    assert r.status_code == 422, r.text
    assert claude.requests == [] and day_row() is None


# --- Claude's draft -----------------------------------------------------------------------------------------
def test_a_ready_draft_and_the_answers_fields(keyed, claude):
    r = Console(keyed["root"]).sample()
    assert r.status_code == 200, r.text
    j = r.json()
    assert set(j) == FIELDS and set(j["draft"]) == DRAFT
    assert j == {"provider": "anthropic", "model_asked": SONNET, "model_served": SONNET,
                 "draft": {**ANSWER, "red_flags": []},
                 "usage": [{"type": "message", "model": SONNET, **USAGE}],
                 "cost_micro_usd": MEASURED[SONNET], "ms": MS, "stop_reason": "end_turn",
                 "refusal_category": None, "error_kind": None, "label": None}
    assert [type(j[k]) for k in ("cost_micro_usd", "ms")] == [int, int]


def test_the_request_is_the_clients_own_draft_on_the_fixed_context(keyed, claude):
    Console(keyed["root"]).sample()
    built = _built()
    assert claude.bodies == [{
        "model": SONNET, "max_tokens": 8000, "system": prompt.system_prompt(2, "credential_harvest"),
        "messages": [{"role": "user", "content": prompt.data_block(smoke.SAMPLE)}],
        "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": schema.SCHEMA}},
        "fallbacks": "default"}]
    assert built.user == prompt.data_block(smoke.SAMPLE)
    sent = claude.requests[0]
    assert sent.headers.get_list("anthropic-beta") == [BETA]
    assert (sent.headers["authorization"], "x-api-key" in sent.headers) == (f"Bearer {keyed['key']}", False)
    assert "Northwind" not in sent.content.decode() and "Southwind" not in sent.content.decode()


@pytest.mark.parametrize(("saved", "named", "asked"), [(SONNET, None, SONNET), (OPUS, None, OPUS),
                                                       (SONNET, OPUS, OPUS), (OPUS, SONNET, SONNET),
                                                       (SONNET, SONNET_56, SONNET_56),
                                                       (SONNET, OPUS_56, OPUS_56),
                                                       (SONNET_56, None, SONNET_56),
                                                       (OPUS_56, None, OPUS_56)])
def test_the_model_is_the_one_named_else_the_saved_one(keyed, claude, saved, named, asked):
    set_provider(model=saved)
    claude.answers = [message(model=asked)]
    r = Console(keyed["root"]).sample(**({} if named is None else {"model": named}))
    assert claude.bodies[0]["model"] == asked
    assert (r.json()["model_asked"], r.json()["cost_micro_usd"]) == (asked, MEASURED[asked])


def test_it_is_counted_in_the_caps_like_a_draft(keyed, claude):
    seen = []
    claude.during = lambda: seen.append((day_row(), smoke_cases.call_slots()))
    Console(keyed["root"]).sample()
    assert seen == [((1, 0, _worst()), (NOW, None))]
    assert day_row() == (1, MEASURED[SONNET], 0)
    assert smoke_cases.call_slots() == (None, None)


def test_red_flags_given_are_kept(keyed, claude):
    flags = ["An unexpected request to sign in.", "A deadline that leaves little time."]
    claude.answers = [message(content={**ANSWER, "red_flags": flags})]
    assert Console(keyed["root"]).sample().json()["draft"]["red_flags"] == flags


@pytest.mark.parametrize(("answer", "status_fields"), [
    (message(stop="refusal", stop_details={"type": "refusal", "category": "cyber"}),
     {"stop_reason": "refusal", "refusal_category": "cyber", "error_kind": None}),
    (message(stop="max_tokens"), {"stop_reason": "max_tokens", "refusal_category": None,
                                  "error_kind": "max_tokens"}),
], ids=["a refusal", "stopped at max_tokens"])
def test_an_answer_that_is_no_draft_is_answered_with_its_reason(keyed, claude, answer, status_fields):
    claude.answers = [answer]
    j = Console(keyed["root"]).sample().json()
    assert {k: j[k] for k in status_fields} == status_fields
    assert (j["draft"], j["provider"], j["label"], j["cost_micro_usd"]) == (None, "anthropic", None,
                                                                            MEASURED[SONNET])


def test_a_draft_the_output_gate_refuses_is_answered_with_the_rules_name(keyed, claude):
    content = {**ANSWER, "button_label": "https://evil.example"}
    with pytest.raises(gate.GateFailed) as failed:
        gate.check(content)                                            # the gate's own word for it
    claude.answers = [message(content=content)]
    j = Console(keyed["root"]).sample().json()
    assert (j["draft"], j["error_kind"], j["stop_reason"]) == (None, failed.value.kind, "end_turn")


def test_a_failed_call_is_answered_with_its_kind_and_keeps_its_whole_reservation(keyed, claude):
    claude.answers = [failure(529, "overloaded_error")]
    j = Console(keyed["root"]).sample().json()
    assert j == {"provider": "anthropic", "model_asked": SONNET, "model_served": None, "draft": None,
                 "usage": [], "cost_micro_usd": 0, "ms": MS, "stop_reason": None, "refusal_category": None,
                 "error_kind": "overloaded", "label": None}
    assert len(claude.requests) == 2 and day_row() == (1, _worst(), 0)


def test_a_rescued_draft_says_both_attempts_and_the_model_that_served(keyed, claude):
    usage = {**USAGE, "iterations": [
        {"type": "message", "model": SONNET, "input_tokens": 1_000, "output_tokens": 50},
        {"type": "fallback_message", "model": "claude-opus-4-8", "input_tokens": 1_000,
         "output_tokens": 500}]}
    claude.answers = [message(model="claude-opus-4-8", usage=usage)]
    j = Console(keyed["root"]).sample().json()
    assert j["usage"] == [
        {"type": "message", "model": SONNET, "input_tokens": 1_000, "output_tokens": 50},
        {"type": "fallback_message", "model": "claude-opus-4-8", "input_tokens": 1_000,
         "output_tokens": 500}]
    assert (j["model_served"], j["cost_micro_usd"]) == ("claude-opus-4-8",
                                                        (1_000 * 2 + 50 * 10) + (1_000 * 5 + 500 * 25))


# --- the simulated provider, by name (decision 15, N3376) ---------------------------------------------------
def test_the_simulated_draft_is_labelled_and_sends_reserves_and_reads_nothing(keyed, claude, monkeypatch):
    monkeypatch.setattr(settings, "AI_DRAFTS", False)                  # off, no key, the breaker open:
    set_provider(api_key=None)                                         # the simulated draft all the same
    for _ in range(breaker.AFTER):
        breaker.failed(NOW)
    r = Console(keyed["root"]).sample(use="simulated", model=OPUS)
    assert r.status_code == 200, r.text
    # K-g-4 (N3376 amended): the simulated provider is asked no model - a model named is let be, none told
    assert r.json() == {"provider": "simulated", "model_asked": None, "model_served": None,
                        "draft": dict(simulated.ANSWERS[(2, "credential_harvest")]), "usage": [],
                        "cost_micro_usd": 0, "ms": MS, "stop_reason": None, "refusal_category": None,
                        "error_kind": None, "label": LABEL}
    assert LABEL == simulated.LABEL
    assert claude.requests == [] and day_row() is None and drafts_stored() == 0


def test_claudes_draft_is_never_labelled_simulated(keyed, claude):
    claude.answers = [failure(401, "authentication_error")]
    j = Console(keyed["root"]).sample().json()
    assert (j["provider"], j["label"], j["draft"]) == ("anthropic", None, None)


# --- what it stores -----------------------------------------------------------------------------------------
def test_it_stores_nothing_but_the_days_counts_and_its_record(keyed, claude):
    root = Console(keyed["root"])
    root.sample()
    claude.answers = [failure(529, "overloaded_error")]
    root.sample(model=OPUS)
    root.sample(use="simulated")
    who = keyed["root"]["email"]
    assert _sampled() == [
        (None, who, "ai_sample_drafted", {
            "provider": "anthropic", "model_asked": SONNET, "model_served": SONNET, "status": "ready",
            "cost_micro_usd": MEASURED[SONNET], "ms": MS, "error_kind": None, "refusal_category": None}),
        (None, who, "ai_sample_drafted", {
            "provider": "anthropic", "model_asked": OPUS, "model_served": None, "status": "failed",
            "cost_micro_usd": 0, "ms": MS, "error_kind": "overloaded", "refusal_category": None}),
        (None, who, "ai_sample_drafted", {
            "provider": "simulated", "model_asked": None, "model_served": None, "status": "ready",
            "cost_micro_usd": 0, "ms": MS, "error_kind": None, "refusal_category": None})]
    assert drafts_stored() == 0 and last_test() == (None,) * 5
    assert audit("ai_key_tested") == []


# --- refused before anything left this PC -------------------------------------------------------------------
def _nothing_happened(claude, before_day) -> None:
    assert claude.requests == [] and day_row() == before_day and _sampled() == [] and drafts_stored() == 0


def test_the_switch_off_refuses_claudes_draft(keyed, claude, monkeypatch):
    monkeypatch.setattr(settings, "AI_DRAFTS", False)
    r = Console(keyed["root"]).sample()
    assert (r.status_code, r.json()) == (503, {"detail": caps.REFUSALS[caps.OFF].sentence})
    _nothing_happened(claude, None)


def test_an_open_breaker_refuses_claudes_draft(keyed, claude, clock):
    clock[0] = NOW - timedelta(minutes=2)
    for _ in range(breaker.AFTER):
        breaker.failed(clock[0])
    clock[0] = NOW
    r = Console(keyed["root"]).sample()
    assert (r.status_code, r.headers["retry-after"]) == (503, "180")
    _nothing_happened(claude, None)


def test_the_dollar_cap_refuses_it(keyed, claude):
    set_day(drafts=3, cost_=500 * 10_000 - _worst() + 1)
    r = Console(keyed["root"]).sample()
    assert (r.status_code, r.json()["detail"]) == (429, caps.REFUSALS[caps.COST_CAP].sentence)
    _nothing_happened(claude, (3, 500 * 10_000 - _worst() + 1, 0))


def test_two_calls_in_flight_refuse_a_third(keyed, claude):
    set_provider(call_slot_a_at=NOW, call_slot_b_at=NOW)
    r = Console(keyed["root"]).sample()
    assert (r.status_code, r.headers["retry-after"]) == (429, "30")
    _nothing_happened(claude, None)


def test_no_key_refuses_claudes_draft(keyed, claude):
    set_provider(api_key=None)
    r = Console(keyed["root"]).sample()
    assert (r.status_code, r.json()) == (409, {"detail": errors.KINDS[errors.NO_KEY].sentence})
    _nothing_happened(claude, None)


def test_a_key_that_cannot_be_read_refuses_it_and_reserves_nothing(keyed, claude):
    """CP-13: "cannot be read with this server's key - enter it again", nothing sent, the day's counts as
    before."""
    cases.under_another_key(made_up_key())
    set_day(drafts=7, cost_=70_000)
    r = Console(keyed["root"]).sample()
    assert r.status_code == 409 and "cannot be read with this server's key - enter it again" in r.text
    _nothing_happened(claude, (7, 70_000, 0))


def test_every_worker_busy_refuses_it_and_gives_its_draft_back(keyed, claude, monkeypatch):
    def never_sent(key, request, **kwargs):
        on_end = kwargs.get("on_end")
        if on_end is not None:
            on_end()
        raise errors.AIError(errors.BUSY)
    monkeypatch.setattr(claude_call, "call", never_sent)
    r = Console(keyed["root"]).sample()
    assert (r.status_code, r.json()) == (503, {"detail": errors.KINDS[errors.BUSY].sentence})
    _nothing_happened(claude, (0, 0, 0))


# --- the key in nothing it writes ---------------------------------------------------------------------------
def test_the_key_is_in_no_answer_audit_detail_or_log_line(keyed, claude, monkeypatch, caplog):
    monkeypatch.setattr(logging.getLogger(LOGGER_NAME), "propagate", True)
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(errors, "_said", {})
    root = Console(keyed["root"])
    for answers in ([message()], [failure(401, "authentication_error")],
                    [message(stop="refusal", stop_details={"type": "refusal", "category": "cyber"})],
                    [failure(529, "overloaded_error")]):
        claude.answers = answers
        assert root.sample().status_code == 200
    assert root.sample(use="simulated").status_code == 200
    cases.under_another_key(keyed["key"])
    assert root.sample().status_code == 409
    answers = "\n".join(f"{r.status_code} {dict(r.headers)} {r.text}" for r in root.answers)
    logged = "\n".join([*(f"{r.name} {r.getMessage()} {r.exc_text or ''}" for r in caplog.records),
                        caplog.text])
    with base.engine.connect() as c:
        tables = "\n".join(repr(row) for table in inspect(c).get_table_names()
                           for row in c.exec_driver_sql(f'SELECT * FROM "{table}"').all())
    assert caplog.records and len(_sampled()) == 5
    assert {name: holds_any(blob, keyed["key"]) for name, blob in (
        ("answers", answers), ("the log", logged), ("the record", repr(audit())),
        ("the database", tables))} == {
        "answers": [], "the log": [], "the record": [], "the database": []}


# --- the description ----------------------------------------------------------------------------------------
def test_the_sample_is_described_with_its_answer_and_refusals():
    spec = app.openapi()
    op = spec["paths"][SAMPLE]["post"]
    out = op["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].rsplit("/", 1)[1]
    props = spec["components"]["schemas"][out]["properties"]
    assert set(props) == set(spec["components"]["schemas"][out]["required"]) == FIELDS
    draft = json.dumps(props["draft"])
    assert "DraftOut" in draft
    assert set(spec["components"]["schemas"]["DraftOut"]["properties"]) == DRAFT
    assert {"401", "403", "409", "422", "429", "503"} <= set(op["responses"])
