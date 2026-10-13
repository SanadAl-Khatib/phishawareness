"""The console's sign-in in two steps (Phase 6b step 5; decision "2FA": an
authenticator app is required for every account). POST /auth/login - the
password - signs nobody in: it starts an unfinished sign-in in two cookies of
its own. /auth/login/code completes it with the authenticator's code (each
code once) or a recovery code; an account without an authenticator sets one
up first (/auth/totp/start, /auth/totp/confirm). Wrong codes are counted: a
sign-in gets five tries, the account's code checks lock after ten.

Through the real routes on a migrated SQLite file; `clock` is the one clock
of the sessions, the wrong-code lock and the authenticator.
"""
import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.db.base as base
from app.accounts import mfa, qr, sessions, setup, totp
from app.api import ratelimit, routes_auth
from app.config import settings
from app.db import models as m
from app.mail import mailer
from app.main import app
from app.tests.accounts import (
    make_user,
    password_step,
    recovery_codes_for,
    sent_mail,
    sign_in,
    step_headers,
)

LOGIN, STATE = "/api/v1/auth/login", "/api/v1/auth/login/state"
CODE, CANCEL = "/api/v1/auth/login/code", "/api/v1/auth/login/cancel"
START, CONFIRM = "/api/v1/auth/totp/start", "/api/v1/auth/totp/confirm"
SESSION = "/api/v1/auth/session"
MIN = timedelta(minutes=1)
FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0"
OVER = {"detail": "This sign-in has ended - sign in again with your password.",
        "code": "start_again"}
# live, but at the other step: refused - not ended, and its cookies stay (review FX14)
OTHER_STEP = {"detail": "This sign-in is at another step - it goes on there.", "code": "wrong_step"}


@pytest.fixture
def client(fresh_db, dev_mail):
    return TestClient(app)


@pytest.fixture
def tid(fresh_db):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Acme")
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


def _password(client, user):
    r = password_step(client, user["email"], user["password"])
    assert r.status_code == 200, r.text
    return r


def _now_code(secret):
    """What the authenticator app shows right now (by the test's clock)."""
    return totp.code_at(secret, totp.step_at())


def _wrong(secret):
    near = {totp.code_at(secret, totp.step_at() + n) for n in (-1, 0, 1)}
    return next(c for c in ("000000", "111111", "222222", "333333") if c not in near)


def _type(client, step, code, url=CODE):
    return client.post(url, json={"code": code}, headers=step_headers(step))


def _set_cookies(r) -> dict[str, str]:
    """name -> the whole Set-Cookie line, lower-cased."""
    return {line.split("=", 1)[0]: line.lower() for line in r.headers.get_list("set-cookie")}


def _z(at):
    return at.isoformat().replace("+00:00", "Z")


def _sessions(user):
    with base.engine.connect() as c:
        return [tuple(r) for r in c.execute(text(
            "SELECT stage, revoked_reason, mfa_failures FROM auth_sessions WHERE user_id = :u "
            "ORDER BY created_at, stage DESC"), {"u": user["id"]})]


def _totp(user):
    with base.SessionLocal() as s:
        return s.query(m.UserTotp).filter_by(user_id=user["id"]).one_or_none()


def _audit(action):
    with base.SessionLocal() as s:
        return [(a.actor, a.detail, a.session_id)
                for a in s.query(m.AuditLog).filter_by(action=action).all()]


# --- the password step ------------------------------------------------------------
def test_the_password_alone_signs_nobody_in(client, clock):
    user = make_user(None, "super_admin")
    r = _password(client, user)
    assert r.json() == {"next": "code", "expires_at": _z(clock[0] + 5 * MIN),
                        "email": user["email"]}
    cookies = _set_cookies(r)
    assert set(cookies) == {"pa_pending", "pa_pending_csrf"}       # no session cookie yet
    for name in cookies:
        assert "max-age=300" in cookies[name] and "samesite=strict" in cookies[name]
        assert "path=/" in cookies[name] and "secure" not in cookies[name]     # development
    assert "httponly" in cookies["pa_pending"] and "httponly" not in cookies["pa_pending_csrf"]
    token = r.cookies["pa_pending"]
    assert token not in r.text
    # the unfinished sign-in opens nothing - by cookie or as a Bearer token
    assert client.get(SESSION).json()["code"] == "signed_out"
    as_bearer = TestClient(app).get(SESSION, headers={"Authorization": f"Bearer {token}"})
    assert (as_bearer.status_code, as_bearer.json()["code"]) == (401, "signed_out")
    as_session = TestClient(app).get(SESSION, headers={"Cookie": f"pa_session={token}"})
    assert as_session.status_code == 401
    assert _sessions(user) == [("pending", None, 0)]


