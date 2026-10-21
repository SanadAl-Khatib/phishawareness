"""Phase 6c step 5: an organisation administrator resets an employee's two-step
sign-in (Phase 6 Gate 1 Q6: portal org admins reset employees, nobody resets
themselves, the acting admin re-enters their own code) - and sees who has it
set up, and what happened (6c Gate 1 Q2: a read-only Activity list).

The admin's own code is checked by PhishAwareness, on the admin's account
(P2 - the portal keeps no copy of an admin's key); operators see the status
but may not reset (P3); an employee account with the admin's own address is
not theirs to reset (P3). A reset removes the authenticator and every
recovery code, ends every sign-in of the employee, is on the record with the
admin as the actor, and is told to the employee.
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.db as dbm
from app import models as m
from app import pa_client as pa
from app.config import settings
from app.mail import mailer, outbox
from app.main import app
from app.tests.accounts import (
    admin_sign_in,
    make_employee,
    password_step,
    recovery_codes_for,
    sign_in,
)
from app.tests.conftest import auth

ANN = "ann@acme.test"
ADMIN = "boss@acme.test"
EMPLOYEES = "/api/portal/admin/employees"
ACTIVITY = "/api/portal/admin/activity"


@pytest.fixture(autouse=True)
def mail_env(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "ENV", "development")
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "MAIL_OUTBOX_DIR", str(tmp_path / "outbox"))
    monkeypatch.setattr(settings, "PORTAL_URL", "https://portal.example.test")


def _reset(client, h, uid, code="123456"):
    return client.post(f"{EMPLOYEES}/{uid}/reset-two-step", json={"code": code}, headers=h)


def _two_step_rows(uid):
    with dbm.SessionLocal() as db:
        return (db.query(m.PortalUserTotp).filter_by(user_id=uid).count(),
                db.query(m.PortalRecoveryCode).filter_by(user_id=uid).count())


def _admin(client, fake_pa, email=ADMIN, role="org_admin"):
    fake_pa.roles[email] = role
    return auth(admin_sign_in(client, email)["session"])


def test_an_org_admin_resets_an_employees_two_step_sign_in(client, fake_pa):
    uid = make_employee(fake_pa, ANN)
    recovery_codes_for(uid)
    employee = auth(sign_in(TestClient(app), ANN)["session"])
    h = _admin(client, fake_pa)
    r = _reset(client, h, uid)
    assert r.status_code == 200, r.text
    assert r.json() == {"id": uid, "email": ANN, "two_step": False}
    assert fake_pa.step_ups[-1][1:] == ("123456", ANN)               # asked with the admin's code
    assert _two_step_rows(uid) == (0, 0)
    ended = client.get("/api/portal/me", headers=employee)
    assert (ended.status_code, ended.json()["code"]) == (401, "access_changed")
    assert password_step(TestClient(app), ANN).json()["next"] == "set_up"
    with dbm.SessionLocal() as db:
        [row] = db.query(m.PortalAuditLog).filter_by(action="reset_two_step").all()
        assert (row.actor_email, row.subject_email, row.actor_id) == (ADMIN, ANN, "pa-" + ADMIN)
    assert mailer.wait_until_sent(10)
    [mail] = [x for x in (outbox.read(y["id"]) for y in outbox.list_messages()) if x["to"] == ANN]
    assert "reset" in mail["subject"].lower() and "http" not in mail["body"]
    assert ADMIN.replace(".", "[.]") in mail["body"]                    # defanged, as every notice


def test_a_wrong_admin_code_changes_nothing(client, fake_pa):
    uid = make_employee(fake_pa, ANN)
    h = _admin(client, fake_pa)
    r = _reset(client, h, uid, code="000000")
    assert (r.status_code, r.json()["code"]) == (403, "wrong_code")
    assert _two_step_rows(uid) == (1, 0)


def test_a_locked_admin_is_told_until_when(client, fake_pa):
    uid = make_employee(fake_pa, ANN)
    h = _admin(client, fake_pa)
    fake_pa.step_up_refusal = pa.PAStepRefused(429, "locked", "Too many wrong codes.",
                                               retry_after="600", until="2026-10-21T20:00:00Z")
    r = _reset(client, h, uid)
    assert (r.status_code, r.json()["code"], r.json()["until"]) == (429, "locked", "2026-10-21T20:00:00Z")
    assert r.headers["Retry-After"] == "600"
    assert _two_step_rows(uid) == (1, 0)


def test_an_operator_sees_the_status_but_may_not_reset(client, fake_pa):
    uid = make_employee(fake_pa, ANN)
    h = _admin(client, fake_pa, "ops@acme.test", role="operator")
    assert client.get(EMPLOYEES, headers=h).json()[0]["two_step"] is True
    r = _reset(client, h, uid)
    assert r.status_code == 403 and fake_pa.step_ups == []
    assert _two_step_rows(uid) == (1, 0)


def test_nobody_resets_an_account_with_their_own_address(client, fake_pa):
    uid = make_employee(fake_pa, ADMIN)                # the admin is also an employee here
    h = _admin(client, fake_pa)
    r = _reset(client, h, uid)
    assert r.status_code == 403 and "another administrator" in r.json()["detail"]
    assert fake_pa.step_ups == [] and _two_step_rows(uid) == (1, 0)


def test_an_unknown_employee(client, fake_pa):
    h = _admin(client, fake_pa)
    assert _reset(client, h, "no-such-id").status_code == 404
    assert fake_pa.step_ups == []


def test_phishawareness_unreachable_changes_nothing(client, fake_pa):
    uid = make_employee(fake_pa, ANN)
    h = _admin(client, fake_pa)
    fake_pa.step_up_refusal = pa.PAUnavailable("PhishAwareness is unavailable")
    r = _reset(client, h, uid)
    assert r.status_code == 503 and r.headers.get("Retry-After")
    assert _two_step_rows(uid) == (1, 0)


def test_an_admin_session_ended_there_is_ended_here(client, fake_pa):
    uid = make_employee(fake_pa, ANN)
    h = _admin(client, fake_pa)
    fake_pa.step_up_refusal = pa.PASessionEnded("access_changed")
    r = _reset(client, h, uid)
    assert (r.status_code, r.json()["code"]) == (401, "access_changed")
    assert _two_step_rows(uid) == (1, 0)
    assert client.get(EMPLOYEES, headers=h).status_code == 401        # ended here too


def test_the_list_and_the_detail_say_who_has_two_step_set_up(client, fake_pa):
    ann = make_employee(fake_pa, ANN)
    bo = make_employee(fake_pa, "bo@acme.test", two_step=False)
    h = _admin(client, fake_pa)
    listed = {row["email"]: row["two_step"] for row in client.get(EMPLOYEES, headers=h).json()}
    assert listed == {ANN: True, "bo@acme.test": False}
    assert client.get(f"{EMPLOYEES}/{ann}", headers=h).json()["two_step"] is True
    assert client.get(f"{EMPLOYEES}/{bo}", headers=h).json()["two_step"] is False


def test_the_activity_list_is_for_org_admins_newest_first(client, fake_pa):
    uid = make_employee(fake_pa, ANN)
    h = _admin(client, fake_pa)
    with dbm.SessionLocal() as db:
        db.add(m.PortalAuditLog(action="recovery_code_used", subject_id=uid, subject_email=ANN,
                                actor_email=ANN, detail={"left": 9},
                                at=datetime.now(timezone.utc) - timedelta(minutes=1)))
        db.commit()
    assert _reset(client, h, uid).status_code == 200
    rows = client.get(ACTIVITY, headers=h).json()
    assert [r["action"] for r in rows] == ["reset_two_step", "recovery_code_used"]
    assert set(rows[0]) == {"at", "action", "actor_email", "subject_email", "detail"}
    assert rows[0]["actor_email"] == ADMIN and rows[1]["detail"] == {"left": 9}
    ops = _admin(TestClient(app), fake_pa, "ops@acme.test", role="operator")
    assert client.get(ACTIVITY, headers=ops).status_code == 403


def test_the_activity_list_shows_the_newest_two_hundred(client, fake_pa):
    h = _admin(client, fake_pa)
    with dbm.SessionLocal() as db:
        db.add_all(m.PortalAuditLog(action=f"a{n:03d}") for n in range(205))
        db.commit()
    rows = client.get(ACTIVITY, headers=h).json()
    assert len(rows) == 200
