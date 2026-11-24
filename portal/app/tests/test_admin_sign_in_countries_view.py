"""The portal's copy of the trusted countries, for its administrators (Phase 7b,
step 9 item 4: N411).

GET /api/portal/admin/sign-in-countries - organisation administrators and
the super administrator (an operator: 403), read-only: the copy of
PhishAwareness's setting the upkeep job last read (accounts/trusted_countries
.keep) - mode, countries with their names, time zone, the lookup tick - and
when it was read (None: never - Off); whether this install's switch
PORTAL_SIGN_IN_COUNTRIES has the checks off (N196); whether this portal has a
lookup service of its own (N209, N351) - never its key - with the provider
and the credit line its terms require. Only PhishAwareness and the settings
are replaced."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.db as dbm
from app.accounts import trusted_countries
from app.config import settings
from app.main import app
from app.tests import test_employee_session_countries as s
from app.tests import test_employee_sign_in_countries as c
from app.tests.test_admin_allow_until import _admin

mail_env, table, clock, people = c.mail_env, c.table, c.clock, c.people          # their fixtures
service = s.service
VIEW = "/api/portal/admin/sign-in-countries"
READ = datetime(2026, 11, 12, 9, 55, tzinfo=timezone.utc)
LOOKUP = {"provider": "IPinfo Lite", "credit": "IP address data is powered by IPinfo",
          "credit_url": "https://ipinfo.io", "service": False}


def _keep(answer) -> None:
    with dbm.SessionLocal() as db:
        trusted_countries.keep(db, answer, READ)


def _view(fake_pa, role="org_admin") -> dict:
    r = _admin(fake_pa, role=role).get(VIEW)
    assert r.status_code == 200, r.text
    return r.json()


def test_never_read_it_is_off_and_says_so(fake_pa, people):
    assert _view(fake_pa) == {"mode": "off", "countries": [], "time_zone": None, "second_source": False,
                              "read_at": None, "gone_since": None, "gone_until": None,   # FX77
                              "install_off": False,
                              "has_data": True,                        # FX64: this portal's own data
                              "install_switch_unknown": False, "lookup": LOOKUP,
                              "your_address": {"country": "FR", "name": "France (FR)", "second": None,
                                               "second_name": None}}


def test_the_copy_as_it_was_read_and_when(fake_pa, people):
    _keep({"mode": "block", "countries": ["FR", "DE"], "time_zone": "Europe/Paris", "second_source": True})
    seen = _view(fake_pa)
    assert {k: seen[k] for k in ("mode", "countries", "time_zone", "second_source", "read_at")} == {
        "mode": "block", "countries": [{"code": "FR", "name": "France (FR)"},
                                       {"code": "DE", "name": "Germany (DE)"}],
        "time_zone": "Europe/Paris", "second_source": True, "read_at": "2026-11-12T09:55:00+00:00"}


def test_phishawareness_without_the_setting_is_off_read_then(fake_pa, people):
    """S5 (N426): its own 404 - the card says since when, apart from the mode; when it was read stays the
    last good read's; a day of it and the copy goes (Off)."""
    _keep({"mode": "block", "countries": ["FR"], "time_zone": "Europe/Paris", "second_source": False})
    gone_at = READ + timedelta(minutes=5)
    with dbm.SessionLocal() as db:
        assert trusted_countries.gone(db, gone_at, timedelta(days=1)) == (gone_at, False)
    seen = _view(fake_pa)
    assert (seen["mode"], seen["read_at"], seen["gone_since"]) == (
        "block", "2026-11-12T09:55:00+00:00", "2026-11-12T10:00:00+00:00")
    with dbm.SessionLocal() as db:
        assert trusted_countries.gone(db, gone_at + timedelta(days=1), timedelta(days=1)) == (gone_at, True)
    seen = _view(fake_pa)
    assert (seen["mode"], seen["countries"], seen["read_at"], seen["gone_since"]) == (
        "off", [], "2026-11-12T09:55:00+00:00", "2026-11-12T10:00:00+00:00")