def test_an_account_without_an_authenticator_is_sent_to_set_it_up(client, clock):
    user = make_user(None, "super_admin", two_step=False)
    r = _password(client, user)
    assert r.json() == {"next": "set_up", "expires_at": _z(clock[0] + 30 * MIN),
                        "email": user["email"]}
    assert all("max-age=1800" in line for line in _set_cookies(r).values())
    assert _sessions(user) == [("enrol", None, 0)]


def test_in_production_the_unfinished_sign_ins_cookies_are_host_bound_and_secure(
        client, monkeypatch):
    monkeypatch.setattr(settings, "ENV", "production")
    cookies = _set_cookies(_password(client, make_user(None, "super_admin")))
    assert set(cookies) == {"__Host-pa_pending", "__Host-pa_pending_csrf"}
    assert all("secure" in line and "samesite=strict" in line for line in cookies.values())


def test_a_wrong_password_starts_nothing(client):
    user = make_user(None, "super_admin")
    r = password_step(client, user["email"], "not-" + user["password"])
    assert (r.status_code, r.json()) == (401, {"detail": "incorrect email or password"})
    assert "set-cookie" not in r.headers and _sessions(user) == []


def test_the_password_step_leaves_a_running_session_alone(client, tid):
    """A sign-in begun in one tab must not disturb the session another tab is
    using: its cookies are its own, and nothing ends before it is finished."""
    user = make_user(tid, "org_admin")
    sign_in(client, user["email"], user["password"])
    csrf = client.cookies["pa_csrf"]
    _password(client, user)                               # the same browser, not finished
    assert client.cookies["pa_csrf"] == csrf
    assert client.get(SESSION).status_code == 200
    changed = client.post(f"/api/v1/tenants/{tid}/recompute", headers={"X-CSRF-Token": csrf})
    assert changed.status_code == 200


# --- the code step ----------------------------------------------------------------
def test_the_code_completes_the_sign_in(client, tid, clock):
    user = make_user(tid, "org_admin")
    step = _password(client, user)
    r = _type(client, step, _now_code(user["totp_secret"]))
    assert r.status_code == 200, r.text
    assert r.json() == {"role": "org_admin", "tenant_id": tid, "email": user["email"],
                        "department_scope": None, "recovery_codes_left": None,
                        "signed_in_until": _z(clock[0] + timedelta(hours=8))}
    cookies = _set_cookies(r)
    assert "httponly" in cookies["pa_session"] and "httponly" not in cookies["pa_csrf"]
    assert "max-age=0" in cookies["pa_pending"] and "max-age=0" in cookies["pa_pending_csrf"]
    # a new token: the one from before the code never reaches a session
    assert r.cookies["pa_session"] != step.cookies["pa_pending"]
    assert r.cookies["pa_session"] not in r.text
    assert client.get(SESSION).json()["email"] == user["email"]
    assert _sessions(user) == [("pending", "completed", 0), ("active", None, 0)]
    with base.SessionLocal() as s:
        done = s.query(m.AuthSession).filter_by(revoked_reason="completed").one()
        assert s.get(m.AuthSession, done.replaced_by).stage == m.SessionStage.active
    again = _type(client, step, _now_code(user["totp_secret"]))
    assert (again.status_code, again.json()) == (401, OVER)


