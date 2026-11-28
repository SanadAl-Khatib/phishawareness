"""A question the lookup refused unsent (the console's running session) - the manager's call N620, the
reviewers' RQ2 and Q1 (Phase 7b, FX76):

* refused for the day's cap or the account's quota, it is asked again on the next UTC day - neither frees
  before midnight - not every five minutes; refused by the breaker it is asked again after BREAKER_FOR;
* each refused (session, network) pair counts ONCE a UTC day in the "could not be asked" numbers (the
  setting page's and the daily summary's): a refusal of a question asked again does not count again
  that day - but another session's pair on the same network counts, and the next day counts again.

Only the lookup's clock and the service's opener are played (the provider fake), and the breaker's,
the cap's and the quota's states are set where the test says so."""
from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

import pytest

from app.api import security
from app.countries import lookup
from app.tests import test_country_lookup_running as lr

people, tid, clock, provider, late = lr.people, lr.tid, lr.clock, lr.provider, lr.late      # their fixtures
_country_data = lr._country_data
T0 = datetime(2026, 11, 12, 10, 0, tzinfo=timezone.utc)
SESSION = f"{lr.A}/session"


def _pool_idle(seconds=10):
    """Every task given to the lookup's workers before now has finished (a refusal is counted by one):
    WORKERS tasks that wait for each other hold every worker at once."""
    meet = threading.Barrier(lookup.WORKERS + 1)
    held = [lookup._POOL.submit(meet.wait, seconds) for _ in range(lookup.WORKERS)]
    meet.wait(seconds)
    for one in held:
        one.result(seconds)


def _not_asked(now):
    _pool_idle()
    state = lookup.state(now=now)
    return state.not_asked_yesterday, state.not_asked_today


@pytest.mark.parametrize("why", ["account", "cap"])
def test_a_daily_refusal_is_asked_again_only_on_the_next_utc_day(people, tid, clock, provider, late,
                                                                 monkeypatch, why):
    browser = lr._ticked(people["amy"], tid, clock, "alert")
    t = lr._lookup_clock(monkeypatch, T0)
    if why == "account":
        monkeypatch.setattr(lookup, "ACCOUNT_DAILY_MAX", 1)
        lr._from(browser, lr.BERLIN).get(SESSION)                    # her account's one question today
        lr._settle()
    else:
        monkeypatch.setattr(lookup, "_capped_on", T0.date())         # the day's cap, reached in this process
    asks, sent = lr._asks(monkeypatch), list(provider.requests)
    away = lr._from(browser, lr.PARIS)
    for _ in range(4):                                               # 10:00, 10:05, 10:10, 10:15
        away.get(SESSION)
        lr._settle()
        t[0] += lookup.BREAKER_FOR
    assert asks == [lr.PARIS_NET] and provider.requests == sent      # refused once - not asked again today
    assert _not_asked(t[0]) == (0, 1)                                # ... and counted once
    t[0] = datetime(2026, 11, 13, 0, 1, tzinfo=timezone.utc)         # the next UTC day: a new cap and quota
    away.get(SESSION)
    lr._settle()
    assert asks == [lr.PARIS_NET] * 2 and provider.requests == [*sent, lr.PARIS_FIRST]


def test_a_sign_ins_question_the_cap_kept_back_is_asked_by_its_session_the_next_day(
        people, tid, clock, provider, late, monkeypatch):
    t = lr._lookup_clock(monkeypatch, T0)
    monkeypatch.setattr(lookup, "_capped_on", T0.date())             # the day's cap, reached in this process
    lr._set(tid, "alert", second_source=True)
    browser = lr._signed_in(people["amy"], clock)                    # by the files: its question kept back
    asks = lr._asks(monkeypatch)
    for _ in range(2):                                               # 10:05 and 10:10: not asked again today
        t[0] += lookup.BREAKER_FOR
        assert lr._keepalive(browser).status_code == 200
        lr._settle()
    assert asks == [] and provider.requests == []
    t[0] = datetime(2026, 11, 13, 0, 1, tzinfo=timezone.utc)         # the next UTC day
    assert lr._keepalive(browser).status_code == 200
    lr._settle()
    assert asks == [lr.HOME_NET] and provider.requests == [lr.HOME_NET.split("/")[0]]


