"""FX125 for the portal (the backend's test_not_asked_counts_by_the_asker.py; the final review's FS-1, N636):
an employee's sign-in the portal's lookup service could not be asked about counts ONCE in the "could not be
asked" number the portal sends with its daily summary, however its questions ended - refused unsent, or sent
and failed: the password step's early question and Block's wait never count, the late ask always does - also
when it joins a question in flight; two sign-ins that join one question count two. A running session's pair
counts once a UTC day, its re-ask sent and failed included. The reviewer's proofs
(pt_c47/rr3/final_server/proof/test_fs_fx121_portal_twin.py), each then counting 1, and the backend's other
cases. The provider is faked at the lookup's opener; only the lookup's clock besides."""
from __future__ import annotations

import threading
from datetime import datetime, timezone

import pytest
from sqlalchemy.exc import OperationalError

import app.db as dbm
from app import models as m
from app.countries import lookup
from app.tests import test_employee_session_countries as s
from app.tests import test_employee_session_lookup as sl
from app.tests import test_employee_sign_in_countries as c
from app.tests import test_employee_sign_in_lookup as lk
from app.tests.accounts import code_for, make_employee, password_step, secret_of, step_headers

mail_env, table, clock = sl.mail_env, sl.table, sl.clock              # their fixtures
provider, people, late = sl.provider, sl.people, sl.late
T0 = datetime(2026, 11, 12, 10, 0, tzinfo=timezone.utc)
BOB, FR_TOO = "bob@acme.test", "2.1.2.77"                            # FR_TOO: Ann's network (2.1.2.0/24)
FR_FIRST, DE_FIRST = s.FR_NET.split("/")[0], s.DE_NET.split("/")[0]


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


def _clock(monkeypatch) -> list:
    t = [T0]
    monkeypatch.setattr(lookup, "_now", lambda: t[0])
    return t


def _password(email=c.ANN, ip=c.FR_IP):
    """The password step: (the browser, its answer) - the early question asked."""
    browser = c._browser(ip)
    first = password_step(browser, email)
    assert first.status_code == 200, first.text
    return browser, first


def _code(browser, first, email=c.ANN):
    return browser.post(c.CODE, json={"code": code_for(secret_of(email))}, headers=step_headers(first))


def _down(provider, monkeypatch):
    def down(req, timeout=None):
        provider.requests.append(req.full_url.rsplit("/", 1)[1])
        raise OSError("the service cannot be reached")
    monkeypatch.setattr(provider, "open", down)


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
def test_an_employees_sign_in_whose_questions_went_out_and_failed_counts_once(people, provider, late,
                                                                              monkeypatch, mode, in_row):
    t = _clock(monkeypatch)
    monkeypatch.setattr(lookup, "_in_row", in_row)                   # failures in a row so far; the breaker
    monkeypatch.setattr(lookup, "_open_until", None)                 # CLOSED
    _down(provider, monkeypatch)
    lk._set(mode)
    browser, first = _password()                                     # France: inside by the files
    lk._settle()                                                     # she types her code: the early one ended
    assert _code(browser, first).status_code == 200                  # let in by the files alone
    lk._settle()
    assert provider.requests and _not_asked_today(t[0]) == 1


def test_a_sessions_pair_refused_then_sent_and_failed_counts_once_that_day(people, provider, late,
                                                                           monkeypatch):
    browser = s._signed_in()                                         # Ann, from France, no setting yet
    lk._set("alert")
    t = _clock(monkeypatch)
    _down(provider, monkeypatch)
    away = s._from(browser, s.DE_IP)
    monkeypatch.setattr(lookup, "_open_until", T0 + lookup.BREAKER_FOR)
    away.get(s.SESSION)                                              # 10:00: refused unsent - counted
    lk._settle()
    t[0] += lookup.BREAKER_FOR                                       # 10:05: the breaker has closed
    away.get(s.SESSION)                                              # asked again: out, and it fails
    lk._settle()
    assert provider.requests == [DE_FIRST] and _not_asked_today(t[0]) == 1


def test_a_sign_in_whose_early_question_met_the_days_cap_counts_once(people, provider, late, monkeypatch):
    t = _clock(monkeypatch)
    monkeypatch.setattr(lookup.settings, "COUNTRY_LOOKUP_DAILY_MAX", 1)
    with dbm.SessionLocal() as db:
        db.add(m.PortalCountryLookupDay(day=T0.date(), asked=1, not_asked=0))     # another process used it
        db.commit()
    lk._set("alert")
    browser, first = _password()
    lk._settle()
    assert _code(browser, first).status_code == 200
    lk._settle()
    assert provider.requests == [] and lookup._capped_on == T0.date()
    assert _not_asked_today(t[0]) == 1


def test_a_sign_in_whose_questions_met_a_database_error_counts_once(people, provider, late, monkeypatch):
    t = _clock(monkeypatch)

    def broken(day):
        raise OperationalError("UPDATE portal_country_lookup_days", {}, Exception("disk I/O error"))
    monkeypatch.setattr(lookup, "_reserve", broken)
    lk._set("alert")
    browser, first = _password()
    lk._settle()
    assert _code(browser, first).status_code == 200
    lk._settle()
    assert provider.requests == [] and _not_asked_today(t[0]) == 1


def test_a_late_ask_that_joins_the_early_question_in_flight_counts_once(people, provider, late, monkeypatch):
    t = _clock(monkeypatch)
    gate = _held_then_down(provider, monkeypatch)
    lk._set("alert")
    browser, first = _password()
    lk._until(lambda: provider.requests)                             # the early question is out, held
    assert _code(browser, first).status_code == 200                  # its late ask joins it
    gate.set()
    lk._settle()
    assert provider.requests == [FR_FIRST] and _not_asked_today(t[0]) == 1


def test_two_sign_ins_that_join_one_question_count_two(people, fake_pa, provider, late, monkeypatch):
    make_employee(fake_pa, BOB)
    t = _clock(monkeypatch)
    gate = _held_then_down(provider, monkeypatch)
    lk._set("alert")
    browser, first = _password()
    lk._until(lambda: provider.requests)                             # Ann's early question is out, held
    assert _code(browser, first).status_code == 200                  # her late ask joins it
    other, its_first = _password(BOB, FR_TOO)                        # the same network: Bob's early ask joins
    assert _code(other, its_first, BOB).status_code == 200
    gate.set()
    lk._settle()
    assert provider.requests == [FR_FIRST] and _not_asked_today(t[0]) == 2
