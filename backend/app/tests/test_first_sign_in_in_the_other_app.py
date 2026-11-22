"""The first sign-in in the OTHER app (Phase 7a, N3 + N24 + N40; Gate 2 G2-F 6).

One browser is one device PER APP (the console's `pa_device` cookie, the portal's
`portal_device` - another host in production). The first sign-in in an app is still
quiet when the same browser (sessions.same_browser) on the same network completed a
sign-in of the person in ANY app in the last 90 days (N24) - unless a device of the
person was forgotten, or "This wasn't me" was said, in that time (N40: a forgotten
browser must be a stranger again). These tests drive the real paths: the console's two
steps, and the portal server's /auth/verify with its proved forwarding (the admin's
address, User-Agent and an empty device value - the browser has no portal cookie yet).
"""
from datetime import timedelta

from fastapi.testclient import TestClient

import app.db.base as base
from app.accounts import sign_in_watch
from app.db import models as m
from app.main import app
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import link_token, make_user
from app.tests.test_security_page import NEW_PASSWORD, _page, _post, _resets
from app.tests.test_sign_in_watch import (
    AWAY,
    CHROME,
    FIREFOX,
    HOME,
    HOME_TOO,
    NOTICE,
    _bodies,
    _browser,
    _devices,
    _portal,
    _sign_in,
    _subjects,
)

tid, clock = watch.tid, watch.clock
S = "/api/v1/security"
FIREFOX_NEWER = FIREFOX.replace("131.0", "133.0")
NEW_DEVICE = NOTICE + sign_in_watch.NEW_DEVICE


def _new_devices(user) -> list[str]:
    """The apps of the person's new_device events, oldest first."""
    with base.SessionLocal() as s:
        return [row.app.value for row in s.query(m.SignInEvent).filter_by(
            user_id=user["id"], kind=m.SignInEventKind.new_device).order_by(m.SignInEvent.created_at)]


def _portal_ok(user, clock, tid, **kw):
    r = _portal(user, clock, device="", tid=tid, **kw)
    assert r.status_code == 200, r.text
    return r


# --- (i) the plain case, and (iv) the other order --------------------------------------------------
def test_the_console_then_the_portal_from_the_same_browser_and_network_is_quiet(tid, clock):
    user = make_user(tid, "org_admin")
    _sign_in(user, clock, _browser())                              # the account's first: quiet anyway
    clock[0] += timedelta(hours=2)
    _portal_ok(user, clock, tid, ip=HOME_TOO)                      # the same /24, the same browser
    assert _devices(user, "portal_admin") == [("Firefox on Windows", "203.0.113.0/24")]
    assert _new_devices(user) == [] and _subjects(user["email"]) == []


def test_the_portal_then_the_console_from_the_same_browser_and_network_is_quiet(tid, clock):
    user = make_user(tid, "org_admin")
    _portal_ok(user, clock, tid, ip=HOME)                          # the account's first
    clock[0] += timedelta(hours=2)
    r = _sign_in(user, clock, _browser())
    assert r.cookies.get("pa_device")
    assert _devices(user) == [("Firefox on Windows", "203.0.113.0/24")]
    assert _new_devices(user) == [] and _subjects(user["email"]) == []


# --- (ii) after a Forget, after "This wasn't me" (N40: by design not quiet) --------------------------
def test_after_a_forget_the_first_portal_sign_in_is_a_new_device(tid, clock):
    user = make_user(tid, "org_admin")
    browser = _browser()
    _sign_in(user, clock, browser)
    clock[0] += timedelta(minutes=5)
    _sign_in(user, clock, _browser(ua=CHROME))                      # another browser: told
    clock[0] += timedelta(minutes=5)
    _sign_in(user, clock, browser)                                  # back - Chrome's sign-in ended
    chrome = next(d for d in _page(browser)["devices"] if d["browser"] == "Chrome on Windows")
    assert _post(browser, f"{S}/devices/{chrome['id']}/forget").status_code == 200
    clock[0] += timedelta(days=30)
    _portal_ok(user, clock, tid, ip=HOME)                           # Firefox, the console's own network
    assert _new_devices(user) == ["console", "portal_admin"]
    assert _subjects(user["email"]) == [NEW_DEVICE] * 2


def test_after_this_wasnt_me_the_first_portal_sign_in_is_a_new_device(tid, clock):
    user = make_user(tid, "org_admin")
    browser = _browser()
    _sign_in(user, clock, browser)
    _post(browser, f"{S}/wasnt-me")
    r = TestClient(app).post("/api/v1/account/link/complete",
                             json={"token": link_token(_resets(user["email"])[0]), "password": NEW_PASSWORD})
    assert r.status_code == 200, r.text
    clock[0] += timedelta(minutes=1)
    _sign_in({**user, "password": NEW_PASSWORD}, clock, browser)     # a new device again (all forgotten)
    clock[0] += timedelta(hours=2)
    _portal_ok({**user, "password": NEW_PASSWORD}, clock, tid, ip=HOME)
    assert _new_devices(user) == ["console", "portal_admin"]
    assert _subjects(user["email"]).count(NEW_DEVICE) == 2


def test_ninety_days_after_a_forget_the_quiet_first_sign_in_is_back(tid, clock):
    user = make_user(tid, "org_admin")
    browser = _browser()
    _sign_in(user, clock, browser)
    device = _page(browser)["devices"][0]
    assert _post(browser, f"{S}/devices/{device['id']}/forget").status_code == 200
    clock[0] += timedelta(days=89)
    _sign_in(user, clock, browser)                                  # a new device (forgotten 89 days ago)
    clock[0] += timedelta(days=1, minutes=1)
    _portal_ok(user, clock, tid, ip=HOME)                           # the Forget is 90 days old: quiet
    assert _new_devices(user) == ["console"]


# --- (iii) another network (N4); (v) the browser's family --------------------------------------------
def test_the_first_portal_sign_in_from_another_network_is_a_new_device(tid, clock):
    user = make_user(tid, "org_admin")
    _sign_in(user, clock, _browser())
    clock[0] += timedelta(hours=2)
    _portal_ok(user, clock, tid, ip=AWAY)
    assert _new_devices(user) == ["portal_admin"]
    assert _subjects(user["email"]) == [NEW_DEVICE]
    body = _bodies(user["email"])[0]
    assert "Signed in to: the portal's admin pages\n" in body
    assert "New network: yes - your account had not used it in the last 90 days" in body


def test_the_forwarded_browser_is_compared_by_its_family(tid, clock):
    user = make_user(tid, "org_admin")
    _sign_in(user, clock, _browser())
    clock[0] += timedelta(hours=2)
    _portal_ok(user, clock, tid, ip=HOME, ua=FIREFOX_NEWER)         # a newer Firefox: the same family
    assert _new_devices(user) == []
    other = make_user(tid, "org_admin")
    _sign_in(other, clock, _browser())
    clock[0] += timedelta(hours=2)
    _portal_ok(other, clock, tid, ip=HOME, ua=CHROME)               # another browser: a new device
    assert _new_devices(other) == ["portal_admin"]
