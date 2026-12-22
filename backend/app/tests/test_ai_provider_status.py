"""Phase 9c, K3 (PLAN_PHASE9C_BUILD.md 5.3; BD-03, SR-12, N2984, N3108): GET /api/v1/ai-provider - the
install's AI provider as the super administrator's screen shows it, and nothing of the key but whether it is
set.

* The super administrator only: every other role 403, a request with no session 401 - an unfinished sign-in
  (its second step not done) is no session.
* The answer's shape exactly as 5.3 writes it: the provider; whether a key is set, when and by whom; the model
  and the models offered (Opus 5.5 first - the default -, Sonnet 5.5); the three caps; the organisations
  ticked (id and name); the last Test (time, ok, ms, model, status word - none until one is recorded whole);
  today's counts (the UTC day's drafts, settled cost and reserved worst cases, in millionths of a dollar - a
  day with no row is zeros); whether AI_DRAFTS is off; whether the breaker is open; who saved the form last.
  No row yet: no key, the defaults, nobody.
* Never the key, nor a part of it (its tail, its start). Whether it is set is read from what the column
  stores, never decrypted - the status opens while the key cannot be read with this server's ENCRYPTION_KEY -
  and the ticked organisations by their columns, never a Tenant row (loading one decrypts its six secrets).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

import app.db.base as base
from app.ai import breaker
from app.config import settings
from app.crypto import CryptoError
from app.db import models as m
from app.main import app
from app.tests import ai_provider_cases as cases
from app.tests.accounts import password_step, step_headers
from app.tests.ai_provider_cases import (
    CAPS,
    MODELS,
    OPUS,
    SONNET,
    URL,
    Console,
    holds_any,
    made_up_key,
    saved_row,
    under_another_key,
)

own_key, clock, install = cases.own_key, cases.clock, cases.install        # the shared fixtures

T = datetime(2026, 12, 18, 16, 5, 7, tzinfo=timezone.utc)
FIELDS = {"provider", "key_set", "key_set_at", "key_set_by", "model", "models", "per_run_cap",
          "daily_draft_cap", "daily_cost_cap_cents", "ticked", "last_test", "today", "drafts_off",
          "breaker_open", "updated_at", "updated_by"}


def _time(value):
    return None if value is None else datetime.fromisoformat(value)


def _day_row(day: date, drafts: int, cost: int, reserved: int) -> None:
    with base.SessionLocal() as s:
        s.add(m.AIDay(day=day, drafts=drafts, cost_micro_usd=cost, reserved_micro_usd=reserved))
        s.commit()


def _ticked(*tenant_ids: str, by: str = "root@install.test") -> None:
    with base.SessionLocal() as s:
        s.add_all(m.AIProviderTenant(tenant_id=tid, ticked_by=by) for tid in tenant_ids)
        s.commit()


# --- who may read it --------------------------------------------------------------------------------------
@pytest.mark.parametrize("who", ["boss", "op", "viewer"])
def test_every_role_but_the_super_administrator_is_refused(install, who):
    r = Console(install[who]).get()
    assert r.status_code == 403, r.text
    assert set(r.json()) == {"detail"}


def test_a_request_with_no_session_is_refused_as_signed_out(install):
    r = TestClient(app).get(URL)
    assert (r.status_code, r.json()["code"]) == (401, "signed_out")


def test_a_sign_in_whose_second_step_is_not_done_is_no_session(install):
    browser = TestClient(app)
    half = password_step(browser, install["root"]["email"], install["root"]["password"])
    assert half.status_code == 200 and half.json()["next"] == "code"
    r = browser.get(URL, headers=step_headers(half))
    assert (r.status_code, r.json()["code"]) == (401, "signed_out")


def test_the_super_administrator_reads_it(install):
    assert Console(install["root"]).get().status_code == 200


# --- what it says -----------------------------------------------------------------------------------------
def test_with_no_row_yet_it_says_no_key_the_defaults_and_nobody(install):
    j = Console(install["root"]).get().json()
    assert set(j) == FIELDS
    assert j == {"provider": "anthropic", "key_set": False, "key_set_at": None, "key_set_by": None,
                 "model": SONNET, "models": MODELS, **CAPS, "ticked": [], "last_test": None,
                 "today": {"day": "2026-12-19", "drafts": 0, "cost_micro_usd": 0, "reserved_micro_usd": 0},
                 "drafts_off": True, "breaker_open": False, "updated_at": None, "updated_by": None}


def test_a_saved_provider_is_read_back_whole(install):
    key = made_up_key()
    saved_row(model=SONNET, api_key=key, key_set_at=T, key_set_by="root@install.test", per_run_cap=7,
              daily_draft_cap=40, daily_cost_cap_cents=250, updated_at=T + timedelta(minutes=2),
              updated_by="root2@install.test", last_test_at=T + timedelta(minutes=3), last_test_ok=True,
              last_test_ms=812, last_test_model=SONNET, last_test_detail="ok")
    _ticked(install["other"], install["tid"])
    _day_row(date(2026, 12, 19), 3, 41_000, 170_000)
    _day_row(date(2026, 12, 18), 9, 99_000, 0)                     # yesterday's: not today's
    r = Console(install["root"]).get()
    j = r.json()
    assert holds_any(r.text, key) == []
    assert (j["provider"], j["key_set"], _time(j["key_set_at"]), j["key_set_by"]) == (
        "anthropic", True, T, "root@install.test")
    assert (j["model"], j["models"], j["per_run_cap"], j["daily_draft_cap"], j["daily_cost_cap_cents"]) == (
        SONNET, MODELS, 7, 40, 250)
    assert j["ticked"] == [{"id": install["tid"], "name": "Northwind"},
                           {"id": install["other"], "name": "Southwind"}]          # by name
    assert {**j["last_test"], "at": _time(j["last_test"]["at"])} == {
        "at": T + timedelta(minutes=3), "ok": True, "ms": 812, "model": SONNET, "status": "ok"}
    assert j["today"] == {"day": "2026-12-19", "drafts": 3, "cost_micro_usd": 41_000,
                          "reserved_micro_usd": 170_000}
    assert (_time(j["updated_at"]), j["updated_by"]) == (T + timedelta(minutes=2), "root2@install.test")


def test_the_times_carry_their_offset(install):
    saved_row(key_set_at=T, updated_at=T, last_test_at=T, last_test_ok=False, last_test_ms=5000,
              last_test_model=OPUS, last_test_detail="timeout")
    j = Console(install["root"]).get().json()
    for value in (j["key_set_at"], j["updated_at"], j["last_test"]["at"]):
        assert datetime.fromisoformat(value).utcoffset() == timedelta(0), value


@pytest.mark.parametrize("missing", ["last_test_ok", "last_test_ms", "last_test_model", "last_test_detail"])
def test_a_test_not_recorded_whole_is_no_last_test(install, missing):
    """K7 writes the five together; a row with one of them missing (a hand edit) shows no last Test rather
    than failing the screen."""
    whole = {"last_test_at": T, "last_test_ok": True, "last_test_ms": 640, "last_test_model": OPUS,
             "last_test_detail": "ok"}
    saved_row(**{**whole, missing: None})
    assert Console(install["root"]).get().json()["last_test"] is None


def test_a_failed_test_is_shown_as_failed(install):
    saved_row(last_test_at=T, last_test_ok=False, last_test_ms=60_000, last_test_model=OPUS,
              last_test_detail="timeout")
    assert {k: v for k, v in Console(install["root"]).get().json()["last_test"].items() if k != "at"} == {
        "ok": False, "ms": 60_000, "model": OPUS, "status": "timeout"}


@pytest.mark.parametrize(("now", "day"), [
    (datetime(2026, 12, 19, 23, 59, tzinfo=timezone.utc), "2026-12-19"),
    (datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc), "2026-12-20"),
    # 01:30 in Amman (UTC+3) on the 20th is still the 19th in UTC (N3108: the UTC day, as the lookup's)
    (datetime(2026, 12, 20, 1, 30, tzinfo=timezone(timedelta(hours=3))), "2026-12-19"),
], ids=["the day's last minute", "midnight UTC", "a later local day"])
def test_today_is_the_utc_day(install, clock, now, day):
    _day_row(date(2026, 12, 19), 4, 10, 20)
    _day_row(date(2026, 12, 20), 1, 30, 40)
    clock[0] = now
    want = {"2026-12-19": (4, 10, 20), "2026-12-20": (1, 30, 40)}[day]
    assert Console(install["root"]).get().json()["today"] == {
        "day": day, "drafts": want[0], "cost_micro_usd": want[1], "reserved_micro_usd": want[2]}


@pytest.mark.parametrize("on", [True, False], ids=["drafts on", "drafts off"])
def test_drafts_off_says_the_switch(install, monkeypatch, on):
    monkeypatch.setattr(settings, "AI_DRAFTS", on)
    assert Console(install["root"]).get().json()["drafts_off"] is (not on)


def test_breaker_open_says_the_breaker(install, monkeypatch):
    console = Console(install["root"])
    assert console.get().json()["breaker_open"] is False
    monkeypatch.setattr(breaker, "is_open", lambda now=None: True)
    assert console.get().json()["breaker_open"] is True


# --- read without decrypting ------------------------------------------------------------------------------
def test_the_status_opens_while_the_key_cannot_be_read(install):
    key = made_up_key()
    saved_row(model=SONNET, key_set_at=T, key_set_by="root@install.test", per_run_cap=3)
    stored = under_another_key(key)
    with base.SessionLocal() as s, pytest.raises(CryptoError), m.ai_key_read():   # the premise: unreadable
        s.execute(select(m.AIProvider.api_key)).scalar_one()
    r = Console(install["root"]).get()
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["key_set"], j["model"], j["per_run_cap"], _time(j["key_set_at"])) == (True, SONNET, 3, T)
    assert holds_any(r.text, key) == [] and stored not in r.text


@pytest.mark.parametrize("stored", [None, ""], ids=["NULL", "empty"])
def test_a_key_column_with_nothing_in_it_is_no_key(install, stored):
    saved_row()
    with base.SessionLocal() as s:
        s.execute(text("UPDATE ai_provider SET api_key = :v"), {"v": stored})
        s.commit()
    assert Console(install["root"]).get().json()["key_set"] is False


def test_the_ticked_organisations_are_read_by_their_columns(install):
    """An organisation whose secrets this server cannot read (another ENCRYPTION_KEY) is named all the
    same."""
    _ticked(install["tid"])
    from app.tests.test_requests_secret_it_cannot_read import _under_another_key
    _under_another_key(install["tid"], ["webhook_secret", "portal_service_token"])     # its row cannot load
    r = Console(install["root"]).get()
    assert r.status_code == 200, r.text
    assert r.json()["ticked"] == [{"id": install["tid"], "name": "Northwind"}]


# --- the description ----------------------------------------------------------------------------------------
def test_the_answer_is_described_as_it_is_sent():
    spec = app.openapi()
    op = spec["paths"][URL]["get"]
    out = op["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].rsplit("/", 1)[1]
    props = spec["components"]["schemas"][out]["properties"]
    assert set(props) == FIELDS
    assert set(spec["components"]["schemas"][out]["required"]) == FIELDS          # each always there
    assert {"401", "403"} <= set(op["responses"])
