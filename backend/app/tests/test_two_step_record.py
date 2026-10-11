"""Wrong codes on the record (Phase 6b review S1; the user's decision of
2026-10-11). Someone who holds a password and guesses at the second step
leaves a trace in the audit log: a sign-in that used up its tries, the wrong
code that locked an account's code checks, and a refused step-up - each with
the sign-in, the address and the browser it came from. One mistyped code
writes nothing, and neither does a right one.

Through the real routes on a migrated SQLite file; `clock` is the one clock
of the sessions, the wrong-code lock and the authenticator.
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.accounts import mfa, sessions, totp
from app.db import models as m
from app.main import app
from app.tests.accounts import make_user, password_step, sign_in, step_headers

A = "/api/v1/auth"
CODE, START, CONFIRM = f"{A}/login/code", f"{A}/totp/start", f"{A}/totp/confirm"
VERIFY, NEW_CODES, REPLACE = f"{A}/verify", f"{A}/two-step/recovery-codes", f"{A}/two-step/replace/start"
MIN = timedelta(minutes=1)
FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0"
HOME = "203.0.113.9"
PORTAL_TOKEN = "portal-service-token-0123456789abcdef"
RECORDED = ("sign_in_tries_used_up", "two_step_locked", "step_up_refused")


@pytest.fixture
def tid(fresh_db, dev_mail):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind", portal_service_token=PORTAL_TOKEN)
        s.add(tenant)
        s.commit()
        return tenant.id


@pytest.fixture
def clock(monkeypatch):
    now = [datetime(2026, 10, 10, 9, 0, 15, tzinfo=timezone.utc)]      # the middle of a step
    monkeypatch.setattr(sessions, "_now", lambda: now[0])
    monkeypatch.setattr(mfa, "_now", lambda: now[0])
    monkeypatch.setattr(totp, "_time", lambda: now[0].timestamp())
    return now


def _browser():
    return TestClient(app, client=(HOME, 4567), headers={"User-Agent": FIREFOX})


def _password(browser, user):
    """The password step: (what the next request carries, the sign-in's id)."""
    r = password_step(browser, user["email"], user["password"])
    assert r.status_code == 200, r.text
    return step_headers(r), _running(user)


def _signed_in(user, clock):
    """`user` signed in on a browser of their own: (browser, the session's id)."""
    clock[0] += timedelta(seconds=30)
    browser = _browser()
    sign_in(browser, user["email"], user["password"])
    return browser, _running(user)


def _running(user):
    """The id of `user`'s one sign-in that has not ended."""
    with base.SessionLocal() as s:
        return s.query(m.AuthSession).filter_by(user_id=user["id"], revoked_at=None).one().id


def _type(browser, step, code, url=CODE):
    return browser.post(url, json={"code": code}, headers=step)


def _post(browser, url, code):
    return browser.post(url, json={"code": code}, headers={"X-CSRF-Token": browser.cookies["pa_csrf"]})


def _right(secret, clock):
    """The code the authenticator shows a step later (each works once)."""
    clock[0] += timedelta(seconds=30)
    return totp.code_at(secret, totp.step_at())


def _wrong(secret):
    near = {totp.code_at(secret, totp.step_at() + n) for n in (-1, 0, 1)}
    return next(c for c in ("000000", "111111", "222222", "333333") if c not in near)


def _record(*actions):
    """What the audit log holds of `actions` (default: all three kinds):
    (action, organisation, actor, detail, sign-in, address, browser)."""
    with base.SessionLocal() as s:
        rows = s.query(m.AuditLog).filter(m.AuditLog.action.in_(actions or RECORDED)).all()
        return [(a.action, a.tenant_id, a.actor, a.detail, a.session_id, a.ip, a.user_agent)
                for a in rows]


# --- a sign-in that used up its tries ---------------------------------------------
def test_a_sign_in_that_uses_up_its_tries_is_on_the_record(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    step, sign_in_id = _password(browser, user)
    for _ in range(4):
        assert _type(browser, step, _wrong(user["totp_secret"])).json()["code"] == "wrong_code"
    assert _record() == []                                # a slip is not an event
    assert _type(browser, step, _wrong(user["totp_secret"])).json()["code"] == "start_again"
    assert _record() == [("sign_in_tries_used_up", tid, user["email"],
                          {"app": "console", "step": "code"}, sign_in_id, HOME, FIREFOX)]


def test_so_is_a_set_up_that_uses_up_its_tries(tid, clock):
    user = make_user(tid, "operator", two_step=False)
    browser = _browser()
    step, sign_in_id = _password(browser, user)
    secret = browser.post(START, headers=step).json()["secret"].replace(" ", "")
    for _ in range(5):
        last = _type(browser, step, _wrong(secret), CONFIRM)
    assert last.json()["code"] == "start_again"
    assert _record() == [("sign_in_tries_used_up", tid, user["email"],
                          {"app": "console", "step": "set_up"}, sign_in_id, HOME, FIREFOX)]


# --- the wrong code that locked the account ---------------------------------------
def test_the_wrong_code_that_locks_an_account_is_on_the_record_once(tid, clock):
    user = make_user(tid, "operator")
    browser, secret = _browser(), user["totp_secret"]
    first, _ = _password(browser, user)
    for _ in range(5):
        _type(browser, first, _wrong(secret))
    second, sign_in_id = _password(browser, user)
    for _ in range(4):
        assert _type(browser, second, _wrong(secret)).json()["code"] == "wrong_code"
    assert _record("two_step_locked") == []
    assert _type(browser, second, _wrong(secret)).status_code == 429
    lock = ("two_step_locked", tid, user["email"],
            {"at": "sign_in", "until": (clock[0] + 15 * MIN).isoformat()}, sign_in_id, HOME, FIREFOX)
    assert _record("two_step_locked") == [lock]
    # locked: the refusals that follow checked nothing - they are not events
    clock[0] += MIN
    third = step_headers(password_step(browser, user["email"], user["password"]))
    for step in (second, third):
        assert _type(browser, step, totp.code_at(secret, totp.step_at())).status_code == 429
    assert _record("two_step_locked") == [lock]
    assert len(_record("sign_in_tries_used_up")) == 1     # the first sign-in's, and no other


def _portal_form(admin, code):
    return {"username": admin["email"], "password": admin["password"], "code": code}


def test_a_lock_at_the_portals_admin_sign_in_says_where_the_admin_was(tid, clock):
    """The portal SERVER calls /verify: the row names the ADMIN's address and
    browser, which the organisation's own portal forwards - not the portal's."""
    admin = make_user(tid, "org_admin")
    portal = TestClient(app)
    long_name = FIREFOX + " x" * 200                      # more than the column holds
    forwarded = {"X-Portal-Token": PORTAL_TOKEN, "X-Portal-Tenant": tid,
                 "X-Portal-Client-IP": "198.51.100.23", "X-Portal-Client-UA": long_name}
    for _ in range(9):
        r = portal.post(VERIFY, data=_portal_form(admin, _wrong(admin["totp_secret"])),
                        headers=forwarded)
        assert r.status_code == 401
    assert _record() == []
    tenth = portal.post(VERIFY, data=_portal_form(admin, _wrong(admin["totp_secret"])),
                        headers=forwarded)
    assert tenth.status_code == 401                       # the same answer - and the account is locked
    lock = ("two_step_locked", tid, admin["email"],
            {"at": "portal_sign_in", "until": (clock[0] + 15 * MIN).isoformat()},
            None, "198.51.100.23", long_name[:300])
    assert _record() == [lock]
    later = portal.post(VERIFY, data=_portal_form(admin, _right(admin["totp_secret"], clock)),
                        headers=forwarded)
    assert later.status_code == 401 and _record() == [lock]


def test_without_a_portal_that_proves_itself_the_callers_own_address_is_recorded(tid, clock):
    admin = make_user(tid, "org_admin")
    caller = _browser()
    for _ in range(10):
        caller.post(VERIFY, data=_portal_form(admin, _wrong(admin["totp_secret"])),
                    headers={"X-Portal-Client-IP": "198.51.100.23"})
    [lock] = _record()
    assert lock[0] == "two_step_locked" and lock[4:] == (None, HOME, FIREFOX)


# --- a refused step-up --------------------------------------------------------------
@pytest.mark.parametrize("what", ["recovery_codes", "replace", "reset_two_step"])
def test_a_refused_step_up_is_on_the_record(tid, clock, what):
    boss, op = make_user(tid, "org_admin"), make_user(tid, "operator")
    browser, session_id = _signed_in(boss, clock)
    url, about = {
        "recovery_codes": (NEW_CODES, {}),
        "replace": (REPLACE, {}),
        "reset_two_step": (f"/api/v1/tenants/{tid}/manage/users/{op['id']}/reset-two-step",
                           {"id": op["id"], "email": op["email"]}),
    }[what]
    r = _post(browser, url, _wrong(boss["totp_secret"]))
    assert (r.status_code, r.json()["code"]) == (403, "wrong_code")
    refused = ("step_up_refused", tid, boss["email"], {"at": what, **about}, session_id, HOME, FIREFOX)
    assert _record() == [refused]
    # the right code: done - and nothing more on this record
    assert _post(browser, url, _right(boss["totp_secret"], clock)).status_code == 200
    assert _record() == [refused]


def test_the_step_up_that_locks_the_account_is_recorded_as_the_lock(tid, clock):
    user = make_user(tid, "operator")
    browser, session_id = _signed_in(user, clock)
    for _ in range(9):
        assert _post(browser, NEW_CODES, _wrong(user["totp_secret"])).status_code == 403
    assert _post(browser, NEW_CODES, _wrong(user["totp_secret"])).status_code == 429
    assert len(_record("step_up_refused")) == 9
    assert _record("two_step_locked") == [
        ("two_step_locked", tid, user["email"],
         {"at": "recovery_codes", "until": (clock[0] + 15 * MIN).isoformat()},
         session_id, HOME, FIREFOX)]
    # locked: nothing is checked - and nothing more is written
    assert _post(browser, NEW_CODES, _right(user["totp_secret"], clock)).status_code == 429
    assert len(_record()) == 10


# --- what is no event ---------------------------------------------------------------
def test_a_slip_and_a_right_code_write_nothing(tid, clock):
    user = make_user(tid, "operator")
    browser, secret = _browser(), user["totp_secret"]
    step, _ = _password(browser, user)
    assert _type(browser, step, _wrong(secret)).json()["code"] == "wrong_code"
    assert _type(browser, step, _right(secret, clock)).status_code == 200
    assert _post(browser, NEW_CODES, _right(secret, clock)).status_code == 200
    assert _record() == []
