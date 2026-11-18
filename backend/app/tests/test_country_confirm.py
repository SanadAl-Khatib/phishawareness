"""The code to go on (POST /auth/session/confirm) and the trusted countries (Phase 7b, step 5 item 3:
N188, N192; design calls N312 onward).

* The country check of every request of a console session (security.require_inside_country) runs for
  this request too - after the session's own checks (the same browser, the CSRF value), and FIRST
  among the rest: from outside under Block, without an allowance that covers it, it is refused with
  401 `outside_country` BEFORE any code is looked at or counted, even on a network that is otherwise
  known (N192). It is put on record as any request is.
* A right code from a network INSIDE the trusted countries (the setting on, country data there): the
  request's device - when its cookie is this person's device in this app, of this browser - is trusted
  until the end of the organisation's day (N188). No device row is made here.
* From outside under Alert, or under Block with an allowance: the code confirms the network for the
  session as today, with no day trust. Off, no data, the super administrator: 7a's rule exactly.
Only the client's address, the clock and the mail transport are replaced; the country data is the
made-up sample (2.x France, 5.1.x Germany, 3.x the US)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

import app.db.base as base
from app import countries
from app.accounts import sign_in_watch
from app.config import settings
from app.countries import lookup
from app.db import models as m
from app.main import app
from app.tests import test_country_running as running
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user
from app.tests.test_country_day_trust import EVENING, LILLE, LYON, MIDNIGHT, PARIS_NET, _device, _on
from app.tests.test_country_running import (
    ALERT,
    NOTICE,
    PARIS,
    PAUSED,
    REFUSED,
    REFUSED_401,
    US,
    US_NET,
    A,
    K,
    _allow,
    _code,
    _events,
    _session,
    _set,
    _signed_in,
    _subjects,
)
from app.tests.test_session_networks import _actions, _confirm, _from, _networks

tid, clock, people = running.tid, running.clock, running.people      # the same fixtures
_country_data = running._country_data                                 # the made-up sample, autouse

NEXT_MIDNIGHT = datetime(2026, 10, 24, 22, 0, tzinfo=timezone.utc)   # Paris, still summer time
OK = {"status": "ok"}


def _after_midnight(user, tid, clock, mode="block"):
    """`user` signed in this evening from home (inside: the device trusted until MIDNIGHT); now it is
    the next day in Paris."""
    browser = _signed_in_at(user, tid, clock, mode)
    clock[0] = MIDNIGHT + timedelta(minutes=1, seconds=15)
    return browser


def _signed_in_at(user, tid, clock, mode):
    _set(tid, mode)
    clock[0] = EVENING
    return _signed_in(user, clock)


def _go_on(client, user, clock):
    """The code to go on, typed from `client`'s network - it must be taken."""
    r = _confirm(client, watch._code(user["totp_secret"], clock))
    assert r.json() == OK, r.text
    return r


def _trust(user):
    """The person's device's day trust, in UTC (None: none)."""
    until = _device(user)
    return None if until is None else until.replace(tzinfo=timezone.utc)


def _counted(user):
    """What the account's code checks counted: (last code's step, wrong codes now, wrong codes today)."""
    with base.SessionLocal() as s:
        row = s.query(m.UserTotp).filter_by(user_id=user["id"]).one()
        return row.last_used_step, row.failed_count, row.failed_day_count


