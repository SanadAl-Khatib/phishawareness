"""
A signed-in account is checked on every request (Phase 5b-1, interim for
audit H1 until Phase 6's server-side sessions): its token only says WHO; the
account must still exist and be active, and its role, organisation and
department come from the database - so disabling, removing or demoting
someone takes effect at once, not when their 12-hour token runs out. That is
what makes a recovery (Gate 1 Q5) shut the replaced super administrator out.
"""
import os

os.environ.setdefault("DATABASE_URL", "sqlite://")

import re  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

import app.db.base as base  # noqa: E402
from app import admin_recovery  # noqa: E402
from app.accounts import setup  # noqa: E402
from app.db import models as m  # noqa: E402
from app.main import app  # noqa: E402
from app.tests.accounts import link_token, login, login_with, make_user, sent_mail  # noqa: E402


@pytest.fixture
def client(fresh_db, dev_mail):
    return TestClient(app)


def _db():
    return base.SessionLocal()


@pytest.fixture
def tenant(client):
    with _db() as db:
        t = m.Tenant(name="Northwind Traders")
        db.add(t)
        db.commit()
        return t.id


def _bearer(client, user):
    return {"Authorization": f"Bearer {login(client, user)}"}


def _users_url(tid):
    return f"/api/v1/tenants/{tid}/manage/users"


def test_a_disabled_account_is_shut_out_at_once(client, tenant):
    boss = make_user(tenant, "org_admin", email="boss@northwind.test")
    headers = _bearer(client, boss)
    assert client.get(_users_url(tenant), headers=headers).status_code == 200
    with _db() as db:
        db.get(m.User, boss["id"]).status = m.UserStatus.disabled
        db.commit()
    r = client.get(_users_url(tenant), headers=headers)
    assert (r.status_code, r.json()["code"]) == (401, "removed")


def test_a_removed_account_is_shut_out_at_once(client, tenant):
    boss = make_user(tenant, "org_admin", email="boss@northwind.test")
    headers = _bearer(client, boss)
    with _db() as db:
        db.delete(db.get(m.User, boss["id"]))
        db.commit()
    assert client.get(_users_url(tenant), headers=headers).status_code == 401


def _browser(user):
    """The person's own browser: a client signed in by cookie."""
    browser = TestClient(app)
    r = browser.post("/api/v1/auth/login",
                     data={"username": user["email"], "password": user["password"]})
    assert r.status_code == 200, r.text
    return browser


def _state(browser, tenant):
    """(status, the 401's code) of the browser's next request."""
    r = browser.get(f"/api/v1/tenants/{tenant}/dashboard/summary")
    return r.status_code, (r.json()["code"] if r.status_code == 401 else None)


def _session_reasons(user):
    with _db() as db:
        return sorted(r or "live" for r in db.execute(text(
            "SELECT revoked_reason FROM auth_sessions WHERE user_id = :u"),
            {"u": user["id"]}).scalars())


def test_a_new_role_ends_the_accounts_sessions(client, tenant):
    """Phase 6a-1 (decision "Sessions"): a role change signs the person out
    everywhere - their next sign-in carries the new role. Others stay in."""
    boss = make_user(tenant, "org_admin", email="boss@northwind.test")
    other = make_user(tenant, "operator", email="other@northwind.test")
    root = make_user(None, "super_admin", email="root@pa.test")
    boss_browser, other_browser = _browser(boss), _browser(other)
    r = client.patch(f"{_users_url(tenant)}/{boss['id']}", headers=_bearer(client, root),
                     json={"role": "operator"})
    assert r.status_code == 200
    assert _state(boss_browser, tenant) == (401, "access_changed")
    assert _state(other_browser, tenant) == (200, None)
    again = _browser(boss)
    assert again.get(_users_url(tenant)).status_code == 403                  # operator now


def test_a_new_department_applies_without_signing_out(client, tenant):
    viewer = make_user(tenant, "dept_viewer", department_scope="Finance",
                       email="viewer@northwind.test")
    boss = make_user(tenant, "org_admin", email="boss@northwind.test")
    viewer_browser = _browser(viewer)
    r = client.patch(f"{_users_url(tenant)}/{viewer['id']}", headers=_bearer(client, boss),
                     json={"department_scope": "IT"})
    assert r.status_code == 200
    assert _state(viewer_browser, tenant) == (200, None)
    assert viewer_browser.get("/api/v1/auth/session").json()["department_scope"] == "IT"


