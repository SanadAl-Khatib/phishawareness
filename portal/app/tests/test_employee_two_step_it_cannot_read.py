"""An employee whose authenticator key this portal cannot read (the final security review: po-auth-3's and
po-app-9's last lines, be-auth-2's twin; design calls N3760, N3761).

`portal_user_totp` holds the key encrypted. Under a PORTAL_ENCRYPTION_KEY that is not the one it was saved
with, the PASSWORD step answered 500 for every employee with two-step sign-in, because "is it set up?" was
asked by decrypting the key. It is read from the column now: the password step goes on, the code step says
what is wrong and counts no try, a recovery code still signs in, and an administrator's reset is the way back.
"""
import pytest
from cryptography.fernet import Fernet

import app.db as dbm
from app import models as m
from app.accounts import mfa
from app.config import settings
from app.tests.accounts import (
    admin_sign_in,
    code_for,
    make_employee,
    password_step,
    recovery_codes_for,
    secret_of,
    sign_in,
    step_headers,
)

CODE = "/api/portal/auth/login/code"
CANNOT_READ = {"detail": "Your two-step sign-in cannot be read on this server - ask an administrator to "
                         "reset it. One of your recovery codes still signs you in.",
               "code": "two_step_unreadable"}
ANN = "ann@acme.test"


@pytest.fixture
def ann(client, fake_pa, monkeypatch, tmp_path):
    """Ann, whose key was saved under the key this portal had before; it has another one now, and does not
    list the old one."""
    monkeypatch.setattr(settings, "ENV", "development")
    monkeypatch.setattr(settings, "MAIL_OUTBOX_DIR", str(tmp_path / "outbox"))
    uid = make_employee(fake_pa, ANN)
    codes = recovery_codes_for(uid)
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", "")
    return uid, codes


def test_the_password_step_goes_on_and_the_code_step_says_so(client, ann, caplog):
    r = password_step(client, ANN)
    assert (r.status_code, r.json()["next"]) == (200, "code")
    for _ in range(6):                                 # one more than a sign-in's tries: none is counted
        said = client.post(CODE, json={"code": "123456"}, headers=step_headers(r))
        assert (said.status_code, said.json()) == (403, CANNOT_READ)
    with dbm.SessionLocal() as db:
        assert db.query(m.PortalUserTotp.failed_count).filter_by(user_id=ann[0]).scalar() == 0
        assert [s.mfa_failures for s in db.query(m.PortalSession).filter_by(subject=ann[0])] == [0]
        assert db.query(m.PortalAuditLog).filter_by(subject_id=ann[0]).count() == 0
    lines = [record.getMessage() for record in caplog.records if ann[0] in record.getMessage()]
    assert len(lines) == 6 and "PORTAL_ENCRYPTION_OLD_KEYS" in lines[0]
    assert ANN not in caplog.text


def test_a_recovery_code_still_signs_her_in(client, ann):
    r = password_step(client, ANN)
    done = client.post(CODE, json={"code": ann[1][0]}, headers=step_headers(r))
    assert (done.status_code, done.json()["recovery_codes_left"]) == (200, 9)


def test_after_an_administrators_reset_she_sets_it_up_again(client, ann, fake_pa):
    admin_sign_in(client)
    csrf = {"X-CSRF-Token": client.cookies["portal_admin_csrf"]}
    done = client.post(f"/api/portal/admin/employees/{ann[0]}/reset-two-step", json={"code": "123456"},
                       headers=csrf)
    assert done.status_code == 200, done.text
    assert password_step(client, ANN).json()["next"] == "set_up"
    sign_in(client, ANN)
    assert secret_of(ANN)                              # kept under the key the portal has now


def test_a_key_that_waits_and_cannot_be_read_is_no_longer_waiting(client, fake_pa, monkeypatch):
    make_employee(fake_pa, ANN, two_step=False)
    r = password_step(client, ANN)
    step = step_headers(r)
    shown = client.post("/api/portal/auth/totp/start", headers=step).json()["secret"]
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", Fernet.generate_key().decode())
    again = client.post("/api/portal/auth/totp/start", headers=step)
    assert again.status_code == 200 and again.json()["secret"] != shown
    done = client.post("/api/portal/auth/totp/confirm", headers=step,
                       json={"code": code_for(again.json()["secret"].replace(" ", ""))})
    assert done.status_code == 200, done.text


def test_the_admins_list_still_says_who_has_set_it_up(ann):
    with dbm.SessionLocal() as db:
        assert mfa.is_set_up(db, ann[0]) and mfa.set_up_ids(db, [ann[0]]) == {ann[0]}
