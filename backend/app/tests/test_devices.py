"""The devices a person signs in from (Phase 7a; design calls N1 and N6).

* Two browser families are the same browser when the browser is the same and
  so is the system - except that a "desktop site" switch makes an iPhone's or
  iPad's browser say macOS and an Android phone's say Linux: those count as
  one (sessions.same_browser).
* A device is a browser that carries a device cookie: "pad_" + 128 random
  bits, in a strict format - anything else is no device cookie at all. The
  database keeps its plain SHA-256: a new SECRET_KEY must not make every
  device new (app/accounts/devices.py).
* The cookie (pa_device; __Host-pa_device in production) is httpOnly,
  SameSite=Lax, Path=/, kept 365 days - and signing out keeps it: it says
  which browser signed in before, never who is signed in.
"""
import hashlib
import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import Response
from starlette.requests import Request

import app.db.base as base
from app.accounts import devices, sessions
from app.api import security
from app.config import settings
from app.db import models as m
from app.timeutil import as_utc

FIREFOX_WIN = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0"
CHROME_WIN = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/130.0.0.0 Safari/537.36")
EDGE_WIN = CHROME_WIN + " Edg/130.0.0.0"
IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
          "Version/18.0 Mobile/15E148 Safari/604.1")
# the same iPhone or an iPad after "Request Desktop Website"
IOS_DESKTOP_SITE = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
                    "(KHTML, like Gecko) Version/18.0 Safari/605.1.15")
ANDROID = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) "
           "Chrome/130.0.0.0 Mobile Safari/537.36")
# the same phone after "Desktop site"
ANDROID_DESKTOP_SITE = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/130.0.0.0 Safari/537.36")
CHROMEBOOK = ("Mozilla/5.0 (X11; CrOS x86_64 14541.0.0) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/130.0.0.0 Safari/537.36")


def _same(a, b):
    return sessions.same_browser(sessions.ua_family(a), sessions.ua_family(b))


# --- the same browser? ---------------------------------------------------------------
@pytest.mark.parametrize("a, b", [
    (FIREFOX_WIN, FIREFOX_WIN),
    (CHROME_WIN, CHROME_WIN.replace("130.0.0.0", "131.0.6778.86")),     # an update changes no family
    (IPHONE, IOS_DESKTOP_SITE), (IOS_DESKTOP_SITE, IPHONE),            # "desktop site": iOS says macOS
    (ANDROID, ANDROID_DESKTOP_SITE), (ANDROID_DESKTOP_SITE, ANDROID),  # ... Android says Linux
    (None, None), ("", None),                                          # no User-Agent either time
    ("curl/8.9.1", "Wget/1.24.5"),                                     # no browser either time
], ids=["same", "an update", "iOS desktop site", "back from it", "Android desktop site",
        "back from that", "none", "blank", "no browser"])
def test_the_same_browser(a, b):
    assert _same(a, b) is True


@pytest.mark.parametrize("a, b", [
    (FIREFOX_WIN, CHROME_WIN),                    # another browser, the same system
    (CHROME_WIN, EDGE_WIN),                       # Edge says Chrome too: it is another browser
    (CHROME_WIN, ANDROID_DESKTOP_SITE),           # the same browser on another system
    (ANDROID, CHROMEBOOK),                        # no switch makes Android say ChromeOS
    (ANDROID_DESKTOP_SITE, CHROMEBOOK),
    (FIREFOX_WIN, None), (None, FIREFOX_WIN),     # a User-Agent once, none the other time
    (FIREFOX_WIN, "curl/8.9.1"),
], ids=["browser", "Edge", "system", "Android-ChromeOS", "Linux-ChromeOS", "none after one",
        "one after none", "no browser"])
def test_another_browser(a, b):
    assert _same(a, b) is False


@pytest.mark.parametrize("a, b", [
    ("Safari on iOS", "Safari on Linux"),         # each switch maps one system to one other
    ("Chrome on Android", "Chrome on macOS"),
    ("Firefox on Windows", "Firefox"),            # a system once, none the other time
    ("Firefox", "Firefox on Windows"),
    ("Unknown browser", None),
])
def test_only_the_desktop_site_switches_are_forgiven(a, b):
    assert sessions.same_browser(a, b) is False


def test_the_desktop_site_switches_work_on_the_families_too():
    assert sessions.same_browser("Safari on iOS", "Safari on macOS")
    assert sessions.same_browser("Firefox on Linux", "Firefox on Android")
    assert sessions.same_browser("Firefox", "Firefox")
    assert not sessions.same_browser("Safari on iOS", "Chrome on macOS")


