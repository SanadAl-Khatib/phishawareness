"""FX125 (the final review's FS-1, N636): a sign-in the lookup service could not be asked about counts ONCE
in the "could not be asked" number - the setting page's and the daily summary's ("could not be asked N times
yesterday - those sign-ins and signed-in sessions were checked with the registry files only") - however its
questions ended: refused unsent, or sent and failed. The password step's early question and Block's wait
never count (they pass
`counted`), the late ask always does - also when it joins a question already in flight; two sign-ins that join
one question count two. A running session's (session, network) pair counts once a UTC day, its re-ask sent and
failed included. The reviewer's proofs (pt_c47/rr3/final_server/proof/test_fs_fx121_sent_and_failed.py), each
then counting 1: Alert and Block, a fresh outage and a long one (the breaker closed again); a session's pair;
plus the day's cap met at the question's reservation, a database error there, a late ask that joins the early
question in flight, and two sign-ins that join one question (2).
Only the lookup's clock and the service's opener are played (the provider fake)."""
from __future__ import annotations

import threading
from datetime import datetime, timezone

import pytest
from sqlalchemy.exc import OperationalError

import app.db.base as base
from app.countries import lookup
from app.db import models as m
from app.tests import test_country_lookup_running as lr
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import password_step

people, tid, clock, provider, late = lr.people, lr.tid, lr.clock, lr.provider, lr.late      # their fixtures
_country_data = lr._country_data
T0 = datetime(2026, 11, 12, 10, 0, tzinfo=timezone.utc)
HOME_FIRST = lr.HOME_NET.split("/")[0]


def _pool_idle(seconds=10):
    """Every task given to the lookup's workers before now has finished (a refusal is counted by one)."""
    meet = threading.Barrier(lookup.WORKERS + 1)
    held = [lookup._POOL.submit(meet.wait, seconds) for _ in range(lookup.WORKERS)]
    meet.wait(seconds)
    for one in held:
        one.result(seconds)


def _not_asked_today(now) -> int:
    _pool_idle()
    return lookup.state(now=now).not_asked_today


def _password(user, ip=lr.HOME):
    """The password step: (the browser, the headers of its second step) - the early question asked."""
    browser = watch._browser(ip=ip)
    return browser, watch._second_step(browser, password_step(browser, user["email"], user["password"]))


def _code(user, browser, headers, clock):
    return browser.post(f"{lr.A}/login/code", headers=headers,
                        json={"code": watch._code(user["totp_secret"], clock)})


def _held_then_down(provider, monkeypatch):
    """The service holds each question until the gate opens, then cannot be reached."""
    gate = threading.Event()

    def held(req, timeout=None):
        provider.requests.append(req.full_url.rsplit("/", 1)[1])
        gate.wait(10)
        raise OSError("the service cannot be reached")
    monkeypatch.setattr(provider, "open", held)
    return gate


@pytest.mark.parametrize("in_row", [0, 3], ids=["a fresh outage", "a long outage, the breaker closed again"])
@pytest.mark.parametrize("mode", ["alert", "block"])
def test_a_sign_in_whose_questions_went_out_and_failed_counts_once(people, tid, clock, provider, late,
                                                                   monkeypatch, mode, in_row):
    t = lr._lookup_clock(monkeypatch, T0)
    monkeypatch.setattr(lookup, "_in_row", in_row)                   # failures in a row so far; the breaker
    monkeypatch.setattr(lookup, "_open_until", None)                 # CLOSED
    lr._down(provider, monkeypatch)                                  # the service cannot be reached
    lr._set(tid, mode, second_source=True)
    amy = people["amy"]
    browser, headers = _password(amy)                                # France: inside by the files
    lr._settle()                                                     # she types her code: the early one ended
    assert _code(amy, browser, headers, clock).status_code == 200    # let in by the files alone
    lr._settle()
    assert provider.requests                                         # questions went out - and failed
    assert _not_asked_today(t[0]) == 1                               # ONE sign-in, counted once


