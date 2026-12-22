"""Saving the lookup tick checks the saver's own network with it (Phase 7b,
step 4 item 6: N187, N209; design calls N299 onward). PUT
/manage/sign-in-countries with the tick on, Alert or Block, an organisation
administrator, and the files putting the saver's network inside: the lookup is
waited for (at most LOOKUP_WAIT_S) BEFORE the save's transaction. Outside by the
service: 409 own_network_outside_lookup (FX33), nothing saved, the code not used. No answer:
saved by the files, with a warning. GET's "your address now" gives the
remembered answer too - it never waits. A fake provider replaces the opener;
nothing is sent outside."""
from __future__ import annotations

import threading
import time
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import text

import app.db.base as base
from app.api.manage import sign_in_countries as route
from app.config import settings
from app.countries import lookup
from app.db import models as m
from app.tests import test_sign_in_countries as page
from app.tests.test_country_lookup_sign_in import _Provider, _settle, a_connection
from app.tests.test_sign_in_countries import ALERT, FR, OFFICE, Browser, _refused_and_code_kept, _row

clock, org, table = page.clock, page.org, page.table           # its fixtures

BLOCK = {**ALERT, "mode": "block"}
TICKED = {"second_source": True}


@pytest.fixture
def provider(monkeypatch):
    """The fake service. A save waits for its answer as long as it takes - 30 s at most, far past any answer
    of the fake's: the wait ends on the answer, so a loaded PC's slow worker changes nothing (Phase 9c, F-c;
    with the 0.5 s it was, a test failed there now and then - FX61's flake). A test that wants no answer in
    time says so: no_answer_in_time."""
    fake = _Provider()
    monkeypatch.setattr(lookup, "_OPENER", fake)
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP", "ipinfo")
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", "test-lookup-token")
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_DAILY_MAX", 10000)
    monkeypatch.setattr(route, "LOOKUP_WAIT_S", 30)
    lookup.clear()
    yield fake
    if fake.gate is not None:
        fake.gate.set()
    _settle()
    lookup.clear()


def no_answer_in_time(provider, monkeypatch):
    """The service holds its answer back until the test's end; a save waits for it half a second."""
    provider.gate = threading.Event()
    monkeypatch.setattr(route, "LOOKUP_WAIT_S", 0.5)


def _waits(monkeypatch):
    calls, begun, real = [], threading.Event(), lookup.wait

    def spy(network, seconds, **kw):
        calls.append((network, seconds))
        begun.set()
        return real(network, seconds, **kw)
    monkeypatch.setattr(lookup, "wait", spy)
    return calls, begun


# --- the save ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("setting", [ALERT, BLOCK])
def test_the_services_inside_answer_saves(org, table, provider, monkeypatch, setting):
    """FX61 (agent A's FA2 - a flake under load): the save's wait ends on its question's own answer. The
    service answers 0.6 s late here, and its answer is taken."""
    answer = provider.open                               # the service answers 0.6 s late
    monkeypatch.setattr(provider, "open", lambda req, timeout=None: time.sleep(0.6) or answer(req, timeout))
    calls, _ = _waits(monkeypatch)
    r = Browser(org["boss"], FR).put(org["tid"], **setting, **TICKED)
    assert r.status_code == 200, r.text
    assert r.json()["warning"] is None and _row(org["tid"])[3] is True
    assert calls == [("2.1.2.0/24", route.LOOKUP_WAIT_S)] and provider.requests == ["2.1.2.0"]


@pytest.mark.parametrize("setting", [ALERT, BLOCK])
def test_the_services_outside_answer_refuses_and_keeps_the_code(org, table, provider, setting):
    provider.country = "US"
    boss = Browser(org["boss"], FR)
    code = _refused_and_code_kept(boss, org["tid"], "own_network_outside_lookup", **setting, **TICKED)
    assert boss.put(org["tid"], code=code, **setting).status_code == 200       # the code still works


def test_the_saves_question_counts_on_the_savers_account(org, table, provider, monkeypatch):
    monkeypatch.setattr(lookup, "ACCOUNT_DAILY_MAX", 0)                 # the early review's S4 (b), N328
    r = Browser(org["boss"], FR).put(org["tid"], **BLOCK, **TICKED)
    assert (r.status_code, r.json()["warning"]) == (200, route.NO_ANSWER)
    assert provider.requests == []


