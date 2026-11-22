"""Resetting an account's two-step sign-in (Phase 6b step 7; decision "2FA";
Phase 6 Gate 1 Q6). Someone who lost their authenticator AND their recovery
codes cannot get in: an administrator resets them - the authenticator and the
codes go, every sign-in of the account ends, and its next sign-in sets
two-step sign-in up again.

Who may: an organisation administrator resets operators and department
viewers of their organisation; the super administrator resets organisation
administrators too; nobody resets themselves. The one who resets proves it is
them, now, with a code of their OWN authenticator (a step-up) - a stolen
session alone resets nobody. It is on the record, and the account is told.
The super administrator's own is reset on the server: python -m
app.admin_recovery --reset-two-step.
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app import admin_recovery
from app.accounts import mfa, sessions, totp
from app.db import models as m
from app.mail import mailer
from app.main import app
from app.tests.accounts import (
    make_user,
    password_step,
    recovery_codes_for,
    sent_mail,
    sign_in,
)

SESSION = "/api/v1/auth/session"
MIN = timedelta(minutes=1)


@pytest.fixture
def client(fresh_db, dev_mail):
    return TestClient(app)


@pytest.fixture
def clock(monkeypatch):
    now = [datetime(2026, 10, 10, 9, 0, 15, tzinfo=timezone.utc)]
    monkeypatch.setattr(sessions, "_now", lambda: now[0])
    monkeypatch.setattr(mfa, "_now", lambda: now[0])
    monkeypatch.setattr(totp, "_time", lambda: now[0].timestamp())
    return now


@pytest.fixture
def org(fresh_db):
    """Two organisations and the people in them, each with two-step sign-in."""
    with base.SessionLocal() as s:
        mine, other = m.Tenant(name="Northwind"), m.Tenant(name="Southwind")
        s.add_all([mine, other])
        s.commit()
        tid, other_id = mine.id, other.id
    return {"tid": tid, "other": other_id,
            "root": make_user(None, "super_admin"),
            "boss": make_user(tid, "org_admin"), "boss2": make_user(tid, "org_admin"),
            "op": make_user(tid, "operator"), "viewer": make_user(tid, "dept_viewer"),
            "outsider": make_user(other_id, "operator")}


def _url(tid, user):
    return f"/api/v1/tenants/{tid}/manage/users/{user['id']}/reset-two-step"


def _browser(user, clock):
    """`user` signed in on a browser of their own, one code later."""
    clock[0] += timedelta(seconds=30)
    browser = TestClient(app)
    sign_in(browser, user["email"], user["password"])
    return browser


def _next_code(user, clock):
    """The code the user's authenticator shows a step later (each works once)."""
    clock[0] += timedelta(seconds=30)
    return totp.code_at(user["totp_secret"], totp.step_at())


def _reset(browser, tid, target, code):
    return browser.post(_url(tid, target), json={"code": code},
                        headers={"X-CSRF-Token": browser.cookies["pa_csrf"]})


def _set_up(user):
    with base.SessionLocal() as s:
        return mfa.is_set_up(s, user["id"])


def _misses(user):
    with base.SessionLocal() as s:
        return s.query(m.UserTotp).filter_by(user_id=user["id"]).one().failed_count


def _audit(action):
    with base.SessionLocal() as s:
        return [(a.tenant_id, a.actor, a.detail, a.session_id)
                for a in s.query(m.AuditLog).filter_by(action=action).all()]


# --- what a reset does ------------------------------------------------------------
def test_a_reset_removes_the_authenticator_ends_the_sign_ins_and_is_on_the_record(
        client, org, clock):
    op, boss, tid = org["op"], org["boss"], org["tid"]
    codes = recovery_codes_for(op)
    theirs = _browser(op, clock)                          # the operator, signed in
    waiting = password_step(TestClient(app), op["email"], op["password"])   # and half signed in
    assert waiting.json()["next"] == "code"
    admin = _browser(boss, clock)
    r = _reset(admin, tid, op, _next_code(boss, clock))
    assert (r.status_code, r.json()) == (200, {"reset": op["id"]})
    assert not _set_up(op)
    with base.SessionLocal() as s:
        assert s.query(m.RecoveryCode).filter_by(user_id=op["id"]).count() == 0
        ended = s.query(m.AuthSession).filter_by(user_id=op["id"], revoked_reason="access_changed")
        assert sorted(row.stage.value for row in ended) == ["active", "pending"]
        signed_in = s.query(m.AuthSession).filter_by(user_id=boss["id"], revoked_at=None).one().id
    assert theirs.get(SESSION).json()["code"] == "access_changed"
    assert _audit("reset_two_step") == [
        (tid, boss["email"], {"id": op["id"], "email": op["email"]}, signed_in)]
    # the account is told - without a link - and sets it up again at its next sign-in
    assert mailer.wait_until_sent()
    [notice] = sent_mail(op["email"])
    assert notice["subject"] == ("PhishAwareness security notice: Two-step sign-in was reset "
                                 "for your account")
    assert f"Reset by: {boss['email']}".replace(".", "[.]") in notice["body"]
    assert "set it up again" in notice["body"] and "http" not in notice["body"]
    again = password_step(TestClient(app), op["email"], op["password"])
    assert again.json()["next"] == "set_up"
    assert codes and admin.get(SESSION).status_code == 200      # the admin stays signed in


