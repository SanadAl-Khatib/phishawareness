"""A signed-in person looks after their own two-step sign-in (Phase 6b step
8; Gate 1 Q3): a new phone - or a lost one, after getting in with a recovery
code - means a new authenticator; recovery codes run out or get lost. Both are
done by the person themselves, behind a code (a step-up): GET /auth/two-step,
POST /auth/two-step/recovery-codes, POST /auth/two-step/replace/start and
/replace/confirm. Each change is on the record and the account is told.
"""
import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.accounts import mfa, sessions, setup, totp
from app.api import ratelimit
from app.config import settings
from app.db import models as m
from app.mail import mailer
from app.main import app
from app.tests.accounts import make_user, recovery_codes_for, sent_mail, sign_in

STATE = "/api/v1/auth/two-step"
CODES = "/api/v1/auth/two-step/recovery-codes"
START, CONFIRM = "/api/v1/auth/two-step/replace/start", "/api/v1/auth/two-step/replace/confirm"
SESSION, VERIFY = "/api/v1/auth/session", "/api/v1/auth/verify"
FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0"
WRONG = {"detail": "That code is not right. Type the code your authenticator app shows now.",
         "code": "wrong_code"}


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
    browser = TestClient(app, client=("203.0.113.9", 4567), headers={"User-Agent": FIREFOX})
    sign_in(browser, user["email"], user["password"])
    return user, browser, clock


def _post(browser, url, code):
    return browser.post(url, json={"code": code}, headers={"X-CSRF-Token": browser.cookies["pa_csrf"]})


def _next_code(secret, clock):
    clock[0] += timedelta(seconds=30)
    return totp.code_at(secret, totp.step_at())


def _wrong(secret):
    near = {totp.code_at(secret, totp.step_at() + n) for n in range(-1, 14)}
    return next(c for c in ("000000", "111111", "222222", "333333") if c not in near)


def _row(user):
    with base.SessionLocal() as s:
        return s.query(m.UserTotp).filter_by(user_id=user["id"]).one()


def _left(user):
    with base.SessionLocal() as s:
        return mfa.recovery_codes_left(s, user["id"])


def _audit(action):
    with base.SessionLocal() as s:
        return [(a.actor, a.detail, a.session_id) for a in s.query(m.AuditLog).filter_by(action=action)]


def _session_id(user):
    with base.SessionLocal() as s:
        return s.query(m.AuthSession).filter_by(user_id=user["id"], stage=m.SessionStage.active,
                                                app=m.SessionApp.console, revoked_at=None).one().id


# --- what is set up -------------------------------------------------------------------
def test_the_state_says_how_many_recovery_codes_are_left(me):
    user, browser, _ = me
    other = make_user(None, "super_admin")
    recovery_codes_for(other, 7)                          # somebody else's do not count
    assert browser.get(STATE).json() == {"recovery_codes_left": 0}
    recovery_codes_for(user, 3)
    assert browser.get(STATE).json() == {"recovery_codes_left": 3}
    assert (TestClient(app).get(STATE).status_code, TestClient(app).get(STATE).json()["code"]) == (
        401, "signed_out")


# --- new recovery codes -----------------------------------------------------------------
def test_new_recovery_codes_behind_the_authenticators_code(me):
    user, browser, clock = me
    old = recovery_codes_for(user)
    r = _post(browser, CODES, _next_code(user["totp_secret"], clock))
    assert r.status_code == 200, r.text
    codes = r.json()["recovery_codes"]
    assert len(set(codes)) == 10 and not set(codes) & set(old)
    assert all(re.fullmatch(rf"[{setup.ALPHABET}]{{4}}(-[{setup.ALPHABET}]{{4}}){{3}}", c)
               for c in codes)
    assert _left(user) == 10
    with base.SessionLocal() as s:                        # the old ones are gone, the new ones work
        with pytest.raises(mfa.WrongCode):
            mfa.check(s, user["id"], old[0], now=clock[0])
        s.rollback()
        assert mfa.check(s, user["id"], codes[0], now=clock[0]) == mfa.BY_RECOVERY_CODE
    assert _audit("recovery_codes_renewed") == [(user["email"], None, _session_id(user))]
    assert mailer.wait_until_sent()
    [notice] = sent_mail(user["email"])
    assert notice["subject"] == ("PhishAwareness security notice: New recovery codes were made "
                                 "for your account")
    assert "Browser: Firefox on Windows" in notice["body"] and "http" not in notice["body"]
    assert not [c for c in codes if c in notice["body"]]


