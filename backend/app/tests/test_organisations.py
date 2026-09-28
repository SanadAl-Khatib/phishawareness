"""
Organisations (Phase 5b-1 task 8, audit N6, decision G, Gate 1 Q1): the super
administrator lists organisations and creates one together with the
invitation of its first organisation administrator - one unit: if the email
cannot be sent, nothing is kept. Whenever the super administrator opens an
organisation's data, that organisation's audit log says so (at most once
per 30 minutes per organisation) - written by the server on the way in, so
no client can skip it.
"""
import os

os.environ.setdefault("DATABASE_URL", "sqlite://")

from datetime import datetime, timedelta, timezone  # noqa: E402
from types import SimpleNamespace  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

import app.db.base as base  # noqa: E402
from app.accounts import oversight  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import models as m  # noqa: E402
from app.mail import outbox  # noqa: E402
from app.main import app  # noqa: E402
from app.tests.accounts import link_token, login, login_with, make_user, sent_mail  # noqa: E402

GOOD = "violet-harbor-ceramic-47"
ORGS = "/api/v1/organisations"


@pytest.fixture
def client(fresh_db, dev_mail):
    return TestClient(app)


def _db():
    return base.SessionLocal()


@pytest.fixture
def root(client):
    user = make_user(None, "super_admin", email="root@pa.test")
    return SimpleNamespace(user=user, h={"Authorization": f"Bearer {login(client, user)}"})


def _create(client, root, name="Northwind Traders", email="boss@northwind.test"):
    return client.post(ORGS, headers=root.h, json={"name": name, "admin_email": email})


def _tenants():
    with _db() as db:
        return sorted(t.name for t in db.query(m.Tenant))


def _audit(action, tenant_id=None):
    with _db() as db:
        q = db.query(m.AuditLog).filter_by(action=action)
        if tenant_id:
            q = q.filter_by(tenant_id=tenant_id)
        return [(a.tenant_id, a.actor, a.detail) for a in q.order_by(m.AuditLog.created_at)]


# --- creating and listing ------------------------------------------------------
def test_the_super_admin_creates_an_organisation_with_its_first_admin(client, root):
    r = _create(client, root)
    assert r.status_code == 201
    body = r.json()
    assert (body["name"], body["users"], body["invited"], body["employees"], body["outbox"]) == (
        "Northwind Traders", 0, 1, 0, True)
    with _db() as db:
        admin = db.query(m.User).filter_by(email="boss@northwind.test").one()
        assert (admin.tenant_id, admin.role, admin.status) == (
            body["id"], m.UserRole.org_admin, m.UserStatus.invited)
    mail, = sent_mail("boss@northwind.test")
    assert "Northwind Traders" in mail["body"] and "organisation administrator" in mail["body"]
    r = client.post("/api/v1/account/link/complete",
                    json={"token": link_token(mail), "password": GOOD})
    assert r.status_code == 200
    boss = {"Authorization": f"Bearer {login_with(client, 'boss@northwind.test', GOOD)}"}
    assert client.get(f"/api/v1/tenants/{body['id']}/manage/users", headers=boss).status_code == 200
    assert _audit("create_organisation") == [
        (body["id"], "root@pa.test", {"name": "Northwind Traders",
                                     "admin_email": "boss@northwind.test"})]


def test_the_list_counts_people_and_accounts(client, root):
    tid = _create(client, root).json()["id"]
    with _db() as db:
        db.add(m.Employee(tenant_id=tid, full_name="Ann", email="ann@northwind.test",
                          department="IT", job_title="Dev"))
        db.add(m.Employee(tenant_id=tid, full_name="Gone", email="gone@northwind.test",
                          department="IT", job_title="Dev", active=False))   # has left
        db.commit()
    make_user(tid, "operator", email="op@northwind.test")
    listed = client.get(ORGS, headers=root.h).json()
    assert [(o["name"], o["users"], o["invited"], o["employees"]) for o in listed] == [
        ("Northwind Traders", 1, 1, 1)]


@pytest.mark.parametrize(("name", "email", "status"), [
    ("", "boss@northwind.test", 422), ("   ", "boss@northwind.test", 422),
    ("Bad" + chr(7) + "Name", "boss@northwind.test", 422), ("x" * 201, "boss@northwind.test", 422),
    ("Fine Name", "not-an-address", 422), ("Fine Name", "root@pa.test", 409),
])
def test_a_bad_organisation_creates_nothing(client, root, name, email, status):
    assert _create(client, root, name, email).status_code == status
    assert _tenants() == [] and sent_mail() == []
    assert _audit("create_organisation") == [] and _audit("organisation_mail_failed") == []


def test_two_organisations_cannot_share_a_name(client, root):
    _create(client, root)
    assert _create(client, root, "  northwind TRADERS ", "other@northwind.test").status_code == 409
    assert _tenants() == ["Northwind Traders"]


def test_only_the_super_admin_manages_organisations(client, root):
    tid = _create(client, root).json()["id"]
    boss = make_user(tid, "org_admin", email="boss2@northwind.test")
    h = {"Authorization": f"Bearer {login(client, boss)}"}
    assert client.get(ORGS, headers=h).status_code == 403
    assert client.post(ORGS, headers=h, json={"name": "X", "admin_email": "x@x.test"}).status_code == 403
    assert TestClient(app).get(ORGS).status_code == 401           # no session at all


