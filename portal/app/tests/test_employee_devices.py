"""An employee's devices (Phase 7a, N1 / N2 / N25) - the portal keeps them
itself (an administrator's are PhishAwareness's, test_admin_device.py).

A completed sign-in - the code step, or setting two-step sign-in up - gives
the browser the `portal_device` cookie, renewed every time: the one it
brought when it is ours, else a new one. The browser is recorded as that
employee's device: one row per employee and cookie (a shared computer is
each one's own device), the cookie's SHA-256 only, the browser it was first
seen as; its network and last sign-in move with every completed sign-in. A
refused code records nothing; signing out keeps the cookie.
"""
import hashlib
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import app.db as dbm
from app import models as m
from app import security
from app.accounts import devices
from app.main import app
from app.tests.accounts import code_for, make_employee, password_step, secret_of, step_headers

FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0"
FIREFOX_NEWER = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:140.0) Gecko/20100101 Firefox/140.0"
DEVICE = "pad_" + "d" * 22
CODE = "/api/portal/auth/login/code"


def _browser(ip="198.51.100.7", ua=FIREFOX) -> TestClient:
    return TestClient(app, client=(ip, 1), headers={"user-agent": ua})


def _sign_in(browser, email="ann@acme.test", cookie=None, code=None):
    """Both steps through the real routes; the code step's answer."""
    if cookie is not None:
        browser.cookies.set(security.DEVICE_COOKIE, cookie)
    step = password_step(browser, email)
    assert step.status_code == 200, step.text
    return browser.post(CODE, headers=step_headers(step),
                        json={"code": code or code_for(secret_of(email))})


def _device_cookie(response) -> dict | None:
    for line in response.headers.get_list("set-cookie"):
        name, _, rest = line.partition("=")
        if name == security.DEVICE_COOKIE:
            value, *attrs = [p.strip() for p in rest.split(";")]
            return {"value": value, **{a.split("=")[0].lower(): (a.split("=", 1) + [True])[1]
                                       for a in attrs}}
    return None


def _devices(user_id=None) -> list[m.PortalDevice]:
    with dbm.SessionLocal() as db:
        q = db.query(m.PortalDevice)
        if user_id is not None:
            q = q.filter_by(user_id=user_id)
        return q.order_by(m.PortalDevice.first_seen_at).all()


def _session(user_id) -> m.PortalSession:
    with dbm.SessionLocal() as db:
        return (db.query(m.PortalSession).filter_by(subject=user_id, stage="active")
                .order_by(m.PortalSession.created_at.desc()).first())


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def test_a_completed_sign_in_gives_the_browser_a_device_cookie(fake_pa):
    ann = make_employee(fake_pa, "ann@acme.test")
    r = _sign_in(_browser())
    assert r.status_code == 200, r.text
    cookie = _device_cookie(r)
    assert cookie["value"].startswith("pad_") and len(cookie["value"]) == 26
    assert cookie.get("httponly") is True and cookie["samesite"].lower() == "lax"
    assert cookie["path"] == "/" and cookie["max-age"] == str(365 * 24 * 3600)
    assert cookie["value"] not in r.text
    [row] = _devices(ann)
    session = _session(ann)
    assert row.cookie_hash == _sha(cookie["value"])            # the database keeps only its hash
    assert (row.ua_family, row.ip_prefix) == ("Firefox on Windows", "198.51.100.0/24")
    assert row.first_seen_at == row.last_seen_at == session.created_at


def test_setting_two_step_up_signs_in_with_a_device_cookie_too(fake_pa):
    ann = make_employee(fake_pa, "ann@acme.test", two_step=False)
    browser = _browser()
    browser.cookies.set(security.DEVICE_COOKIE, DEVICE)        # e.g. a colleague's on a shared computer
    step = password_step(browser, "ann@acme.test")
    assert step.json()["next"] == "set_up"
    begun = browser.post("/api/portal/auth/totp/start", headers=step_headers(step))
    r = browser.post("/api/portal/auth/totp/confirm", headers=step_headers(step),
                     json={"code": code_for(begun.json()["secret"].replace(" ", ""))})
    assert r.status_code == 200, r.text
    assert _device_cookie(r)["value"] == DEVICE
    [row] = _devices(ann)
    assert row.cookie_hash == _sha(DEVICE)


