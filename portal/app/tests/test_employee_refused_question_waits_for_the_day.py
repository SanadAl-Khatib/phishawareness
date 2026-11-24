"""The portal's twin of the backend's test_refused_question_waits_for_the_day.py: an employee session's
question the portal's lookup refused unsent - the manager's call N620, the reviewers' RQ2 and Q1 (Phase
7b, FX76):

* refused for the day's cap or the account's quota, it is asked again on the next UTC day - neither frees
  before midnight - not every five minutes; any other refusal is asked again after BREAKER_FOR;
* each refused (session, network) pair counts ONCE a UTC day in the "could not be asked" number (the
  portal's daily summary line): a refusal of a question asked again does not count again that day - but
  another session's pair on the same network counts.

The provider is faked at the lookup's opener (the outermost I/O); only the lookup's clock and the
breaker's, the cap's and the quota's states are set where the test says so."""
from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

import pytest

from app import security
from app.countries import lookup
from app.tests import test_admin_session_countries as asc
from app.tests import test_employee_session_countries as s
from app.tests import test_employee_session_lookup as sl
from app.tests import test_employee_sign_in_countries as c
from app.tests import test_employee_sign_in_lookup as lk
from app.tests.accounts import make_employee

mail_env, table, clock = sl.mail_env, sl.table, sl.clock              # their fixtures
provider, people, late = sl.provider, sl.people, sl.late
T0 = datetime(2026, 11, 12, 10, 0, tzinfo=timezone.utc)
DE_FIRST = "5.1.4.0"                                  # what the service is asked about s.DE_NET
BOB = "bob@acme.test"


def _clock(monkeypatch, at=T0) -> list:
    t = [at]
    monkeypatch.setattr(lookup, "_now", lambda: t[0])
    return t


def _asks(monkeypatch) -> list:
    """The networks each lookup.ask was given, as it is called (a refused question's callback comes in a
    worker's thread, later)."""
    asks, real = [], lookup.ask
    monkeypatch.setattr(lookup, "ask", lambda net, *a, **kw: asks.append(net) or real(net, *a, **kw))
    return asks


def _pool_idle(seconds=10):
    """Every task given to the lookup's workers before now has finished (a refusal is counted by one):
    WORKERS tasks that wait for each other hold every worker at once."""
    meet = threading.Barrier(lookup.WORKERS + 1)
    held = [lookup._POOL.submit(meet.wait, seconds) for _ in range(lookup.WORKERS)]
    meet.wait(seconds)
    for one in held:
        one.result(seconds)


def _not_asked(now) -> tuple:
    _pool_idle()
    state = lookup.state(now=now)
    return state.not_asked_yesterday, state.not_asked_today


@pytest.mark.parametrize("why", ["account", "cap"])
def test_a_daily_refusal_is_asked_again_only_on_the_next_utc_day(people, provider, late, monkeypatch, why):
    browser = s._signed_in()                                         # Ann, from France, no setting yet
    lk._set("alert")
    t = _clock(monkeypatch)
    if why == "account":
        monkeypatch.setattr(lookup, "ACCOUNT_DAILY_MAX", 1)
        s._from(browser, sl.DE2_IP).get(s.SESSION)                   # her account's one question today
        lk._settle()
    else:
        monkeypatch.setattr(lookup, "_capped_on", T0.date())         # the day's cap, reached in this process
    asks, sent = _asks(monkeypatch), list(provider.requests)
    away = s._from(browser, s.DE_IP)
    for _ in range(4):                                               # 10:00, 10:05, 10:10, 10:15
        away.get(s.SESSION)
        lk._settle()
        t[0] += lookup.BREAKER_FOR
    assert asks == [s.DE_NET] and provider.requests == sent          # refused once - not asked again today
    assert _not_asked(t[0]) == (0, 1)                                # ... and counted once
    t[0] = datetime(2026, 11, 13, 0, 1, tzinfo=timezone.utc)         # the next UTC day: a new cap and quota
    away.get(s.SESSION)
    lk._settle()
    assert asks == [s.DE_NET] * 2 and provider.requests == [*sent, DE_FIRST]


