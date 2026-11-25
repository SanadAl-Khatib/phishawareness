"""FX126 for the portal (the backend's test_allowed_from_outside_asks_after.py; the final review's FS-2,
N637): under Block, an employee's sign-in from OUTSIDE that an allowance lets in by the registry files
alone - the lookup applying to it (the tick, a service on this portal) and no answer remembered - asks ONE
more question once it has committed, with no callback, counted as every late ask is (N636). Its answer is
remembered, and the session's next request is judged with it; nothing is written at the answer itself.
Refused: counted once, nothing written twice. Answered with a country the allowance does not hold:
remembered, the next request refused, on record once. Answered and still covered: nothing.
The provider is faked at the lookup's opener; only the lookup's clock besides."""
from __future__ import annotations

import threading
from datetime import datetime, timezone

import app.db as dbm
from app import models as m
from app.countries import lookup
from app.tests import test_employee_session_countries as s
from app.tests import test_employee_session_lookup as sl
from app.tests import test_employee_sign_in_countries as c
from app.tests import test_employee_sign_in_lookup as lk
from app.tests.accounts import code_for, password_step, secret_of, step_headers

mail_env, table, clock = sl.mail_env, sl.table, sl.clock              # their fixtures
provider, people, late = sl.provider, sl.people, sl.late
T0 = datetime(2026, 11, 12, 10, 0, tzinfo=timezone.utc)
US_FIRST = c.US_NET.split("/")[0]


def _pool_idle(seconds=10):
    meet = threading.Barrier(lookup.WORKERS + 1)
    held = [lookup._POOL.submit(meet.wait, seconds) for _ in range(lookup.WORKERS)]
    meet.wait(seconds)
    for one in held:
        one.result(seconds)


def _not_asked_today(now) -> int:
    _pool_idle()
    return lookup.state(now=now).not_asked_today


def _clock(monkeypatch) -> list:
    t = [T0]
    monkeypatch.setattr(lookup, "_now", lambda: t[0])
    return t


def _allowed_from_the_us():
    """Block with the tick (trusted: FR, DE); Ann may sign in from the US for a week."""
    lk._set("block")
    c._allow(c._id(c.ANN), scope="listed", codes=["US"])


def _sign_in_from_the_us():
    """(the browser, the code step's answer) - the early question has ended before the code is typed."""
    browser = c._browser(c.US_IP)
    first = password_step(browser, c.ANN)
    assert first.status_code == 200, first.text
    lk._settle()
    return browser, browser.post(c.CODE, json={"code": code_for(secret_of(c.ANN))},
                                 headers=step_headers(first))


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


def _kinds():
    """The kinds of Ann's events about countries, in no order (one clock: written at the same moment)."""
    return sorted(kind for kind, *_ in c._events(c.ANN))


def _asks(monkeypatch) -> list:
    """The network of each lookup.ask, as it is called."""
    asks, real = [], lookup.ask
    monkeypatch.setattr(lookup, "ask", lambda net, *a, **kw: asks.append(net) or real(net, *a, **kw))
    return asks


def test_refused_it_counts_once_and_nothing_is_written_twice(people, provider, late, monkeypatch):
    t = _clock(monkeypatch)
    monkeypatch.setattr(lookup, "_open_until", T0 + lookup.BREAKER_FOR)       # every question refused
    _allowed_from_the_us()
    browser, r = _sign_in_from_the_us()
    assert r.status_code == 200, r.text                                       # by the files and the allowance
    lk._settle()
    assert provider.requests == [] and _not_asked_today(t[0]) == 1            # its late ask: counted once
    assert browser.get(s.SESSION).status_code == 200                          # no answer: the files decide
    lk._settle()
    assert _kinds() == ["outside_country"] and _not_asked_today(t[0]) == 1


def test_answered_with_a_country_the_allowance_does_not_hold_the_next_request_is_refused(
        people, provider, late, monkeypatch):
    t = _clock(monkeypatch)
    _two_fail_then(provider, monkeypatch, "JP")
    _allowed_from_the_us()
    browser, r = _sign_in_from_the_us()
    assert r.status_code == 200, r.text
    lk._settle()
    assert provider.requests == [US_FIRST] * 3                                # ... and asked once more after
    assert lookup.remembered(c.US_NET) == "JP" and late == []                 # remembered; no callback
    for _ in range(2):
        assert s._said(browser.get(s.SESSION)) == s.OUTSIDE_401               # judged with the answer
        lk._settle()
    assert _kinds() == ["blocked_country", "outside_country"]                 # on record once
    assert _not_asked_today(t[0]) == 0


def test_answered_and_still_covered_nothing_changes(people, provider, late, monkeypatch):
    t = _clock(monkeypatch)
    _two_fail_then(provider, monkeypatch, "US")
    _allowed_from_the_us()
    browser, r = _sign_in_from_the_us()
    assert r.status_code == 200, r.text
    lk._settle()
    assert provider.requests == [US_FIRST] * 3 and lookup.remembered(c.US_NET) == "US"
    assert browser.get(s.SESSION).status_code == 200
    lk._settle()
    assert _kinds() == ["outside_country"] and late == [] and _not_asked_today(t[0]) == 0


def test_without_a_service_nothing_is_asked_after(people, provider, late, monkeypatch):
    t = _clock(monkeypatch)
    monkeypatch.setattr(lookup.settings, "COUNTRY_LOOKUP_KEY", "")            # the tick, and no service
    _allowed_from_the_us()
    asks = _asks(monkeypatch)
    browser, r = _sign_in_from_the_us()
    assert r.status_code == 200, r.text
    lk._settle()
    assert asks == [] and provider.requests == [] and _not_asked_today(t[0]) == 0


def test_an_answer_already_remembered_asks_nothing_after(people, provider, late, monkeypatch):
    _clock(monkeypatch)
    with dbm.SessionLocal() as db:
        db.add(m.PortalNetworkCountry(network=c.US_NET, country="US", answered_at=T0))   # an hour's answer
        db.commit()
    _allowed_from_the_us()
    asks = _asks(monkeypatch)
    browser, r = _sign_in_from_the_us()
    assert r.status_code == 200, r.text
    lk._settle()
    assert asks == [c.US_NET] and provider.requests == []            # the password step's only: it is known


def test_without_the_tick_nothing_is_asked_after(people, provider, late, monkeypatch):
    _clock(monkeypatch)
    lk._set("block", second=False)
    c._allow(c._id(c.ANN), scope="listed", codes=["US"])
    asks = _asks(monkeypatch)
    browser, r = _sign_in_from_the_us()
    assert r.status_code == 200, r.text
    lk._settle()
    assert asks == [] and provider.requests == []
