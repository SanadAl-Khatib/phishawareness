"""The cookies of an unfinished sign-in belong to that sign-in (Phase 6b
review FX14: S3 + C3 + P3). One browser has ONE pending cookie pair.

* An answer clears a cookie pair only for a request that PRESENTED it:
  another site's link or form arrives without the SameSite cookies and must
  not end the sign-in the person is in the middle of - nor sign them out.
* A sign-in that is live at the OTHER step is refused, not ended (409
  `wrong_step`).
* A second-step request must carry the CSRF value of the sign-in the cookie
  holds. A page still showing an earlier sign-in - another tab has started a
  new one since - gets 403 `not_this_sign_in`: nothing is checked, counted or
  ended, for either account.

The client's own cookie jar is used throughout, as a browser does.
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.accounts import mfa, sessions, totp
from app.api import security
from app.db import models as m
from app.main import app
from app.tests.accounts import make_user, password_step, sign_in

A = "/api/v1/auth"
STATE, CODE, CANCEL = f"{A}/login/state", f"{A}/login/code", f"{A}/login/cancel"
START, CONFIRM, LOGOUT, SESSION = f"{A}/totp/start", f"{A}/totp/confirm", f"{A}/logout", f"{A}/session"
PAIR = ("pa_pending", "pa_pending_csrf")


@pytest.fixture
def clock(fresh_db, dev_mail, monkeypatch):
    now = [datetime(2026, 10, 10, 9, 0, 15, tzinfo=timezone.utc)]
    monkeypatch.setattr(sessions, "_now", lambda: now[0])
    monkeypatch.setattr(mfa, "_now", lambda: now[0])
    monkeypatch.setattr(totp, "_time", lambda: now[0].timestamp())
    return now


def _begin(browser, user):
    """The password step in `browser`: the CSRF value of the sign-in it started."""
    r = password_step(browser, user["email"], user["password"])
    assert r.status_code == 200, r.text
    return browser.cookies["pa_pending_csrf"]


def _post(browser, url, proof, code=None):
    """A second-step request as the console sends it: the jar's cookies, `proof` as the header."""
    return browser.post(url, headers={"X-CSRF-Token": proof}, **({"json": {"code": code}} if code else {}))


def _code(user):
    return totp.code_at(user["totp_secret"], totp.step_at())


def _cleared(r):
    """The cookies this answer removes."""
    return sorted(line.split("=", 1)[0] for line in r.headers.get_list("set-cookie")
                  if "max-age=0" in line.lower())


def _sign_ins(user):
    with base.SessionLocal() as s:
        return [(row.stage.value, row.revoked_reason, row.mfa_failures)
                for row in s.query(m.AuthSession).filter_by(user_id=user["id"])]


def _totp(user):
    with base.SessionLocal() as s:
        row = s.query(m.UserTotp).filter_by(user_id=user["id"]).one()
        return row.failed_count, row.last_used_step


# --- a request that presents no cookie clears none ------------------------------------
@pytest.mark.parametrize("call", [
    lambda c: c.get(STATE), lambda c: c.post(CODE, json={"code": "123456"}), lambda c: c.post(START),
    lambda c: c.post(CONFIRM, json={"code": "123456"}), lambda c: c.post(CANCEL), lambda c: c.post(LOGOUT)],
    ids=["state", "code", "start", "confirm", "cancel", "logout"])
def test_an_answer_to_a_request_without_cookies_removes_none(clock, call):
    r = call(TestClient(app))
    assert "set-cookie" not in r.headers


def test_a_sign_in_that_is_over_takes_the_cookies_it_was_presented_with(clock):
    user = make_user(None, "super_admin")
    browser = TestClient(app)
    proof = _begin(browser, user)
    clock[0] += timedelta(minutes=5)
    r = _post(browser, CODE, proof, _code(user))
    assert (r.status_code, r.json()["code"], _cleared(r)) == (401, "start_again", sorted(PAIR))
    assert not any(name in browser.cookies for name in PAIR)


def test_giving_a_sign_in_up_removes_the_cookies_it_was_presented_with(clock):
    user = make_user(None, "super_admin")
    browser = TestClient(app)
    proof = _begin(browser, user)
    r = _post(browser, CANCEL, proof)
    assert (r.status_code, _cleared(r)) == (200, sorted(PAIR))
    assert _sign_ins(user) == [("pending", "signed_out", 0)]
    again = _post(browser, CANCEL, proof)                 # nothing left to present: nothing to remove
    assert (again.status_code, _cleared(again)) == (200, [])