def test_a_wrong_code_is_counted_and_the_fifth_ends_the_sign_in(client, clock):
    user = make_user(None, "super_admin")
    step = _password(client, user)
    for left in (4, 3, 2, 1):
        r = _type(client, step, _wrong(user["totp_secret"]))
        assert (r.status_code, r.json()) == (401, {
            "detail": "That code is not right. Type the code your authenticator app shows now.",
            "code": "wrong_code", "tries_left": left})
        assert "set-cookie" not in r.headers
    last = _type(client, step, _wrong(user["totp_secret"]))
    assert (last.status_code, last.json()) == (401, {
        "detail": "Too many wrong codes - sign in again with your password.",
        "code": "start_again"})
    assert "max-age=0" in _set_cookies(last)["pa_pending"]
    # over is over - the right code comes too late
    late = _type(client, step, _now_code(user["totp_secret"]))
    assert (late.status_code, late.json()) == (401, OVER)
    assert _sessions(user) == [("pending", "too_many_codes", 5)]
    assert _totp(user).failed_count == 5 and _totp(user).last_used_step is None


def test_the_code_step_needs_this_sign_ins_own_csrf_value(client, clock):
    user = make_user(None, "super_admin")
    step = _password(client, user)
    cookie = {"Cookie": step_headers(step)["Cookie"]}
    other = step_headers(_password(TestClient(app), user))["X-CSRF-Token"]
    code = {"code": _wrong(user["totp_secret"])}
    for headers in (cookie, {**cookie, "X-CSRF-Token": other}, {**cookie, "X-CSRF-Token": "0" * 64}):
        r = client.post(CODE, json=code, headers=headers)
        assert r.status_code == 403 and "csrf" in r.json()["detail"].lower()
    assert _sessions(user)[0] == ("pending", None, 0) and _totp(user).failed_count == 0
    assert _type(client, step, _now_code(user["totp_secret"])).status_code == 200


@pytest.mark.parametrize("call", [
    lambda c: c.get(STATE), lambda c: c.post(CODE, json={"code": "123456"}),
    lambda c: c.post(START), lambda c: c.post(CONFIRM, json={"code": "123456"})])
def test_without_an_unfinished_sign_in_there_is_no_second_step(client, call):
    r = call(client)
    assert (r.status_code, r.json()) == (401, OVER)


def test_an_unfinished_sign_in_runs_out(client, clock):
    user = make_user(None, "super_admin")
    step = _password(client, user)
    clock[0] += 5 * MIN - timedelta(seconds=1)
    assert client.get(STATE, headers=step_headers(step)).status_code == 200
    clock[0] += timedelta(seconds=1)
    r = _type(client, step, _now_code(user["totp_secret"]))
    assert (r.status_code, r.json()) == (401, OVER)
    assert _totp(user).last_used_step is None             # the code was not even looked at


def test_a_code_works_for_one_sign_in_only(client, clock):
    user = make_user(None, "super_admin")
    code = _now_code(user["totp_secret"])
    assert _type(client, _password(client, user), code).status_code == 200
    second = _password(TestClient(app), user)
    r = _type(client, second, code)
    assert (r.status_code, r.json()["code"], r.json()["tries_left"]) == (401, "wrong_code", 4)
    clock[0] += timedelta(seconds=30)
    assert _type(client, second, _now_code(user["totp_secret"])).status_code == 200


def test_a_recovery_code_signs_in_once_and_the_account_is_told(client, tid, clock):
    user = make_user(tid, "operator")
    codes = recovery_codes_for(user)
    browser = TestClient(app, client=("203.0.113.9", 4567), headers={"User-Agent": FIREFOX})
    r = _type(browser, _password(browser, user), codes[0].lower())
    assert r.status_code == 200 and r.json()["recovery_codes_left"] == 9
    assert _totp(user).last_used_step is None             # the authenticator's codes: untouched
    with base.SessionLocal() as s:
        signed_in = s.query(m.AuthSession).filter_by(stage=m.SessionStage.active).one().id
    assert _audit("recovery_code_used") == [
        (user["email"], {"app": "console", "left": 9}, signed_in)]
    assert mailer.wait_until_sent()
    [notice] = sent_mail(user["email"])
    assert notice["subject"] == ("PhishAwareness security notice: A recovery code was used to "
                                 "sign in to your account")
    for line in ("Signed in to: the console", "Browser: Firefox on Windows",
                 "Network: 203[.]0[.]113[.]0/24", "Recovery codes left: 9"):
        assert line in notice["body"]
    assert "http" not in notice["body"] and codes[0] not in notice["body"]
    again = _type(browser, _password(browser, user), codes[0])
    assert (again.status_code, again.json()["code"]) == (401, "wrong_code")
    assert len(sent_mail(user["email"])) == 1