def test_a_completed_password_reset_ends_the_accounts_sessions(client, tenant):
    """N9's console twin: a session started before a reset must not outlive
    it - every app's (the portal admin's too). Sending the link alone ends
    nothing (anyone may ask for one), only setting the new password does."""
    from app.accounts import sessions
    admin = make_user(tenant, "org_admin", email="admin@northwind.test")
    op = make_user(tenant, "operator", email="op@northwind.test")
    other = make_user(tenant, "operator", email="other@northwind.test")
    op_browser, other_browser = _browser(op), _browser(other)
    with _db() as db:
        sessions.issue(db, op["id"], m.SessionApp.portal_admin)
        db.commit()
    r = client.post(f"{_users_url(tenant)}/{op['id']}/reset-password",
                    headers=_bearer(client, admin))
    assert r.status_code == 200
    assert _state(op_browser, tenant) == (200, None)
    done = client.post("/api/v1/account/link/complete",
                       json={"token": link_token(sent_mail("op@northwind.test")[0]),
                             "password": "violet-harbor-ceramic-47"})
    assert done.status_code == 200
    assert _state(op_browser, tenant) == (401, "password_changed")
    assert _session_reasons(op) == ["password_changed", "password_changed"]
    assert _state(other_browser, tenant) == (200, None)


def test_deleting_an_account_ends_its_sessions(client, tenant):
    admin = make_user(tenant, "org_admin", email="admin@northwind.test")
    op = make_user(tenant, "operator", email="op@northwind.test")
    other = make_user(tenant, "operator", email="other@northwind.test")
    op_browser, other_browser = _browser(op), _browser(other)
    r = client.delete(f"{_users_url(tenant)}/{op['id']}", headers=_bearer(client, admin))
    assert r.status_code == 200
    assert _state(op_browser, tenant) == (401, "signed_out")   # went with the account
    assert _session_reasons(op) == []
    assert _state(other_browser, tenant) == (200, None)


def test_the_organisation_and_department_come_from_the_account(client, tenant):
    viewer = make_user(tenant, "dept_viewer", department_scope="Finance",
                       email="viewer@northwind.test")
    token = login(client, viewer)                   # the token says Finance
    with _db() as db:
        db.get(m.User, viewer["id"]).department_scope = "IT"
        db.commit()
    me = client.get("/api/v1/auth/session", headers={"Authorization": f"Bearer {token}"}).json()
    assert (me["department_scope"], me["tenant_id"], me["role"]) == ("IT", tenant, "dept_viewer")


_CODE = re.compile(r"\b([2-9A-HJ-NP-Z]{4}(?:-[2-9A-HJ-NP-Z]{4}){3})\b")


def test_a_recovery_shuts_the_replaced_super_admin_out(client, tenant, capsys):
    setup.on_startup()
    code, = _CODE.findall(capsys.readouterr().out)
    client.post("/api/v1/setup", json={"code": code, "email": "lost@pa.test"})
    client.post("/api/v1/account/link/complete",
                json={"token": link_token(sent_mail("lost@pa.test")[0]),
                      "password": "violet-harbor-ceramic-47"})
    old = {"Authorization": "Bearer " + login_with(client, "lost@pa.test", "violet-harbor-ceramic-47")}
    assert client.get(_users_url(tenant), headers=old).status_code == 200
    admin_recovery.main([])
    code, = _CODE.findall(capsys.readouterr().out)
    client.post("/api/v1/setup", json={"code": code, "email": "new-owner@pa.test"})
    client.post("/api/v1/account/link/complete",
                json={"token": link_token(sent_mail("new-owner@pa.test")[0]),
                      "password": "copper-lantern-meadow-58"})
    r = client.get(_users_url(tenant), headers=old)
    assert (r.status_code, r.json()["code"]) == (401, "removed")
    with _db() as db:
        lost = db.query(m.User).filter_by(email="lost@pa.test").one()
        ended = db.query(m.AuthSession).filter_by(user_id=lost.id).all()
        assert [row.revoked_reason for row in ended] == ["removed"]