def test_no_answer_in_time_saves_by_the_files_with_a_warning(org, table, provider, monkeypatch):
    no_answer_in_time(provider, monkeypatch)
    started = time.monotonic()
    r = Browser(org["boss"], FR).put(org["tid"], **BLOCK, **TICKED)
    assert time.monotonic() - started >= route.LOOKUP_WAIT_S
    assert r.status_code == 200, r.text
    assert r.json()["warning"] == route.NO_ANSWER
    assert _row(org["tid"])[0] == "block"


def test_the_services_no_country_saves_without_a_warning(org, table, provider):
    provider.country = None
    r = Browser(org["boss"], FR).put(org["tid"], **BLOCK, **TICKED)
    assert (r.status_code, r.json()["warning"]) == (200, None)


@pytest.mark.parametrize("who, ip, setting", [
    ("boss", FR, ALERT),                       # the tick off: not asked
    ("boss", OFFICE, {**ALERT, **TICKED}),     # a private network: never sent
    ("root", FR, {**ALERT, **TICKED}),         # the super administrator is not covered (N187)
    ("boss", FR, {"mode": "off", "countries": [], "time_zone": "Europe/Paris", **TICKED}),   # Off
])
def test_nothing_is_asked_otherwise(org, table, provider, monkeypatch, who, ip, setting):
    calls, _ = _waits(monkeypatch)
    r = Browser(org[who], ip).put(org["tid"], **setting)
    assert r.status_code == 200, r.text
    _settle()
    assert calls == [] and provider.requests == []


def test_another_writer_gets_through_while_a_save_waits(org, table, provider, monkeypatch):
    _, begun = _waits(monkeypatch)
    no_answer_in_time(provider, monkeypatch)
    boss, answers = Browser(org["boss"], FR), []
    saving = threading.Thread(
        target=lambda: answers.append(boss.put(org["tid"], **BLOCK, **TICKED).status_code))
    saving.start()
    assert begun.wait(5)
    with base.engine.connect() as other:                     # another writer, who gives up after 0.2 s
        other.exec_driver_sql("PRAGMA busy_timeout = 200")
        other.execute(text("UPDATE tenants SET name = 'Northwind Ltd' WHERE id = :t"), {"t": org["tid"]})
        other.commit()
    saving.join(10)
    assert answers == [200]


def test_while_a_save_waits_its_connection_is_free_for_others(org, table, provider, monkeypatch,
                                                              one_connection_pool):
    """FX26 (the database review's D3, N444): the save's wait for the lookup
    holds no database connection - a pool of ONE: while it waits, another
    user of the database gets it; the save goes on after."""
    had = []

    def wait(network, seconds, **kw):
        had.append(a_connection())
        return "FR"
    monkeypatch.setattr(lookup, "wait", wait)
    r = Browser(org["boss"], FR).put(org["tid"], **BLOCK, **TICKED)
    assert r.status_code == 200, r.text
    assert had == [True] and _row(org["tid"])[0] == "block"


# --- the page: "your address now" with both answers -------------------------------------------------
def test_the_page_gives_the_remembered_answer_with_the_tick_and_never_waits(org, table, provider,
                                                                            monkeypatch):
    boss = Browser(org["boss"], FR)
    provider.country = "DE"
    assert boss.put(org["tid"], **ALERT, **TICKED).status_code == 200
    calls, _ = _waits(monkeypatch)
    page = boss.get(org["tid"]).json()["your_address"]
    assert page == {"country": "FR", "name": "France (FR)", "second": "DE", "second_name": "Germany (DE)"}
    lookup.clear()                                            # nothing remembered in this process...
    with base.SessionLocal() as s:                            # ... nor in the table
        s.execute(text("DELETE FROM network_countries"))
        s.commit()
    assert boss.get(org["tid"]).json()["your_address"]["second"] is None
    _settle()
    assert calls == [] and provider.requests == ["2.1.2.0"]   # the page asked nothing


def test_the_page_says_the_services_no_country(org, table, provider):
    provider.country = None
    boss = Browser(org["boss"], FR)
    assert boss.put(org["tid"], **ALERT, **TICKED).status_code == 200
    assert boss.get(org["tid"]).json()["your_address"]["second_name"] == route.NO_COUNTRY_NAME


