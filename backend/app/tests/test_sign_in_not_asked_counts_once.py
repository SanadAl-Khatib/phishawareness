"""FX121 (agent B's own find in FX76; the manager's call): a sign-in the lookup service could not be asked
about counts ONCE in the "could not be asked" number - the setting page's and the daily summary's ("could not
be asked N times yesterday - those sign-ins and signed-in sessions were checked with the registry files
only") - not once for each step that asked: the password step's early question and Block's wait at the
code step are not counted; the
question asked once the files alone let the sign-in in (_ask_late) is, and its running session asking again
counts no more that day (N620). A sign-in Block stopped by the files counts nothing: the lookup could only
have stopped it too, and nothing was checked by the files alone.
The breaker is held open, so every ask is refused; only the lookup's clock and the service's opener are
played besides (the provider fake)."""
from __future__ import annotations

import threading
from datetime import datetime, timezone

import pytest

from app.countries import lookup
from app.tests import test_country_lookup_running as lr
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import password_step

people, tid, clock, provider, late = lr.people, lr.tid, lr.clock, lr.provider, lr.late      # their fixtures
_country_data = lr._country_data
T0 = datetime(2026, 11, 12, 10, 0, tzinfo=timezone.utc)


def _pool_idle(seconds=10):
    meet = threading.Barrier(lookup.WORKERS + 1)
    held = [lookup._POOL.submit(meet.wait, seconds) for _ in range(lookup.WORKERS)]
    meet.wait(seconds)
    for one in held:
        one.result(seconds)


def _not_asked_today(now) -> int:
    _pool_idle()
    return lookup.state(now=now).not_asked_today


def _questions(monkeypatch) -> list:
    """Each lookup.ask and lookup.wait, as it is called."""
    seen, ask, wait = [], lookup.ask, lookup.wait
    monkeypatch.setattr(lookup, "ask", lambda net, *a, **kw: seen.append("ask") or ask(net, *a, **kw))
    monkeypatch.setattr(lookup, "wait", lambda net, *a, **kw: seen.append("wait") or wait(net, *a, **kw))
    return seen


def _breaker_open(monkeypatch, until):
    monkeypatch.setattr(lookup, "_open_until", until)


@pytest.mark.parametrize("mode, steps", [("alert", ["ask", "ask"]), ("block", ["ask", "wait", "ask"])])
def test_a_sign_in_the_lookup_could_not_be_asked_about_counts_once(people, tid, clock, provider, late,
                                                                    monkeypatch, mode, steps):
    t = lr._lookup_clock(monkeypatch, T0)
    _breaker_open(monkeypatch, T0 + lookup.BREAKER_FOR)
    lr._set(tid, mode, second_source=True)
    seen = _questions(monkeypatch)
    browser = lr._signed_in(people["amy"], clock)                    # France: let in by the files alone
    assert seen == steps                                             # each step asked - and was refused
    assert _not_asked_today(t[0]) == 1                               # ... the sign-in counted once
    t[0] += lookup.BREAKER_FOR
    _breaker_open(monkeypatch, t[0] + lookup.BREAKER_FOR)
    assert lr._keepalive(browser).status_code == 200                # its session asks again, refused again
    lr._settle()
    assert seen == [*steps, "ask"] and _not_asked_today(t[0]) == 1  # ... counted no more that day (N620)


def test_a_sign_in_block_stopped_by_the_files_counts_nothing(people, tid, clock, provider, late, monkeypatch):
    t = lr._lookup_clock(monkeypatch, T0)
    _breaker_open(monkeypatch, T0 + lookup.BREAKER_FOR)
    lr._set(tid, "block", second_source=True)
    seen = _questions(monkeypatch)
    amy, browser = people["amy"], watch._browser(ip=lr.US)
    headers = watch._second_step(browser, password_step(browser, amy["email"], amy["password"]))
    code = watch._code(amy["totp_secret"], clock)
    r = browser.post(f"{lr.A}/login/code", headers=headers, json={"code": code})
    assert r.status_code == 403                                      # outside by the files: stopped
    assert seen == ["ask", "wait"]                                   # asked from outside too (S5) - refused
    assert _not_asked_today(t[0]) == 0