@pytest.mark.parametrize("what", ["wrong", "a recovery code", "the sign-in's own code"])
def test_without_the_authenticators_next_code_the_codes_stay(me, what):
    user, browser, clock = me
    old = recovery_codes_for(user)
    code = {"wrong": _wrong(user["totp_secret"]), "a recovery code": old[0],
            "the sign-in's own code": totp.code_at(user["totp_secret"], totp.step_at())}[what]
    r = _post(browser, CODES, code)
    assert (r.status_code, r.json()) == (403, WRONG)
    assert _left(user) == 10 and _row(user).failed_count == 1
    assert _audit("recovery_codes_renewed") == [] and sent_mail(user["email"]) == []
    assert browser.get(SESSION).status_code == 200        # never a 401: still signed in


def test_the_changes_need_the_sessions_csrf_value_and_a_code(me):
    user, browser, clock = me
    for url in (CODES, START, CONFIRM):
        assert browser.post(url, json={"code": "123456"}).status_code == 403
        assert browser.post(url, headers={"X-CSRF-Token": browser.cookies["pa_csrf"]}).status_code == 422
        assert TestClient(app).post(url, json={"code": "123456"}).status_code == 401
    assert _row(user).failed_count == 0 and _row(user).pending_secret is None


def test_a_locked_account_changes_nothing(me):
    user, browser, clock = me
    for _ in range(9):
        assert _post(browser, CODES, _wrong(user["totp_secret"])).status_code == 403
    tenth = _post(browser, START, _wrong(user["totp_secret"]))
    assert (tenth.status_code, tenth.json()["code"], tenth.headers["Retry-After"]) == (
        429, "locked", "900")
    for url in (CODES, START):
        r = _post(browser, url, _next_code(user["totp_secret"], clock))
        assert (r.status_code, r.json()["code"]) == (429, "locked")
    assert _row(user).pending_secret is None and browser.get(SESSION).status_code == 200


# --- a new authenticator ------------------------------------------------------------------
def test_replacing_the_authenticator(me):
    user, browser, clock = me
    old_secret = user["totp_secret"]
    colleague = make_user(None, "super_admin")
    their_browser = TestClient(app)
    sign_in(their_browser, colleague["email"], colleague["password"])
    portal = TestClient(app).post(VERIFY, data={
        "username": user["email"], "password": user["password"],
        "code": _next_code(old_secret, clock)}).json()["session_token"]
    begun = _post(browser, START, _next_code(old_secret, clock))
    assert begun.status_code == 200, begun.text
    shown = begun.json()
    new_secret = shown["secret"].replace(" ", "")
    assert new_secret != old_secret and shown["uri"] == totp.uri(new_secret, user["email"])
    assert shown["qr"] and len(shown["qr"]) == len(shown["qr"][0])
    # until the new one has proved itself the old one is the account's authenticator
    assert (_row(user).secret, _row(user).pending_secret) == (old_secret, new_secret)
    assert _audit("two_step_replaced") == []

    r = _post(browser, CONFIRM, _next_code(new_secret, clock))
    assert r.status_code == 200, r.text
    codes = r.json()["recovery_codes"]
    assert len(set(codes)) == 10 and _left(user) == 10
    assert (_row(user).secret, _row(user).pending_secret) == (new_secret, None)
    # this browser stays signed in; the account's other sign-ins end
    assert browser.get(SESSION).status_code == 200
    ended = TestClient(app).get("/api/v1/auth/portal-session",
                                headers={"Authorization": f"Bearer {portal}"})
    assert (ended.status_code, ended.json()["code"]) == (401, "access_changed")
    assert their_browser.get(SESSION).status_code == 200  # other people: untouched
    with base.SessionLocal() as s:                        # and what had ended keeps its reason
        mine = s.query(m.AuthSession).filter_by(user_id=user["id"])
        assert sorted(row.revoked_reason or "live" for row in mine) == [
            "access_changed", "completed", "live"]
    assert _audit("two_step_replaced") == [(user["email"], None, _session_id(user))]
    assert mailer.wait_until_sent()
    subjects = [mail["subject"] for mail in sent_mail(user["email"])]
    assert subjects == ["PhishAwareness security notice: The authenticator app of your account "
                        "was replaced"]
    # the next sign-in takes the NEW app's code (the helper reads the stored secret)
    clock[0] += timedelta(seconds=30)
    again = TestClient(app)
    assert sign_in(again, user["email"], user["password"]).status_code == 200
    with base.SessionLocal() as s:
        with pytest.raises(mfa.WrongCode):
            mfa.check(s, user["id"], totp.code_at(old_secret, totp.step_at() + 1), now=clock[0])