def test_ten_wrong_codes_lock_the_accounts_code_checks_for_fifteen_minutes(client, clock):
    user = make_user(None, "super_admin")
    secret = user["totp_secret"]
    first = _password(client, user)
    for _ in range(5):
        _type(client, first, _wrong(secret))
    second = _password(client, user)
    for _ in range(4):
        assert _type(client, second, _wrong(secret)).json()["code"] == "wrong_code"
    tenth = _type(client, second, _wrong(secret))
    locked = {"detail": "Too many wrong codes for this account - codes are not checked again "
                        "for a while.",
              "code": "locked", "until": (clock[0] + 15 * MIN).isoformat()}
    assert (tenth.status_code, tenth.json(), tenth.headers["Retry-After"]) == (429, locked, "900")
    assert "set-cookie" not in tenth.headers              # the sign-in itself is not over
    # locked: the right code is not looked at - in this sign-in or a new one
    clock[0] += MIN
    for step in (second, _password(client, user)):
        r = _type(client, step, _now_code(secret))
        assert (r.status_code, r.json(), r.headers["Retry-After"]) == (429, locked, "840")
    assert _totp(user).last_used_step is None and _totp(user).failed_count == 10
    assert [row[2] for row in _sessions(user)] == [5, 4, 0]     # a locked answer is not a try
    clock[0] += 14 * MIN                                  # the lock ends by itself
    assert _type(client, _password(client, user), _now_code(secret)).status_code == 200


def _reset_completed(user):
    with base.SessionLocal() as s:                        # what a completed reset link does
        sessions.revoke_all(s, user["id"], sessions.PASSWORD_CHANGED)
        s.commit()


def _disabled(user):
    with base.SessionLocal() as s:
        s.get(m.User, user["id"]).status = m.UserStatus.disabled
        s.commit()


def _removed(user):
    with base.SessionLocal() as s:
        s.delete(s.get(m.User, user["id"]))
        s.commit()


def _two_step_reset(user):
    with base.SessionLocal() as s:                        # the store alone: no session ended
        mfa.reset(s, user["id"])
        s.commit()


@pytest.mark.parametrize("meanwhile", [_reset_completed, _disabled, _removed, _two_step_reset])
def test_a_change_to_the_account_between_the_steps_ends_the_sign_in(client, clock, meanwhile):
    """The password was checked BEFORE the change: a sign-in must not outlive
    a reset, a disabling or a removal by finishing afterwards (review FX1)."""
    user = make_user(None, "super_admin")
    step = _password(client, user)
    code = _now_code(user["totp_secret"])
    meanwhile(user)
    r = _type(client, step, code)
    assert (r.status_code, r.json()) == (401, OVER)
    assert "max-age=0" in _set_cookies(r)["pa_pending"]
    assert [row for row in _sessions(user) if row[0] == "active"] == []


def test_a_busy_database_is_said_so_and_costs_neither_the_code_nor_a_try(
        client, fresh_db, monkeypatch):
    user = make_user(None, "super_admin")
    step = _password(client, user)
    code = {"code": totp.code_at(user["totp_secret"], totp.step_at())}
    monkeypatch.setattr(routes_auth, "SIGN_IN_WAIT_MS", 300)
    with fresh_db.connect() as holder:
        holder.exec_driver_sql("BEGIN IMMEDIATE")         # a roster import holds the write lock
        r = client.post(CODE, json=code, headers=step_headers(step))
        holder.exec_driver_sql("ROLLBACK")
    assert (r.status_code, r.headers["Retry-After"]) == (503, "5")
    assert r.json() == {"detail": "The server is busy - try again in a moment."}
    assert _sessions(user) == [("pending", None, 0)] and _totp(user).failed_count == 0
    assert client.post(CODE, json=code, headers=step_headers(step)).status_code == 200