def test_a_sign_ins_question_the_cap_kept_back_is_asked_by_its_session_the_next_day(people, provider, late,
                                                                                   monkeypatch):
    t = _clock(monkeypatch)
    monkeypatch.setattr(lookup, "_capped_on", T0.date())             # the day's cap, reached in this process
    lk._set("alert")
    browser = s._signed_in()                                         # by the files: its question kept back
    asks = _asks(monkeypatch)
    for _ in range(2):                                               # 10:05 and 10:10: not asked again today
        t[0] += lookup.BREAKER_FOR
        assert browser.get(s.SESSION).status_code == 200
        lk._settle()
    assert asks == [] and provider.requests == []
    t[0] = datetime(2026, 11, 13, 0, 1, tzinfo=timezone.utc)         # the next UTC day
    assert browser.get(s.SESSION).status_code == 200
    lk._settle()
    assert asks == [s.FR_NET] and provider.requests == [s.FR_NET.split("/")[0]]


def test_an_administrators_question_asked_again_counts_once(fake_pa, table, provider, monkeypatch):
    browser = asc._signed_in(fake_pa)                                # an administrator, from France
    c._set("block", second=True)
    t = _clock(monkeypatch)
    asks = _asks(monkeypatch)
    for _ in range(2):                                               # 10:00 and 10:05, the breaker open
        monkeypatch.setattr(lookup, "_open_until", t[0] + lookup.BREAKER_FOR)
        assert browser.get(asc.OVERVIEW).status_code == 200
        lk._settle()
        t[0] += lookup.BREAKER_FOR
    assert asks == [s.FR_NET] * 2                                    # its own network, and again ...
    assert _not_asked(t[0]) == (0, 1)                                # ... counted once


def test_two_sessions_on_one_network_count_once_each(people, provider, late, monkeypatch, fake_pa):
    make_employee(fake_pa, BOB)
    browsers = [s._signed_in(), s._signed_in(email=BOB)]             # no setting yet: nothing asked
    lk._set("alert")
    t = _clock(monkeypatch)
    asks = _asks(monkeypatch)
    for _ in range(2):                                               # 10:00 and 10:05, the breaker open
        monkeypatch.setattr(lookup, "_open_until", t[0] + lookup.BREAKER_FOR)
        for browser in browsers:
            s._from(browser, s.DE_IP).get(s.SESSION)
            lk._settle()
        t[0] += lookup.BREAKER_FOR
    assert asks == [s.DE_NET] * 4                                    # each session asked, and again
    assert _not_asked(t[0]) == (0, 2)                                # each pair once: not each try or network


def test_a_pair_refused_again_on_the_next_utc_day_counts_on_that_day(people, provider, late, monkeypatch):
    browser = s._signed_in()
    lk._set("alert")
    t = _clock(monkeypatch, datetime(2026, 11, 12, 23, 58, tzinfo=timezone.utc))
    away = s._from(browser, s.DE_IP)
    for _ in range(2):                                               # 23:58, then 00:03 the next UTC day
        monkeypatch.setattr(lookup, "_open_until", t[0] + lookup.BREAKER_FOR)
        away.get(s.SESSION)
        lk._settle()
        t[0] += lookup.BREAKER_FOR
    assert _not_asked(t[0]) == (1, 1)                                # once on each day


@pytest.mark.parametrize("why", ["breaker", "busy", "nothing", "no_service", None])
def test_any_other_refusal_is_asked_again_after_breaker_for(why):
    assert not security._again(T0, why, T0 + lookup.BREAKER_FOR - timedelta(seconds=1))
    assert security._again(T0, why, T0 + lookup.BREAKER_FOR)


@pytest.mark.parametrize("why", ["cap", "account"])
def test_a_daily_refusal_waits_until_the_utc_day_changes(why):
    assert not security._again(T0, why, datetime(2026, 11, 12, 23, 59, 59, tzinfo=timezone.utc))
    assert security._again(T0, why, datetime(2026, 11, 13, 0, 0, tzinfo=timezone.utc))
