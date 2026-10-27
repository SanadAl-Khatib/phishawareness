"""The administrators' device cookie (Phase 7a, N1 / N5 / N23).

PhishAwareness keeps an administrator's devices (its app portal_admin) and
writes the emails; the portal only carries the cookie. It forwards the
browser's `portal_device` value with the sign-in (X-Portal-Client-Device -
"" when the browser has none of ours) next to the admin's address and
browser, proved by this portal's service token, and sets exactly the
`device` PhishAwareness answers. Without that proof nothing goes along (the
backend would not believe it anyway). Signing out keeps the cookie: it opens
nothing. One `portal_device` cookie for both kinds of sign-in here (N1).

These drive the real login_verify; only httpx (the outermost I/O) is faked.
"""
import re
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from app import pa_client as pa
from app import security
from app.accounts import devices
from app.config import settings
from app.main import app
from app.tests.conftest import set_setting

LOGIN = "/api/portal/admin/auth/login"
LOGOUT = "/api/portal/admin/auth/logout"
BASE = "https://pa.example"
FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0"
DEVICE = "pad_" + "d" * 22                 # a device cookie of ours: "pad_" + 22 URL-safe characters
NEW = "pad_" + "n" * 21 + "-"
CREDS = {"email": "ops@acme.test", "password": "x", "code": "123456"}
NO_DEVICE = object()                       # an older PhishAwareness: no `device` in its answer
SERVICE = pa.PAConn(BASE, "T1", "svc-token")


class _Answer:
    def __init__(self, status_code, body=None):
        self.status_code, self._body = status_code, body

    def json(self):
        return self._body


class _PhishAwareness:
    """/auth/verify and /auth/portal-session/logout as httpx sees them: the
    headers each sign-in sent, and the answer it gets."""

    def __init__(self, device=NEW, status=200, tenant="T1"):
        self.device, self.status, self.tenant = device, status, tenant
        self.sent, self.logouts = [], []

    def __call__(self, url, data=None, json=None, headers=None, timeout=None, verify=None):
        if url.endswith("/auth/portal-session/logout"):
            self.logouts.append(headers["Authorization"])
            return _Answer(200, {"status": "signed_out"})
        assert url.endswith("/api/v1/auth/verify")
        self.sent.append(dict(headers or {}))
        if self.status != 200:
            return _Answer(self.status, {"detail": "Incorrect email, password or code"})
        body = {"role": "org_admin", "tenant_id": self.tenant, "email": data["username"],
                "user_id": "U-1", "department_scope": None, "session_token": "pas_" + "s" * 43}
        if self.device is not NO_DEVICE:
            body["device"] = self.device
        return _Answer(200, body)


@pytest.fixture
def phishawareness(monkeypatch):
    backend = _PhishAwareness()
    monkeypatch.setattr(httpx, "post", backend)
    set_setting(pa_base_url=BASE, pa_service_token="svc-token", pa_tenant_id="T1")
    return backend


def _browser(cookie: str | None = None) -> TestClient:
    headers = {"user-agent": FIREFOX}
    if cookie is not None:
        headers["Cookie"] = cookie
    return TestClient(app, client=("198.51.100.7", 1), headers=headers)


def _device_cookies(response) -> dict:
    """The device cookies this answer sets, by name: the attributes."""
    out = {}
    for line in response.headers.get_list("set-cookie"):
        name, _, rest = line.partition("=")
        if name.endswith(security.DEVICE_COOKIE):
            value, *attrs = [p.strip() for p in rest.split(";")]
            out[name] = {"value": value, **{a.split("=")[0].lower(): (a.split("=", 1) + [True])[1]
                                            for a in attrs}}
    return out


# --- what the portal forwards ---------------------------------------------------
def test_the_device_cookie_goes_with_the_portals_proof():
    headers = pa.forwarded_client(SERVICE, "198.51.100.7", FIREFOX, DEVICE)
    assert headers["X-Portal-Client-Device"] == DEVICE
    assert headers["X-Portal-Token"] == b"svc-token" and headers["X-Portal-Tenant"] == b"T1"


