"""The day trust in 7a's network check (Phase 7b, step 5 item 2: N188).

A network that N19's three rules do not know (the session's own, one this
session confirmed, one a completed sign-in of the person came from) is known
when ALL hold:
* the organisation's countries setting is on (Alert or Block);
* the network is INSIDE the trusted countries by both sources NOW (the files
  and, with the tick, the lookup's remembered answer - no data is not inside);
* the request carries a device cookie that is this person's device in this
  app, of the request's browser family, and its `trusted_until` is still to
  come (a sign-in from inside trusts it until the organisation's midnight).
Anything else - no cookie, another person's or app's device, another browser,
the trust over, outside, Off - is N19's rule exactly as before. Both callers
(every request's check, and the code to go on) ask it.
Only the client's address, the clock and the mail transport are replaced; the
country data is the made-up sample (2.x France, 5.1.x Germany, 3.x the US)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

import app.db.base as base
from app import countries
from app.accounts import devices
from app.config import settings
from app.countries import lookup
from app.db import models as m
from app.tests import test_country_running as running
from app.tests.test_country_running import (
    BERLIN,
    PARIS,
    PAUSED,
    REFUSED_401,
    US,
    A,
    _code,
    _keepalive,
    _set,
    _signed_in,
)
from app.tests.test_session_networks import _confirm, _from

tid, clock, people = running.tid, running.clock, running.people      # the same fixtures
_country_data = running._country_data                                 # the made-up sample, autouse

LYON, LILLE = "2.7.7.7", "2.9.3.4"            # two more networks in France
PARIS_NET = "2.5.5.0/24"
EVENING = datetime(2026, 10, 23, 21, 40, 15, tzinfo=timezone.utc)
MIDNIGHT = datetime(2026, 10, 23, 22, 0, tzinfo=timezone.utc)     # Paris, summer time


def _on(browser, ip, device=None):
    """The same browser - User-Agent, session, CSRF AND device cookie - on another network."""
    other = _from(browser, ip)
    other.cookies.set("pa_device", device or browser.cookies.get("pa_device"))
    return other


def _device(user, **values):
    with base.SessionLocal() as s:
        row = s.query(m.Device).filter_by(user_id=user["id"]).one()
        for key, value in values.items():
            setattr(row, key, value)
        s.commit()
        return row.trusted_until


def _evening_sign_in(user, tid, clock, mode="block"):
    _set(tid, mode)
    clock[0] = EVENING
    return _signed_in(user, clock)


# --- the trust works ----------------------------------------------------------------------------------
@pytest.mark.parametrize("mode", ["alert", "block"])
def test_a_trusted_device_moves_between_trusted_networks_and_is_paused_after_midnight(
        people, tid, clock, mode):
    amy = people["amy"]
    browser = _evening_sign_in(amy, tid, clock, mode)
    assert _device(amy).replace(tzinfo=timezone.utc) == MIDNIGHT          # the sign-in from inside trusted it
    assert _on(browser, PARIS).get(f"{A}/session").status_code == 200    # no pause
    clock[0] += timedelta(minutes=10)
    assert _on(browser, BERLIN).get(f"{A}/session").status_code == 200   # another trusted country, no pause
    clock[0] += timedelta(minutes=11)                                     # 22:01:15 - past Paris midnight
    assert _code(_on(browser, LYON).get(f"{A}/session")) == PAUSED
    assert _keepalive(browser).status_code == 200                         # its own network: as today


def test_the_edge_of_trusted_until(people, tid, clock):
    amy = people["amy"]
    browser = _evening_sign_in(amy, tid, clock)
    _device(amy, trusted_until=clock[0])                                  # ends this very moment: over
    assert _code(_on(browser, PARIS).get(f"{A}/session")) == PAUSED
    _device(amy, trusted_until=clock[0] + timedelta(seconds=1))           # one second still to come
    assert _on(browser, PARIS).get(f"{A}/session").status_code == 200


def test_the_code_to_go_on_needs_no_code_on_a_trusted_device(people, tid, clock):
    amy = people["amy"]
    browser = _evening_sign_in(amy, tid, clock)
    assert _confirm(_on(browser, PARIS), "000000").json() == {"status": "ok"}     # known: no code looked at
    away = _from(browser, BERLIN)                                                 # no device cookie
    assert _confirm(away, "000000").status_code == 403


def test_the_device_is_looked_up_only_for_a_network_not_known(people, tid, clock, monkeypatch):
    amy = people["amy"]
    browser = _evening_sign_in(amy, tid, clock)
    looked = []
    real = devices.find
    monkeypatch.setattr(devices, "find", lambda *a, **kw: looked.append(1) or real(*a, **kw))
    assert _keepalive(browser).status_code == 200          # the session's own network
    assert looked == []
    assert _on(browser, PARIS).get(f"{A}/session").status_code == 200
    assert looked == [1]


# --- each condition alone turns it off -----------------------------------------------------------------
def test_no_device_cookie(people, tid, clock):
    browser = _evening_sign_in(people["amy"], tid, clock)
    assert _code(_from(browser, PARIS).get(f"{A}/session")) == PAUSED


def test_a_device_cookie_that_is_not_ours(people, tid, clock):
    browser = _evening_sign_in(people["amy"], tid, clock)
    assert _code(_on(browser, PARIS, device="not-a-device-cookie").get(f"{A}/session")) == PAUSED


def test_another_persons_trusted_device(people, tid, clock):
    browser = _evening_sign_in(people["amy"], tid, clock)
    boss = _signed_in(people["boss"], clock)                              # his own browser, trusted too
    assert _device(people["boss"]) is not None
    assert _code(_on(browser, PARIS, device=boss.cookies.get("pa_device")).get(f"{A}/session")) == PAUSED


def test_a_device_of_another_app(people, tid, clock):
    amy = people["amy"]
    browser = _evening_sign_in(amy, tid, clock)
    _device(amy, app=m.SessionApp.portal_admin)
    assert _code(_on(browser, PARIS).get(f"{A}/session")) == PAUSED


def test_a_device_cookie_copied_into_another_browser(people, tid, clock):
    amy = people["amy"]
    browser = _evening_sign_in(amy, tid, clock)
    _device(amy, ua_family="Chrome on Windows")                  # the device was first seen as Chrome
    assert _code(_on(browser, PARIS).get(f"{A}/session")) == PAUSED


def test_no_trust_given(people, tid, clock):
    amy = people["amy"]
    browser = _evening_sign_in(amy, tid, clock)
    _device(amy, trusted_until=None)
    assert _code(_on(browser, PARIS).get(f"{A}/session")) == PAUSED


def test_outside_the_trusted_countries(people, tid, clock):
    amy = people["amy"]
    browser = _evening_sign_in(amy, tid, clock, "alert")
    assert _code(_on(browser, US).get(f"{A}/session")) == PAUSED          # Alert lets it on to N19: paused
    browser = _signed_in(amy, clock)
    _set(tid, "block")
    assert _code(_on(browser, US).get(f"{A}/session")) == REFUSED_401


def test_outside_by_the_lookups_remembered_answer(people, tid, clock):
    amy = people["amy"]
    browser = _evening_sign_in(amy, tid, clock, "alert")
    _set(tid, "alert", second_source=True)
    with base.SessionLocal() as s:
        s.add(m.NetworkCountry(network=PARIS_NET, country="US", answered_at=lookup._now()))
        s.commit()
    assert _code(_on(browser, PARIS).get(f"{A}/session")) == PAUSED
    assert _on(browser, BERLIN).get(f"{A}/session").status_code == 200   # no answer there: the files: inside


@pytest.mark.parametrize("how", ["off", "install_off", "no_data"])
def test_off_or_no_data_keeps_7as_rule_exactly(people, tid, clock, monkeypatch, how):
    amy = people["amy"]
    browser = _evening_sign_in(amy, tid, clock)                           # trusted until midnight
    if how == "off":
        _set(tid, "off")
    elif how == "install_off":
        monkeypatch.setattr(settings, "SIGN_IN_COUNTRIES", "off")
    else:
        monkeypatch.setattr(countries, "_table", None)
    assert _code(_on(browser, PARIS).get(f"{A}/session")) == PAUSED
    assert _code(_on(browser, LILLE).get(f"{A}/session")) == PAUSED
    assert _keepalive(browser).status_code == 200
