"""An authenticator key this server cannot read (the final security review, be-auth-2; design calls N3760,
N3761).

`user_totp` holds the authenticator's key encrypted. After a lost backend/.env, or on another PC with an
ENCRYPTION_KEY of its own, no such key opens - and the two documented ways back asked "is it set up?" by
decrypting the key they were about to delete: an administrator's reset answered 500, and the server's rescue
command ended in a traceback. "Set up" is read from the column now. The password step goes on, and the code
step says what is wrong - no try counted - instead of a 500; a recovery code still signs in (they are hashes,
no key opens them).
"""
from datetime import datetime, timezone

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.db.base as base
from app import admin_recovery
from app.accounts import mfa
from app.crypto import CryptoError
from app.db import models as m
from app.main import app
from app.tests.accounts import (
    LOGIN_CODE,
    TOTP_CONFIRM,
    TOTP_START,
    code_for,
    make_user,
    password_step,
    recovery_codes_for,
    secret_of,
    sign_in,
    step_headers,
)

CANNOT_READ = {"detail": "Your two-step sign-in cannot be read on this server - ask an administrator to "
                         "reset it. One of your recovery codes still signs you in.",
               "code": "two_step_unreadable"}


@pytest.fixture
def org(fresh_db, dev_mail):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind")
        s.add(tenant)
        s.commit()
        return tenant.id


def lose(user, column="secret"):
    """The person's key as stored under a key this server does not have - written with SQL."""
    held = Fernet(Fernet.generate_key()).encrypt(b"JBSWY3DPEHPK3PXP").decode()
    with base.SessionLocal() as s:
        s.execute(text(f"UPDATE user_totp SET {column} = :v WHERE user_id = :u"),
                  {"v": held, "u": user["id"]})
        s.commit()
    return held


def counted(user):
    """(the account's wrong codes, its unfinished sign-ins' wrong codes, its audit rows)."""
    with base.SessionLocal() as s:
        misses = s.execute(text("SELECT failed_count FROM user_totp WHERE user_id = :u"),
                           {"u": user["id"]}).scalar_one()
        tries = [row.mfa_failures for row in s.query(m.AuthSession).filter_by(user_id=user["id"])]
        return misses, sum(tries), s.query(m.AuditLog).filter_by(actor=user["email"]).count()


def test_set_up_is_read_from_the_column(org):
    user = make_user(org, "operator")
    lose(user)
    with base.SessionLocal() as s:
        with pytest.raises(CryptoError):               # the case is real: the key itself does not open
            s.query(m.UserTotp).filter_by(user_id=user["id"]).one()
        assert mfa.is_set_up(s, user["id"]) is True
        assert mfa.set_up_ids(s, [user["id"]]) == {user["id"]}


def test_the_code_step_says_so_and_counts_nothing(org, caplog):
    user = make_user(org, "operator")
    held = lose(user)
    browser = TestClient(app)
    r = password_step(browser, user["email"], user["password"])
    assert (r.status_code, r.json()["next"]) == (200, "code")
    for _ in range(6):                                 # one more than a sign-in's tries: none is counted
        said = browser.post(LOGIN_CODE, json={"code": "123456"}, headers=step_headers(r))
        assert (said.status_code, said.json()) == (403, CANNOT_READ)
    assert counted(user) == (0, 0, 0)
    assert browser.get("/api/v1/auth/login/state", headers=step_headers(r)).status_code == 200    # it goes on
    lines = [record.getMessage() for record in caplog.records if user["id"] in record.getMessage()]
    assert len(lines) == 6 and "ENCRYPTION_KEY" in lines[0]
    assert held not in caplog.text and user["email"] not in caplog.text


def test_a_recovery_code_still_signs_in_and_the_authenticator_can_be_changed(org):
    user = make_user(org, "operator")
    first, second = recovery_codes_for(user)[:2]
    lose(user)
    browser = TestClient(app)
    r = password_step(browser, user["email"], user["password"])
    done = browser.post(LOGIN_CODE, json={"code": first}, headers=step_headers(r))
    assert (done.status_code, done.json()["recovery_codes_left"]) == (200, 9)
    csrf = {"X-CSRF-Token": browser.cookies["pa_csrf"]}
    begun = browser.post("/api/v1/auth/two-step/replace/start", json={"code": second}, headers=csrf)
    assert begun.status_code == 200, begun.text
    ended = browser.post("/api/v1/auth/two-step/replace/confirm", headers=csrf,
                         json={"code": code_for(begun.json()["secret"].replace(" ", ""))})
    assert ended.status_code == 200, ended.text
    assert secret_of(user["email"]) == begun.json()["secret"].replace(" ", "")      # under this server's key
    sign_in(TestClient(app), user["email"], user["password"])