# --- the device cookie's value ---------------------------------------------------------
def test_a_device_value_is_pad_and_128_random_bits():
    values = {devices.new_value() for _ in range(300)}
    assert len(values) == 300
    for value in values:
        assert re.fullmatch(r"pad_[A-Za-z0-9_-]{22}", value)
        assert devices.well_formed(value) == value


@pytest.mark.parametrize("value", [
    None, "", "pad_", "pad_" + "a" * 21, "pad_" + "a" * 23, "pas_" + "a" * 22, "PAD_" + "a" * 22,
    "pad_" + "a" * 21 + "=", "pad_" + "a" * 21 + ".", "pad_" + "a" * 22 + "\n", " pad_" + "a" * 22,
    "pad_" + "é" * 22, "pad_" + "ａ" * 22, 12345, b"pad_" + b"a" * 22, ["pad_" + "a" * 22],
])
def test_anything_else_is_no_device_cookie(value):
    assert devices.well_formed(value) is None


def test_the_database_keeps_the_values_sha256_whatever_the_secret_key(monkeypatch):
    value = devices.new_value()
    expected = hashlib.sha256(value.encode("ascii")).hexdigest()
    assert devices.hash_value(value) == expected
    monkeypatch.setattr(settings, "SECRET_KEY", "another-test-only-key-0123456789abcdefghij")
    assert devices.hash_value(value) == expected            # a new key makes no device new


# --- the device cookie -------------------------------------------------------------------
def _request(*cookies):
    header = "; ".join(f"{name}={value}" for name, value in cookies).encode("latin-1")
    return Request({"type": "http", "method": "GET", "path": "/",
                    "headers": [(b"cookie", header)] if cookies else []})


def _attributes(set_cookie: str) -> tuple[str, set]:
    first, *rest = [part.strip() for part in set_cookie.split(";")]
    return first, {part.lower() for part in rest}


def test_the_device_cookie_is_httponly_lax_and_kept_a_year(monkeypatch):
    monkeypatch.setattr(settings, "ENV", "development")
    value = devices.new_value()
    response = Response()
    security.set_device_cookie(response, value)
    [header] = response.headers.getlist("set-cookie")
    first, attributes = _attributes(header)
    assert first == f"pa_device={value}"
    assert {"httponly", "samesite=lax", "path=/", f"max-age={365 * 24 * 3600}"} <= attributes
    assert "secure" not in attributes and not any(a.startswith("domain") for a in attributes)


def test_in_production_it_is_a_secure_host_cookie(monkeypatch):
    monkeypatch.setattr(settings, "ENV", "production")
    value = devices.new_value()
    response = Response()
    security.set_device_cookie(response, value)
    first, attributes = _attributes(response.headers["set-cookie"])
    assert first == f"__Host-pa_device={value}"
    assert {"secure", "httponly", "samesite=lax", "path=/"} <= attributes


def test_a_request_says_its_device_only_with_a_well_formed_cookie(monkeypatch):
    monkeypatch.setattr(settings, "ENV", "development")
    value = devices.new_value()
    assert security.device_value(_request(("pa_device", value))) == value
    assert security.device_value(_request(("pa_device", value), ("pa_session", "x"))) == value
    assert security.device_value(_request(("pa_device", value + "x"))) is None
    assert security.device_value(_request(("pa_device", "pas_" + value[4:]))) is None
    assert security.device_value(_request(("other", value))) is None
    assert security.device_value(_request()) is None


def test_in_production_only_the_host_cookie_counts(monkeypatch):
    monkeypatch.setattr(settings, "ENV", "production")
    value = devices.new_value()
    assert security.device_value(_request(("__Host-pa_device", value))) == value
    # one without the prefix could have been set by a subdomain: it is no device
    assert security.device_value(_request(("pa_device", value))) is None


def test_signing_out_keeps_the_device_cookie(monkeypatch):
    monkeypatch.setattr(settings, "ENV", "development")
    request = _request(("pa_session", "pas_" + "a" * 43), ("pa_csrf", "c"),
                       ("pa_pending", "pas_" + "b" * 43), ("pa_pending_csrf", "d"),
                       ("pa_device", devices.new_value()))
    response = Response()
    security.clear_session_cookies(request, response)
    security.clear_pending_cookies(request, response)
    cleared = [_attributes(h)[0].split("=")[0] for h in response.headers.getlist("set-cookie")]
    assert {"pa_session", "pa_csrf", "pa_pending", "pa_pending_csrf"} <= set(cleared)
    assert "pa_device" not in cleared


# --- the devices table (step 2): one row per person, app and cookie -------------------------
T0 = datetime(2026, 10, 23, 9, 0, tzinfo=timezone.utc)
FIREFOX, HOME, AWAY = "Firefox on Windows", "203.0.113.0/24", "198.51.100.0/24"


