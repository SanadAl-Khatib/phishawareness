"""An unproved portal forwarding names no network anywhere (Phase 7a, RS3 -
the focused re-review of FX8; design call N124 amended).

/verify comes from the portal SERVER. When its forwarding is not proved (no
portal service token yet, or one rotated in the console before the portal's
Settings), the caller's address is the portal server's: its network is no
admin's. The session already recorded none (N124); the wrong code's
`bad_code` event (and its delayed email), the lock event and the
administrators' alerts still named the portal server's network as the
admin's. Now one network serves the whole request - the forwarded one when the
forwarding is proved, else none.

RS4: a wrong PASSWORD at /verify is noted on the request path and written by
the upkeep job, which proves the forwarding then. Unproved (or nothing
forwarded) it recorded the caller's - the portal server's - network on the
Security page and on heavy guessing's "To review" entry; now none. A wrong
password at the console's own sign-in keeps the caller's network.
"""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.accounts import mfa, sign_in_watch, upkeep, wrong_passwords
from app.db import models as m
from app.main import app
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user, password_step
from app.tests.test_review_list import _admin_browser, _entries

tid, clock = watch.tid, watch.clock      # its fixtures: an organisation with a portal token, a set clock
PORTAL_HOST = "100.64.7.7"               # the portal SERVER's address - its /24 is no admin's network
PORTAL_NET = "100[.]64[.]7[.]0/24"       # as an email writes it
AWAY, AWAY_NET = watch.AWAY, "198[.]51[.]100[.]0/24"
STOPPED, LOCKED = watch.NOTICE + sign_in_watch.STOPPED, watch.NOTICE + sign_in_watch.LOCKED


def _verify(user, tid, token, code="000000"):
    """The portal server signs its admin in with a wrong code, forwarding the admin's address."""
    return TestClient(app, client=(PORTAL_HOST, 4567)).post("/api/v1/auth/verify", headers={
        "X-Portal-Token": token, "X-Portal-Tenant": tid, "X-Portal-Client-IP": AWAY,
        "X-Portal-Client-UA": watch.FIREFOX}, data={"username": user["email"], "password": user["password"],
                                                    "code": code})


def _networks(user, kind):
    with base.SessionLocal() as s:
        return [row.ip_prefix for row in s.query(m.SignInEvent).filter_by(user_id=user["id"], kind=kind)]


def test_a_wrong_code_through_an_unproved_forwarding_names_no_network(tid, clock):
    admin = make_user(tid, "org_admin")
    assert _verify(admin, tid, "a-rotated-token").status_code == 401
    assert _networks(admin, m.SignInEventKind.bad_code) == [None]
    clock[0] += timedelta(minutes=16)
    upkeep.deliver(clock[0])
    assert watch._subjects(admin["email"]) == [STOPPED]
    [body] = watch._bodies(admin["email"])
    assert "unknown network" in body and PORTAL_NET not in body


def test_a_lock_through_an_unproved_forwarding_names_no_network(tid, clock):
    people = watch._org(tid)
    admin = people["admin"]
    for _ in range(mfa.LOCK_AFTER):
        assert _verify(admin, tid, "a-rotated-token").status_code == 401
    assert _networks(admin, m.SignInEventKind.code_lock) == [None]
    assert watch._subjects(admin["email"]) == [LOCKED]
    for who in ("admin", "admin2", "boss"):                         # the person and their administrators
        [body] = watch._bodies(people[who]["email"])
        assert "Network: unknown" in body and PORTAL_NET not in body


def test_a_proved_forwarding_names_the_admins_own_network(tid, clock):
    people = watch._org(tid)
    admin = people["admin"]
    assert _verify(admin, tid, watch.PORTAL_TOKEN).status_code == 401
    assert _networks(admin, m.SignInEventKind.bad_code) == ["198.51.100.0/24"]
    for _ in range(mfa.LOCK_AFTER - 1):
        _verify(admin, tid, watch.PORTAL_TOKEN)
    assert _networks(admin, m.SignInEventKind.code_lock) == ["198.51.100.0/24"]
    for who in ("admin", "admin2", "boss"):
        assert any(AWAY_NET in body for body in watch._bodies(people[who]["email"]))


# --- a wrong PASSWORD at /verify (RS4): noted on the request path, written by the upkeep job -----------
WRONG = "not-the-password-1"


def _wrong_password(user, tid, token):
    """The portal server signs its admin in with a wrong password, forwarding the
    admin's address (`token` None: it forwards nothing at all)."""
    headers = ({} if token is None else {"X-Portal-Token": token, "X-Portal-Tenant": tid,
                                         "X-Portal-Client-IP": AWAY, "X-Portal-Client-UA": watch.FIREFOX})
    return TestClient(app, client=(PORTAL_HOST, 4567)).post("/api/v1/auth/verify", headers=headers, data={
        "username": user["email"], "password": WRONG, "code": "000000"})


def _page_networks(user, clock):
    """The networks the person's Security page lists for their wrong passwords."""
    browser = watch._browser()
    watch._sign_in(user, clock, browser)
    r = browser.get("/api/v1/security")
    assert r.status_code == 200, r.text
    return [row["network"] for row in r.json()["wrong_passwords"]]


@pytest.mark.parametrize("token", ["a-rotated-token", None], ids=["unproved", "nothing_forwarded"])
def test_a_wrong_password_through_an_unproved_forwarding_names_no_network(tid, clock, token):
    admin = make_user(tid, "org_admin")
    assert _wrong_password(admin, tid, token).status_code == 401
    assert wrong_passwords.write(clock[0]) == 1
    assert _networks(admin, m.SignInEventKind.wrong_password) == [None]
    assert _page_networks(admin, clock) == [None]


def test_a_wrong_password_through_a_proved_forwarding_names_the_admins_own_network(tid, clock):
    admin = make_user(tid, "org_admin")
    assert _wrong_password(admin, tid, watch.PORTAL_TOKEN).status_code == 401
    assert wrong_passwords.write(clock[0]) == 1
    assert _networks(admin, m.SignInEventKind.wrong_password) == ["198.51.100.0/24"]


def test_a_wrong_password_at_the_consoles_own_sign_in_keeps_the_callers_network(tid, clock):
    user = make_user(tid, "operator")
    browser = TestClient(app, client=(PORTAL_HOST, 4567), headers={"User-Agent": watch.FIREFOX})
    assert password_step(browser, user["email"], WRONG).status_code == 401
    assert wrong_passwords.write(clock[0]) == 1
    assert _networks(user, m.SignInEventKind.wrong_password) == ["100.64.7.0/24"]


def test_heavy_guessing_through_an_unproved_forwarding_names_no_network(tid, clock):
    admin, boss = make_user(tid, "org_admin"), make_user(tid, "org_admin")
    for _ in range(wrong_passwords.HEAVY):
        assert _wrong_password(admin, tid, "a-rotated-token").status_code == 401
    assert wrong_passwords.write(clock[0]) == wrong_passwords.HEAVY
    assert _networks(admin, m.SignInEventKind.heavy_guessing) == [None]
    entries = _entries(_admin_browser(boss, clock))
    assert [(e["account"], e["kind"], e["network"]) for e in entries] == [
        (admin["email"], "heavy_guessing", None)]
