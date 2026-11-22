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
from app import security
from app.config import settings
from app.mail import mailer, outbox
from app.main import app
from app.routes_admin import NOT_YOURSELF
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
EVIL = "https://evil.example.test"
EMPLOYEES = "/api/portal/admin/employees"
ACTIVITY = "/api/portal/admin/activity"
# the reset after PhishAwareness may have used the code (review S2 / FX4)
RESET_UNAVAILABLE = ("PhishAwareness did not answer, so nothing was reset. Try again in a moment with a new "
                     "code - the one you typed may have been used.")
RESET_BUSY = ("The server is busy, so nothing was reset. Try again in a moment with a new code - the one "
              "you typed has been used.")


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
    assert fake_pa.step_up_ats == ["reset_two_step"]                 # ... for this (P10)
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
    # PhishAwareness may have used the code before its answer was lost: typed
    # again it would be a replay - a wrong code on the admin's own account
    # (review S2 / FX4): the next try takes a new one
    assert r.json() == {"detail": RESET_UNAVAILABLE}
    assert _two_step_rows(uid) == (1, 0)


def test_a_busy_database_after_phishawareness_took_the_code_asks_for_a_new_one(
        client, fake_pa, file_db, monkeypatch):
    """Review S2 / FX4: PhishAwareness said yes - the code is used there - and the
    portal's database was busy: nothing reset, and "try again in a moment" invited
    the same code, a replay counted as a wrong one on the admin's account."""
    uid = make_employee(fake_pa, ANN)
    h = _admin(client, fake_pa)
    monkeypatch.setattr(security, "SIGN_IN_WAIT_MS", 200)
    holder, step_up = file_db.connect(), pa.portal_step_up

    def taken_then_busy(*args, **kwargs):
        out = step_up(*args, **kwargs)
        holder.exec_driver_sql("BEGIN IMMEDIATE")
        return out
    monkeypatch.setattr(pa, "portal_step_up", taken_then_busy)
    try:
        r = _reset(client, h, uid)
    finally:
        holder.rollback()
        holder.close()
    assert r.status_code == 503 and r.headers.get("Retry-After")
    assert r.json() == {"detail": RESET_BUSY}
    assert len(fake_pa.step_ups) == 1
    assert _two_step_rows(uid) == (1, 0)


def test_an_employee_gone_meanwhile_is_still_a_404(client, fake_pa, monkeypatch):
    """The 503 above is the busy database's only: what else the reset refuses
    after PhishAwareness answered stays as it was."""
    uid = make_employee(fake_pa, ANN)
    h = _admin(client, fake_pa)
    step_up = pa.portal_step_up

    def answered_then_gone(*args, **kwargs):
        out = step_up(*args, **kwargs)
        with dbm.SessionLocal() as db:
            db.delete(db.get(m.PortalUser, uid))
            db.commit()
        return out
    monkeypatch.setattr(pa, "portal_step_up", answered_then_gone)
    assert _reset(client, h, uid).status_code == 404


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


def test_the_employee_row_does_not_shadow_the_two_step_module():
    """Review C7: `_user_row(..., two_step=...)` hid routes_admin's own `two_step`
    module inside it - a later two_step.record() there would have called a bool."""
    import inspect

    from app import routes_admin, two_step
    assert routes_admin.two_step is two_step
    params = inspect.signature(routes_admin._user_row).parameters
    assert "two_step" not in params and "has_two_step" in params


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


# --- the 6c review round ---------------------------------------------------------
def _admin_session_row():
    from app import sessions
    with dbm.SessionLocal() as db:
        return db.query(m.PortalSession).filter_by(kind=sessions.ADMIN).one()


def test_the_reset_asks_only_the_phishawareness_the_session_came_from(client, fake_pa):
    """Review S1 / PY1: the step-up went to the PhishAwareness configured NOW -
    an admin session left open or stolen could point the settings at a server
    of its own (within the minute between checks) and reset anyone, sending
    the session's token and a live code there. The session's own PhishAwareness
    only: another one configured since ends the session (SEC-L2)."""
    uid = make_employee(fake_pa, ANN)
    recovery_codes_for(uid)
    h = _admin(client, fake_pa)
    with dbm.SessionLocal() as db:
        db.query(m.Setting).first().pa_base_url = EVIL
        db.commit()
    r = _reset(client, h, uid)
    assert (r.status_code, r.json()["code"]) == (401, "access_changed")
    assert fake_pa.step_ups == []
    assert _two_step_rows(uid) == (1, 10)                             # nothing reset
    assert _admin_session_row().revoked_reason == "access_changed"


def test_the_reset_sends_this_sessions_own_token_to_its_own_phishawareness(client, fake_pa):
    """Review PY7: the tests never looked at which token, or which address, the
    step-up used."""
    uid = make_employee(fake_pa, ANN)
    h = _admin(client, fake_pa)
    mine = fake_pa.last_token
    _admin(TestClient(app), fake_pa, "deputy@acme.test")               # another admin signs in after
    assert _reset(client, h, uid).status_code == 200
    assert fake_pa.step_ups[-1][0] == mine
    assert fake_pa.step_up_bases[-1] == _admin_session_row_of(mine)


def test_settings_changed_after_the_check_do_not_redirect_the_step_up(client, fake_pa, monkeypatch):
    """Review C6: the address half of the test above compared two equal values.
    Here the configured PhishAwareness changes AFTER the reset's check said
    yes (between the check and the step-up): the step-up still goes to the
    PhishAwareness the session came from."""
    uid = make_employee(fake_pa, ANN)
    h = _admin(client, fake_pa)
    own = _admin_session_row_of(fake_pa.last_token)
    checked = fake_pa.portal_session

    def then_repointed(*args, **kwargs):
        answer = checked(*args, **kwargs)
        with dbm.SessionLocal() as db:
            db.query(m.Setting).first().pa_base_url = EVIL
            db.commit()
        return answer
    monkeypatch.setattr(pa, "portal_session", then_repointed)
    assert _reset(client, h, uid).status_code == 200
    assert fake_pa.step_up_bases == [own]