def test_a_lost_phone_a_recovery_code_starts_the_replacement_and_is_used_up(me):
    user, browser, clock = me
    codes = recovery_codes_for(user)
    begun = _post(browser, START, codes[0])
    assert begun.status_code == 200 and _left(user) == 9
    assert _post(browser, START, codes[0]).status_code == 403            # once
    new_secret = begun.json()["secret"].replace(" ", "")
    assert _post(browser, CONFIRM, _next_code(new_secret, clock)).status_code == 200


def test_asking_again_shows_the_same_waiting_secret(me):
    user, browser, clock = me
    first = _post(browser, START, _next_code(user["totp_secret"], clock)).json()
    again = _post(browser, START, _next_code(user["totp_secret"], clock)).json()
    assert again == first


def test_a_wrong_code_starts_no_replacement(me):
    user, browser, clock = me
    r = _post(browser, START, _wrong(user["totp_secret"]))
    assert (r.status_code, r.json()) == (403, WRONG)
    assert _row(user).pending_secret is None and _row(user).failed_count == 1


def test_confirming_needs_the_new_apps_code_and_something_to_confirm(me):
    user, browser, clock = me
    nothing = _post(browser, CONFIRM, _next_code(user["totp_secret"], clock))
    assert (nothing.status_code, nothing.json()["code"]) == (409, "no_secret")
    new_secret = _post(browser, START, _next_code(user["totp_secret"], clock)).json()[
        "secret"].replace(" ", "")
    old_code = _post(browser, CONFIRM, _next_code(user["totp_secret"], clock))   # the OLD app's
    assert (old_code.status_code, old_code.json()) == (403, {**WRONG, "tries_left": 4})   # FX15
    assert (_row(user).secret, _row(user).pending_secret) == (user["totp_secret"], new_secret)
    assert _row(user).failed_count == 0                   # not a guess at the account's code
    assert _audit("two_step_replaced") == []
    assert _post(browser, CONFIRM, _next_code(new_secret, clock)).status_code == 200


def test_the_account_routes_spend_the_sign_in_budget_of_their_address(me, monkeypatch):
    """Codes typed at the account routes are counted per address with
    signing in - shown, not read off ratelimit.GROUPS (review FX27)."""
    user, browser, clock = me
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 3)
    ratelimit._reset()
    try:
        wrong = _wrong(user["totp_secret"])
        answers = [_post(browser, url, wrong) for url in (CODES, START, CONFIRM, CODES)]
        assert [r.status_code for r in answers] == [403, 403, 409, 429]
        assert "code" not in answers[-1].json()                  # the address's budget, not a lock
        here = TestClient(app, client=("203.0.113.9", 4567))
        assert here.post("/api/v1/auth/login",
                         data={"username": "x@y.test", "password": "n"}).status_code == 429
        elsewhere = TestClient(app, client=("198.51.100.7", 4567))
        assert elsewhere.post("/api/v1/auth/login",
                              data={"username": "x@y.test", "password": "n"}).status_code == 401
    finally:
        ratelimit._reset()