def test_a_sessions_pair_refused_then_sent_and_failed_counts_once_that_day(people, tid, clock, provider, late,
                                                                           monkeypatch):
    browser = lr._ticked(people["amy"], tid, clock, "alert")
    t = lr._lookup_clock(monkeypatch, T0)
    lr._down(provider, monkeypatch)
    away = lr._from(browser, lr.PARIS)
    monkeypatch.setattr(lookup, "_open_until", T0 + lookup.BREAKER_FOR)
    away.get(f"{lr.A}/session")                                      # 10:00: refused unsent - counted
    lr._settle()
    t[0] += lookup.BREAKER_FOR                                       # 10:05: the breaker has closed
    away.get(f"{lr.A}/session")                                      # asked again: out, and it fails
    lr._settle()
    assert provider.requests == [lr.PARIS_FIRST] and _not_asked_today(t[0]) == 1


def test_a_sign_in_whose_early_question_met_the_days_cap_counts_once(people, tid, clock, provider, late,
                                                                     monkeypatch):
    """The process learns that the day's cap is used only at a question's reservation: the early question
    passes the start and is kept back there, unsent; the late ask is then refused for the cap."""
    t = lr._lookup_clock(monkeypatch, T0)
    monkeypatch.setattr(lookup.settings, "COUNTRY_LOOKUP_DAILY_MAX", 1)
    with base.SessionLocal() as s:
        s.add(m.CountryLookupDay(day=T0.date(), asked=1, not_asked=0))     # another process used it
        s.commit()
    lr._set(tid, "alert", second_source=True)
    amy = people["amy"]
    browser, headers = _password(amy)
    lr._settle()
    assert _code(amy, browser, headers, clock).status_code == 200
    lr._settle()
    assert provider.requests == [] and lookup._capped_on == T0.date()
    assert _not_asked_today(t[0]) == 1


def test_a_sign_in_whose_questions_met_a_database_error_counts_once(people, tid, clock, provider, late,
                                                                    monkeypatch):
    t = lr._lookup_clock(monkeypatch, T0)

    def broken(day):
        raise OperationalError("UPDATE country_lookup_days", {}, Exception("disk I/O error"))
    monkeypatch.setattr(lookup, "_reserve", broken)                  # every question's reservation fails
    lr._set(tid, "alert", second_source=True)
    amy = people["amy"]
    browser, headers = _password(amy)
    lr._settle()
    assert _code(amy, browser, headers, clock).status_code == 200
    lr._settle()
    assert provider.requests == [] and _not_asked_today(t[0]) == 1


def test_a_late_ask_that_joins_the_early_question_in_flight_counts_once(people, tid, clock, provider, late,
                                                                        monkeypatch):
    t = lr._lookup_clock(monkeypatch, T0)
    gate = _held_then_down(provider, monkeypatch)
    lr._set(tid, "alert", second_source=True)
    amy = people["amy"]
    browser, headers = _password(amy)
    lr._until(lambda: provider.requests)                             # the early question is out, held
    assert _code(amy, browser, headers, clock).status_code == 200    # its late ask joins it
    gate.set()                                                       # ... and it fails
    lr._settle()
    assert provider.requests == [HOME_FIRST] and _not_asked_today(t[0]) == 1


def test_two_sign_ins_that_join_one_question_count_two(people, tid, clock, provider, late, monkeypatch):
    t = lr._lookup_clock(monkeypatch, T0)
    gate = _held_then_down(provider, monkeypatch)
    lr._set(tid, "alert", second_source=True)
    amy, boss = people["amy"], people["boss"]
    browser, headers = _password(amy)
    lr._until(lambda: provider.requests)                             # amy's early question is out, held
    assert _code(amy, browser, headers, clock).status_code == 200    # her late ask joins it
    other, its_headers = _password(boss, ip=lr.HOME_TOO)             # the same network: his early ask joins,
    assert _code(boss, other, its_headers, clock).status_code == 200  # ... and his late ask
    gate.set()                                                       # the one question fails
    lr._settle()
    assert provider.requests == [HOME_FIRST] and _not_asked_today(t[0]) == 2
