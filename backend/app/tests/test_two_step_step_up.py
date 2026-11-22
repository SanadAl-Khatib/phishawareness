"""A recovery code spent on a step-up is on the record (Phase 6b review FX17:
S5 + C9). "Change authenticator app" takes a recovery code when the old
phone is gone - and using one there was neither audited nor told to the
account, unlike a sign-in with one: an abandoned change left a spent code
nobody could explain. two_step.step_up now says HOW the check passed.
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.accounts import mfa, sessions, totp
from app.api import two_step
from app.db import models as m
from app.mail import mailer
from app.main import app
from app.tests.accounts import make_user, recovery_codes_for, sent_mail, sign_in

A = "/api/v1/auth"
RENEW, START = f"{A}/two-step/recovery-codes", f"{A}/two-step/replace/start"
FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0"
SUBJECT = "PhishAwareness security notice: A recovery code was used to begin changing your authenticator app"


@pytest.fixture
def me(fresh_db, dev_mail, monkeypatch):
    """An operator signed in on their own browser: (user, browser, clock, session id)."""
    now = [datetime(2026, 10, 10, 9, 0, 15, tzinfo=timezone.utc)]
    monkeypatch.setattr(sessions, "_now", lambda: now[0])
    monkeypatch.setattr(mfa, "_now", lambda: now[0])
    monkeypatch.setattr(totp, "_time", lambda: now[0].timestamp())
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind")
        s.add(tenant)
        s.commit()
        tid = tenant.id
    user = make_user(tid, "operator")
    browser = TestClient(app, client=("203.0.113.9", 4567), headers={"User-Agent": FIREFOX})
    sign_in(browser, user["email"], user["password"])
    with base.SessionLocal() as s:
        session_id = s.query(m.AuthSession).filter_by(user_id=user["id"],
                                                      stage=m.SessionStage.active).one().id
    return user, browser, now, session_id


def _post(browser, url, code):
    return browser.post(url, json={"code": code}, headers={"X-CSRF-Token": browser.cookies["pa_csrf"]})


def _app_code(user, clock):
    clock[0] += timedelta(seconds=30)
    return totp.code_at(user["totp_secret"], totp.step_at())


def _used():
    with base.SessionLocal() as s:
        return [(a.tenant_id is not None, a.actor, a.detail, a.session_id)
                for a in s.query(m.AuditLog).filter_by(action="recovery_code_used")]


def test_a_recovery_code_spent_on_changing_the_app_is_on_the_record_and_the_account_is_told(me):
    user, browser, _, session_id = me
    codes = recovery_codes_for(user)
    r = _post(browser, START, codes[0])
    assert r.status_code == 200
    assert _used() == [(True, user["email"], {"at": "replace", "left": 9}, session_id)]
    assert mailer.wait_until_sent()
    [notice] = sent_mail(user["email"])
    assert notice["subject"] == SUBJECT
    for line in ("Browser: Firefox on Windows", "Network: 203[.]0[.]113[.]0/24", "Recovery codes left: 9",
                 "What happens now: the new app takes over once you confirm it with a code - until then "
                 "the old one keeps working"):
        assert line in notice["body"]
    assert "http" not in notice["body"] and codes[0] not in notice["body"]


def test_the_authenticators_own_code_is_not_told_as_a_recovery_code(me):
    user, browser, clock, _ = me
    recovery_codes_for(user)
    assert _post(browser, START, _app_code(user, clock)).status_code == 200
    assert _post(browser, RENEW, _app_code(user, clock)).status_code == 200
    assert _used() == []
    assert mailer.wait_until_sent()
    assert [mail["subject"] for mail in sent_mail(user["email"])] == [
        "PhishAwareness security notice: New recovery codes were made for your account"]


def test_a_recovery_code_that_was_refused_is_not_told_as_used(me):
    user, browser, _, _ = me
    codes = recovery_codes_for(user)
    assert _post(browser, RENEW, codes[0]).status_code == 403          # no step-up for new codes: not used up
    assert _post(browser, START, "ABCD-EFGH-JKLM-NPQR").status_code == 403
    assert _used() == [] and mailer.wait_until_sent() and sent_mail(user["email"]) == []
    with base.SessionLocal() as s:
        assert mfa.recovery_codes_left(s, user["id"]) == 10


def test_a_step_up_says_how_it_passed(me):
    user, _, clock, _ = me
    codes = recovery_codes_for(user)
    with base.SessionLocal() as s:
        who = s.get(m.User, user["id"])
        assert two_step.step_up(s, who, _app_code(user, clock), "replace") == (None, mfa.BY_APP)
        assert two_step.step_up(s, who, codes[1], "replace", recovery=True) == (None, mfa.BY_RECOVERY_CODE)
        refusal, how = two_step.step_up(s, who, codes[2], "recovery_codes")       # no recovery code here
        assert (refusal.status_code, refusal.code, how) == (403, "wrong_code", None)
