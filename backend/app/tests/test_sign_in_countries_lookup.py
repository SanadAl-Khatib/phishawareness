"""Saving the lookup tick checks the saver's own network with it (Phase 7b,
step 4 item 6: N187, N209; design calls N299 onward). PUT
/manage/sign-in-countries with the tick on, Alert or Block, an organisation
administrator, and the files putting the saver's network inside: the lookup is
waited for (at most LOOKUP_WAIT_S) BEFORE the save's transaction. Outside by the
service: 409 own_network_outside, nothing saved, the code not used. No answer:
saved by the files, with a warning. GET's "your address now" gives the
remembered answer too - it never waits. A fake provider replaces the opener;
nothing is sent outside."""
from __future__ import annotations

import threading
import time

import pytest
from sqlalchemy import text

import app.db.base as base
from app.api.manage import sign_in_countries as route
from app.config import settings
from app.countries import lookup
from app.tests import test_sign_in_countries as page
from app.tests.test_country_lookup_sign_in import _Provider, _settle
from app.tests.test_sign_in_countries import ALERT, FR, OFFICE, Browser, _refused_and_code_kept, _row

clock, org, table = page.clock, page.org, page.table           # its fixtures

BLOCK = {**ALERT, "mode": "block"}
TICKED = {"second_source": True}


@pytest.fixture
def provider(monkeypatch):
    fake = _Provider()
    monkeypatch.setattr(lookup, "_OPENER", fake)
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP", "ipinfo")
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", "test-lookup-token")
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_DAILY_MAX", 10000)
    monkeypatch.setattr(route, "LOOKUP_WAIT_S", 0.5)
    lookup.clear()
    yield fake
    if fake.gate is not None:
        fake.gate.set()
    _settle()
    lookup.clear()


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
    calls, _ = _waits(monkeypatch)
    r = Browser(org["boss"], FR).put(org["tid"], **setting, **TICKED)
    assert r.status_code == 200, r.text
    assert r.json()["warning"] is None and _row(org["tid"])[3] is True
    assert calls == [("2.1.2.0/24", route.LOOKUP_WAIT_S)] and provider.requests == ["2.1.2.0"]


@pytest.mark.parametrize("setting", [ALERT, BLOCK])
def test_the_services_outside_answer_refuses_and_keeps_the_code(org, table, provider, setting):
    provider.country = "US"
    boss = Browser(org["boss"], FR)
    code = _refused_and_code_kept(boss, org["tid"], "own_network_outside", **setting, **TICKED)
    assert boss.put(org["tid"], code=code, **setting).status_code == 200       # the code still works


def test_the_saves_question_counts_on_the_savers_account(org, table, provider, monkeypatch):
    monkeypatch.setattr(lookup, "ACCOUNT_DAILY_MAX", 0)                 # the early review's S4 (b), N328
    r = Browser(org["boss"], FR).put(org["tid"], **BLOCK, **TICKED)
    assert (r.status_code, r.json()["warning"]) == (200, route.NO_ANSWER)
    assert provider.requests == []


def test_no_answer_in_time_saves_by_the_files_with_a_warning(org, table, provider):
    provider.gate = threading.Event()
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
    provider.gate = threading.Event()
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
