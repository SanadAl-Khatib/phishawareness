"""Phase 6c step 4: an employee's own two-step sign-in (Gate 1 Q1 of 6c: the
self-service the console got in 6b) - how many recovery codes are left, ten
new ones (with the authenticator's code), and replacing the authenticator app
(with its code - or, the phone gone, a recovery code). The new app's key
waits for this session only, 30 minutes and 5 wrong codes at most - counted
on the key, never on the account (G51); confirming it ends every other
sign-in of the account and keeps this one. Every change is on the record and
told to the employee (no link).
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.db as dbm
from app import models as m
from app.accounts import totp
from app.config import settings
from app.mail import mailer, outbox
from app.main import app
from app.tests.accounts import (
    code_for,
    make_employee,
    password_step,
    recovery_codes_for,
    secret_of,
    sign_in,
    step_headers,
)
from app.tests.conftest import auth

BASE = "/api/portal/two-step"
RENEW = BASE + "/recovery-codes"
START = BASE + "/replace/start"
CONFIRM = BASE + "/replace/confirm"
CANCEL = BASE + "/replace/cancel"
LOGIN_CODE = "/api/portal/auth/login/code"
ME = "/api/portal/me"
ANN = "ann@acme.test"


@pytest.fixture(autouse=True)
def mail_env(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "ENV", "development")
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "MAIL_OUTBOX_DIR", str(tmp_path / "outbox"))
    monkeypatch.setattr(settings, "PORTAL_URL", "https://portal.example.test")


def _mail_to(email):
    assert mailer.wait_until_sent(10)
    return [x for x in (outbox.read(y["id"]) for y in outbox.list_messages()) if x["to"] == email]


def _audit(action):
    with dbm.SessionLocal() as db:
        return db.query(m.PortalAuditLog).filter_by(action=action).all()


def _wrong(secret):
    """Six digits that are no code of `secret` around the authenticator's now."""
    now = totp.step_at()
    near = {totp.code_at(secret, now + d) for d in (-1, 0, 1, 2)}
    return next(c for c in ("000000", "111111", "222222", "333333") if c not in near)


def _failed_count():
    with dbm.SessionLocal() as db:
        return db.query(m.PortalUserTotp).one().failed_count


def _signed(client, fake_pa):
    """Ann, signed in: (her id, the Bearer header of her session)."""
    uid = make_employee(fake_pa, ANN)
    return uid, auth(sign_in(client, ANN)["session"])


def test_the_count_of_recovery_codes_left(client, fake_pa):
    uid, h = _signed(client, fake_pa)
    recovery_codes_for(uid, 7)
    r = client.get(BASE, headers=h)
    assert r.status_code == 200 and r.json() == {"recovery_codes_left": 7}
    assert TestClient(app).get(BASE).status_code == 401


def test_new_recovery_codes_need_the_authenticators_code(client, fake_pa):
    uid, h = _signed(client, fake_pa)
    old = recovery_codes_for(uid)
    wrong = client.post(RENEW, json={"code": _wrong(secret_of(ANN))}, headers=h)
    assert (wrong.status_code, wrong.json()["code"]) == (403, "wrong_code")
    by_recovery_code = client.post(RENEW, json={"code": old[0]}, headers=h)
    assert (by_recovery_code.status_code, by_recovery_code.json()["code"]) == (403, "wrong_code")
    assert client.get(BASE, headers=h).json()["recovery_codes_left"] == 10    # it stays unused
    assert _failed_count() == 2
    assert [r.detail["at"] for r in _audit("step_up_refused")] == ["recovery_codes"] * 2
    done = client.post(RENEW, json={"code": code_for(secret_of(ANN))}, headers=h)
    assert done.status_code == 200, done.text
    codes = done.json()["recovery_codes"]
    assert len(set(codes)) == 10 and not set(codes) & set(old)
    assert [r.subject_email for r in _audit("recovery_codes_renewed")] == [ANN]
    [mail] = _mail_to(ANN)
    assert "recovery codes" in mail["subject"].lower() and "http" not in mail["body"]
    r = password_step(TestClient(app), ANN)
    stranger = TestClient(app, cookies=r.cookies)
    a = stranger.post(LOGIN_CODE, json={"code": old[1]}, headers=step_headers(r))
    assert a.json()["code"] == "wrong_code"                                    # the old ones are gone


def test_replacing_the_app_with_the_old_apps_code(client, fake_pa):
    _, h = _signed(client, fake_pa)
    old_secret = secret_of(ANN)
    begun = client.post(START, json={"code": code_for(old_secret)}, headers=h)
    assert begun.status_code == 200, begun.text
    key = begun.json()
    new = key["secret"].replace(" ", "")
    left = datetime.fromisoformat(key["until"]) - datetime.now(timezone.utc)
    assert timedelta(minutes=29) < left <= timedelta(minutes=30)
    assert key["uri"].startswith("otpauth://totp/Awareness%20Portal:") and key["qr"]
    assert secret_of(ANN) == old_secret            # the old app works until the new one is confirmed
    pending = password_step(TestClient(app), ANN)  # someone with the password, mid-sign-in
    done = client.post(CONFIRM, json={"code": code_for(new)}, headers=h)
    assert done.status_code == 200, done.text
    assert len(done.json()["recovery_codes"]) == 10
    assert secret_of(ANN) == new
    assert client.get(ME, headers=h).status_code == 200                         # this session stays
    stranger = TestClient(app, cookies=pending.cookies)
    late = stranger.post(LOGIN_CODE, json={"code": code_for(new)}, headers=step_headers(pending))
    assert (late.status_code, late.json()["code"]) == (401, "start_again")      # every other one ends
    assert [r.subject_email for r in _audit("two_step_replaced")] == [ANN]
    assert any("replaced" in x["subject"].lower() for x in _mail_to(ANN))