def test_a_browser_without_a_device_cookie_forwards_an_empty_one():
    """"" = the browser has none yet: PhishAwareness then makes one. (No
    header at all would mean a portal older than Phase 7 - network only.)"""
    assert pa.forwarded_client(SERVICE, "198.51.100.7", FIREFOX)["X-Portal-Client-Device"] == ""
    assert pa.forwarded_client(SERVICE, "198.51.100.7", FIREFOX, None)["X-Portal-Client-Device"] == ""


@pytest.mark.parametrize("value", [
    "pad_" + "d" * 21,                     # too short
    "pad_" + "d" * 23,                     # too long
    DEVICE + "\r\nX-Portal-Token: forged",  # a header of its own
    "pad_" + "d" * 21 + "=",               # not URL-safe base64
    "pps_" + "d" * 22,                     # another of our tokens
    " " + DEVICE,
    "pad_" + "é" * 22,
    123,
])
def test_a_value_that_is_no_device_cookie_of_ours_is_forwarded_as_none(value):
    assert devices.well_formed(value) is None
    assert pa.forwarded_client(SERVICE, "198.51.100.7", FIREFOX, value)["X-Portal-Client-Device"] == ""


def test_a_device_cookie_of_ours_is_one():
    assert devices.well_formed(DEVICE) == DEVICE and devices.well_formed(NEW) == NEW


@pytest.mark.parametrize("cookie, value", [
    (f"{security.DEVICE_COOKIE}={DEVICE}", DEVICE),
    (f"{security.DEVICE_COOKIE}=pad_forged", None),       # not ours: no device
    ("", None)])
def test_the_browsers_device_cookie_is_read_in_the_strict_format(cookie, value):
    request = Request({"type": "http", "headers": [(b"cookie", cookie.encode("ascii"))]})
    assert security.device_value(request) == value


@pytest.mark.parametrize("service, ip", [
    (None, "198.51.100.7"),
    (pa.PAConn(BASE, "T1", ""), "198.51.100.7"),          # no service token
    (SERVICE, "testclient"),                             # not an address
])
def test_no_device_goes_without_the_portals_proof(service, ip):
    assert pa.forwarded_client(service, ip, FIREFOX, DEVICE) == {}


# --- end to end: the sign-in ----------------------------------------------------
def test_the_browsers_device_cookie_goes_to_phishawareness_with_the_sign_in(phishawareness):
    r = _browser(f"{security.DEVICE_COOKIE}={DEVICE}").post(LOGIN, json=CREDS)
    assert r.status_code == 200, r.text
    sent = phishawareness.sent[-1]
    assert sent["X-Portal-Client-Device"] == DEVICE
    assert sent["X-Portal-Client-IP"] == "198.51.100.7" and sent["X-Portal-Token"] == b"svc-token"


def test_a_browser_with_none_says_so(phishawareness):
    _browser().post(LOGIN, json=CREDS)
    _browser(f"{security.DEVICE_COOKIE}=pad_forged").post(LOGIN, json=CREDS)
    assert [s["X-Portal-Client-Device"] for s in phishawareness.sent] == ["", ""]


def test_the_device_phishawareness_answers_is_set_in_the_browser(phishawareness):
    r = _browser().post(LOGIN, json=CREDS)
    assert r.status_code == 200, r.text
    cookie = _device_cookies(r)[security.DEVICE_COOKIE]
    assert cookie["value"] == NEW
    assert cookie.get("httponly") is True and cookie["samesite"].lower() == "lax"
    assert cookie["path"] == "/" and cookie["max-age"] == str(365 * 24 * 3600)
    assert "secure" not in cookie                          # development: plain http
    assert NEW not in r.text                               # only in the cookie


