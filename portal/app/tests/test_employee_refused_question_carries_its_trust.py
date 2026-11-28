"""An employee's question the lookup refused unsent, asked again by the running session, carries what its
first ask carried (Phase 7b, the re-review's RS5 - FX82; the backend's twin is
test_refused_question_carries_its_trust.py): the device and the day trust its sign-in - or its code to go on
- gave, so an answer that puts the network outside clears that trust, as a first answer does. Only the
outermost I/O is played: the lookup service's opener (the provider fake), the clocks."""
from __future__ import annotations

import pytest

from app.countries import lookup
from app.tests import test_employee_session_countries as s
from app.tests import test_employee_session_lookup as sl
from app.tests import test_employee_sign_in_countries as c
from app.tests import test_employee_sign_in_lookup as lk

mail_env, table, clock = sl.mail_env, sl.table, sl.clock                    # their fixtures
provider, people, late = sl.provider, sl.people, sl.late


@pytest.mark.parametrize("refusals", [1, 2])
def test_a_sign_ins_day_trust_is_cleared_when_its_refused_question_comes_back_outside(
        people, provider, late, monkeypatch, refusals):
    t = sl._breaker_open(monkeypatch)
    lk._set("alert")
    browser = sl._signed_in()                                # by the files: its question refused unsent
    lk._settle()
    assert c._trusted() == [c.PARIS_MIDNIGHT] and provider.requests == []
    for _ in range(2, refusals + 1):                         # asked again and refused again: still carried
        t[0] += lookup.BREAKER_FOR
        monkeypatch.setattr(lookup, "_open_until", t[0] + lookup.BREAKER_FOR)
        browser.get(s.SESSION)
        lk._settle()
    t[0] += lookup.BREAKER_FOR                               # the breaker has closed
    provider.country = "US"
    browser.get(s.SESSION)                                   # the running session asks again
    lk._settle()
    lk._until(lambda: "US" in late)
    lk._settle()
    assert provider.requests == ["2.1.2.0"]
    [(kind, detail, _, _)] = c._events()
    assert kind == "outside_country" and "running" not in detail      # the sign-in's words, as asked
    assert c._trusted() == [None]                            # the day trust the sign-in gave is cleared


def test_a_code_to_go_ons_day_trust_is_cleared_when_its_refused_question_comes_back_outside(
        people, provider, late, monkeypatch):
    browser = sl._signed_in()
    lk._set("block")
    t = sl._breaker_open(monkeypatch)
    away = s._from(browser, c.DE_IP)
    r = away.post(s.CONFIRM, json={"code": s._code()}, headers=sl._csrf(away))
    assert r.json() == {"status": "ok"}                      # by the files: inside - the day trust given
    lk._settle()
    assert c._trusted() == [c.PARIS_MIDNIGHT] and provider.requests == []      # ... its question refused
    t[0] += lookup.BREAKER_FOR
    provider.country = "US"
    away.get(s.SESSION)                                      # the running session asks again
    lk._settle()
    lk._until(lambda: "US" in late)
    lk._settle()
    assert c._trusted() == [None]                            # the trust the code to go on gave is cleared
