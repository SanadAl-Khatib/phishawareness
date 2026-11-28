"""An organisation's trusted countries (Phase 7b, step 3: N185-N187, N196,
N209's stored tick; Q2 = A). The setting's module (accounts/trusted_countries:
what applies now, inside or outside, the end of the day) and its API
(GET / PUT /manage/sign-in-countries: who, the step-up, the refusals, the
record and the change email). The country data is the made-up sample of
test_countries.py (2.1.2.0/24 is in France, 5.1.4.0/24 in Germany); nothing
is downloaded and nothing is asked outside. Only the outermost I/O is
replaced: the client's address (the test client's), the clock, the mail
(the dev outbox)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app import countries
from app.accounts import trusted_countries as tc
from app.api.manage import sign_in_countries as route
from app.config import settings
from app.countries import lookup, parse
from app.db import models as m
from app.mail import mailer
from app.main import app
from app.tests.accounts import code_for, login, make_user, sent_mail

SAMPLE = Path(__file__).parent / "fixtures" / "delegated-sample.txt"
FR, DE, US = "2.1.2.9", "5.1.4.20", "3.200.1.7"   # addresses in France, Germany, the US
UNLISTED, OFFICE = "9.9.9.9", "10.1.2.3"          # in no block; a private network
NOW = datetime(2026, 11, 12, 10, 0, tzinfo=timezone.utc)   # two days after the sample's date


@pytest.fixture
def table(monkeypatch):
    monkeypatch.setattr(countries, "_table", None)
    countries.install(parse(SAMPLE.read_text(encoding="ascii").splitlines()))
    return countries.current()


@pytest.fixture
def no_table(monkeypatch):
    monkeypatch.setattr(countries, "_table", None)


@pytest.fixture
def clock(monkeypatch):
    now = [NOW]
    monkeypatch.setattr(route, "_now", lambda: now[0])
    return now


@pytest.fixture
def org(fresh_db, dev_mail):
    with base.SessionLocal() as s:
        mine, other = m.Tenant(name="Northwind"), m.Tenant(name="Southwind")
        s.add_all([mine, other])
        s.commit()
        tid, other_id = mine.id, other.id
    return {"tid": tid, "other": other_id,
            "root": make_user(None, "super_admin"),
            "boss": make_user(tid, "org_admin"), "boss2": make_user(tid, "org_admin"),
            "op": make_user(tid, "operator"), "viewer": make_user(tid, "dept_viewer"),
            "elsewhere": make_user(other_id, "org_admin")}


class Browser:
    """`user` signed in from `ip` (every request of the session comes from there)."""

    def __init__(self, user, ip):
        self.user = user
        self.client = TestClient(app, client=(ip, 50000))
        self.auth = {"Authorization": f"Bearer {login(self.client, user)}"}

    def get(self, tid):
        return self.client.get(f"/api/v1/tenants/{tid}/manage/sign-in-countries", headers=self.auth)

    def put(self, tid, code=None, **setting):
        body = {"code": code or code_for(self.user["totp_secret"]), **setting}
        return self.client.put(f"/api/v1/tenants/{tid}/manage/sign-in-countries", json=body,
                               headers=self.auth)


ALERT = {"mode": "alert", "countries": ["FR", "DE"], "time_zone": "Europe/Paris"}


def _row(tid):
    with base.SessionLocal() as s:
        row = s.get(m.SignInCountries, tid)
        return None if row is None else (row.mode.value, row.countries, row.time_zone,
                                         row.second_source, row.updated_by)


def _audit(action):
    with base.SessionLocal() as s:
        return [(a.tenant_id, a.actor, a.detail) for a in s.query(m.AuditLog).filter_by(action=action)]


def _misses(user):
    with base.SessionLocal() as s:
        return s.query(m.UserTotp).filter_by(user_id=user["id"]).one().failed_count


def _save(tid, **values):
    with base.SessionLocal() as s:
        s.merge(m.SignInCountries(tenant_id=tid, **values))
        s.commit()


def _effective(tid):
    with base.SessionLocal() as s:
        return tc.effective(s, tid)


# --- the module: what applies now (N185, N196) -------------------------------------------------
def test_an_organisation_without_a_row_is_off(org):
    assert _effective(org["tid"]) == tc.OFF


def test_a_saved_setting_applies(org):
    _save(org["tid"], mode=m.CountryMode.block, countries=["FR"], time_zone="Europe/Paris",
          second_source=True)
    assert _effective(org["tid"]) == tc.Setting("block", ("FR",), "Europe/Paris", True)


def test_a_setting_saved_off_is_off(org):
    _save(org["tid"], mode=m.CountryMode.off, countries=[], time_zone="Europe/Paris")
    assert _effective(org["tid"]) == tc.OFF


def test_the_install_switch_turns_every_organisation_off(org, monkeypatch):
    _save(org["tid"], mode=m.CountryMode.alert, countries=["FR"], time_zone="Europe/Paris")
    monkeypatch.setattr(settings, "SIGN_IN_COUNTRIES", "off")
    assert _effective(org["tid"]) == tc.OFF
    with base.SessionLocal() as s:                     # what was saved stays as it is
        assert tc.stored(s, org["tid"]).mode == "alert"


def test_no_organisation_is_off(org):
    assert _effective(None) == tc.OFF


# --- the module: inside or outside, by the registries' table (N182, N184) ---------------------------
SETTING = tc.Setting("alert", ("FR", "DE"), "Europe/Paris")


@pytest.mark.parametrize("network, where", [
    ("2.1.2.0/24", tc.INSIDE),             # France, listed
    ("5.1.4.0/24", tc.INSIDE),             # Germany, listed
    ("3.200.1.0/24", tc.OUTSIDE),          # the US, not listed
    ("9.9.9.0/24", tc.OUTSIDE),            # no country named: unknown is outside
    ("10.1.2.0/24", tc.INSIDE),            # a private network
    (None, tc.INSIDE),                     # no address at all: nothing to compare
])
def test_a_network_is_inside_or_outside_the_list(table, network, where):
    assert tc.inside(SETTING, network) == where


def test_without_data_the_check_is_skipped_not_inside(no_table):
    assert tc.inside(SETTING, "3.200.1.0/24") == tc.SKIPPED
    assert tc.inside(SETTING, "2.1.2.0/24") == tc.SKIPPED
    assert tc.inside(SETTING, "10.1.2.0/24") == tc.INSIDE      # a private network needs no data


def test_an_off_setting_has_nothing_outside(table):
    assert tc.inside(tc.OFF, "3.200.1.0/24") == tc.INSIDE


# --- the module: the end of the day, in the organisation's time zone (N188, Q2 = A) ---------------
def _utc(*args):
    return datetime(*args, tzinfo=timezone.utc)


@pytest.mark.parametrize("zone, now, end", [
    # east of UTC: Tokyo is 9 hours ahead
    ("Asia/Tokyo", _utc(2026, 11, 15, 14, 59, 59), _utc(2026, 11, 15, 15, 0)),    # 23:59:59 there
    ("Asia/Tokyo", _utc(2026, 11, 15, 15, 0, 1), _utc(2026, 11, 16, 15, 0)),      # 00:00:01 there
    # west of UTC: New York is 5 hours behind in November
    ("America/New_York", _utc(2026, 11, 16, 4, 59, 59), _utc(2026, 11, 16, 5, 0)),
    ("America/New_York", _utc(2026, 11, 16, 5, 0, 1), _utc(2026, 11, 17, 5, 0)),
    # the clocks go forward in London on 29 March 2026: that midnight is summer time
    ("Europe/London", _utc(2026, 3, 29, 12, 0), _utc(2026, 3, 29, 23, 0)),
    ("Europe/London", _utc(2026, 3, 28, 12, 0), _utc(2026, 3, 29, 0, 0)),
    # ... and back on 25 October: the day before ends in summer time, that day in winter time
    ("Europe/London", _utc(2026, 10, 24, 12, 0), _utc(2026, 10, 24, 23, 0)),
    ("Europe/London", _utc(2026, 10, 25, 12, 0), _utc(2026, 10, 26, 0, 0)),
    ("UTC", _utc(2026, 11, 15, 23, 59, 59), _utc(2026, 11, 16, 0, 0)),
])
def test_the_day_ends_at_midnight_in_the_organisations_time_zone(zone, now, end):
    got = tc.end_of_day(zone, now)
    assert got == end and got.utcoffset().total_seconds() == 0


def test_the_time_zones_are_the_iana_names():
    assert tc.is_time_zone("Europe/Paris") and tc.is_time_zone("Asia/Amman")
    for name in ("Mars/Base", "europe/paris", "../etc/passwd", "", None):
        assert not tc.is_time_zone(name)


# --- the API: what the page reads -----------------------------------------------------------------
def test_an_administrator_reads_the_setting_and_their_address_now(org, table, clock):
    r = Browser(org["boss"], FR).get(org["tid"])
    assert r.status_code == 200, r.text
    assert r.json() == {
        "tenant_id": org["tid"], "mode": "off", "countries": [], "time_zone": None,
        "second_source": False, "updated_at": None, "updated_by": None,
        "your_address": {"country": "FR", "name": "France (FR)", "second": None, "second_name": None},
        "data": {"has_data": True, "date": "2026-11-10", "is_old": False},
        "install_off": False, "install_switch_unknown": False, "lookup_service": False, "warning": None,
        # the lookup's state (N208, N389): the one provider named even when this server has none
        "lookup": {"provider": "IPinfo Lite", "credit": "IP address data is powered by IPinfo",
                   "credit_url": "https://ipinfo.io", "service": False, "last_answer": None,
                   "not_asked_yesterday": 0},
        # FX18 (N501): no portal token, so no portal reads the setting - and none was noted
        "portal_token": False, "portal_read_at": None,
        "changed": False}                                       # FX49 (N503): a read never says changed


@pytest.mark.parametrize("ip, country, name", [
    (OFFICE, "private", "a private network"),
    (UNLISTED, "unknown", "an unknown country"),
])
def test_the_address_now_says_a_private_network_or_an_unknown_country(org, table, ip, country, name):
    assert Browser(org["boss"], ip).get(org["tid"]).json()["your_address"] == {
        "country": country, "name": name, "second": None, "second_name": None}


def test_the_page_says_when_the_data_is_old_missing_or_switched_off(org, table, clock, monkeypatch):
    boss = Browser(org["boss"], FR)
    clock[0] = _utc(2026, 11, 18, 10, 0)                     # 8 days after the file's date
    assert boss.get(org["tid"]).json()["data"]["is_old"] is True
    monkeypatch.setattr(settings, "SIGN_IN_COUNTRIES", "off")
    assert boss.get(org["tid"]).json()["install_off"] is True
    monkeypatch.setattr(countries, "_table", None)
    j = boss.get(org["tid"]).json()
    assert j["data"] == {"has_data": False, "date": None, "is_old": False}
    assert j["your_address"] == {"country": None, "name": None, "second": None, "second_name": None}


@pytest.mark.parametrize("value, off, unknown", [("off", True, False), ("disabled", False, True),
                                                 ("on", False, False), ("Yes", False, False)])
def test_the_page_says_a_value_the_switch_does_not_know(org, table, monkeypatch, value, off, unknown):
    """F6 (N436): a value that is neither on nor off is taken as on - the page says so (before: nothing)."""
    monkeypatch.setattr(settings, "SIGN_IN_COUNTRIES", value)
    j = Browser(org["boss"], FR).get(org["tid"]).json()
    assert (j["install_off"], j.get("install_switch_unknown")) == (off, unknown)


def test_the_page_says_a_lookup_service_is_set_never_its_key(org, table, monkeypatch):
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP", "ipinfo")
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", "key-0f9e8d7c6b5a")
    r = Browser(org["boss"], FR).get(org["tid"])
    assert r.json()["lookup_service"] is True and "key-0f9e8d7c6b5a" not in r.text


def test_a_saved_setting_is_read_back_with_its_names(org, table):
    _save(org["tid"], mode=m.CountryMode.block, countries=["JO", "FR"], time_zone="Asia/Amman",
          updated_by="someone@example.com")
    j = Browser(org["boss"], FR).get(org["tid"]).json()
    assert (j["mode"], j["countries"], j["time_zone"], j["updated_by"]) == (
        "block", [{"code": "JO", "name": "Jordan (JO)"}, {"code": "FR", "name": "France (FR)"}],
        "Asia/Amman", "someone@example.com")


# --- the API: who may (N186) -------------------------------------------------------------------------
@pytest.mark.parametrize("who", ["op", "viewer", "elsewhere"])
def test_operators_viewers_and_other_organisations_neither_read_nor_change_it(org, table, who):
    b = Browser(org[who], FR)
    assert b.get(org["tid"]).status_code == 403
    assert b.put(org["tid"], **ALERT).status_code == 403
    assert _row(org["tid"]) is None


def test_the_super_administrator_reads_and_changes_any_organisation(org, table):
    root = Browser(org["root"], FR)
    assert root.get(org["other"]).status_code == 200
    assert root.put(org["other"], **ALERT).status_code == 200
    assert _row(org["other"])[0] == "alert"


def test_an_organisation_that_does_not_exist_is_not_found(org, table):
    assert Browser(org["root"], FR).get("no-such-org").status_code == 404


# --- the API: a save ------------------------------------------------------------------------------------
def test_a_save_is_kept_recorded_and_told_to_the_other_administrators(org, table):
    boss = Browser(org["boss"], FR)
    r = boss.put(org["tid"], **ALERT)
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["mode"], [c["code"] for c in j["countries"]], j["time_zone"], j["updated_by"]) == (
        "alert", ["FR", "DE"], "Europe/Paris", org["boss"]["email"])
    assert _row(org["tid"]) == ("alert", ["FR", "DE"], "Europe/Paris", False, org["boss"]["email"])
    assert _audit("update_sign_in_countries") == [(org["tid"], org["boss"]["email"], {
        "old": {"mode": "off", "countries": [], "time_zone": None, "second_source": False},
        "new": {"mode": "alert", "countries": ["FR", "DE"], "time_zone": "Europe/Paris",
                "second_source": False}})]
    assert mailer.wait_until_sent()
    for who in ("boss2", "root"):
        [mail] = sent_mail(org[who]["email"])
        assert mail["subject"] == "PhishAwareness: the trusted sign-in countries of Northwind were changed"
        body = mail["body"]
        assert body.startswith(f"{org['boss']['email'].replace('.', '[.]')} changed the trusted "
                               "sign-in countries of Northwind.\n\n")
        assert "Before: Off - sign-ins are not checked by country.\n" in body
        assert ("Now: Alert - a sign-in from outside France (FR) and Germany (DE) is let in, and is "
                "reported. Time zone: Europe/Paris.\n") in body
        assert "http" not in body
    for who in ("boss", "op", "viewer", "elsewhere"):          # not the saver, not the others
        assert sent_mail(org[who]["email"]) == []


def test_an_administrator_who_is_not_active_is_not_told(org, table):
    with base.SessionLocal() as s:
        s.get(m.User, org["boss2"]["id"]).status = m.UserStatus.disabled
        s.get(m.User, org["root"]["id"]).status = m.UserStatus.disabled
        s.commit()
    assert Browser(org["boss"], FR).put(org["tid"], **ALERT).status_code == 200
    assert mailer.wait_until_sent()
    assert sent_mail(org["boss2"]["email"]) == [] and sent_mail(org["root"]["email"]) == []


def test_a_change_back_to_off_says_what_it_was(org, table):
    _save(org["tid"], mode=m.CountryMode.block, countries=["FR", "DE", "JO"], time_zone="Europe/Paris",
          second_source=True)
    root = Browser(org["root"], US)                            # the super admin: told is the organisation
    assert root.put(org["tid"], mode="off").status_code == 200
    assert _row(org["tid"])[:4] == ("off", [], None, False)
    assert mailer.wait_until_sent()
    for who in ("boss", "boss2"):
        [mail] = sent_mail(org[who]["email"])
        assert ("Before: Block - a sign-in from outside France (FR), Germany (DE) and Jordan (JO) waits "
                "for an administrator's approval. Time zone: Europe/Paris. Also checked with the lookup "
                "service.\nNow: Off - sign-ins are not checked by country.\n") in mail["body"]
    assert sent_mail(org["root"]["email"]) == []


def test_a_save_that_changes_nothing_writes_nothing_and_tells_nobody(org, table):
    _save(org["tid"], mode=m.CountryMode.alert, countries=["FR", "DE"], time_zone="Europe/Paris",
          updated_by="earlier@example.com")
    assert Browser(org["boss"], FR).put(org["tid"], **ALERT).status_code == 200
    assert _row(org["tid"])[4] == "earlier@example.com"
    assert _audit("update_sign_in_countries") == []
    assert mailer.wait_until_sent()
    assert sent_mail(org["boss2"]["email"]) == [] and sent_mail(org["root"]["email"]) == []


def test_the_setting_saved_is_the_one_that_applies(org, table):
    Browser(org["boss"], FR).put(org["tid"], mode="block", countries=["FR"], time_zone="Asia/Tokyo")
    assert _effective(org["tid"]) == tc.Setting("block", ("FR",), "Asia/Tokyo", False)


# --- the API: the saver's own code (N186) -------------------------------------------------------------
def test_a_wrong_code_saves_nothing_and_counts_on_the_savers_account(org, table):
    r = Browser(org["boss"], FR).put(org["tid"], code="000000", **ALERT)
    assert (r.status_code, r.json()["code"]) == (403, "wrong_code")
    assert _row(org["tid"]) is None and _audit("update_sign_in_countries") == []
    assert _misses(org["boss"]) == 1
    [(tid, actor, detail)] = _audit("step_up_refused")
    assert (actor, detail) == (org["boss"]["email"], {"at": "sign_in_countries",
                                                     "organisation": org["tid"]})


def test_a_code_works_once(org, table):
    boss = Browser(org["boss"], FR)
    code = code_for(org["boss"]["totp_secret"])
    assert boss.put(org["tid"], code=code, **ALERT).status_code == 200
    r = boss.put(org["tid"], code=code, mode="off")
    assert (r.status_code, r.json()["code"]) == (403, "wrong_code")
    assert _row(org["tid"])[0] == "alert"


# --- the API: refusals - nothing saved, the code not used (N187, N209) ---------------------------------
def _refused_and_code_kept(browser, tid, expect, **setting):
    code = code_for(browser.user["totp_secret"])
    r = browser.put(tid, code=code, **setting)
    assert (r.status_code, r.json().get("code")) == (409, expect), r.text
    assert _row(tid) is None and _audit("update_sign_in_countries") == []
    assert _misses(browser.user) == 0
    return code


def test_alert_or_block_without_country_data_is_refused(org, no_table):
    boss = Browser(org["boss"], FR)
    for mode in ("alert", "block"):
        _refused_and_code_kept(boss, org["tid"], "no_country_data", **{**ALERT, "mode": mode})
    assert boss.put(org["tid"], mode="off", time_zone="Europe/Paris").status_code == 200   # Off is fine


def test_without_country_data_the_super_administrator_is_refused_too(org, no_table):
    _refused_and_code_kept(Browser(org["root"], FR), org["tid"], "no_country_data", **ALERT)


def test_data_that_went_away_during_the_save_is_no_data(org, no_table, monkeypatch):
    from app.countries import refresh
    monkeypatch.setattr(refresh, "has_data", lambda: True)      # it was there when first asked
    _refused_and_code_kept(Browser(org["boss"], US), org["tid"], "no_country_data", **ALERT)


def test_a_refused_save_leaves_the_code_unused(org, table):
    boss = Browser(org["boss"], FR)
    countries.install(None)
    code = _refused_and_code_kept(boss, org["tid"], "no_country_data", **ALERT)
    countries.install(parse(SAMPLE.read_text(encoding="ascii").splitlines()))
    assert boss.put(org["tid"], code=code, **ALERT).status_code == 200


@pytest.mark.parametrize("ip", [DE, US, UNLISTED])
def test_an_administrator_cannot_lock_themselves_out(org, table, ip):
    b = Browser(org["boss"], ip)
    _refused_and_code_kept(b, org["tid"], "own_network_outside", mode="block", countries=["FR"],
                           time_zone="Europe/Paris")


@pytest.mark.parametrize("ip", [FR, OFFICE])
def test_an_administrator_inside_the_new_list_saves(org, table, ip):
    assert Browser(org["boss"], ip).put(org["tid"], mode="block", countries=["FR"],
                                        time_zone="Europe/Paris").status_code == 200


def test_the_super_administrator_is_not_covered_and_may_save_from_outside(org, table):
    assert Browser(org["root"], US).put(org["tid"], mode="block", countries=["FR"],
                                        time_zone="Europe/Paris").status_code == 200


def test_the_lookup_tick_needs_a_lookup_service(org, table, monkeypatch):
    boss = Browser(org["boss"], FR)
    _refused_and_code_kept(boss, org["tid"], "no_lookup_service", **ALERT, second_source=True)
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP", "ipinfo")           # a provider without its key: none
    _refused_and_code_kept(boss, org["tid"], "no_lookup_service", **ALERT, second_source=True)
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", "key-0f9e8d7c6b5a")
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP", "another")          # a provider not known: none
    _refused_and_code_kept(boss, org["tid"], "no_lookup_service", **ALERT, second_source=True)
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP", "ipinfo")
    from app.tests.test_country_lookup_sign_in import _Provider, _settle
    monkeypatch.setattr(lookup, "_OPENER", _Provider())               # the save asks it (N209): never outside
    lookup.clear()
    assert boss.put(org["tid"], **ALERT, second_source=True).status_code == 200
    assert _row(org["tid"])[3] is True
    _settle()
    lookup.clear()


@pytest.mark.parametrize("name, key, shown", [
    ("ipinfo", "key-0f9e8d7c6b5a", True), ("ipinfo", "", False), ("another", "key-0f9e8d7c6b5a", False)])
def test_the_page_says_a_lookup_service_only_with_its_provider_and_key(org, table, monkeypatch, name, key,
                                                                         shown):
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP", name)
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", key)
    j = Browser(org["boss"], FR).get(org["tid"]).json()
    assert j["lookup_service"] is shown and j["lookup"]["service"] is shown
    assert j["lookup"]["provider"] == "IPinfo Lite"                   # named either way (N389)


# --- the API: what a setting must be ---------------------------------------------------------------
@pytest.mark.parametrize("setting", [
    {"mode": "alert", "countries": ["XX"], "time_zone": "Europe/Paris"},       # not a code
    {"mode": "alert", "countries": ["fr"], "time_zone": "Europe/Paris"},       # as the table writes them
    {"mode": "alert", "countries": ["FR", "FR"], "time_zone": "Europe/Paris"}, # a repeat
    {"mode": "alert", "countries": sorted(countries.NAMES)[:31], "time_zone": "Europe/Paris"},
    {"mode": "block", "countries": [], "time_zone": "Europe/Paris"},           # none
    {"mode": "off", "countries": ["FR"]},                                      # Off takes none
    {"mode": "alert", "countries": ["FR"]},                                    # no time zone
    {"mode": "alert", "countries": ["FR"], "time_zone": "Mars/Base"},          # not a time zone
    {"mode": "alert", "countries": ["FR"], "time_zone": "../../etc/passwd"},
    {"mode": "sometimes", "countries": ["FR"], "time_zone": "Europe/Paris"},
])
def test_a_setting_that_breaks_a_rule_is_refused_before_the_code(org, table, setting):
    boss = Browser(org["boss"], FR)
    code = code_for(org["boss"]["totp_secret"])
    assert boss.put(org["tid"], code=code, **setting).status_code == 422
    assert _row(org["tid"]) is None and _misses(org["boss"]) == 0
    assert boss.put(org["tid"], code=code, **ALERT).status_code == 200      # the code was not used


def test_thirty_countries_are_allowed(org, table):
    many = ["FR", *[c for c in sorted(countries.NAMES) if c != "FR"][:29]]
    assert Browser(org["boss"], FR).put(org["tid"], mode="alert", countries=many,
                                        time_zone="UTC").status_code == 200
    assert len(_row(org["tid"])[1]) == 30


# --- the early review's S2: a server that sees no client address (N323) -------------------------------------
class Unseen(Browser):
    """`user` signed in through a server that sees no usable client address:
    none at all (uvicorn on a Unix socket), or a proxy's value that is not an
    address ("unknown", "ip:port")."""

    def __init__(self, user, address):
        self.user = user
        self.client = TestClient(app, client=None if address is None else (address, 50000))
        self.auth = {"Authorization": f"Bearer {login(self.client, user)}"}


NO_ADDRESSES = [None, "unknown", "203.0.113.9:4431"]


@pytest.mark.parametrize("address", NO_ADDRESSES)
@pytest.mark.parametrize("who", ["boss", "root"])
def test_alert_or_block_is_refused_when_the_server_sees_no_client_address(org, table, address, who):
    unseen = Unseen(org[who], address)
    for mode in ("alert", "block"):
        _refused_and_code_kept(unseen, org["tid"], "no_address", **{**ALERT, "mode": mode})
    r = unseen.put(org["tid"], **ALERT)
    assert r.json()["detail"] == route.NO_ADDRESS
    assert "FORWARDED_ALLOW_IPS" in route.NO_ADDRESS and route.NO_ADDRESS.endswith("Nothing was saved.")
    assert unseen.put(org["tid"], mode="off", time_zone="Europe/Paris").status_code == 200   # Off is saved


def test_no_address_is_refused_before_the_lookup_is_asked(org, table, monkeypatch):
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP", "ipinfo")
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", "tok-test")
    asked = []
    monkeypatch.setattr(lookup, "wait", lambda network, seconds, **kw: asked.append(network))
    _refused_and_code_kept(Unseen(org["boss"], None), org["tid"], "no_address", **ALERT, second_source=True)
    assert asked == []


def test_the_409_names_no_address_in_the_openapi_description(org):
    assert "no_address" in route._REFUSALS[409]["description"]
    from app.api import schemas as s
    assert "no_address" in s.SignInCountriesRefusedOut.model_fields["code"].annotation.__args__


@pytest.fixture
def said(monkeypatch):
    lines, now = [], [NOW]
    monkeypatch.setattr(tc, "log", type("Log", (), {
        "warning": staticmethod(lambda msg, *a, **kw: lines.append(msg % a))})(), raising=False)
    monkeypatch.setattr(tc, "_now", lambda: now[0], raising=False)
    monkeypatch.setattr(tc, "_no_address", [None, 0], raising=False)
    return lines, now


def test_a_sign_in_with_no_address_while_the_setting_is_on_is_said_about_once_a_day(org, table, said):
    lines, now = said
    _save(org["tid"], mode=m.CountryMode.block, countries=["FR"], time_zone="Europe/Paris")
    Unseen(org["boss2"], None)                       # signed in: N34 lets it through, unchecked
    [line] = lines
    assert org["tid"] in line and "no client address" in line and "FORWARDED_ALLOW_IPS" in line
    Unseen(org["boss2"], "unknown").get(org["tid"])  # a sign-in and a request more, the same day
    assert len(lines) == 1
    now[0] = NOW + timedelta(days=1)
    Unseen(org["boss2"], None)
    assert len(lines) == 2 and lines[1].endswith(" more since the last such line")
    assert int(lines[1].rsplit(" - ", 1)[1].split()[0]) >= 2         # the sign-in and the request left out


def test_with_the_setting_off_or_with_an_address_nothing_is_said(org, table, said):
    lines, _ = said
    Unseen(org["boss2"], None)                       # no row: Off
    _save(org["tid"], mode=m.CountryMode.off, countries=["FR"], time_zone="Europe/Paris")
    Unseen(org["boss2"], None)
    _save(org["tid"], mode=m.CountryMode.alert, countries=["FR"], time_zone="Europe/Paris")
    Browser(org["boss2"], FR).get(org["tid"])
    assert lines == []