def test_a_lost_phone_replaces_the_app_with_a_recovery_code(client, fake_pa):
    uid, h = _signed(client, fake_pa)
    codes = recovery_codes_for(uid)
    begun = client.post(START, json={"code": codes[0]}, headers=h)
    assert begun.status_code == 200, begun.text
    assert client.get(BASE, headers=h).json()["recovery_codes_left"] == 9      # used up
    [row] = _audit("recovery_code_used")
    assert row.subject_email == ANN and row.detail == {"at": "replace", "left": 9}
    assert any("changing your authenticator" in x["subject"].lower() for x in _mail_to(ANN))


def test_the_new_apps_key_takes_five_wrong_codes_and_the_account_none(client, fake_pa):
    _, h = _signed(client, fake_pa)
    key = client.post(START, json={"code": code_for(secret_of(ANN))}, headers=h).json()
    key = key["secret"].replace(" ", "")
    for left in (4, 3, 2, 1):
        a = client.post(CONFIRM, json={"code": _wrong(key)}, headers=h)
        assert (a.status_code, a.json()["code"], a.json()["tries_left"]) == (403, "wrong_code", left)
    last = client.post(CONFIRM, json={"code": _wrong(key)}, headers=h)
    assert (last.status_code, last.json()["code"], last.json()["tries_left"]) == (403, "wrong_code", 0)
    assert [r.subject_email for r in _audit("new_app_tries_used_up")] == [ANN]
    gone = client.post(CONFIRM, json={"code": code_for(key)}, headers=h)
    assert (gone.status_code, gone.json()["code"]) == (409, "no_secret")
    assert _failed_count() == 0                    # a guess at the key, not at the account's code
    assert client.get(ME, headers=h).status_code == 200


def test_giving_a_change_up(client, fake_pa):
    _, h = _signed(client, fake_pa)
    old_secret = secret_of(ANN)
    key = client.post(START, json={"code": code_for(old_secret)}, headers=h).json()
    key = key["secret"].replace(" ", "")
    c = client.post(CANCEL, headers=h)
    assert c.status_code == 200 and c.json() == {"status": "cancelled"}
    gone = client.post(CONFIRM, json={"code": code_for(key)}, headers=h)
    assert (gone.status_code, gone.json()["code"]) == (409, "no_secret")
    assert client.post(CANCEL, headers=h).json() == {"status": "cancelled"}    # nothing waits: the same
    assert secret_of(ANN) == old_secret


def test_nothing_to_confirm(client, fake_pa):
    _, h = _signed(client, fake_pa)
    a = client.post(CONFIRM, json={"code": "123456"}, headers=h)
    assert (a.status_code, a.json()["code"]) == (409, "no_secret")


def test_a_key_waits_for_the_session_that_was_shown_it(client, fake_pa):
    _, h = _signed(client, fake_pa)
    key = client.post(START, json={"code": code_for(secret_of(ANN))}, headers=h).json()
    key = key["secret"].replace(" ", "")
    newer = auth(sign_in(TestClient(app), ANN)["session"])     # a newer sign-in: the first one ends
    a = client.post(CONFIRM, json={"code": code_for(key)}, headers=newer)
    assert (a.status_code, a.json()["code"]) == (409, "no_secret")


def test_a_locked_account_is_told_until_when(client, fake_pa):
    _, h = _signed(client, fake_pa)
    with dbm.SessionLocal() as db:
        db.query(m.PortalUserTotp).one().locked_until = datetime.now(timezone.utc) + timedelta(minutes=10)
        db.commit()
    for path in (RENEW, START):
        a = client.post(path, json={"code": code_for(secret_of(ANN))}, headers=h)
        assert (a.status_code, a.json()["code"]) == (429, "locked")
        assert 500 < int(a.headers["Retry-After"]) <= 600


def test_by_cookie_a_change_needs_the_sessions_csrf_value(client, fake_pa):
    make_employee(fake_pa, ANN)
    sign_in(client, ANN)                                   # the session cookies are on `client`
    a = client.post(RENEW, json={"code": code_for(secret_of(ANN))})
    assert a.status_code == 403 and "csrf" in a.json()["detail"].lower()
    assert _failed_count() == 0                            # refused before anything was checked
    b = client.post(RENEW, json={"code": code_for(secret_of(ANN))},
                    headers={"X-CSRF-Token": client.cookies.get("portal_csrf")})
    assert b.status_code == 200, b.text
