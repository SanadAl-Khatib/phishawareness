"""FX121 for the portal (the backend's test_sign_in_not_asked_counts_once.py): an employee's sign-in the
portal's lookup service could not be asked about counts ONCE in the "could not be asked" number the portal
sends with its daily summary - the password step's early question and Block's wait at the code step are not
counted; the question asked once the files alone let the sign-in in (_ask_late) is, and its running session
asking again counts no more that day (N620). A sign-in Block stopped by the files counts nothing.
The breaker is held open, so every ask is refused; the provider is faked at the lookup's opener."""
from __future__ import annotations

import threading
from datetime import datetime, timezone

import pytest

from app.countries import lookup
from app.tests import test_employee_session_countries as s
from app.tests import test_employee_session_lookup as sl
from app.tests import test_employee_sign_in_countries as c
from app.tests import test_employee_sign_in_lookup as lk

mail_env, table, clock = sl.mail_env, sl.table, sl.clock              # their fixtures
provider, people, late = sl.provider, sl.people, sl.late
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


def _clock_with_the_breaker_open(monkeypatch) -> list:
    t = [T0]
    monkeypatch.setattr(lookup, "_now", lambda: t[0])
    monkeypatch.setattr(lookup, "_open_until", T0 + lookup.BREAKER_FOR)
    return t


@pytest.mark.parametrize("mode, steps", [("alert", ["ask", "ask"]), ("block", ["ask", "wait", "ask"])])
def test_a_sign_in_the_lookup_could_not_be_asked_about_counts_once(people, provider, late, monkeypatch,
                                                                    mode, steps):
    t = _clock_with_the_breaker_open(monkeypatch)
    lk._set(mode)
    seen = _questions(monkeypatch)
    browser = s._signed_in()                                         # Ann, from France: by the files alone
    assert seen == steps                                             # each step asked - and was refused
    assert _not_asked_today(t[0]) == 1                               # ... the sign-in counted once
    t[0] += lookup.BREAKER_FOR
    monkeypatch.setattr(lookup, "_open_until", t[0] + lookup.BREAKER_FOR)
    assert browser.get(s.SESSION).status_code == 200                 # its session asks again, refused again
    lk._settle()
    assert seen == [*steps, "ask"] and _not_asked_today(t[0]) == 1  # ... counted no more that day (N620)


def test_a_sign_in_block_stopped_by_the_files_counts_nothing(people, provider, late, monkeypatch):
    t = _clock_with_the_breaker_open(monkeypatch)
    lk._set("block")
    seen = _questions(monkeypatch)
    _, _, r = c._code_step(c.US_IP)
    assert r.status_code == 403                                      # outside by the files: stopped
    assert seen == ["ask", "wait"]                                   # asked from outside too (S5) - refused
    assert _not_asked_today(t[0]) == 0