def test_the_list_says_who_has_two_step_sign_in(client, org, clock):
    tid, boss = org["tid"], org["boss"]
    new = make_user(tid, "operator", two_step=False)
    with base.SessionLocal() as s:                        # a secret shown, never confirmed
        mfa.begin(s, new["id"], "some-unfinished-sign-in")
        s.commit()
    admin = _browser(boss, clock)
    listed = {u["id"]: u["two_step"] for u in admin.get(
        f"/api/v1/tenants/{tid}/manage/users").json()}
    assert (listed[org["op"]["id"]], listed[new["id"]]) == (True, False)
    assert _reset(admin, tid, org["op"], _next_code(boss, clock)).status_code == 200
    listed = {u["id"]: u["two_step"] for u in admin.get(
        f"/api/v1/tenants/{tid}/manage/users").json()}
    assert listed[org["op"]["id"]] is False


# --- who may ----------------------------------------------------------------------
@pytest.mark.parametrize("actor, target, status", [
    ("boss", "op", 200), ("boss", "viewer", 200),
    ("boss", "boss2", 403),          # an organisation administrator is the super administrator's
    ("root", "boss", 200), ("root", "op", 200),
    ("op", "viewer", 403), ("viewer", "op", 403),         # not an administrator
    ("boss", "outsider", 404),       # another organisation's: not in this one
])
def test_who_may_reset_whom(client, org, clock, actor, target, status):
    browser = _browser(org[actor], clock)
    r = _reset(browser, org["tid"], org[target], _next_code(org[actor], clock))
    assert r.status_code == status, r.text
    assert _set_up(org[target]) is (status != 200)
    assert len(_audit("reset_two_step")) == (1 if status == 200 else 0)


def test_an_administrator_of_another_organisation_is_refused(client, org, clock):
    with base.SessionLocal() as s:
        s.get(m.User, org["boss2"]["id"]).tenant_id = org["other"]
        s.commit()
    browser = _browser(org["boss2"], clock)
    r = _reset(browser, org["tid"], org["op"], _next_code(org["boss2"], clock))
    assert r.status_code == 403 and _set_up(org["op"])


def test_nobody_resets_themselves(client, org, clock):
    for who in ("boss", "root"):
        browser = _browser(org[who], clock)
        tid = org["tid"]
        r = browser.post(f"/api/v1/tenants/{tid}/manage/users/{org[who]['id']}/reset-two-step",
                         json={"code": _next_code(org[who], clock)},
                         headers={"X-CSRF-Token": browser.cookies["pa_csrf"]})
        # the organisation's admin: not yourself; root is in no organisation: not found
        assert r.status_code == {"boss": 400, "root": 404}[who], r.text
        assert _set_up(org[who])
    assert _audit("reset_two_step") == []


# --- the step-up ------------------------------------------------------------------
def test_a_wrong_code_resets_nothing_counts_on_the_one_who_asked_and_signs_nobody_out(
        client, org, clock):
    op, boss, tid = org["op"], org["boss"], org["tid"]
    admin = _browser(boss, clock)
    r = _reset(admin, tid, op, "000000" if _next_code(boss, clock) != "000000" else "111111")
    assert (r.status_code, r.json()) == (403, {
        "detail": "That code is not right. Type the code your authenticator app shows now.",
        "code": "wrong_code"})
    assert _set_up(op) and (_misses(boss), _misses(op)) == (1, 0)
    assert admin.get(SESSION).status_code == 200          # never a 401: the admin stays signed in
    assert _audit("reset_two_step") == []
    assert _reset(admin, tid, op, _next_code(boss, clock)).status_code == 200