def _admin_session_row_of(token):
    """The PhishAwareness the admin session holding `token` came from."""
    from app import sessions
    with dbm.SessionLocal() as db:
        rows = db.query(m.PortalSession).filter_by(kind=sessions.ADMIN).all()
        return next(r.pa_base_url for r in rows if r.backend_token == token)


def test_the_reset_asks_phishawareness_first_a_role_taken_away_counts_at_once(client, fake_pa):
    """Review PY1: the reset's check was the once-a-minute one - an
    administrator made an operator a moment ago still reset employees."""
    uid = make_employee(fake_pa, ANN)
    h = _admin(client, fake_pa)
    fake_pa.sessions[fake_pa.last_token]["role"] = "operator"
    r = _reset(client, h, uid)
    assert r.status_code == 403
    assert fake_pa.step_ups == []
    assert _two_step_rows(uid)[0] == 1


def test_the_reset_lets_go_of_its_database_connection_while_phishawareness_checks_the_code(
        client, fake_pa, file_db, monkeypatch):
    """Review S4 / PY3 (the SEC-M1 pattern): the reset held its pooled connection
    for the whole step-up (up to 10 s)."""
    uid = make_employee(fake_pa, ANN)
    h = _admin(client, fake_pa)
    held, step_up = [], pa.portal_step_up

    def slow(*args, **kwargs):
        held.append(file_db.pool.checkedout())
        return step_up(*args, **kwargs)
    monkeypatch.setattr(pa, "portal_step_up", slow)
    assert _reset(client, h, uid).status_code == 200
    assert held == [0]
    assert _two_step_rows(uid)[0] == 0


def test_an_unknown_reason_from_phishawareness_is_kept_as_signed_out(client, fake_pa):
    """Review S4 / PY4: the reason PhishAwareness gave was stored as it came -
    an unknown one too (the recheck keeps only the known ones)."""
    uid = make_employee(fake_pa, ANN)
    h = _admin(client, fake_pa)
    fake_pa.step_up_refusal = pa.PASessionEnded("something_new")
    assert _reset(client, h, uid).status_code == 401
    assert _admin_session_row().revoked_reason == "signed_out"


def test_a_confirm_again_from_phishawareness_is_kept_as_signed_out(client, fake_pa):
    """Phase 7a, FX13 (review SECURITY Q-C): `confirm_again` is the portal's
    own pause, never a reason a session ended - ended there with it, the
    portal session ends as signed_out, and its 401 says signed_out."""
    uid = make_employee(fake_pa, ANN)
    h = _admin(client, fake_pa)
    fake_pa.step_up_refusal = pa.PASessionEnded("confirm_again")
    r = _reset(client, h, uid)
    assert (r.status_code, r.json()["code"]) == (401, "signed_out")
    assert _admin_session_row().revoked_reason == "signed_out"


@pytest.mark.parametrize("employee,admin_says", [
    ("Boss@ACME.test", ADMIN),                   # the employee's address in other capitals
    ("  boss@acme.test\t", ADMIN),               # ... with spaces around it
    (ADMIN, "BOSS@Acme.Test"),                   # the admin's, as PhishAwareness answers it
    (ADMIN, " boss@acme.test "),
], ids=["employee in capitals", "employee with spaces", "admin in capitals", "admin with spaces"])
def test_nobody_resets_their_own_address_whatever_its_case_or_spaces(client, fake_pa, employee,
                                                                    admin_says):
    """Review PY7b: P3 compares the two addresses stripped and lower-cased, but
    only the very same spelling was tested - a check that compared them as
    they came would have let an administrator reset their own two-step
    sign-in. Each side in turn: the employee row as stored, the admin as
    PhishAwareness answers the reset's check (acting_org_admin asks it now)."""
    uid = make_employee(fake_pa, ADMIN)                # the admin is also an employee here
    recovery_codes_for(uid)
    with dbm.SessionLocal() as db:
        db.get(m.PortalUser, uid).email = employee
        db.commit()
    h = _admin(client, fake_pa)
    fake_pa.sessions[fake_pa.last_token]["email"] = admin_says
    r = _reset(client, h, uid)
    assert (r.status_code, r.json()["detail"]) == (403, NOT_YOURSELF)
    assert fake_pa.step_ups == []                      # the admin's code went nowhere
    assert _two_step_rows(uid) == (1, 10)              # nothing reset


def test_a_super_admin_resets_an_employees_two_step_sign_in(client, fake_pa):
    """Review PY7b: P3 lets a super_admin reset as well as an org_admin - only
    the org_admin's reset was tested."""
    root = "root@platform.test"
    uid = make_employee(fake_pa, ANN)
    recovery_codes_for(uid)
    h = _admin(client, fake_pa, root, role="super_admin")
    r = _reset(client, h, uid)
    assert r.status_code == 200, r.text
    assert fake_pa.step_ups[-1][1:] == ("123456", ANN)
    assert _two_step_rows(uid) == (0, 0)
    with dbm.SessionLocal() as db:
        [row] = db.query(m.PortalAuditLog).filter_by(action="reset_two_step").all()
        assert (row.actor_email, row.actor_id, row.subject_email) == (root, "pa-" + root, ANN)
