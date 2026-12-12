"""Phase 8, review S-2 (the manager's call N1127): another account's ENDED session is refused as a live one.

N1005's rule (test_console_tab_names_its_account.py) held for a live session only. When the browser's cookie
was another account's session that had ENDED - it signed in again elsewhere, ran out of time, was ended - a
tab that names its own account (X-Console-As) was told THAT account's end, and for a newer sign-in when, from
which browser family and from which network it came (`where`): "This account signed in again at ... from ...
If that wasn't you, reset your password." about an account that is not the tab's. Now such a request is
answered as check_tab answers a live one - 409 `other_account`, nothing touched - and so is the sign-out: it
leaves that account's cookies, so that account's own tab is still told why its session ended. A request
without the header, or one that names the ended session's own account, is answered as before; a token that
is no session at all names no account (401 `signed_out`, as before).

How a person meets it (review S-2): tab A shows Ann; Bob signs in in tab B of the same browser - the cookie is
Bob's - and then signs in again on another computer: his session in this browser ends, while tab A's request
is on its way (or tab B, still showing Ann's "Save your recovery codes", asks).
"""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.db.base as base
from app.accounts import sessions
from app.db import models as m
from app.main import app
from app.tests import test_console_tab_names_its_account as tab
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user
from app.tests.test_sign_in_watch import AWAY, CHROME, _browser, _code, _sign_in

tid, clock = watch.tid, watch.clock      # an organisation (dev mail on), a set clock
A = "/api/v1/auth"
SESSION, LOGOUT, KEEPALIVE, AS = tab.SESSION, tab.LOGOUT, tab.KEEPALIVE, tab.AS


def _bob_signed_in_again_elsewhere(tid, clock):
    """Ann's tab and then Bob's in one browser (its cookie Bob's); then Bob signs in again from another
    browser on another network - his session in this browser ends, `signed_in_elsewhere`, pointing at the
    new one."""
    ann, bob, browser = tab._both_signed_in(tid, clock)
    _sign_in(bob, clock, _browser(ua=CHROME, ip=AWAY))
    return ann, bob, browser


def _told_his_end(r):
    """Bob's own end, as before: when, from which browser family and network he signed in again."""
    assert r.status_code == 401, r.text
    body = r.json()
    assert body["code"] == "signed_in_elsewhere"
    assert body["where"]["network"] == "198.51.100.0/24" and "Chrome" in body["where"]["browser"]


# --- refused, never told that account's end, and nothing happened -----------------------------
def test_another_accounts_ended_session_is_refused_never_told(tid, clock):
    ann, bob, browser = _bob_signed_in_again_elsewhere(tid, clock)
    before = tab._everything()
    tab._refused(browser.get(SESSION, headers=tab._tab_of(ann, browser)))     # exactly OTHER: no `where`
    tab._refused(browser.get(f"/api/v1/tenants/{tid}/dashboard/summary", headers=tab._tab_of(ann, browser)))
    tab._refused(browser.post(KEEPALIVE, headers=tab._tab_of(ann, browser)))
    tab._refused(browser.post(f"{A}/session/confirm", json={"code": _code(bob["totp_secret"], clock)},
                              headers=tab._tab_of(ann, browser)))
    assert tab._everything() == before


def test_its_own_tab_and_a_request_without_the_header_are_told_as_before(tid, clock):
    ann, bob, browser = _bob_signed_in_again_elsewhere(tid, clock)
    _told_his_end(browser.get(SESSION, headers={AS: tab._as(bob["email"])}))
    _told_his_end(browser.get(SESSION, headers={AS: tab._as(f"  {bob['email'].upper()} ")}))   # any spelling
    _told_his_end(browser.get(SESSION))


def _end(user, clock, end):
    """`user`'s one live console session ends: by the clock, or ended for `end`."""
    if end == "idle":
        clock[0] += sessions.IDLE
    elif end == "expired":
        clock[0] += sessions.ABSOLUTE
    else:
        row = tab._session_of(user)
        with base.SessionLocal() as s:
            assert sessions.revoke(s, row.id, end, now=clock[0])
            s.commit()


@pytest.mark.parametrize("end", ["idle", "expired", "signed_out", "password_changed", "access_changed",
                                 "removed", "different_browser", "reported", "ended_by_owner",
                                 "network_code_failed"])
def test_every_end_of_another_accounts_session_is_refused_the_same(tid, clock, end):
    ann, bob, browser = tab._both_signed_in(tid, clock)
    _end(bob, clock, end)
    r = browser.get(SESSION)                                                  # without the header: as before
    assert (r.status_code, r.json()["code"]) == (401, end)
    before = tab._everything()
    tab._refused(browser.get(SESSION, headers={AS: tab._as(ann["email"])}))
    assert tab._everything() == before
    r = browser.get(SESSION, headers={AS: tab._as(bob["email"])})             # his own tab: his end
    assert (r.status_code, r.json()["code"]) == (401, end)