def test_the_code_that_signed_in_is_no_step_up_and_neither_is_a_recovery_code(
        client, org, clock):
    op, boss, tid = org["op"], org["boss"], org["tid"]
    codes = recovery_codes_for(boss)
    admin = _browser(boss, clock)
    used = totp.code_at(boss["totp_secret"], totp.step_at())     # the sign-in's own code
    for code in (used, codes[0]):
        r = _reset(admin, tid, op, code)
        assert (r.status_code, r.json()["code"]) == (403, "wrong_code")
    assert _set_up(op) and _misses(boss) == 2
    with base.SessionLocal() as s:                        # the recovery code was not used up
        assert mfa.recovery_codes_left(s, boss["id"]) == 10


def test_a_locked_administrator_cannot_step_up(client, org, clock):
    op, boss, tid = org["op"], org["boss"], org["tid"]
    admin = _browser(boss, clock)
    wrong = "000000" if "000000" not in {
        totp.code_at(boss["totp_secret"], totp.step_at() + n) for n in range(-1, 14)} else "111111"
    for _ in range(9):
        assert _reset(admin, tid, op, wrong).status_code == 403
    tenth = _reset(admin, tid, op, wrong)
    assert (tenth.status_code, tenth.json()["code"], tenth.headers["Retry-After"]) == (
        429, "locked", "900")
    assert tenth.json()["until"] == (clock[0] + 15 * MIN).isoformat()
    right = _reset(admin, tid, op, _next_code(boss, clock))
    assert (right.status_code, right.json()["code"]) == (429, "locked")
    assert _set_up(op) and admin.get(SESSION).status_code == 200


def test_the_request_needs_a_code(client, org, clock):
    admin = _browser(org["boss"], clock)
    url, csrf = _url(org["tid"], org["op"]), {"X-CSRF-Token": admin.cookies["pa_csrf"]}
    assert admin.post(url, headers=csrf).status_code == 422
    assert admin.post(url, json={"code": ""}, headers=csrf).status_code == 422
    assert admin.post(url, json={"code": "123456"}).status_code == 403     # no CSRF value
    assert _misses(org["boss"]) == 0 and _set_up(org["op"])


def test_an_account_without_an_authenticator_has_nothing_to_reset_and_no_code_is_spent(
        client, org, clock):
    tid, boss = org["tid"], org["boss"]
    new = make_user(tid, "operator", two_step=False)
    admin = _browser(boss, clock)
    code = _next_code(boss, clock)
    r = _reset(admin, tid, new, code)
    assert (r.status_code, r.json()) == (409, {
        "detail": "This account has not set up two-step sign-in - there is nothing to reset."})
    assert _audit("reset_two_step") == [] and sent_mail(new["email"]) == []
    assert _reset(admin, tid, org["op"], code).status_code == 200      # the code is still good


# --- the super administrator's own: on the server ----------------------------------
def test_the_server_console_resets_the_super_administrators_two_step_sign_in(
        client, org, clock, capsys):
    root = org["root"]
    browser = _browser(root, clock)
    assert admin_recovery.main(["--reset-two-step"]) == 0
    out = capsys.readouterr().out
    assert root["email"] in out and "sets it up again" in out
    assert not _set_up(root)
    assert browser.get(SESSION).json()["code"] == "access_changed"
    assert _audit("reset_two_step") == [
        (None, "server-console", {"id": root["id"], "email": root["email"]}, None)]
    [notice] = sent_mail(root["email"])
    assert "Reset by: the server console" in notice["body"]
    assert password_step(TestClient(app), root["email"], root["password"]).json()["next"] == "set_up"
    # nothing left to reset
    assert admin_recovery.main(["--reset-two-step"]) == 3
    assert "nothing to reset" in capsys.readouterr().err


def test_with_several_super_administrators_the_console_asks_which(client, org, clock, capsys):
    second = make_user(None, "super_admin")
    assert admin_recovery.main(["--reset-two-step"]) == 3
    err = capsys.readouterr().err
    assert org["root"]["email"] in err and second["email"] in err and "--email" in err
    assert _set_up(org["root"]) and _set_up(second)
    assert admin_recovery.main(["--reset-two-step", "--email", second["email"].upper()]) == 0
    assert not _set_up(second) and _set_up(org["root"])
    capsys.readouterr()
    for other in (org["boss"]["email"], "nobody@nowhere.test"):       # not a super administrator
        assert admin_recovery.main(["--reset-two-step", "--email", other]) == 3
        assert "no active super administrator" in capsys.readouterr().err
    assert _set_up(org["boss"])


def test_email_alone_is_not_an_action(client, org, capsys):
    with pytest.raises(SystemExit) as stopped:
        admin_recovery.main(["--email", org["root"]["email"]])
    assert stopped.value.code == 2 and _set_up(org["root"])
    with pytest.raises(SystemExit) as stopped:            # two different things at once
        admin_recovery.main(["--cancel", "--reset-two-step"])
    assert stopped.value.code == 2 and _set_up(org["root"])
