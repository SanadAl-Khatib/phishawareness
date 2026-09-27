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

import app.db.base as base  # noqa: E402
from app import admin_recovery  # noqa: E402
from app.accounts import setup  # noqa: E402
from app.api.security import get_current_user  # noqa: E402
from app.db import models as m  # noqa: E402
from app.main import app  # noqa: E402
from app.tests.accounts import link_token, login, make_user, sent_mail  # noqa: E402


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
    assert (r.status_code, r.json()) == (401, {"detail": "not authenticated"})


def test_a_removed_account_is_shut_out_at_once(client, tenant):
    boss = make_user(tenant, "org_admin", email="boss@northwind.test")
    headers = _bearer(client, boss)
    with _db() as db:
        db.delete(db.get(m.User, boss["id"]))
        db.commit()
    assert client.get(_users_url(tenant), headers=headers).status_code == 401


def test_a_new_role_applies_at_once(client, tenant):
    boss = make_user(tenant, "org_admin", email="boss@northwind.test")
    root = make_user(None, "super_admin", email="root@pa.test")
    headers = _bearer(client, boss)
    r = client.patch(f"{_users_url(tenant)}/{boss['id']}", headers=_bearer(client, root),
                     json={"role": "operator"})
    assert r.status_code == 200
    assert client.get(_users_url(tenant), headers=headers).status_code == 403   # operator now


def test_the_organisation_and_department_come_from_the_account(client, tenant):
    viewer = make_user(tenant, "dept_viewer", department_scope="Finance",
                       email="viewer@northwind.test")
    token = login(client, viewer)                   # the token says Finance
    with _db() as db:
        db.get(m.User, viewer["id"]).department_scope = "IT"
        db.commit()
    with _db() as db:
        user = get_current_user(token, db)
    assert (user.department_scope, user.tenant_id, user.role) == ("IT", tenant, "dept_viewer")


_CODE = re.compile(r"\b([2-9A-HJ-NP-Z]{4}(?:-[2-9A-HJ-NP-Z]{4}){3})\b")


def test_a_recovery_shuts_the_replaced_super_admin_out(client, tenant, capsys):
    setup.on_startup()
    code, = _CODE.findall(capsys.readouterr().out)
    client.post("/api/v1/setup", json={"code": code, "email": "lost@pa.test"})
    client.post("/api/v1/account/link/complete",
                json={"token": link_token(sent_mail("lost@pa.test")[0]),
                      "password": "violet-harbor-ceramic-47"})
    old = {"Authorization": "Bearer " + client.post("/api/v1/auth/login", data={
        "username": "lost@pa.test", "password": "violet-harbor-ceramic-47"}).json()["access_token"]}
    assert client.get(_users_url(tenant), headers=old).status_code == 200
    admin_recovery.main([])
    code, = _CODE.findall(capsys.readouterr().out)
    client.post("/api/v1/setup", json={"code": code, "email": "new-owner@pa.test"})
    client.post("/api/v1/account/link/complete",
                json={"token": link_token(sent_mail("new-owner@pa.test")[0]),
                      "password": "copper-lantern-meadow-58"})
    assert client.get(_users_url(tenant), headers=old).status_code == 401