def test_nothing_is_kept_when_the_invitation_cannot_be_sent(client, root, monkeypatch):
    for name, value in (("SMTP_HOST", "127.0.0.1"), ("SMTP_PORT", 1), ("SMTP_TLS", "none"),
                        ("SMTP_FROM", "pa@pa.test")):
        monkeypatch.setattr(settings, name, value)
    r = _create(client, root)
    assert r.status_code == 502 and "Nothing was created" in r.json()["detail"]
    assert _tenants() == []
    with _db() as db:
        assert db.query(m.User).count() == 1                     # only the super admin
    assert _audit("organisation_mail_failed") == [
        (None, "root@pa.test", {"name": "Northwind Traders", "admin_email": "boss@northwind.test"})]


def test_nothing_is_kept_when_sending_fails_in_an_unexpected_way(client, root, monkeypatch):
    def save(msg):
        raise OSError("disk full")
    monkeypatch.setattr(outbox, "save", save)
    r = TestClient(app, raise_server_exceptions=False).post(
        ORGS, headers=root.h, json={"name": "Northwind Traders", "admin_email": "boss@northwind.test"})
    assert r.status_code == 500 and "Nothing was created" in r.json()["detail"]
    assert _tenants() == []
    monkeypatch.undo()
    assert _create(client, root).status_code == 201


def test_a_failed_undo_is_reported_and_logged(client, root, monkeypatch):
    """If what was saved cannot be taken back (something was added to the new
    organisation meanwhile), the answer and the log say so - no bare 500."""
    from app.api import mail_errors
    logged = []
    monkeypatch.setattr(mail_errors.log, "exception", lambda *a, **k: logged.append(a))

    def save(msg):
        with _db() as db:                      # someone adds a person to the new organisation
            tenant = db.query(m.Tenant).one()
            db.add(m.Employee(tenant_id=tenant.id, email="p@northwind.test", full_name="P",
                              department="Sales", job_title="Clerk"))
            db.commit()
        raise OSError("disk full")
    monkeypatch.setattr(outbox, "save", save)
    r = TestClient(app, raise_server_exceptions=False).post(
        ORGS, headers=root.h, json={"name": "Northwind Traders", "admin_email": "boss@northwind.test"})
    assert r.status_code == 500 and "could not be taken back" in r.json()["detail"]
    with _db() as db:
        tenant_id = db.query(m.Tenant.id).scalar()
    assert _tenants() == ["Northwind Traders"]
    assert logged and f"organisation {tenant_id}" in str(logged[0])    # names what is left


def _used_then_failed(client, monkeypatch, password):
    """The mail server accepts the message, the person uses the link, THEN
    the server reports an error (review DB-L5)."""
    from app.mail import mailer
    real_save = outbox.save

    def save(msg):
        real_save(msg)
        token = link_token({"body": msg.get_body().get_content()})
        assert client.post("/api/v1/account/link/complete",
                           json={"token": token, "password": password}).status_code == 200
        raise mailer.MailDeliveryError("the server hung up after accepting the message")
    monkeypatch.setattr(outbox, "save", save)


def test_an_organisation_whose_admin_set_up_before_the_failure_report_is_kept(
        client, root, monkeypatch):
    _used_then_failed(client, monkeypatch, "violet-harbor-ceramic-47")
    assert _create(client, root).status_code == 201
    assert _tenants() == ["Northwind Traders"]
    assert _audit("organisation_mail_failed") == []


def test_no_connection_is_held_while_the_invitation_is_sent(client, root, monkeypatch, fresh_db):
    real_save, held = outbox.save, []

    def save(msg):
        held.append(fresh_db.pool.checkedout())
        return real_save(msg)
    monkeypatch.setattr(outbox, "save", save)
    assert _create(client, root).status_code == 201
    assert held == [0]


# --- Q1: opening an organisation is on its record ----------------------------------
def test_opening_an_organisation_is_written_to_its_audit_log_once_per_half_hour(client, root):
    tid = _create(client, root).json()["id"]
    other = _create(client, root, "Contoso", "boss@contoso.test").json()["id"]
    for _ in range(3):
        assert client.get(f"/api/v1/tenants/{tid}/manage/users", headers=root.h).status_code == 200
    opened = _audit(oversight.OPENED, tid)
    assert opened == [(tid, "root@pa.test", {"super_admin_id": root.user["id"]})]
    assert _audit(oversight.OPENED, other) == []                   # only the one opened
    with _db() as db:                                              # half an hour later
        db.execute(text("UPDATE audit_log SET created_at = :t WHERE action = :a"),
                   {"t": datetime.now(timezone.utc) - timedelta(minutes=31), "a": oversight.OPENED})
        db.commit()
    client.get(f"/api/v1/tenants/{tid}/manage/users", headers=root.h)
    assert len(_audit(oversight.OPENED, tid)) == 2


def test_an_organisations_own_people_are_not_noted(client, root):
    tid = _create(client, root).json()["id"]
    boss = make_user(tid, "org_admin", email="boss2@northwind.test")
    h = {"Authorization": f"Bearer {login(client, boss)}"}
    client.get(f"/api/v1/tenants/{tid}/manage/users", headers=h)
    assert _audit(oversight.OPENED) == []


def test_a_made_up_organisation_is_not_noted(client, root):
    r = client.get("/api/v1/tenants/no-such-tenant/manage/users", headers=root.h)
    assert r.status_code == 404
    assert _audit(oversight.OPENED) == []


def test_listing_organisations_opens_none_of_them(client, root):
    _create(client, root)
    client.get(ORGS, headers=root.h)
    assert _audit(oversight.OPENED) == []