def test_a_breaker_refusal_is_asked_again_after_five_minutes_and_the_pair_counts_once(
        people, tid, clock, provider, late, monkeypatch):
    browser = lr._ticked(people["amy"], tid, clock, "alert")
    t = lr._lookup_clock(monkeypatch, T0)
    asks = lr._asks(monkeypatch)
    away = lr._from(browser, lr.PARIS)
    for _ in range(3):                                               # the breaker open at each ask
        monkeypatch.setattr(lookup, "_open_until", t[0] + lookup.BREAKER_FOR)
        away.get(SESSION)
        lr._settle()
        t[0] += lookup.BREAKER_FOR
    assert asks == [lr.PARIS_NET] * 3                                # asked again every five minutes ...
    assert _not_asked(t[0]) == (0, 1)                                # ... the pair counted once


def test_two_sessions_on_one_network_count_once_each(people, tid, clock, provider, late, monkeypatch):
    browsers = [lr._signed_in(people["amy"], clock), lr._signed_in(people["boss"], clock)]   # Off: not asked
    lr._set(tid, "alert", second_source=True)
    t = lr._lookup_clock(monkeypatch, T0)
    asks = lr._asks(monkeypatch)
    for _ in range(2):                                               # 10:00 and 10:05, the breaker open
        monkeypatch.setattr(lookup, "_open_until", t[0] + lookup.BREAKER_FOR)
        for browser in browsers:
            lr._from(browser, lr.PARIS).get(SESSION)
            lr._settle()
        t[0] += lookup.BREAKER_FOR
    assert asks == [lr.PARIS_NET] * 4                                # each session asked, and again
    assert _not_asked(t[0]) == (0, 2)                                # each pair once: not each try or network


def test_a_pair_refused_again_on_the_next_utc_day_counts_on_that_day(people, tid, clock, provider, late,
                                                                    monkeypatch):
    browser = lr._ticked(people["amy"], tid, clock, "alert")
    t = lr._lookup_clock(monkeypatch, datetime(2026, 11, 12, 23, 58, tzinfo=timezone.utc))
    away = lr._from(browser, lr.PARIS)
    for _ in range(2):                                               # 23:58, then 00:03 the next UTC day
        monkeypatch.setattr(lookup, "_open_until", t[0] + lookup.BREAKER_FOR)
        away.get(SESSION)
        lr._settle()
        t[0] += lookup.BREAKER_FOR
    assert _not_asked(t[0]) == (1, 1)                                # once on each day


def test_ask_names_why_no_question_went_out(provider, monkeypatch):
    """ask's false answer is a NotAsked whose text says why: the session's memo keeps it, and _again
    reads it (a daily refusal waits for the next UTC day)."""
    t = lr._lookup_clock(monkeypatch, T0)

    def said(network, account=None, **state):
        with monkeypatch.context() as change:
            for name, value in state.items():
                change.setattr(lookup, name, value)
            answer = lookup.ask(network, account=account)
        assert not answer and isinstance(answer, lookup.NotAsked)
        return str(answer)
    assert said("10.1.2.3") == "nothing"                             # a private address: never asked
    assert said(lr.PARIS, _open_until=t[0] + lookup.BREAKER_FOR) == "breaker"
    assert said(lr.PARIS, _capped_on=T0.date()) == "cap"
    assert said(lr.PARIS, MAX_WAITING=0) == "busy"
    assert said(lr.PARIS, account="amy", ACCOUNT_DAILY_MAX=0) == "account"
    monkeypatch.setattr(lookup.settings, "COUNTRY_LOOKUP_KEY", "")
    assert said(lr.PARIS) == "no_service"
    assert provider.requests == []


@pytest.mark.parametrize("why", ["breaker", "busy", "nothing", "no_service", None])
def test_any_other_refusal_is_asked_again_after_breaker_for(why):
    assert not security._again(T0, why, T0 + lookup.BREAKER_FOR - timedelta(seconds=1))
    assert security._again(T0, why, T0 + lookup.BREAKER_FOR)


@pytest.mark.parametrize("why", ["cap", "account"])
def test_a_daily_refusal_waits_until_the_utc_day_changes(why):
    assert not security._again(T0, why, datetime(2026, 11, 12, 23, 59, 59, tzinfo=timezone.utc))
    assert security._again(T0, why, datetime(2026, 11, 13, 0, 0, tzinfo=timezone.utc))