# --- Block from outside: refused before any code ----------------------------------------------------
def test_block_refuses_the_code_from_outside_before_it_is_looked_at(people, tid, clock):
    amy = people["amy"]
    browser = _signed_in(amy, clock)          # the setting still off: no day trust
    _set(tid, "block")
    before = _counted(amy)
    code = watch._code(amy["totp_secret"], clock)
    r = _confirm(_from(browser, US), code)
    assert _code(r) == REFUSED_401 and r.json()["detail"] == REFUSED
    assert _counted(amy) == before                                       # the code was not looked at
    assert _networks(amy) == [] and _actions(amy, "network_code_refused") == []
    assert _session(amy).revoked_at is None
    assert [(k, n) for k, n, *_ in _events(amy)] == [(K.blocked_country, US_NET)]      # on record, once
    assert _subjects("amy@northwind.test") == [NOTICE + sign_in_watch.RUNNING_BLOCKED]
    assert _subjects("boss@northwind.test") == [ALERT + sign_in_watch.RUNNING_BLOCKED_ADMIN]
    assert _confirm(_from(browser, PARIS), code).json() == OK            # ... so it is still unused


def test_wrong_codes_from_outside_under_block_are_never_counted(people, tid, clock):
    amy = people["amy"]
    browser = _signed_in(amy, clock)
    _set(tid, "block")
    before = _counted(amy)
    away = _from(browser, US)
    for _ in range(6):                        # more than the 5 that end a session (N19)
        assert _code(_confirm(away, "000000")) == REFUSED_401
    assert _counted(amy) == before
    assert _networks(amy) == [] and _actions(amy, "network_code_refused") == []
    assert _session(amy).revoked_at is None                              # not `network_code_failed`
    assert len(_events(amy)) == 1


def test_a_known_network_outside_is_refused_too(people, tid, clock):
    amy = people["amy"]
    _signed_in(amy, clock, ip=US)             # a trip last month: the US network is known (7a)
    clock[0] += timedelta(minutes=5)
    browser = _signed_in(amy, clock)
    assert _confirm(_from(browser, US), "000000").json() == OK          # 7a: known, no code looked at
    _set(tid, "block")
    assert _code(_confirm(_from(browser, US), "000000")) == REFUSED_401


def test_the_sessions_own_checks_come_first(people, tid, clock):
    """Without the session's CSRF value (by cookie) the request is refused before the country check:
    nothing is put on record."""
    amy = people["amy"]
    browser = _signed_in(amy, clock)
    _set(tid, "block")
    r = _confirm(_from(browser, US), "000000", csrf=False)
    assert r.status_code == 403 and "CSRF" in r.json()["detail"]
    assert _events(amy) == []


# --- inside: the day trust ------------------------------------------------------------------------------
@pytest.mark.parametrize("mode", ["alert", "block"])
def test_a_right_code_inside_trusts_the_device_until_the_organisations_midnight(people, tid, clock, mode):
    amy = people["amy"]
    browser = _after_midnight(amy, tid, clock, mode)
    assert _trust(amy) == MIDNIGHT                                       # yesterday's trust: over
    lyon = _on(browser, LYON)
    assert _code(lyon.get(f"{A}/session")) == PAUSED
    _go_on(lyon, amy, clock)
    assert _trust(amy) == NEXT_MIDNIGHT
    assert lyon.get(f"{A}/session").status_code == 200
    assert _on(browser, LILLE).get(f"{A}/session").status_code == 200   # another trusted network: no pause
    assert _code(_from(browser, PARIS).get(f"{A}/session")) == PAUSED  # without the device cookie: N19
    assert _events(amy) == []


def test_a_wrong_code_inside_trusts_nothing(people, tid, clock):
    amy = people["amy"]
    browser = _after_midnight(amy, tid, clock)
    r = _confirm(_on(browser, LYON), "000000")
    assert _code(r) == (403, "wrong_code")
    assert _trust(amy) == MIDNIGHT


# --- no day trust ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("mode, allowed", [("alert", False), ("block", True)], ids=["alert", "allowance"])
def test_from_outside_the_code_confirms_the_network_without_a_day_trust(people, tid, clock, mode, allowed):
    amy = people["amy"]
    browser = _signed_in_at(amy, tid, clock, mode)
    _device(amy, trusted_until=None)
    if allowed:
        _allow(amy, clock[0] + timedelta(days=7))
    away = _on(browser, US)
    assert _code(away.get(f"{A}/session")) == PAUSED                     # on to N19
    _go_on(away, amy, clock)
    assert _networks(amy) == [(US_NET, True, 0)]                         # confirmed, as today
    assert away.get(f"{A}/session").status_code == 200
    assert _trust(amy) is None                                           # no day trust from outside
    assert [k for k, *_ in _events(amy)] == [K.outside_country]          # the paused request's record