@pytest.fixture
def people(fresh_db):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind")
        s.add(tenant)
        s.flush()
        ann, bob = (m.User(tenant_id=tenant.id, email=f"{name}@northwind.test", role=m.UserRole.org_admin,
                           status=m.UserStatus.active) for name in ("ann", "bob"))
        s.add_all([ann, bob])
        s.commit()
        return ann.id, bob.id


def test_a_device_is_remembered_and_found_again(people):
    ann, _ = people
    value = devices.new_value()
    with base.SessionLocal() as s:
        assert devices.find(s, ann, m.SessionApp.console, value) is None
        assert devices.any_for(s, ann, m.SessionApp.console) is False
        row, new = devices.remember(s, ann, m.SessionApp.console, value, family=FIREFOX, network=HOME,
                                    now=T0)
        assert new is True
        s.commit()
    with base.SessionLocal() as s:
        found = devices.find(s, ann, m.SessionApp.console, value)
        assert (found.id, found.cookie_hash, found.ua_family, found.ip_prefix) == (
            row.id, devices.hash_value(value), FIREFOX, HOME)
        assert as_utc(found.first_seen_at) == as_utc(found.last_seen_at) == T0
        assert devices.any_for(s, ann, m.SessionApp.console) is True
        assert devices.any_for(s, ann, m.SessionApp.portal_admin) is False


def test_signing_in_again_moves_its_last_sign_in_and_network_and_keeps_its_browser(people):
    ann, _ = people
    value = devices.new_value()
    later = T0 + timedelta(days=3)
    with base.SessionLocal() as s:
        first, _ = devices.remember(s, ann, m.SessionApp.console, value, family="Safari on iOS",
                                    network=HOME, now=T0)
        s.commit()
        again, new = devices.remember(s, ann, m.SessionApp.console, value, family="Safari on macOS",
                                      network=AWAY, now=later)       # "desktop site" since
        s.commit()
        assert new is False and again.id == first.id
    with base.SessionLocal() as s:
        row = devices.find(s, ann, m.SessionApp.console, value)
        assert (row.ua_family, row.ip_prefix) == ("Safari on iOS", AWAY)      # the browser it was first
        assert (as_utc(row.first_seen_at), as_utc(row.last_seen_at)) == (T0, later)
        assert s.query(m.Device).count() == 1


def test_the_same_cookie_is_another_persons_device_and_the_other_apps_too(people):
    ann, bob = people
    value = devices.new_value()
    with base.SessionLocal() as s:
        for who, app in ((ann, m.SessionApp.console), (bob, m.SessionApp.console),
                         (ann, m.SessionApp.portal_admin)):
            assert devices.remember(s, who, app, value, family=FIREFOX, network=HOME, now=T0)[1] is True
        s.commit()
        assert s.query(m.Device).count() == 3
        assert devices.find(s, bob, m.SessionApp.console, value).user_id == bob
        assert devices.find(s, ann, m.SessionApp.portal_admin, value).app == m.SessionApp.portal_admin


@pytest.mark.parametrize("value", [None, "", "pad_" + "a" * 21, "pas_" + "a" * 22])
def test_no_device_cookie_finds_no_device(people, value):
    ann, _ = people
    with base.SessionLocal() as s:
        devices.remember(s, ann, m.SessionApp.console, "pad_" + "a" * 22, family=FIREFOX, network=HOME,
                         now=T0)
        s.commit()
        assert devices.find(s, ann, m.SessionApp.console, value) is None


@pytest.mark.parametrize("value", [None, "", "pad_" + "a" * 21, "pas_" + "a" * 22])
def test_only_a_device_cookie_is_remembered(people, value):
    ann, _ = people
    with base.SessionLocal() as s:
        with pytest.raises(ValueError):
            devices.remember(s, ann, m.SessionApp.console, value, family=FIREFOX, network=HOME, now=T0)
        assert s.query(m.Device).count() == 0


def test_each_cookie_finds_its_own_device(people):
    ann, _ = people
    firefox, chrome = devices.new_value(), devices.new_value()
    with base.SessionLocal() as s:
        devices.remember(s, ann, m.SessionApp.console, firefox, family=FIREFOX, network=HOME, now=T0)
        devices.remember(s, ann, m.SessionApp.console, chrome, family="Chrome on Windows", network=AWAY,
                         now=T0)
        s.commit()
        assert devices.find(s, ann, m.SessionApp.console, firefox).ua_family == FIREFOX
        assert devices.find(s, ann, m.SessionApp.console, chrome).ua_family == "Chrome on Windows"
        assert devices.find(s, ann, m.SessionApp.console, devices.new_value()) is None     # a new browser


def test_no_device_value_sets_no_cookie():
    response = Response()
    security.set_device_cookie(response, None)            # nothing was looked at
    assert response.headers.getlist("set-cookie") == []