def test_a_super_administrator_reads_it_an_operator_cannot(fake_pa, people):
    _keep({"mode": "alert", "countries": ["FR"], "time_zone": "Europe/Paris", "second_source": False})
    assert _view(fake_pa, role="super_admin")["mode"] == "alert"
    assert _admin(fake_pa, role="operator").get(VIEW).status_code == 403


def test_signed_out_it_is_refused(people):
    assert TestClient(app, client=(c.FR_IP, 50000)).get(VIEW).status_code == 401


def test_this_portals_own_lookup_service_never_its_key(fake_pa, people, monkeypatch):
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP", "ipinfo")
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", "tok-secret-1234")
    r = _admin(fake_pa).get(VIEW)
    assert r.json()["lookup"] == {**LOOKUP, "service": True}
    assert "tok-secret-1234" not in r.text


def test_a_provider_without_its_key_is_no_service(fake_pa, people, monkeypatch):
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP", "ipinfo")
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", "")
    assert _view(fake_pa)["lookup"]["service"] is False


def test_this_installs_switch_off_is_said_the_copy_stays(fake_pa, people, monkeypatch):
    _keep({"mode": "block", "countries": ["FR"], "time_zone": "Europe/Paris", "second_source": False})
    monkeypatch.setattr(settings, "SIGN_IN_COUNTRIES", "off")
    seen = _view(fake_pa)
    assert (seen["install_off"], seen["mode"]) == (True, "block")


@pytest.mark.parametrize("value, off, unknown", [("off", True, False), ("disabled", False, True),
                                                 ("1", False, False)])
def test_a_value_the_switch_does_not_know_is_said(fake_pa, people, monkeypatch, value, off, unknown):
    """F6 (N436): PORTAL_SIGN_IN_COUNTRIES neither on nor off is taken as on - the card is told so."""
    _keep({"mode": "block", "countries": ["FR"], "time_zone": "Europe/Paris", "second_source": False})
    monkeypatch.setattr(settings, "SIGN_IN_COUNTRIES", value)
    seen = _view(fake_pa)
    assert (seen["install_off"], seen.get("install_switch_unknown"), seen["mode"]) == (off, unknown, "block")


@pytest.mark.parametrize("ip, country, name", [(c.FR_IP, "FR", "France (FR)"),
                                               ("10.0.0.5", "private", "a private network")])
def test_the_card_says_the_viewers_address_as_this_portal_sees_it(fake_pa, people, table, ip, country, name):
    """S4 (N425): the portal shows how IT sees the viewer's address - behind a proxy it does not trust, every
    address is the proxy's, "a private network" (inside: nothing is checked)."""
    seen = _admin(fake_pa, ip=ip).get(VIEW).json()
    assert seen.get("your_address") == {"country": country, "name": name, "second": None, "second_name": None}


@pytest.mark.parametrize("ticked, remembered, second, second_name", [
    (True, "FR", "FR", "France (FR)"), (True, "none", "none", None), (False, "FR", None, None)])
def test_with_the_tick_and_a_service_here_the_lookups_answer_is_said(fake_pa, people, table, service, ticked,
                                                                    remembered, second, second_name):
    _keep({"mode": "alert", "countries": ["FR"], "time_zone": "Europe/Paris", "second_source": ticked})
    s._remember(s.FR_NET, remembered)
    seen = _admin(fake_pa).get(VIEW).json()
    assert seen.get("your_address") == {"country": "FR", "name": "France (FR)", "second": second,
                                        "second_name": second_name}


def test_without_a_service_here_the_lookups_answer_is_not_said(fake_pa, people, table):
    """The tick counts only where this portal has a lookup service (N209): none here, no second answer."""
    _keep({"mode": "alert", "countries": ["FR"], "time_zone": "Europe/Paris", "second_source": True})
    s._remember(s.FR_NET, "FR")
    assert _admin(fake_pa).get(VIEW).json()["your_address"]["second"] is None