def test_no_device_cookie_trusts_nothing_and_makes_no_device(people, tid, clock):
    amy = people["amy"]
    browser = _after_midnight(amy, tid, clock)
    _go_on(_from(browser, LYON), amy, clock)                             # no device cookie
    assert _trust(amy) == MIDNIGHT                                       # (one device row: _device's .one())


def test_another_persons_device_is_not_trusted(people, tid, clock):
    amy, boss = people["amy"], people["boss"]
    _set(tid, "block")
    clock[0] = EVENING
    theirs = _signed_in(boss, clock).cookies.get("pa_device")           # his device: trusted until MIDNIGHT
    browser = _signed_in(amy, clock)
    clock[0] = MIDNIGHT + timedelta(minutes=1, seconds=15)
    _go_on(_on(browser, LYON, device=theirs), amy, clock)
    assert _trust(amy) == MIDNIGHT and _trust(boss) == MIDNIGHT


@pytest.mark.parametrize("change", [{"app": m.SessionApp.portal_admin}, {"ua_family": "Chrome on Windows"}],
                         ids=["another_app", "another_browser"])
def test_a_device_of_another_app_or_browser_is_not_trusted(people, tid, clock, change):
    amy = people["amy"]
    browser = _after_midnight(amy, tid, clock)
    _device(amy, **change)
    _go_on(_on(browser, LYON), amy, clock)
    assert _trust(amy) == MIDNIGHT


@pytest.mark.parametrize("how", ["off", "install_off", "no_data"])
def test_off_or_no_data_confirms_as_today_without_a_day_trust(people, tid, clock, monkeypatch, how):
    amy = people["amy"]
    browser = _after_midnight(amy, tid, clock)
    if how == "off":
        _set(tid, "off")
    elif how == "install_off":
        monkeypatch.setattr(settings, "SIGN_IN_COUNTRIES", "off")
    else:
        monkeypatch.setattr(countries, "_table", None)
    lyon = _on(browser, LYON)
    _go_on(lyon, amy, clock)
    assert _trust(amy) == MIDNIGHT
    assert _networks(amy) == [("2.7.7.0/24", True, 0)]
    assert _code(_on(browser, LILLE).get(f"{A}/session")) == PAUSED    # 7a's rule exactly


def test_outside_by_the_lookups_remembered_answer_gives_no_day_trust(people, tid, clock):
    amy = people["amy"]
    browser = _after_midnight(amy, tid, clock, "alert")
    _set(tid, "alert", second_source=True)
    with base.SessionLocal() as s:
        s.add(m.NetworkCountry(network=PARIS_NET, country="US", answered_at=lookup._now()))
        s.commit()
    paris = _on(browser, PARIS)
    _go_on(paris, amy, clock)
    assert _trust(amy) == MIDNIGHT
    assert [k for k, *_ in _events(amy)] == [K.outside_country]


def test_the_super_administrator_is_never_checked(tid, clock):
    _set(tid, "block")
    root = make_user(None, "super_admin", email="root@example.test")
    browser = _signed_in(root, clock)
    _go_on(_from(browser, US), root, clock)
    assert _events(root) == []


# --- the API's description ----------------------------------------------------------------------------
def test_the_401_of_the_code_to_go_on_says_what_outside_country_means():
    said = app.openapi()["paths"]["/api/v1/auth/session/confirm"]["post"]["responses"]["401"]["description"]
    assert "`outside_country`" in said and "`network_code_failed`" in said
