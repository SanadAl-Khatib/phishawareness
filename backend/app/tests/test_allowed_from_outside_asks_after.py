"""FX126 (the final review's FS-2, N637): under Block, a sign-in from OUTSIDE that an allowance lets in by the
registry files alone - the lookup applying to it (the organisation's tick, a service) and no answer
remembered - asks ONE more question once it has committed, with no callback: it joins the question in flight
or starts one, and counts as every late ask does (N636). Its answer is remembered, and the session's next
request is judged with it (require_inside_country); nothing is written at the answer itself.
Refused: counted once, nothing written twice. Answered with a country the allowance does not hold:
remembered, the next request refused, on record once. Answered and still covered: nothing.
Only the lookup's clock and the service's opener are played (the provider fake)."""
from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

import app.db.base as base
from app.countries import lookup
from app.db import models as m
from app.tests import test_country_lookup_running as lr
from app.tests import test_country_running as running
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import password_step

people, tid, clock, provider, late = lr.people, lr.tid, lr.clock, lr.provider, lr.late      # their fixtures
_country_data = lr._country_data
T0 = datetime(2026, 11, 12, 10, 0, tzinfo=timezone.utc)
US_FIRST = running.US_NET.split("/")[0]


def _pool_idle(seconds=10):
    meet = threading.Barrier(lookup.WORKERS + 1)
    held = [lookup._POOL.submit(meet.wait, seconds) for _ in range(lookup.WORKERS)]
    meet.wait(seconds)
    for one in held:
        one.result(seconds)


def _not_asked_today(now) -> int:
    _pool_idle()
    return lookup.state(now=now).not_asked_today


def _allowed_from_the_us(tid, amy, clock):
    """Block with the tick (trusted: FR, DE); amy may sign in from the US until the day after tomorrow."""
    lr._set(tid, "block", second_source=True)
    running._allow(amy, clock[0] + timedelta(days=2), scope=m.AllowanceScope.listed, codes=["US"])


def _sign_in_from_the_us(amy, clock):
    """(the browser, the code step's answer) - the early question has ended before the code is typed."""
    browser = watch._browser(ip=lr.US)
    headers = watch._second_step(browser, password_step(browser, amy["email"], amy["password"]))
    lr._settle()
    return browser, browser.post(f"{lr.A}/login/code", headers=headers,
                                 json={"code": watch._code(amy["totp_secret"], clock)})


def _two_fail_then(provider, monkeypatch, country):
    """The early question and the code step's wait find the service down; the next is answered `country`."""
    real = provider.open
    provider.country = country

    def answer(req, timeout=None):
        if len(provider.requests) < 2:
            provider.requests.append(req.full_url.rsplit("/", 1)[1])
            raise OSError("the service cannot be reached")
        return real(req, timeout)
    monkeypatch.setattr(provider, "open", answer)


def _kinds(amy):
    """The kinds of amy's events about countries, in no order (one clock: written at the same moment)."""
    return sorted(kind.value for kind, *_ in lr._events(amy))


def test_refused_it_counts_once_and_nothing_is_written_twice(people, tid, clock, provider, late, monkeypatch):
    t = lr._lookup_clock(monkeypatch, T0)
    monkeypatch.setattr(lookup, "_open_until", T0 + lookup.BREAKER_FOR)       # every question refused
    amy = people["amy"]
    _allowed_from_the_us(tid, amy, clock)
    browser, r = _sign_in_from_the_us(amy, clock)
    assert r.status_code == 200                                               # by the files and the allowance
    lr._settle()
    assert provider.requests == [] and _not_asked_today(t[0]) == 1            # its late ask: counted once
    assert lr._keepalive(browser).status_code == 200                          # no answer: the files decide
    lr._settle()
    assert _kinds(amy) == ["outside_country"] and _not_asked_today(t[0]) == 1


def test_answered_with_a_country_the_allowance_does_not_hold_the_next_request_is_refused(
        people, tid, clock, provider, late, monkeypatch):
    t = lr._lookup_clock(monkeypatch, T0)
    _two_fail_then(provider, monkeypatch, "JP")
    amy = people["amy"]
    _allowed_from_the_us(tid, amy, clock)
    browser, r = _sign_in_from_the_us(amy, clock)
    assert r.status_code == 200                                               # by the files and the allowance
    lr._settle()
    assert provider.requests == [US_FIRST] * 3                                # ... and asked once more after
    assert lookup.remembered(running.US_NET) == "JP" and late == []           # remembered; no callback
    for _ in range(2):
        assert running._code(lr._keepalive(browser)) == running.REFUSED_401  # judged with the answer
        lr._settle()
    assert _kinds(amy) == ["blocked_country", "outside_country"]             # on record once
    assert _not_asked_today(t[0]) == 0


def test_answered_and_still_covered_nothing_changes(people, tid, clock, provider, late, monkeypatch):
    t = lr._lookup_clock(monkeypatch, T0)
    _two_fail_then(provider, monkeypatch, "US")
    amy = people["amy"]
    _allowed_from_the_us(tid, amy, clock)
    browser, r = _sign_in_from_the_us(amy, clock)
    assert r.status_code == 200
    lr._settle()
    assert provider.requests == [US_FIRST] * 3 and lookup.remembered(running.US_NET) == "US"
    assert lr._keepalive(browser).status_code == 200
    lr._settle()
    assert _kinds(amy) == ["outside_country"] and late == [] and _not_asked_today(t[0]) == 0


def test_without_a_service_nothing_is_asked_after(people, tid, clock, provider, late, monkeypatch):
    t = lr._lookup_clock(monkeypatch, T0)
    monkeypatch.setattr(lookup.settings, "COUNTRY_LOOKUP_KEY", "")            # the tick, and no service
    amy = people["amy"]
    _allowed_from_the_us(tid, amy, clock)
    asks = lr._asks(monkeypatch)
    browser, r = _sign_in_from_the_us(amy, clock)
    assert r.status_code == 200
    lr._settle()
    assert asks == [] and provider.requests == [] and _not_asked_today(t[0]) == 0


def test_an_answer_already_remembered_asks_nothing_after(people, tid, clock, provider, late, monkeypatch):
    lr._lookup_clock(monkeypatch, T0)
    with base.SessionLocal() as s:
        s.add(m.NetworkCountry(network=running.US_NET, country="US", answered_at=T0))     # an hour's answer
        s.commit()
    amy = people["amy"]
    _allowed_from_the_us(tid, amy, clock)
    asks = lr._asks(monkeypatch)
    browser, r = _sign_in_from_the_us(amy, clock)
    assert r.status_code == 200
    lr._settle()
    assert asks == [running.US_NET] and provider.requests == []      # the password step's only: it is known


def test_without_the_tick_nothing_is_asked_after(people, tid, clock, provider, late, monkeypatch):
    lr._lookup_clock(monkeypatch, T0)
    amy = people["amy"]
    lr._set(tid, "block", second_source=False)
    running._allow(amy, clock[0] + timedelta(days=2), scope=m.AllowanceScope.listed, codes=["US"])
    asks = lr._asks(monkeypatch)
    browser, r = _sign_in_from_the_us(amy, clock)
    assert r.status_code == 200
    lr._settle()
    assert asks == [] and provider.requests == []