def test_a_wrong_recovery_code_is_a_wrong_code_as_ever(org):
    user = make_user(org, "operator")
    recovery_codes_for(user)
    lose(user)
    browser = TestClient(app)
    r = password_step(browser, user["email"], user["password"])
    said = browser.post(LOGIN_CODE, json={"code": "2222-2222-2222-2222"}, headers=step_headers(r))
    assert (said.status_code, said.json()["code"], said.json()["tries_left"]) == (401, "wrong_code", 4)
    assert counted(user)[:2] == (1, 1)


def test_an_administrator_resets_it(org):
    boss, user = make_user(org, "org_admin"), make_user(org, "operator")
    lose(user)
    browser = TestClient(app)
    sign_in(browser, boss["email"], boss["password"])
    csrf = {"X-CSRF-Token": browser.cookies["pa_csrf"]}
    of = f"/api/v1/tenants/{org}/manage/users/{user['id']}"
    changed = browser.patch(of, json={"role": "dept_viewer", "department_scope": "Finance"}, headers=csrf)
    assert (changed.status_code, changed.json()["two_step"]) == (200, True)
    r = browser.post(f"{of}/reset-two-step", json={"code": code_for(boss["totp_secret"])}, headers=csrf)
    assert (r.status_code, r.json()) == (200, {"reset": user["id"]})
    assert password_step(TestClient(app), user["email"], user["password"]).json()["next"] == "set_up"
    sign_in(TestClient(app), user["email"], user["password"])


def test_the_rescue_command_resets_the_super_administrator(org, capsys):
    root = make_user(None, "super_admin")
    lose(root)
    assert admin_recovery.main(["--reset-two-step"]) == 0
    assert "was reset" in capsys.readouterr().out
    sign_in(TestClient(app), root["email"], root["password"])


def test_a_key_that_waits_and_cannot_be_read_is_no_longer_waiting(org):
    """Half way through setting it up when the server's key changed: the next ask shows a new one."""
    user = make_user(org, "operator", two_step=False)
    browser = TestClient(app)
    r = password_step(browser, user["email"], user["password"])
    step = step_headers(r)
    shown = browser.post(TOTP_START, headers=step).json()["secret"]
    lose(user, "pending_secret")
    said = browser.post(TOTP_CONFIRM, json={"code": code_for(shown.replace(" ", ""))}, headers=step)
    assert (said.status_code, said.json()["code"]) == (409, "no_secret")
    again = browser.post(TOTP_START, headers=step)
    assert again.status_code == 200 and again.json()["secret"] != shown
    done = browser.post(TOTP_CONFIRM, json={"code": code_for(again.json()["secret"].replace(" ", ""))},
                        headers=step)
    assert done.status_code == 200, done.text


@pytest.mark.parametrize("path,body", [
    ("/api/v1/auth/two-step/recovery-codes", {}), ("/api/v1/auth/two-step/replace/start", {}),
])
def test_a_signed_in_person_hears_it_at_a_change_too(org, path, body):
    user = make_user(org, "operator")
    browser = TestClient(app)
    sign_in(browser, user["email"], user["password"])
    before = counted(user)
    lose(user)
    r = browser.post(path, json={"code": "123456", **body},
                     headers={"X-CSRF-Token": browser.cookies["pa_csrf"]})
    assert (r.status_code, r.json()) == (403, CANNOT_READ)
    assert counted(user) == before
    assert browser.get("/api/v1/auth/session").status_code == 200              # signed in as before


def test_a_locked_account_is_still_locked(org):
    user = make_user(org, "operator")
    lose(user)
    now = datetime.now(timezone.utc)
    with base.SessionLocal() as s:
        s.query(m.UserTotp).filter_by(user_id=user["id"]).update(
            {"locked_until": now + mfa.LOCK_FOR[0], "lock_level": 1})
        s.commit()
    browser = TestClient(app)
    r = password_step(browser, user["email"], user["password"])
    said = browser.post(LOGIN_CODE, json={"code": "123456"}, headers=step_headers(r))
    assert (said.status_code, said.json()["code"]) == (429, "locked")


def test_the_row_is_read_again_and_never_from_memory(org):
    """The two keys are loaded only where one is wanted; one changed meanwhile by another request is read
    again, not taken from what this database session saw before."""
    user = make_user(org, "operator")
    with base.SessionLocal() as s:
        assert mfa._row(s, user["id"]).secret == user["totp_secret"]
        s.execute(text("UPDATE user_totp SET secret = 'JBSWY3DPEHPK3PXP' WHERE user_id = :u"),
                  {"u": user["id"]})
        assert mfa._row(s, user["id"]).secret == "JBSWY3DPEHPK3PXP"
        s.rollback()