def test_a_double_submit_of_the_code_signs_in_once_and_counts_no_wrong_code(
        client, monkeypatch):
    """Two requests with the right code for ONE sign-in at the same moment:
    the second waits for the first, finds the sign-in completed and says so -
    it is not answered "wrong code" and counts as none."""
    import threading
    import time
    user = make_user(None, "super_admin")
    step = _password(client, user)
    code = {"code": totp.code_at(user["totp_secret"], totp.step_at())}
    real = sessions.lock_person

    def slow(db, user_id):
        time.sleep(0.2)                                   # both requests have read the sign-in
        real(db, user_id)
    monkeypatch.setattr(sessions, "lock_person", slow)
    answers = []

    def one():
        r = TestClient(app).post(CODE, json=code, headers=step_headers(step))
        answers.append((r.status_code, r.json().get("code")))
    threads = [threading.Thread(target=one) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert sorted(answers, key=str) == [(200, None), (401, "start_again")]
    assert _totp(user).failed_count == 0
    assert [row[:2] for row in _sessions(user)] == [("pending", "completed"), ("active", None)]


def test_a_sign_in_that_ends_in_its_last_instant_is_over_and_uses_nothing_up(
        client, clock, monkeypatch):
    """The sign-in runs out between the check of the code and its completion:
    the answer is "start again" - and the code was not used up."""
    user = make_user(None, "super_admin")
    step = _password(client, user)
    real = sessions.promote

    def too_late(db, session_id, **kw):
        return real(db, session_id, **{**kw, "now": clock[0] + 5 * MIN})
    monkeypatch.setattr(sessions, "promote", too_late)
    r = _type(client, step, _now_code(user["totp_secret"]))
    assert (r.status_code, r.json()) == (401, OVER)
    assert _totp(user).last_used_step is None and _sessions(user) == [("pending", None, 0)]


def test_a_notice_that_cannot_be_sent_never_fails_the_sign_in(client, clock):
    user = make_user(None, "super_admin", email="no address at all")
    codes = recovery_codes_for(user)
    r = _type(client, _password(client, user), codes[0])
    assert r.status_code == 200 and r.json()["recovery_codes_left"] == 9
    assert [row[1] for row in _audit("recovery_code_used")] == [{"app": "console", "left": 9}]
    assert client.get(SESSION).status_code == 200


def test_a_disabled_account_has_no_unfinished_sign_in_to_come_back_to(client, clock):
    user = make_user(None, "super_admin")
    step = _password(client, user)
    _disabled(user)
    r = client.get(STATE, headers=step_headers(step))
    assert (r.status_code, r.json()) == (401, OVER)


# --- giving up, and a reload ----------------------------------------------------------
def test_giving_a_sign_in_up(client, clock):
    user = make_user(None, "super_admin")
    step = _password(client, user)
    no_csrf = client.post(CANCEL, headers={"Cookie": step_headers(step)["Cookie"]})
    assert no_csrf.status_code == 403 and _sessions(user) == [("pending", None, 0)]
    r = client.post(CANCEL, headers=step_headers(step))
    assert (r.status_code, r.json()) == (200, {"status": "cancelled"})
    assert "max-age=0" in _set_cookies(r)["pa_pending"]
    assert _sessions(user) == [("pending", "signed_out", 0)]
    assert _type(client, step, _now_code(user["totp_secret"])).json() == OVER
    again = TestClient(app).post(CANCEL)                  # nothing to give up: still fine
    assert (again.status_code, again.json()) == (200, {"status": "cancelled"})


def test_a_reload_finds_the_unfinished_sign_in_and_is_not_a_try(client, clock):
    user = make_user(None, "super_admin")
    new = make_user(None, "super_admin", two_step=False)
    step = _password(client, user)
    for _ in range(7):
        r = client.get(STATE, headers={"Cookie": step_headers(step)["Cookie"]})
        assert r.json() == {"next": "code", "expires_at": _z(clock[0] + 5 * MIN),
                            "email": user["email"]}
    assert _sessions(user) == [("pending", None, 0)]
    enrol = client.get(STATE, headers=step_headers(_password(client, new)))
    assert enrol.json()["next"] == "set_up"


# --- setting two-step sign-in up ------------------------------------------------------
def test_setting_two_step_sign_in_up_signs_in_and_shows_the_recovery_codes_once(
        client, tid, clock):
    user = make_user(tid, "operator", two_step=False)
    step = _password(client, user)
    begun = client.post(START, headers=step_headers(step))
    assert begun.status_code == 200, begun.text
    shown = begun.json()
    secret = shown["secret"].replace(" ", "")
    assert re.fullmatch(r"([A-Z2-7]{4} ){7}[A-Z2-7]{4}", shown["secret"])
    assert shown["uri"] == totp.uri(secret, user["email"]) and shown["qr"] == qr.rows(shown["uri"])
    assert client.post(START, headers=step_headers(step)).json() == shown     # a reload
    waiting = _totp(user)
    assert (waiting.secret, waiting.pending_secret) == (None, secret)
    assert not _audit("two_step_set_up")

    r = _type(client, step, _now_code(secret), CONFIRM)
    assert r.status_code == 200, r.text
    body = r.json()
    codes = body.pop("recovery_codes")
    assert body == {"role": "operator", "tenant_id": tid, "email": user["email"],
                    "department_scope": None, "signed_in_until": _z(clock[0] + timedelta(hours=8))}
    assert len(set(codes)) == 10
    assert all(re.fullmatch(rf"[{setup.ALPHABET}]{{4}}(-[{setup.ALPHABET}]{{4}}){{3}}", c)
               for c in codes)
    cookies = _set_cookies(r)
    assert "httponly" in cookies["pa_session"] and "max-age=0" in cookies["pa_pending"]
    assert client.get(SESSION).json()["email"] == user["email"]
    assert _sessions(user) == [("enrol", "completed", 0), ("active", None, 0)]
    with base.SessionLocal() as s:
        signed_in = s.query(m.AuthSession).filter_by(stage=m.SessionStage.active).one().id
        assert mfa.is_set_up(s, user["id"])
    assert _audit("two_step_set_up") == [(user["email"], None, signed_in)]

    # from now on the password is followed by the code - a new one, and a recovery code works
    later = _password(TestClient(app), user)
    assert later.json()["next"] == "code"
    assert _type(client, later, _now_code(secret)).json()["code"] == "wrong_code"
    assert _type(client, later, codes[0]).json()["recovery_codes_left"] == 9


def test_a_wrong_code_sets_nothing_up_and_the_fifth_ends_the_sign_in(client, clock):
    user = make_user(None, "super_admin", two_step=False)
    step = _password(client, user)
    secret = client.post(START, headers=step_headers(step)).json()["secret"].replace(" ", "")
    for left in (4, 3, 2, 1):
        r = _type(client, step, _wrong(secret), CONFIRM)
        assert (r.status_code, r.json()["code"], r.json()["tries_left"]) == (401, "wrong_code", left)
    last = _type(client, step, _wrong(secret), CONFIRM)
    assert (last.status_code, last.json()["code"]) == (401, "start_again")
    assert _type(client, step, _now_code(secret), CONFIRM).json() == OVER
    assert _sessions(user) == [("enrol", "too_many_codes", 5)]
    assert _totp(user).secret is None


def test_there_is_nothing_to_confirm_before_the_secret_was_shown(client, clock):
    user = make_user(None, "super_admin", two_step=False)
    step = _password(client, user)
    r = _type(client, step, "123456", CONFIRM)
    assert (r.status_code, r.json()) == (409, {
        "detail": "There is nothing to confirm yet - show the QR code again and scan it first.",
        "code": "no_secret"})
    assert _sessions(user) == [("enrol", None, 0)]        # not a try, and not over


def test_the_set_up_routes_need_the_sign_ins_csrf_value(client):
    user = make_user(None, "super_admin", two_step=False)
    step = _password(client, user)
    cookie = {"Cookie": step_headers(step)["Cookie"]}
    assert client.post(START, headers=cookie).status_code == 403
    assert client.post(CONFIRM, json={"code": "123456"}, headers=cookie).status_code == 403
    assert _totp(user) is None


def test_an_account_with_an_authenticator_cannot_be_set_up_through_a_sign_in(client, clock):
    """The code step and the set-up step are different sign-ins: knowing the
    password of an account that HAS an authenticator shows no secret."""
    user = make_user(None, "super_admin")
    step = _password(client, user)
    for r in (client.post(START, headers=step_headers(step)),
              _type(client, step, _now_code(user["totp_secret"]), CONFIRM)):
        assert (r.status_code, r.json(), "set-cookie" in r.headers) == (409, OTHER_STEP, False)
    assert _totp(user).pending_secret is None and _totp(user).secret == user["totp_secret"]
    # asking at the wrong step changed nothing: the sign-in still takes its code
    assert _sessions(user) == [("pending", None, 0)]
    assert _type(client, step, _now_code(user["totp_secret"])).status_code == 200


def test_a_set_up_sign_in_has_no_code_step(client, clock):
    user = make_user(None, "super_admin", two_step=False)
    step = _password(client, user)
    r = _type(client, step, "123456")
    assert (r.status_code, r.json(), "set-cookie" in r.headers) == (409, OTHER_STEP, False)
    assert _sessions(user) == [("enrol", None, 0)]        # not a try, and not over
    assert client.post(START, headers=step_headers(step)).status_code == 200


def test_someone_elses_set_up_sign_in_never_sees_or_changes_the_owners_authenticator(
        client, clock):
    """Two unfinished sign-ins of one account at the set-up step - the owner,
    and someone else who knows the password. Each is shown a secret of its
    own; when the owner has finished, the other's sign-in is over."""
    user = make_user(None, "super_admin", two_step=False)
    owner, other = TestClient(app), TestClient(app)
    mine, theirs = _password(owner, user), _password(other, user)

    def shown(browser, step):
        return browser.post(START, headers=step_headers(step)).json()["secret"].replace(" ", "")
    their_secret = shown(other, theirs)
    my_secret = shown(owner, mine)                        # replaces the other's waiting secret
    assert my_secret != their_secret
    stale = _type(other, theirs, _now_code(their_secret), CONFIRM)
    assert (stale.status_code, stale.json()["code"]) == (409, "no_secret")
    assert _type(owner, mine, _now_code(my_secret), CONFIRM).status_code == 200
    # the owner is set up: the other sign-in can neither begin nor confirm any more
    assert other.post(START, headers=step_headers(theirs)).json() == OVER
    assert _type(other, theirs, _now_code(my_secret), CONFIRM).json() == OVER
    assert (_totp(user).secret, _totp(user).pending_secret) == (my_secret, None)
    assert sorted(row[:2] for row in _sessions(user) if row[0] == "enrol") == [
        ("enrol", "completed"), ("enrol", "signed_out")]
    assert [row[:2] for row in _sessions(user) if row[0] == "active"] == [("active", None)]


# --- the budget per address ---------------------------------------------------------
def test_the_second_step_spends_the_sign_in_budget_of_its_address(client, monkeypatch):
    """Guessing codes or confirming is counted per address with signing in."""
    assert ("/api/v1/auth/totp/", "login", 1) in ratelimit.GROUPS
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 3)
    ratelimit._reset()
    try:
        answers = [client.post(url, json={"code": "123456"}).status_code
                   for url in (CODE, CONFIRM, START, CODE, CONFIRM)]
        assert answers == [401, 401, 401, 429, 429]
        assert client.post(LOGIN, data={"username": "x@y.test", "password": "n"}).status_code == 429
    finally:
        ratelimit._reset()