def test_in_production_only_the_host_cookie_counts_and_it_is_secure(phishawareness, monkeypatch):
    monkeypatch.setattr(settings, "ENV", "production")
    # one without the prefix could have been set by another subdomain: not ours
    _browser(f"{security.DEVICE_COOKIE}={DEVICE}").post(LOGIN, json=CREDS)
    r = _browser(f"__Host-{security.DEVICE_COOKIE}={DEVICE}").post(LOGIN, json=CREDS)
    assert [s["X-Portal-Client-Device"] for s in phishawareness.sent] == ["", DEVICE]
    jar = _device_cookies(r)
    assert set(jar) == {f"__Host-{security.DEVICE_COOKIE}"}
    assert jar[f"__Host-{security.DEVICE_COOKIE}"].get("secure") is True


@pytest.mark.parametrize("answer", [NO_DEVICE, None, "", "pad_short", NEW + "; Domain=evil.test", 42])
def test_no_device_in_the_answer_sets_no_cookie(phishawareness, answer):
    """An older PhishAwareness (no `device`), one that looked at none (null),
    or an answer that is no device cookie: the sign-in goes on, nothing is
    set."""
    phishawareness.device = answer
    r = _browser(f"{security.DEVICE_COOKIE}={DEVICE}").post(LOGIN, json=CREDS)
    assert r.status_code == 200, r.text
    assert _device_cookies(r) == {}


def test_a_refused_sign_in_sets_no_device_cookie(phishawareness):
    phishawareness.status = 401
    r = _browser().post(LOGIN, json=CREDS)
    assert r.status_code == 401 and r.headers.get_list("set-cookie") == []


def test_a_sign_in_the_portal_refuses_sets_none_either(phishawareness):
    """PhishAwareness let the admin in and answered a device, but this portal
    serves another organisation: no sign-in here, so no cookie - and the
    session PhishAwareness started is ended there."""
    phishawareness.tenant = "T2"
    r = _browser().post(LOGIN, json=CREDS)
    assert r.status_code == 403 and r.headers.get_list("set-cookie") == []
    assert phishawareness.logouts == ["Bearer pas_" + "s" * 43]


def test_without_the_portals_proof_no_device_goes(phishawareness):
    set_setting(pa_service_token="", pa_tenant_id="T1")
    _browser(f"{security.DEVICE_COOKIE}={DEVICE}").post(LOGIN, json=CREDS)
    assert "X-Portal-Client-Device" not in phishawareness.sent[-1]


def test_signing_out_keeps_the_device_cookie(phishawareness):
    browser = _browser()
    browser.post(LOGIN, json=CREDS)
    r = browser.post(LOGOUT, headers={security.CSRF_HEADER: browser.cookies.get(security.ADMIN_CSRF_COOKIE)})
    assert r.status_code == 200, r.text
    assert phishawareness.logouts                         # it was a real sign-out
    assert _device_cookies(r) == {}
    assert browser.cookies.get(security.DEVICE_COOKIE) == NEW


def test_the_device_cookie_never_shares_a_name_with_the_consoles():
    """Browsers keep cookies per host, not per port (localhost:8000 and :8100
    share one jar): the console's `pa_device` and the portal's must differ.
    Read from the backend's source (both packages are `app`)."""
    src = (Path(__file__).resolve().parents[3] / "backend" / "app" / "api" /
           "security.py").read_text(encoding="utf-8")
    console = re.search(r'^DEVICE_COOKIE = "([^"]+)"', src, re.M).group(1)
    assert console == "pa_device" and security.DEVICE_COOKIE == "portal_device"
    assert security.DEVICE_COOKIE not in {security.EMPLOYEE_SESSION_COOKIE, security.EMPLOYEE_CSRF_COOKIE,
                                          security.ADMIN_SESSION_COOKIE, security.ADMIN_CSRF_COOKIE,
                                          security.PENDING_COOKIE, security.PENDING_CSRF_COOKIE}
