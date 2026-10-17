"""The new app's key waits - but not for ever (Phase 6b review FX15 / S2).

Once its owner has passed "Change authenticator app", the new app's key waits
for their session until a code made from it confirms it. It used to wait for
the session's whole life (up to eight hours) and take any number of wrong
codes, and Cancel told the server nothing: whoever held the session
afterwards - an unattended browser, a stolen cookie - could guess at it
without ever having seen it, and a hit replaced the owner's authenticator
and showed ten new recovery codes. Now a key takes mfa.TRIES_PER_SIGN_IN
wrong codes, waits mfa.WAITS_FOR, and Cancel drops it at once
(POST /auth/two-step/replace/cancel). A guess at the key is still no guess
at the account's own code: the account's count is not touched.
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.accounts import mfa, sessions, totp
from app.db import models as m
from app.main import app
from app.tests.accounts import make_user, sign_in

START = "/api/v1/auth/two-step/replace/start"
CONFIRM = "/api/v1/auth/two-step/replace/confirm"
CANCEL = "/api/v1/auth/two-step/replace/cancel"
KEEPALIVE = "/api/v1/auth/session/keepalive"


@pytest.fixture
def clock(monkeypatch):
    now = [datetime(2026, 10, 10, 9, 0, 15, tzinfo=timezone.utc)]
    monkeypatch.setattr(sessions, "_now", lambda: now[0])
    monkeypatch.setattr(mfa, "_now", lambda: now[0])
    monkeypatch.setattr(totp, "_time", lambda: now[0].timestamp())
    return now


@pytest.fixture
def me(fresh_db, dev_mail, clock):
    """An operator signed in on their own browser: (user, browser, clock)."""
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind")
        s.add(tenant)
        s.commit()
        tid = tenant.id
    user = make_user(tid, "operator")
    browser = TestClient(app)
    sign_in(browser, user["email"], user["password"])
    return user, browser, clock


def _csrf(browser):
    return {"X-CSRF-Token": browser.cookies["pa_csrf"]}


def _post(browser, url, code):
    return browser.post(url, json={"code": code}, headers=_csrf(browser))


def _next_code(secret, clock):
    clock[0] += timedelta(seconds=30)
    return totp.code_at(secret, totp.step_at())


def _wrong(secret):
    near = {totp.code_at(secret, totp.step_at() + n) for n in range(-1, 14)}
    return next(c for c in ("000000", "111111", "222222", "333333") if c not in near)


def _begin(user, browser, clock):
    """The owner passes the first step: (the new app's key, the answer)."""
    r = _post(browser, START, _next_code(user["totp_secret"], clock))
    assert r.status_code == 200, r.text
    return r.json()["secret"].replace(" ", ""), r.json()


def _wait(browser, clock, minutes):
    """Time goes by - with the session kept alive (it ends IDLE after its last request)."""
    for _ in range(minutes):
        clock[0] += timedelta(minutes=1)
        if clock[0].minute % 10 == 0:
            assert browser.post(KEEPALIVE, headers=_csrf(browser)).status_code == 200


def _row(user):
    with base.SessionLocal() as s:
        return s.query(m.UserTotp).filter_by(user_id=user["id"]).one()


def _audit(action):
    with base.SessionLocal() as s:
        return [(a.actor, a.detail) for a in s.query(m.AuditLog).filter_by(action=action)]


# --- wrong codes ----------------------------------------------------------------------------
def test_wrong_codes_for_the_new_app_are_counted_and_the_last_try_drops_its_key(me):
    user, browser, clock = me
    new, _ = _begin(user, browser, clock)
    for left in range(mfa.TRIES_PER_SIGN_IN - 1, -1, -1):
        r = _post(browser, CONFIRM, _wrong(new))
        assert (r.status_code, r.json()["code"], r.json()["tries_left"]) == (403, "wrong_code", left)
    assert "last try" in r.json()["detail"]
    row = _row(user)
    assert (row.pending_secret, row.pending_session_id, row.secret) == (None, None, user["totp_secret"])
    # the right code comes too late: nothing waits any more
    late = _post(browser, CONFIRM, _next_code(new, clock))
    assert (late.status_code, late.json()["code"]) == (409, "no_secret")
    assert _row(user).secret == user["totp_secret"]
    # a guess at the key is no guess at the account's own code - but a key
    # given up for wrong codes is on the record (review S1), once
    assert (_row(user).failed_count, _row(user).failed_day_count) == (0, 0)
    assert _audit("new_app_tries_used_up") == [(user["email"], {})]


def test_after_the_last_try_the_old_app_starts_a_new_key_with_all_its_tries(me):
    user, browser, clock = me
    first, _ = _begin(user, browser, clock)
    for _ in range(mfa.TRIES_PER_SIGN_IN):
        _post(browser, CONFIRM, _wrong(first))
    second, _ = _begin(user, browser, clock)
    assert second != first
    r = _post(browser, CONFIRM, _wrong(second))
    assert r.json()["tries_left"] == mfa.TRIES_PER_SIGN_IN - 1
    assert _post(browser, CONFIRM, _next_code(second, clock)).status_code == 200
    assert (_row(user).secret, _row(user).pending_misses) == (second, 0)


def test_asking_again_keeps_the_count_of_the_same_key(me):
    user, browser, clock = me
    new, _ = _begin(user, browser, clock)
    _post(browser, CONFIRM, _wrong(new))
    again, _ = _begin(user, browser, clock)            # a reload of the first step: the same key ...
    assert again == new
    r = _post(browser, CONFIRM, _wrong(new))           # ... and the same count
    assert r.json()["tries_left"] == mfa.TRIES_PER_SIGN_IN - 2


# --- time -----------------------------------------------------------------------------------
def test_the_answer_says_until_when_the_key_waits(me):
    user, browser, clock = me
    _, shown = _begin(user, browser, clock)
    assert datetime.fromisoformat(shown["until"]) == clock[0] + mfa.WAITS_FOR
    _wait(browser, clock, 5)
    _, again = _begin(user, browser, clock)            # the same key: the same end
    assert again["until"] == shown["until"]


def test_the_key_works_until_its_time_is_up(me):
    user, browser, clock = me
    new, _ = _begin(user, browser, clock)
    _wait(browser, clock, 29)
    assert _post(browser, CONFIRM, _next_code(new, clock)).status_code == 200      # 29:30 after


def test_once_its_time_is_up_the_key_is_gone(me):
    user, browser, clock = me
    new, _ = _begin(user, browser, clock)
    _wait(browser, clock, 29)
    clock[0] += timedelta(seconds=30)
    r = _post(browser, CONFIRM, _next_code(new, clock))                               # 30:00 after
    assert (r.status_code, r.json()["code"]) == (409, "no_secret")
    assert (_row(user).pending_secret, _row(user).secret) == (None, user["totp_secret"])
    second, shown = _begin(user, browser, clock)       # starting again: a new key, half an hour again
    assert second != new
    assert datetime.fromisoformat(shown["until"]) == clock[0] + mfa.WAITS_FOR


def test_asking_again_once_its_time_is_up_shows_a_new_key_with_all_its_tries(me):
    user, browser, clock = me
    new, _ = _begin(user, browser, clock)
    _post(browser, CONFIRM, _wrong(new))
    _wait(browser, clock, 30)
    again, shown = _begin(user, browser, clock)
    assert again != new
    assert datetime.fromisoformat(shown["until"]) == clock[0] + mfa.WAITS_FOR
    assert _post(browser, CONFIRM, _wrong(again)).json()["tries_left"] == mfa.TRIES_PER_SIGN_IN - 1


def test_nothing_waits_for_an_account_that_never_began(fresh_db, clock):
    user = make_user(None, "super_admin", two_step=False)
    with base.SessionLocal() as s:
        assert mfa.waits_until(s, user["id"]) is None


def test_a_key_that_waited_before_the_upgrade_waits_no_longer(me):
    """A key shown before pending_since existed has no start: it is not
    waiting (it could have waited for hours)."""
    user, browser, clock = me
    new, _ = _begin(user, browser, clock)
    with base.SessionLocal() as s:
        s.query(m.UserTotp).filter_by(user_id=user["id"]).update({"pending_since": None})
        s.commit()
    r = _post(browser, CONFIRM, _next_code(new, clock))
    assert (r.status_code, r.json()["code"]) == (409, "no_secret")
    assert _begin(user, browser, clock)[0] != new


def test_the_key_of_an_unfinished_set_up_waits_no_longer_either(fresh_db, clock):
    """The same limit for the key a sign-in sets up (that sign-in ends at
    the same time - sessions.ENROL_FOR)."""
    user = make_user(None, "super_admin", two_step=False)
    with base.SessionLocal() as s:
        secret = mfa.begin(s, user["id"], "the-sign-in")
        s.commit()
    up = clock[0] + mfa.WAITS_FOR
    with base.SessionLocal() as s:
        with pytest.raises(mfa.NotSetUp):
            mfa.confirm(s, user["id"], "the-sign-in", totp.code_at(secret, totp.step_at(up.timestamp())),
                        now=up)
    before = up - timedelta(seconds=1)
    with base.SessionLocal() as s:                     # a second earlier it was still waiting
        assert mfa.confirm(s, user["id"], "the-sign-in",
                           totp.code_at(secret, totp.step_at(before.timestamp())), now=before)
    assert mfa.WAITS_FOR == sessions.ENROL_FOR


# --- cancel ---------------------------------------------------------------------------------
def test_cancel_drops_the_key_at_once(me):
    user, browser, clock = me
    new, _ = _begin(user, browser, clock)
    r = browser.post(CANCEL, headers=_csrf(browser))
    assert (r.status_code, r.json()) == (200, {"status": "cancelled"})
    row = _row(user)
    assert (row.pending_secret, row.pending_session_id, row.pending_since, row.pending_misses) == (
        None, None, None, 0)
    with base.SessionLocal() as s:
        assert mfa.waits_until(s, user["id"]) is None
    late = _post(browser, CONFIRM, _next_code(new, clock))
    assert (late.status_code, late.json()["code"]) == (409, "no_secret")
    again = browser.post(CANCEL, headers=_csrf(browser))          # nothing waits: the same answer
    assert (again.status_code, again.json()) == (200, {"status": "cancelled"})
    assert _row(user).secret == user["totp_secret"]               # the old app: untouched


def test_cancel_leaves_a_key_shown_to_another_session_alone(me):
    user, browser, clock = me
    with base.SessionLocal() as s:
        theirs = mfa.begin(s, user["id"], "another-session", replace=True)
        s.commit()
    assert browser.post(CANCEL, headers=_csrf(browser)).status_code == 200
    assert (_row(user).pending_secret, _row(user).pending_session_id) == (theirs, "another-session")


def test_cancel_needs_the_session_and_its_csrf_value(me):
    user, browser, clock = me
    new, _ = _begin(user, browser, clock)
    assert browser.post(CANCEL).status_code == 403
    assert TestClient(app).post(CANCEL).status_code == 401
    assert _row(user).pending_secret == new


def test_the_api_description_says_until_when_and_how_to_give_up():
    spec = app.openapi()

    def answer(path):
        ref = spec["paths"][path]["post"]["responses"]["200"]["content"]["application/json"]["schema"]
        return spec["components"]["schemas"][ref["$ref"].rsplit("/", 1)[1]]
    assert "until" in answer(START)["required"]
    assert answer(CANCEL)["required"] == ["status"]
    assert {"401", "403", "503"} <= set(spec["paths"][CANCEL]["post"]["responses"])
