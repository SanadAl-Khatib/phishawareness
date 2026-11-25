"""The lookup counts "could not be asked" by its ASKERS, not by its questions (Phase 7b, the final review's
FS-1: FX125, N636). The twin of the other app's app/tests/test_lookup_counts_by_the_asker.py - the same
text byte for byte.

An asker that says its count is kept elsewhere (`counted`) never counts: neither when its question is
refused unsent nor when the question it started goes out and brings no answer. Every other asker counts
ONCE when its question brings no answer - refused at the start, or failed in the worker (the service, the
day's cap met at the reservation, the database, a bug) - also when it JOINED a question in flight that
another asker started; two counting askers of one failed question count two. Written in two steps: the
askers so far before the question leaves the questions in flight (whatever waits for it, or is called back,
sees the count), one that joined while that was written where it leaves - either counted with it or
starting anew, never lost between the two. Nothing is written for a question that brought an answer, or
whose askers all count elsewhere. Only the opener (the outermost I/O), the clock and the module's database
are played - test_country_lookup's `service`."""
from __future__ import annotations

import threading
import time

import pytest
from sqlalchemy.exc import OperationalError

from app.config import settings
from app.countries import lookup
from app.tests import test_country_lookup as twin
from app.tests.test_country_lookup import ADDRESS, NETWORK, _counts, _drain

service = twin.service                                 # its fixture
DOWN = OSError("the service cannot be reached")


def _sent(service, n=1, seconds=10):
    """The worker has sent `n` questions (each held at the gate, when there is one)."""
    deadline = time.monotonic() + seconds
    while len(service.fake.requests) < n:
        assert time.monotonic() < deadline, "not sent"
        time.sleep(0.01)


def _writes(monkeypatch, then=None) -> list:
    """Each count the worker writes: (how many, was the question still in flight) - `then()` first."""
    seen, real = [], lookup._not_asked

    def write(day, n=1):
        if then is not None:
            then()
        seen.append((n, NETWORK in lookup._in_flight))
        real(day, n)
    monkeypatch.setattr(lookup, "_not_asked", write)
    return seen


@pytest.mark.parametrize("counted, n", [(False, 1), (True, 0)])
def test_a_question_that_goes_out_and_fails_counts_by_its_asker(service, counted, n):
    service.fake.answers = [DOWN]
    assert lookup.wait(ADDRESS, 2, counted=counted) is None
    assert _counts(service) == (1, n)              # sent - and counted before its waiter was let go


@pytest.mark.parametrize("starter, joiner, n", [(False, False, 2), (False, True, 1), (True, False, 1),
                                                 (True, True, 0)])
def test_each_counting_asker_of_a_failed_question_counts_once(service, starter, joiner, n):
    service.fake.gate, service.fake.answers, got = threading.Event(), [DOWN], []
    lookup.ask(ADDRESS, got.append, counted=starter)
    _sent(service)                                 # out, held at the service
    assert lookup.ask(ADDRESS, got.append, counted=joiner)        # it joins the question in flight
    service.fake.gate.set()
    _drain()
    assert got == [None, None] and len(service.fake.requests) == 1 and _counts(service) == (1, n)


def _capped(service, monkeypatch):
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_DAILY_MAX", 0)    # met at the question's reservation


def _no_database(service, monkeypatch):
    def broken(day):
        raise OperationalError("UPDATE", {}, Exception("disk I/O error"))
    monkeypatch.setattr(lookup, "_reserve", broken)


def _a_bug(service, monkeypatch):
    service.fake.answers = [AttributeError("a bug of ours")]


@pytest.mark.parametrize("why", [_capped, _no_database, _a_bug],
                         ids=["the day's cap at the reservation", "a database error", "a bug"])
@pytest.mark.parametrize("counted, n", [(False, 1), (True, 0)])
def test_every_kind_of_no_answer_in_the_worker_counts_by_its_asker(service, monkeypatch, why, counted, n):
    why(service, monkeypatch)
    assert lookup.ask(ADDRESS, counted=counted)    # it passed the start: the worker found no answer
    _drain()
    assert _counts(service)[1] == n


def test_two_counting_askers_may_be_the_days_first_count(service, monkeypatch):
    """The day has no row yet: the question's reservation met the day's cap, so it took no place."""
    gate = threading.Event()
    monkeypatch.setattr(lookup, "_reserve", lambda day: gate.wait(10) and False)
    lookup.ask(ADDRESS, counted=False)
    assert lookup.ask(ADDRESS, counted=False)      # it joins the question held at its reservation
    gate.set()
    _drain()
    assert _counts(service) == (0, 2)


@pytest.mark.parametrize("counted, n", [(False, 1), (True, 0)])
def test_a_refusal_at_the_start_counts_by_its_asker(service, monkeypatch, counted, n):
    monkeypatch.setattr(lookup, "_open_until", lookup._now() + lookup.BREAKER_FOR)
    assert not lookup.ask(ADDRESS, counted=counted)
    _drain()
    assert _counts(service) == (0, n)


def test_the_count_is_written_before_the_question_leaves(service, monkeypatch):
    """So what waits for the questions in flight to end - a test's settling, a caller - finds it written."""
    service.fake.answers = [DOWN]
    writes = _writes(monkeypatch)
    lookup.ask(ADDRESS)
    _drain()
    assert writes == [(1, True)] and _counts(service) == (1, 1)


def test_an_asker_that_joins_while_the_count_is_written_counts_too(service, monkeypatch):
    service.fake.answers, joined = [DOWN], []
    writes = _writes(monkeypatch, then=lambda: joined or joined.append(lookup.ask(ADDRESS, counted=False)))
    lookup.ask(ADDRESS, counted=False)
    _drain()
    assert joined == [True]                        # it joined the question still in flight ...
    assert writes == [(1, True), (1, False)]       # ... and was counted where the question left
    assert len(service.fake.requests) == 1 and _counts(service) == (1, 2)


def test_an_asker_after_the_question_left_starts_a_new_one(service):
    service.fake.answers = [DOWN]
    lookup.ask(ADDRESS, counted=True)
    _drain()
    lookup.ask(ADDRESS, counted=False)
    _drain()
    assert len(service.fake.requests) == 2 and _counts(service) == (2, 1)


def test_an_answered_question_writes_no_count_whoever_asked(service, monkeypatch):
    service.fake.gate, got = threading.Event(), []
    writes = _writes(monkeypatch)
    lookup.ask(ADDRESS, got.append, counted=False)
    _sent(service)
    lookup.ask(ADDRESS, got.append, counted=False)
    service.fake.gate.set()
    _drain()
    assert got == ["DE", "DE"] and writes == [] and _counts(service) == (1, 0)


def test_a_failed_question_whose_askers_all_count_elsewhere_writes_no_count(service, monkeypatch):
    service.fake.answers = [DOWN]
    writes = _writes(monkeypatch)
    assert lookup.wait(ADDRESS, 2, counted=True) is None
    _drain()
    assert writes == [] and _counts(service) == (1, 0)