def test_a_browser_that_has_one_keeps_it(fake_pa):
    ann = make_employee(fake_pa, "ann@acme.test")
    r = _sign_in(_browser(), cookie=DEVICE)
    assert _device_cookie(r)["value"] == DEVICE                # renewed: 365 days from now
    assert [d.cookie_hash for d in _devices(ann)] == [_sha(DEVICE)]


@pytest.mark.parametrize("cookie", ["pad_forged", "pad_" + "d" * 23, DEVICE + "="])
def test_a_value_that_is_no_device_cookie_of_ours_gets_a_new_one(fake_pa, cookie):
    ann = make_employee(fake_pa, "ann@acme.test")
    r = _sign_in(_browser(), cookie=cookie)
    value = _device_cookie(r)["value"]
    assert value != cookie and value.startswith("pad_") and len(value) == 26
    assert [d.cookie_hash for d in _devices(ann)] == [_sha(value)]


@pytest.mark.usefixtures("own_outbox")               # its sign-ins' notices: the test's own outbox (FX115)
def test_each_sign_in_gets_its_own_new_cookie_until_one_is_kept(fake_pa):
    make_employee(fake_pa, "ann@acme.test")
    first = _device_cookie(_sign_in(_browser()))["value"]
    second = _device_cookie(_sign_in(_browser()))["value"]      # a browser that kept nothing
    assert first != second and len(_devices()) == 2


@pytest.mark.usefixtures("own_outbox")               # its sign-ins' notices: the test's own outbox (FX115)
def test_signing_in_again_moves_the_network_and_the_last_sign_in(fake_pa):
    """N25: the row keeps the browser it was first seen as and when; its
    network and latest sign-in are the latest completed sign-in's."""
    ann = make_employee(fake_pa, "ann@acme.test")
    _sign_in(_browser(), cookie=DEVICE)
    [before] = _devices(ann)
    r = _sign_in(_browser(ip="203.0.113.9", ua=FIREFOX_NEWER), cookie=DEVICE)
    assert _device_cookie(r)["value"] == DEVICE
    [after] = _devices(ann)
    assert after.id == before.id and after.first_seen_at == before.first_seen_at
    assert after.ua_family == "Firefox on Windows" and after.ip_prefix == "203.0.113.0/24"
    assert after.last_seen_at == _session(ann).created_at > before.last_seen_at


def test_a_shared_computer_is_each_employees_own_device(fake_pa):
    ann = make_employee(fake_pa, "ann@acme.test")
    bob = make_employee(fake_pa, "bob@acme.test")
    browser = _browser()
    assert _device_cookie(_sign_in(browser, "ann@acme.test", cookie=DEVICE))["value"] == DEVICE
    assert _device_cookie(_sign_in(browser, "bob@acme.test"))["value"] == DEVICE
    assert [d.cookie_hash for d in _devices(ann)] == [d.cookie_hash for d in _devices(bob)] == [_sha(DEVICE)]


def test_only_a_device_cookie_of_ours_is_remembered(fake_pa):
    ann = make_employee(fake_pa, "ann@acme.test")
    with dbm.SessionLocal() as db, pytest.raises(ValueError):
        devices.remember(db, ann, "pad_forged", family=None, network=None, now=datetime.now(timezone.utc))
    assert _devices() == []


@pytest.mark.parametrize("value", [None, "pad_" + "é" * 22, 42])
def test_no_device_cookie_finds_no_device(fake_pa, value):
    ann = make_employee(fake_pa, "ann@acme.test")
    _sign_in(_browser(), cookie=DEVICE)
    with dbm.SessionLocal() as db:
        assert devices.find(db, ann, DEVICE).cookie_hash == _sha(DEVICE)
        assert devices.find(db, ann, value) is None


def test_a_refused_code_records_no_device_and_sets_no_cookie(fake_pa):
    make_employee(fake_pa, "ann@acme.test")
    r = _sign_in(_browser(), code="000000")
    assert r.status_code == 401
    assert _device_cookie(r) is None and _devices() == []


def test_signing_out_keeps_the_device_cookie(fake_pa):
    make_employee(fake_pa, "ann@acme.test")
    browser = _browser()
    value = _device_cookie(_sign_in(browser))["value"]
    r = browser.post("/api/portal/auth/logout",
                     headers={security.CSRF_HEADER: browser.cookies.get(security.EMPLOYEE_CSRF_COOKIE)})
    assert r.status_code == 200, r.text
    assert _device_cookie(r) is None and browser.cookies.get(security.DEVICE_COOKIE) == value
