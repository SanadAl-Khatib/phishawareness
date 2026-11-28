"""A question the lookup refused unsent, asked again by the running session, carries what its first ask
carried (Phase 7b, the re-review's RS5 - FX82; the fix list's "FX16's residual"): the device and the day
trust its sign-in - or its code to go on - gave, so an answer that puts the network outside clears that
trust, as a first answer does (N188, N207). Only the outermost I/O is played: the lookup service's opener
(the provider fake), the clocks."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.countries import lookup
from app.tests import test_country_lookup_running as lr
from app.tests import test_sign_in_watch as watch
from app.tests.test_country_lookup_sign_in import _trusted

people, tid, clock, provider, late = lr.people, lr.tid, lr.clock, lr.provider, lr.late      # their fixtures
_country_data = lr._country_data
K = lr.K
T0 = datetime(2026, 11, 12, 10, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("refusals", [1, 2])
def test_a_sign_ins_day_trust_is_cleared_when_its_refused_question_comes_back_outside(
        people, tid, clock, provider, late, monkeypatch, refusals):
    amy = people["amy"]
    t = lr._lookup_clock(monkeypatch, T0)
    monkeypatch.setattr(lookup, "_open_until", t[0] + lookup.BREAKER_FOR)        # the breaker is open
    lr._set(tid, "alert", second_source=True)
    browser = lr._signed_in(amy, clock)                                          # from home (France)
    lr._settle()
    given = _trusted(amy)
    assert len(given) == 1 and given[0] is not None          # the sign-in trusted the device for the day
    assert provider.requests == []                           # ... and its question was refused unsent
    lr._until(lambda: late == [None])
    for n in range(2, refusals + 1):                         # asked again and refused again: still carried
        t[0] += lookup.BREAKER_FOR
        monkeypatch.setattr(lookup, "_open_until", t[0] + lookup.BREAKER_FOR)
        assert lr._keepalive(browser).status_code == 200
        lr._until(lambda n=n: late == [None] * n)
    t[0] += lookup.BREAKER_FOR                               # the breaker has closed
    provider.country = "US"
    assert lr._keepalive(browser).status_code == 200         # the running session asks again
    lr._until(lambda: len(late) == refusals + 1)
    lr._settle()
    assert provider.requests == [lr.HOME_NET.split("/")[0]]
    [(kind, _, detail, _)] = lr._events(amy)
    assert kind == K.outside_country and "running" not in detail       # the sign-in's words, as asked
    assert _trusted(amy) == [None]                           # the day trust the sign-in gave is cleared


def test_a_code_to_go_ons_day_trust_is_cleared_when_its_refused_question_comes_back_outside(
        people, tid, clock, provider, late, monkeypatch):
    amy = people["amy"]
    t = lr._lookup_clock(monkeypatch, T0)
    browser = lr._ticked(amy, tid, clock, "block")                    # no day trust: signed in while Off
    monkeypatch.setattr(lookup, "_open_until", t[0] + lookup.BREAKER_FOR)        # the breaker is open
    lyon = lr._on(browser, lr.LYON)
    assert lr._code(lyon.get(f"{lr.A}/session")) == lr.PAUSED                   # its question: refused
    assert lr._confirm(lyon, watch._code(amy["totp_secret"], clock)).json() == {"status": "ok"}
    assert lr._device(amy) is not None                                           # trusted until midnight
    t[0] += lookup.BREAKER_FOR                               # the breaker has closed
    provider.country = "US"
    lyon.get(f"{lr.A}/session")                              # the running session asks again
    lr._until(lambda: "US" in late)
    lr._settle()
    assert provider.requests == [lr.LYON_FIRST]
    assert lr._device(amy) is None                           # the trust the code to go on gave is cleared