@pytest.mark.parametrize("tail", ["%FF", "%C3%28", "%ED%A0%80"])
def test_a_value_that_cannot_be_decoded_names_no_account_for_an_ended_session_either(tid, clock, tail):
    """Decoded leniently - the bad bytes dropped - each would name Bob, the ended session's own account."""
    ann, bob, browser = _bob_signed_in_again_elsewhere(tid, clock)
    before = tab._everything()
    tab._refused(browser.get(SESSION, headers={AS: tab._as(bob["email"]) + tail}))
    tab._refused(browser.get(SESSION, headers={AS: "bo%zz@acme.test"}))     # a broken escape
    assert tab._everything() == before


# --- the sign-out: never another account's cookies ----------------------------------------------
def test_a_tab_never_signs_out_another_accounts_ended_session(tid, clock):
    """Tab A's Sign out with the cookie of Bob's ended session: refused, its cookies stay - so Bob's own tab
    is still told why his session ended and where he signed in again. His own tab's Sign out: as before."""
    ann, bob, browser = _bob_signed_in_again_elsewhere(tid, clock)
    before = tab._everything()
    tab._refused(browser.post(LOGOUT, headers=tab._tab_of(ann, browser)))     # no Set-Cookie
    assert tab._everything() == before
    _told_his_end(browser.get(SESSION, headers={AS: tab._as(bob["email"])}))
    r = browser.post(LOGOUT, headers=tab._tab_of(bob, browser))
    assert r.status_code == 200 and r.json() == {"status": "logged_out"}
    assert any(c.startswith("pa_session=") for c in r.headers.get_list("set-cookie"))   # removed, as before
    assert browser.cookies.get("pa_session") is None


def test_a_sign_out_without_the_header_removes_the_ended_sessions_cookies_as_before(tid, clock):
    ann, bob, browser = _bob_signed_in_again_elsewhere(tid, clock)
    r = browser.post(LOGOUT)
    assert r.status_code == 200 and r.json() == {"status": "logged_out"}
    assert browser.cookies.get("pa_session") is None


# --- what names no account: no session at all, an account that is gone ---------------------------
def test_a_token_that_is_no_session_names_no_account(tid, clock):
    ann = make_user(tid, "org_admin")
    browser = _browser()
    browser.cookies.set("pa_session", "pas_" + "A" * 43)                      # a session's shape, nobody's
    for headers in ({AS: tab._as(ann["email"])}, {}):
        r = browser.get(SESSION, headers=headers)
        assert (r.status_code, r.json()["code"]) == (401, "signed_out"), r.text
        assert r.json().get("where") is None
    r = browser.post(LOGOUT, headers={AS: tab._as(ann["email"])})
    assert r.status_code == 200 and r.json() == {"status": "logged_out"}
    assert any(c.startswith("pa_session=") for c in r.headers.get_list("set-cookie"))   # removed, as before


def test_an_ended_session_whose_account_is_gone_says_its_end_whatever_the_tab_names(tid, clock):
    """N1102's rule, for an ended session too: whose address it had is not known any more (a removal deletes
    the account's sessions with it - only in a race), so no tab is refused for it."""
    ann, bob, browser = _bob_signed_in_again_elsewhere(tid, clock)
    with base.engine.connect() as c:
        c.exec_driver_sql("PRAGMA foreign_keys=OFF")
        c.execute(text("DELETE FROM users WHERE id = :u"), {"u": bob["id"]})
        c.commit()
    for headers in ({AS: tab._as(ann["email"])}, {AS: tab._as(bob["email"])}, {}):
        r = browser.get(SESSION, headers=headers)
        assert (r.status_code, r.json()["code"]) == (401, "signed_in_elsewhere"), r.text


# --- not part of it: the portal's administrator sessions ----------------------------------------
def test_the_portals_ended_administrator_sessions_are_not_part_of_it(tid, clock):
    ann, bob = make_user(tid, "org_admin"), make_user(tid, "org_admin")
    portal = TestClient(app)
    r = portal.post(f"{A}/verify", data={"username": bob["email"], "password": bob["password"],
                                         "code": _code(bob["totp_secret"], clock)})
    assert r.status_code == 200, r.text
    token = r.json()["session_token"]
    with base.SessionLocal() as s:
        row = s.query(m.AuthSession).filter_by(user_id=bob["id"], app=m.SessionApp.portal_admin).one()
        assert sessions.revoke(s, row.id, sessions.SIGNED_OUT, now=clock[0] + timedelta(seconds=1))
        s.commit()
    check = portal.get(f"{A}/portal-session",
                       headers={"Authorization": f"Bearer {token}", AS: tab._as(ann["email"])})
    assert (check.status_code, check.json()["code"]) == (401, "signed_out"), check.text