def test_signing_out_removes_the_session_cookies_only_when_they_were_presented(clock):
    user = make_user(None, "super_admin")
    browser = TestClient(app)
    sign_in(browser, user["email"], user["password"])
    with base.SessionLocal() as s:                        # the session ends on the server meanwhile
        sessions.revoke_all(s, user["id"], sessions.ACCESS_CHANGED)
        s.commit()
    r = browser.post(LOGOUT)
    assert r.status_code == 200 and "pa_csrf" in _cleared(r) and "pa_session" in _cleared(r)


@pytest.mark.parametrize("left_over", PAIR)
def test_one_cookie_of_the_pair_is_enough_to_have_both_removed(clock, left_over):
    """A browser left with one of the two (it then keeps asking what comes next)."""
    r = TestClient(app).get(STATE, headers={"Cookie": f"{left_over}=stale"})
    assert (r.status_code, _cleared(r)) == (401, sorted(PAIR))


@pytest.mark.parametrize("left_over", ["pa_session", "pa_csrf", security.LEGACY_COOKIES[0]])
def test_any_cookie_of_a_session_is_enough_to_have_them_removed_at_sign_out(clock, left_over):
    r = TestClient(app).post(LOGOUT, headers={"Cookie": f"{left_over}=stale"})
    assert r.status_code == 200 and {"pa_session", "pa_csrf", *security.LEGACY_COOKIES} <= set(_cleared(r))


# --- live at the other step: refused, not ended ---------------------------------------
def test_a_set_up_sign_in_sent_to_the_code_step_is_refused_and_goes_on(clock):
    user = make_user(None, "super_admin", two_step=False)
    browser = TestClient(app)
    proof = _begin(browser, user)
    r = _post(browser, CODE, proof, "123456")
    assert (r.status_code, r.json()["code"], _cleared(r)) == (409, "wrong_step", [])
    assert all(name in browser.cookies for name in PAIR)
    assert _sign_ins(user) == [("enrol", None, 0)]        # not a try, and not over
    assert _post(browser, START, proof).status_code == 200


@pytest.mark.parametrize("url, code", [(START, None), (CONFIRM, "123456")])
def test_a_code_sign_in_sent_to_the_set_up_is_refused_and_goes_on(clock, url, code):
    user = make_user(None, "super_admin")
    browser = TestClient(app)
    proof = _begin(browser, user)
    r = _post(browser, url, proof, code)
    assert (r.status_code, r.json()["code"], _cleared(r)) == (409, "wrong_step", [])
    assert _sign_ins(user) == [("pending", None, 0)] and _totp(user) == (0, None)
    assert _post(browser, CODE, proof, _code(user)).status_code == 200


# --- a page that shows an earlier sign-in ----------------------------------------------
def test_a_page_showing_an_earlier_sign_in_cannot_act_for_the_one_that_replaced_it(clock):
    """Two tabs, one browser: tab 1 is at alice's code step; tab 2 starts a
    sign-in for bob - the cookie pair is bob's now. Tab 1 still says "Signing
    in as alice": what is typed there must not be checked or counted for bob."""
    alice, bob = make_user(None, "super_admin"), make_user(None, "super_admin")
    browser = TestClient(app)
    alices = _begin(browser, alice)
    bobs = _begin(browser, bob)                           # the jar holds bob's sign-in now
    assert alices != bobs
    for url, code in ((CODE, _code(alice)), (CODE, "000000"), (CANCEL, None)):
        r = _post(browser, url, alices, code)
        assert (r.status_code, r.json()["code"], _cleared(r)) == (403, "not_this_sign_in", [])
        assert "csrf" in r.json()["detail"].lower()
    assert all(name in browser.cookies for name in PAIR)
    assert _sign_ins(bob) == [("pending", None, 0)]       # not a try of bob's sign-in, and it is not over
    assert _totp(bob) == (0, None) and _totp(alice) == (0, None)        # nothing checked, nothing counted
    assert _post(browser, CODE, bobs, _code(bob)).status_code == 200    # tab 2 goes on
    assert browser.get(SESSION).json()["email"] == bob["email"]


def test_a_request_without_the_sign_ins_value_changes_nothing(clock):
    user = make_user(None, "super_admin")
    browser = TestClient(app)
    _begin(browser, user)
    for headers in ({}, {"X-CSRF-Token": "0" * 64}):
        r = browser.post(CODE, json={"code": _code(user)}, headers=headers)
        assert (r.status_code, r.json()["code"], _cleared(r)) == (403, "not_this_sign_in", [])
    assert _sign_ins(user) == [("pending", None, 0)] and _totp(user) == (0, None)
    assert browser.get(STATE).status_code == 200          # asking what comes next needs no value