def test_without_the_tick_the_page_gives_no_second_answer(org, table, provider):
    boss = Browser(org["boss"], FR)
    assert boss.put(org["tid"], **ALERT, **TICKED).status_code == 200
    assert boss.put(org["tid"], **ALERT).status_code == 200
    assert boss.get(org["tid"]).json()["your_address"]["second"] is None


# --- the page: the lookup's state (N208; N389, approved by the main session) ------------------------
# The clock is page.NOW, 12 November 10:00 UTC: "yesterday" is 11 November (the lookup's days are UTC).
def _at(*args):
    return datetime(*args, tzinfo=timezone.utc)


def _kept(*answers, days=()):
    """Answers the lookup service gave (network, country, when) and its days' counts (day, asked,
    not asked), as the lookup module writes them - any process's."""
    with base.SessionLocal() as s:
        s.add_all([m.NetworkCountry(network=n, country=c, answered_at=at) for n, c, at in answers])
        s.add_all([m.CountryLookupDay(day=d, asked=a, not_asked=n) for d, a, n in days])
        s.commit()


THREE_DAYS = [(date(2026, 11, 12), 9, 5), (date(2026, 11, 11), 40, 3), (date(2026, 11, 10), 50, 7)]


def test_the_page_gives_the_last_answer_and_yesterdays_misses(org, table, clock, provider):
    _kept(("2.1.2.0/24", "FR", _at(2026, 11, 12, 9, 30)), ("5.1.4.0/24", None, _at(2026, 11, 11, 22, 0)),
          days=THREE_DAYS)
    j = Browser(org["boss"], FR).get(org["tid"]).json()
    assert j["lookup"] == {"provider": "IPinfo Lite", "credit": "IP address data is powered by IPinfo",
                           "credit_url": "https://ipinfo.io", "service": True,
                           "last_answer": "2026-11-12T09:30:00Z", "not_asked_yesterday": 3}
    assert provider.requests == []                            # the page asked nothing


def test_the_saves_answer_gives_the_lookups_state_too(org, table, clock, provider):
    _kept(("2.1.2.0/24", "FR", _at(2026, 11, 11, 8, 0)), days=THREE_DAYS)
    r = Browser(org["boss"], FR).put(org["tid"], **ALERT)
    assert r.status_code == 200, r.text
    lk = r.json()["lookup"]
    assert (lk["service"], lk["last_answer"], lk["not_asked_yesterday"]) == (True, "2026-11-11T08:00:00Z", 3)


def test_the_days_counts_follow_the_clock(org, table, clock, provider):
    _kept(days=THREE_DAYS)
    boss = Browser(org["boss"], FR)
    clock[0] = _at(2026, 11, 13, 0, 5)                        # past midnight UTC: 12 November is yesterday
    assert boss.get(org["tid"]).json()["lookup"]["not_asked_yesterday"] == 5
    clock[0] = _at(2026, 11, 20, 10, 0)                       # no row for yesterday: none missed
    assert boss.get(org["tid"]).json()["lookup"]["not_asked_yesterday"] == 0


def test_without_a_service_the_page_still_gives_what_was_kept(org, table, clock):
    _kept(("2.1.2.0/24", "FR", _at(2026, 11, 12, 9, 30)), days=THREE_DAYS)     # the key was taken away since
    lk = Browser(org["boss"], FR).get(org["tid"]).json()["lookup"]
    assert (lk["provider"], lk["service"], lk["last_answer"], lk["not_asked_yesterday"]) == (
        "IPinfo Lite", False, "2026-11-12T09:30:00Z", 3)


def test_the_lookups_state_has_its_openapi_words(org):
    from app.main import app
    schemas = app.openapi()["components"]["schemas"]
    assert schemas["SignInCountriesOut"]["properties"]["lookup"]["$ref"].endswith("/LookupStateOut")
    words = " ".join(schemas["LookupStateOut"]["description"].split())
    for said in ("credit line", "wherever its answers are shown",
                 "how many times it could not be asked yesterday (UTC) - those sign-ins and signed-in "
                 "sessions were checked with the registry files only", "never its key"):
        assert said in words
