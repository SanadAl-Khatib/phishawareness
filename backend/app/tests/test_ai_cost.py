"""Phase 9c, K5 (PLAN_PHASE9C_BUILD.md 5.4's cost): a draft's estimated cost, in millionths of a US dollar.

- The price table in code, per million tokens: Claude Opus 5.5 and 5.6 $4 / $20, Claude Sonnet 5.5 and 5.6
  $2 / $10 (the 5.6 models' overview pages, read 22 Dec 2026 - F-a, N3541), and the other models a "default"
  fallback may serve - Claude Opus 4.8 and Claude Opus 5 $5 / $25, Claude Sonnet 5 $2 / $10 (the claude-api
  reference's table agrees). $X per million tokens is X millionths of a dollar a token, so every cost is a
  whole number.
- A model not in the table is priced at the table's highest rates ($5 / $25) and said once a (UTC) day.
- A draft's cost is the sum over `usage.iterations`, each attempt at its own model's rates: a `message` entry
  at the model it names, else the model asked; a `fallback_message` entry at the model that served it - the
  top-level `usage` covers only the attempt that served. Without iterations: the top-level usage, at the
  model that served.
- Cache reads at the input rate, cache writes at twice it - never under the bill (N3306).

Every expected figure is worked out by hand in the test's own comment. The usage objects are built the way
the SDK builds an answer's (its lenient construct_type: a field the API leaves out is None).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

import pytest
from anthropic._models import construct_type
from anthropic.types.beta import BetaUsage

from app.ai import cost, provider
from app.logging_config import LOGGER_NAME

DAY = datetime(2026, 12, 19, 9, 30, tzinfo=timezone.utc)
OPUS, SONNET = "claude-opus-5-5", "claude-sonnet-5-5"


def usage(**fields) -> BetaUsage:
    return construct_type(type_=BetaUsage, value=fields)


def entry(type_: str = "message", input_tokens: int = 0, output_tokens: int = 0, **more) -> dict:
    return {"type": type_, "input_tokens": input_tokens, "output_tokens": output_tokens, **more}


@pytest.fixture
def lines(monkeypatch, caplog):
    """The log lines of app.ai.cost (its unknown models said afresh in this test)."""
    monkeypatch.setattr(cost, "_unknown_said", {})
    monkeypatch.setattr(logging.getLogger(LOGGER_NAME), "propagate", True)
    caplog.set_level(logging.DEBUG)
    return lambda: [r.getMessage() for r in caplog.records if r.name.endswith(".cost")]


# --- the table --------------------------------------------------------------------------------------------
@pytest.mark.parametrize("model, input_rate, output_rate", [
    ("claude-opus-5-5", 4, 20), ("claude-sonnet-5-5", 2, 10),
    ("claude-opus-5-6", 4, 20), ("claude-sonnet-5-6", 2, 10),
    ("claude-opus-4-8", 5, 25), ("claude-opus-5", 5, 25), ("claude-sonnet-5", 2, 10),
])
def test_the_price_table(model, input_rate, output_rate, lines):
    assert cost.price(model) == cost.Price(input_rate, output_rate)
    assert lines() == []                                     # a known model is never said


def test_the_tables_highest_rates():
    assert cost.HIGHEST == cost.Price(5, 25)


@pytest.mark.parametrize("model, expected", [
    (OPUS, 44_000),                  # 1,000 x 4 + 2,000 x 20
    (SONNET, 22_000),                # 1,000 x 2 + 2,000 x 10
    ("claude-opus-4-8", 55_000),     # 1,000 x 5 + 2,000 x 25
    ("claude-opus-5", 55_000),
    ("claude-sonnet-5", 22_000),
])
def test_an_attempts_cost(model, expected):
    assert cost.attempt_cost(cost.Attempt("message", model, 1_000, 2_000)) == expected


def test_cache_reads_at_the_input_rate_and_cache_writes_at_twice_it():
    # 100 x 4 + 1,000 read x 4 + 500 written x 8 + 10 out x 20 = 400 + 4,000 + 4,000 + 200
    attempt = cost.Attempt("message", OPUS, 100, 10, cache_creation_input_tokens=500,
                           cache_read_input_tokens=1_000)
    assert cost.attempt_cost(attempt) == 8_600


# the models each offered one may fall back to (platform.claude.com, "Fallback models" - Permitted fallback
# models, read 22 Dec 2026): "default" serves one of them, whichever the refusal's category names
FALLBACKS = {"claude-opus-5-6": ("claude-opus-5-5", "claude-opus-5", "claude-opus-4-8"),
             "claude-opus-5-5": ("claude-opus-5", "claude-opus-4-8"),
             "claude-sonnet-5-6": ("claude-sonnet-5-5", "claude-sonnet-5"),
             "claude-sonnet-5-5": ("claude-sonnet-5",)}


def test_every_model_a_fallback_may_serve_has_a_price_of_its_own():
    assert set(FALLBACKS) == {model for model, _ in provider.MODELS}
    assert {name for names in FALLBACKS.values() for name in names} | set(FALLBACKS) == set(cost.PRICES)


@pytest.mark.parametrize("asked, served", [(a, b) for a, names in FALLBACKS.items() for b in names])
def test_the_worst_case_reserved_covers_each_model_and_its_rescue(asked, served):
    """One attempt that uses all it may: the asked model writes its whole max_tokens (thinking is part of it),
    declines, and the fallback - reading the request and that partial - writes its own whole max_tokens."""
    size, most = 12_000, 8_000
    first, rescue = cost.PRICES[asked], cost.PRICES[served]
    prompt = size + 2_000                                                # a token a byte, and the framing
    spent = (prompt * first.input + most * first.output
             + (prompt + most) * rescue.input + most * rescue.output)
    assert spent <= cost.worst_case(size, max_tokens=most, attempts=1, fallback=True).call


# --- a model not in the table -----------------------------------------------------------------------------
def test_a_model_not_in_the_table_is_priced_at_the_highest_rates(lines):
    # 1,000 x 5 + 2,000 x 25, whatever the model's own price may be
    assert cost.attempt_cost(cost.Attempt("message", "claude-not-yet-0", 1_000, 2_000), now=DAY) == 55_000
    assert cost.price("", now=DAY) == cost.HIGHEST


def test_a_model_not_in_the_table_is_said_once_a_utc_day(lines):
    cost.price("claude-not-yet-0", now=DAY)
    cost.price("claude-not-yet-0", now=DAY + timedelta(hours=10))
    assert len(lines()) == 1 and "claude-not-yet-0" in lines()[0]
    cost.price("claude-not-yet-1", now=DAY + timedelta(hours=11))           # another model: its own line
    assert len(lines()) == 2
    cost.price("claude-not-yet-0", now=DAY + timedelta(days=1))             # the next UTC day
    assert len(lines()) == 3


def test_the_unknown_models_name_is_said_safely(lines):
    cost.price("claude" + chr(10) + "INFO forged" + "x" * 200, now=DAY)
    (line,) = lines()
    assert chr(10) not in line and "x" * 100 not in line


# --- the sum over the iterations --------------------------------------------------------------------------
def test_a_rescued_draft_is_priced_over_both_attempts():
    # the declined attempt, a `message` entry with no model: the model asked, 1,200 x 4 = 4,800;
    # the fallback that served, at its own model: 1,200 x 5 + 900 x 25 = 6,000 + 22,500 = 28,500
    served = usage(input_tokens=1_200, output_tokens=900, iterations=[
        entry("message", 1_200, 0),
        entry("fallback_message", 1_200, 900, model="claude-opus-4-8")])
    attempts = cost.attempts(served, model_asked=OPUS, model_served="claude-opus-4-8")
    assert attempts == (cost.Attempt("message", OPUS, 1_200, 0),
                        cost.Attempt("fallback_message", "claude-opus-4-8", 1_200, 900))
    assert cost.total(attempts) == 33_300


def test_a_fallback_entry_without_its_model_is_priced_at_the_model_that_served():
    # the API names it; else the model that served: 1,000 x 5 + 400 x 25 (not 1,000 x 4 + 400 x 20)
    served = usage(input_tokens=1_000, output_tokens=400, iterations=[entry("fallback_message", 1_000, 400)])
    attempts = cost.attempts(served, model_asked=OPUS, model_served="claude-opus-4-8")
    assert attempts == (cost.Attempt("fallback_message", "claude-opus-4-8", 1_000, 400),)
    assert cost.total(attempts) == 15_000


def test_an_entry_that_names_its_model_is_priced_at_it():
    # a declined hop of a chain on Claude Sonnet 5: 1,000 x 2 + 100 x 10 = 3,000; then Claude Opus 5 served:
    # 1,000 x 5 + 400 x 25 = 15,000
    served = usage(input_tokens=1_000, output_tokens=400, iterations=[
        entry("message", 1_000, 100, model="claude-sonnet-5"),
        entry("fallback_message", 1_000, 400, model="claude-opus-5")])
    assert cost.total(cost.attempts(served, model_asked=OPUS, model_served="claude-opus-5")) == 18_000


def test_without_iterations_the_top_level_usage_at_the_model_that_served():
    # 300 x 2 + 700 x 10 (Claude Sonnet 5.5 served; the top level covers the attempt that served)
    for iterations in (None, []):
        served = usage(input_tokens=300, output_tokens=700, iterations=iterations)
        attempts = cost.attempts(served, model_asked=OPUS, model_served=SONNET)
        assert attempts == (cost.Attempt("message", SONNET, 300, 700),)
        assert cost.total(attempts) == 7_600


def test_the_top_level_counts_are_never_added_to_the_iterations():
    # top level 5,000 / 5,000 (the serving attempt again): only the iterations count - 100 x 4 + 50 x 20
    served = usage(input_tokens=5_000, output_tokens=5_000, iterations=[entry("message", 100, 50)])
    assert cost.total(cost.attempts(served, model_asked=OPUS, model_served=OPUS)) == 1_400


def test_a_count_the_api_leaves_out_is_none_and_counts_nothing():
    served = usage(input_tokens=10, output_tokens=None, iterations=[{"type": "message", "input_tokens": 10}])
    found = cost.attempts(served, model_asked=OPUS, model_served=OPUS)
    assert found == (cost.Attempt("message", OPUS, 10, 0),)


def test_an_entry_of_another_type_is_priced_too():
    # a compaction entry's tokens are not in the top level, but billed: 2,000 x 4 + 300 x 20 = 14,000, then
    # the message 100 x 4 = 400
    served = usage(input_tokens=100, output_tokens=0, iterations=[
        entry("compaction", 2_000, 300), entry("message", 100, 0)])
    assert cost.total(cost.attempts(served, model_asked=OPUS, model_served=OPUS)) == 14_400


def test_cache_tokens_are_read_from_each_entry():
    # 10 x 4 + 20 read x 4 + 30 written x 8 + 5 x 20 = 40 + 80 + 240 + 100
    served = usage(input_tokens=10, output_tokens=5, iterations=[
        entry("message", 10, 5, cache_read_input_tokens=20, cache_creation_input_tokens=30)])
    (attempt,) = cost.attempts(served, model_asked=OPUS, model_served=OPUS)
    assert (attempt.cache_read_input_tokens, attempt.cache_creation_input_tokens) == (20, 30)
    assert cost.attempt_cost(attempt) == 460


def test_an_attempt_as_stored():
    attempt = cost.Attempt("fallback_message", "claude-opus-4-8", 1, 2, 3, 4)
    assert attempt.as_dict() == {"type": "fallback_message", "model": "claude-opus-4-8", "input_tokens": 1,
                                 "output_tokens": 2, "cache_creation_input_tokens": 3,
                                 "cache_read_input_tokens": 4}
