"""Phase 9c, K6 (PLAN_PHASE9C_BUILD.md 5.5's breaker; section 12's row "the caps ... the breaker"; TR-13):
three failures in a row stop Claude's calls for five minutes, as the country lookup's breaker does
(countries/lookup.py `_broke`, `_held`, `_refusal`) - kept in this process, as the lookup's.

* `failed(now)`: a call failed in a way the breaker counts (errors.AIError.counts_in_breaker - every kind that
  was sent); the third in a row opens it for five minutes. `worked()`: a call answered - the count back to
  nought. Once past its five minutes, the next call is tried: a failure opens it again at once (the count is
  still past three), an answer closes it.
* `is_open()`: the one question asked of it (the calls' entry point; the AI provider's status, K3).
  `seconds_left()`: the refusal's Retry-After, whole seconds rounded up, at least one.
* The five minutes are the process's own stopwatch's (time.monotonic), never the PC's clock's, which may be
  put right meanwhile (the final review's SEC-2); `now` only dates the log line.
* Its opening is said in the log once a UTC day at most (as errors.note says each kind).

Every test starts with it closed (the conftest's autouse fixture puts it back - its state is the process's).
The calls through the entry point that open and meet it are test_ai_caps.py's.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone

import pytest

from app.ai import breaker
from app.logging_config import LOGGER_NAME
from app.tests import ai_provider_cases as cases

own_key, clock, install = cases.own_key, cases.clock, cases.install        # the shared fixtures

T = datetime(2026, 12, 19, 14, 0, tzinfo=timezone.utc)
MINUTE = timedelta(minutes=1)
TICK = timedelta(microseconds=1)


@pytest.fixture
def heard(monkeypatch, caplog):
    monkeypatch.setattr(logging.getLogger(LOGGER_NAME), "propagate", True)
    caplog.set_level(logging.DEBUG)
    return caplog


def _said(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == breaker.log.name]


ITS_STOPWATCH = breaker._monotonic               # the breaker's own, before any test stands in for it
STARTED = 1_000.0
stopwatch = [STARTED]                            # the tests': the seconds it shows, STARTED at T


@pytest.fixture(autouse=True)
def _stopwatch_of_the_test(monkeypatch):
    stopwatch[0] = STARTED
    monkeypatch.setattr(breaker, "_monotonic", lambda: stopwatch[0])


def _at(at: datetime) -> None:
    stopwatch[0] = STARTED + (at - T).total_seconds()


def fail(times: int, at: datetime = T) -> None:
    _at(at)
    for _ in range(times):
        breaker.failed(at)


def is_open(at: datetime) -> bool:
    _at(at)
    return breaker.is_open()


def seconds_left(at: datetime) -> int:
    _at(at)
    return breaker.seconds_left()


def test_its_numbers_are_the_plans():
    assert (breaker.AFTER, breaker.FOR) == (3, timedelta(minutes=5))


def test_it_starts_closed():
    assert is_open(T) is False and seconds_left(T) == 0


def test_two_failures_leave_it_closed_the_third_opens_it_for_five_minutes():
    fail(2)
    assert is_open(T) is False
    fail(1)
    assert is_open(T) is True
    assert is_open(T + 5 * MINUTE - TICK) is True
    assert is_open(T + 5 * MINUTE) is False                           # its five minutes are over


def test_the_five_minutes_count_from_the_third_failure():
    fail(2, T)
    fail(1, T + 2 * MINUTE)
    assert is_open(T + 7 * MINUTE - TICK) is True and is_open(T + 7 * MINUTE) is False


def test_an_answer_between_the_failures_starts_the_count_again():
    fail(2)
    breaker.worked()
    fail(2)
    assert is_open(T) is False
    fail(1)
    assert is_open(T) is True


def test_an_answer_closes_it_while_it_is_open():
    fail(3)
    breaker.worked()
    assert is_open(T) is False and seconds_left(T) == 0


def test_past_its_five_minutes_one_more_failure_opens_it_again_at_once():
    fail(3, T)
    later = T + 5 * MINUTE
    assert is_open(later) is False                                     # the next call is tried ...
    fail(1, later)
    assert is_open(later) is True                                      # ... and its failure opens it again
    assert is_open(later + 5 * MINUTE - TICK) is True


def test_past_its_five_minutes_an_answer_closes_it_for_good():
    fail(3, T)
    breaker.worked()
    fail(2, T + 6 * MINUTE)
    assert is_open(T + 6 * MINUTE) is False


def test_its_five_minutes_are_the_stopwatchs_whatever_the_clock_says():
    for wrong in (T + timedelta(days=200), T - timedelta(days=200)):
        breaker.reset()
        for _ in range(3):
            breaker.failed(wrong)                     # the PC's clock, wrong
        assert breaker.is_open() is True and breaker.seconds_left() == 300
        stopwatch[0] += 299.5
        assert breaker.is_open() is True and breaker.seconds_left() == 1
        stopwatch[0] += 0.5
        assert breaker.is_open() is False and breaker.seconds_left() == 0


@pytest.mark.parametrize("shows", [16284.667, 16348.201, 3813.976, 32566.554])
def test_the_seconds_left_are_whole_whatever_the_stopwatch_shows(shows):
    stopwatch[0] = shows                              # shows + 300 - shows may be a hair over 300
    for _ in range(3):
        breaker.failed(T)
    assert breaker.seconds_left() == 300


def test_the_stopwatch_is_the_one_no_clock_moves():
    assert ITS_STOPWATCH is time.monotonic


@pytest.mark.parametrize(("after", "left"), [
    (timedelta(0), 300),
    (timedelta(seconds=0.4), 300),                    # 299.6 s left: rounded up
    (timedelta(seconds=1), 299),
    (5 * MINUTE - timedelta(seconds=0.25), 1),        # a quarter of a second: at least one
])
def test_seconds_left_whole_seconds_rounded_up_at_least_one(after, left):
    fail(3)
    assert seconds_left(T + after) == left


@pytest.mark.parametrize("after", [5 * MINUTE, 6 * MINUTE, timedelta(hours=2)])
def test_seconds_left_when_its_five_minutes_are_over_is_nought(after):
    fail(3)
    assert seconds_left(T + after) == 0


def test_reset_closes_it_and_forgets_the_count():
    fail(2)
    breaker.reset()
    fail(2)
    assert is_open(T) is False


def test_its_opening_is_said_once_a_utc_day(heard):
    fail(3, T)
    fail(1, T + 10 * MINUTE)                          # opened again the same day: not said again
    assert len(_said(heard)) == 1
    assert "three" in _said(heard)[0] and "five minutes" in _said(heard)[0]
    fail(1, T + timedelta(days=1))                    # the next UTC day: said again
    assert len(_said(heard)) == 2


def test_a_failure_that_does_not_open_it_says_nothing(heard):
    fail(2)
    assert _said(heard) == []


def test_the_ai_provider_screen_says_the_breaker_three_failures_opened(install):
    """K3's status asks is_open(now) - "the screen says so" (5.5), with no stand-in for the breaker."""
    console = cases.Console(install["root"])
    assert console.get().json()["breaker_open"] is False
    fail(3, cases.NOW)                                # the status's clock (ai_provider_cases.clock)
    assert console.get().json()["breaker_open"] is True
    breaker.worked()
    assert console.get().json()["breaker_open"] is False
