"""
Invitations instead of temporary passwords (Phase 5b-1 task 6, decisions H and
N7): an administrator invites by email, the person chooses their own password
through the link; nothing ever shows or returns a password. An organisation
administrator manages operators and department viewers only - organisation
administrators are the super administrator's. Sign-in refuses invited and
disabled accounts exactly like a wrong password.
"""
import os

os.environ.setdefault("DATABASE_URL", "sqlite://")

import hashlib  # noqa: E402
from types import SimpleNamespace  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

import app.api.security as security  # noqa: E402
import app.db.base as base  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import models as m  # noqa: E402
from app.mail import mailer, outbox  # noqa: E402
from app.main import app  # noqa: E402
from app.tests.accounts import (  # noqa: E402
    PASSWORD,
    invited_at_once,
    link_token,
    login,
    login_with,
    make_user,
    own_code,
    sent_mail,
)

GOOD = "violet-harbor-ceramic-47"
LOGIN = "/api/v1/auth/login"


@pytest.fixture
def client(fresh_db, dev_mail):
    return TestClient(app)


def _db():
    return base.SessionLocal()


@pytest.fixture
def org(client):
    with _db() as db:
        tenant = m.Tenant(name="Northwind Traders")
        db.add(tenant)
        db.commit()
        tid = tenant.id
    admin = make_user(tid, "org_admin", email="boss@northwind.test")
    root = make_user(None, "super_admin", email="root@pa.test")
    return SimpleNamespace(
        tid=tid, url=f"/api/v1/tenants/{tid}/manage/users",
        admin={"Authorization": f"Bearer {login(client, admin)}"},
        root={"Authorization": f"Bearer {login(client, root)}"})


def _invite(client, org, email="ann@northwind.test", role="operator", who="admin", code=None, **extra):
    headers = getattr(org, who)
    return client.post(org.url, headers=headers,
                       json={"email": email, "role": role, "code": code or own_code(headers), **extra})


def _accept(client, email, password=GOOD):
    token = link_token(sent_mail(email)[0])
    r = client.post("/api/v1/account/link/complete", json={"token": token, "password": password})
    assert r.status_code == 200, r.text


def _user(email):
    with _db() as db:
        return db.query(m.User).filter_by(email=email).one_or_none()


def _audit(action):
    with _db() as db:
        return [(a.actor, a.detail) for a in db.query(m.AuditLog).filter_by(action=action)]


# --- the invitation ------------------------------------------------------------
def test_an_invited_person_chooses_their_own_password_and_can_then_sign_in(client, org):
    r = _invite(client, org, email="Ann@Northwind.test")
    assert r.status_code == 201
    body = r.json()
    assert (body["email"], body["role"], body["status"], body["confirmed"], body["outbox"]) == (
        "ann@northwind.test", "operator", "invited", False, True)
    assert "password" not in r.text
    mail, = sent_mail("ann@northwind.test")
    assert "Northwind Traders" in mail["body"] and "operator" in mail["body"]
    assert "https://console.example.test/#link=" in mail["body"]
    with _db() as db:
        link = db.query(m.AccountLink).one()
        assert link.purpose == m.LinkPurpose.invite and link.created_by == "boss@northwind.test"
        assert (link.expires_at - link.created_at).total_seconds() == 72 * 3600
    _accept(client, "ann@northwind.test")
    assert login_with(client, "ann@northwind.test", GOOD)
    assert _audit("invite_user") == [("boss@northwind.test",
                                      {"email": "ann@northwind.test", "role": "operator"})]


def test_the_list_shows_who_is_invited_and_who_is_active(client, org):
    _invite(client, org)
    rows = {u["email"]: (u["status"], u["confirmed"])
            for u in client.get(org.url, headers=org.admin).json()}
    assert rows == {"ann@northwind.test": ("invited", False),
                    "boss@northwind.test": ("active", True)}


@pytest.mark.parametrize(("extra", "status"), [
    ({"email": "not-an-address"}, 422), ({"email": "a@b.test\r\nBcc: c@d.test"}, 422),
    ({"role": "super_admin"}, 403), ({"role": "dept_viewer"}, 422),
    ({"email": "BOSS@northwind.test"}, 409), ({"email": "root@pa.test"}, 409),
    # longer than an address may be stored (218 characters, otherwise valid)
    ({"email": "a" * 60 + "@" + ".".join(["b" * 50] * 3) + ".test"}, 422),
])
def test_bad_invitations_create_nothing(client, org, extra, status):
    assert _invite(client, org, **extra).status_code == status
    with _db() as db:
        assert db.query(m.User).count() == 2 and db.query(m.AccountLink).count() == 0
    assert sent_mail() == []
    assert _audit("invite_user") == [] and _audit("invite_mail_failed") == []   # never begun


def test_a_department_viewer_is_invited_with_their_department(client, org):
    r = _invite(client, org, role="dept_viewer", department_scope="Finance")
    assert r.status_code == 201 and r.json()["department_scope"] == "Finance"


def test_an_operator_cannot_invite(client, org):
    op = make_user(org.tid, "operator", email="op@northwind.test")
    headers = {"Authorization": f"Bearer {login(client, op)}"}
    assert client.post(org.url, headers=headers,
                       json={"email": "x@northwind.test", "role": "operator",
                             "code": own_code(headers)}).status_code == 403


# --- N7: organisation administrators are the super administrator's -------------
def test_only_the_super_admin_invites_an_organisation_admin(client, org):
    assert _invite(client, org, email="a2@northwind.test", role="org_admin").status_code == 403
    assert _invite(client, org, email="a2@northwind.test", role="org_admin",
                   who="root").status_code == 201


def test_an_org_admin_cannot_promote_change_or_remove_an_org_admin(client, org):
    _invite(client, org, email="ann@northwind.test")
    _invite(client, org, email="a2@northwind.test", role="org_admin", who="root")
    ann, other_admin = _user("ann@northwind.test").id, _user("a2@northwind.test").id
    assert client.patch(f"{org.url}/{ann}", headers=org.admin,
                        json={"role": "org_admin"}).status_code == 403
    assert client.patch(f"{org.url}/{other_admin}", headers=org.admin,
                        json={"role": "operator"}).status_code == 403
    assert client.delete(f"{org.url}/{other_admin}", headers=org.admin).status_code == 403
    assert _user("a2@northwind.test").role == m.UserRole.org_admin
    # the super administrator may do all three
    assert client.patch(f"{org.url}/{ann}", headers=org.root,
                        json={"role": "org_admin", "code": own_code(org.root)}).status_code == 200
    assert client.patch(f"{org.url}/{other_admin}", headers=org.root,
                        json={"role": "operator"}).status_code == 200
    assert client.delete(f"{org.url}/{other_admin}", headers=org.root).status_code == 200


def test_an_org_admin_still_manages_operators_and_viewers(client, org):
    _invite(client, org)
    ann = _user("ann@northwind.test").id
    r = client.patch(f"{org.url}/{ann}", headers=org.admin,
                     json={"role": "dept_viewer", "department_scope": "IT"})
    assert r.status_code == 200 and r.json()["role"] == "dept_viewer"
    assert client.delete(f"{org.url}/{ann}", headers=org.admin).status_code == 200


def test_an_org_admin_cannot_demote_themselves_either(client, org):
    boss = _user("boss@northwind.test").id
    assert client.patch(f"{org.url}/{boss}", headers=org.admin,
                        json={"role": "operator"}).status_code == 403
    assert _user("boss@northwind.test").role == m.UserRole.org_admin


def test_a_viewer_needs_a_department(client, org):
    _invite(client, org)
    ann = _user("ann@northwind.test").id
    assert client.patch(f"{org.url}/{ann}", headers=org.admin,
                        json={"role": "dept_viewer"}).status_code == 422



@pytest.mark.parametrize("body", [
    {"role": "dept_viewer", "department_scope": ""},       # the old scope must not count
    {"role": "dept_viewer", "department_scope": "   "},
], ids=["blank", "spaces"])
def test_a_viewer_cannot_be_made_with_a_blank_department(client, org, body):
    """Review CR-M2 / SEC-L6: an empty department means "no filter" to the
    dashboards - a viewer must never end up without one."""
    _invite(client, org)
    ann = _user("ann@northwind.test").id
    assert client.patch(f"{org.url}/{ann}", headers=org.admin,
                        json={"department_scope": "Finance"}).status_code == 200
    assert client.patch(f"{org.url}/{ann}", headers=org.admin, json=body).status_code == 422
    assert (_user("ann@northwind.test").role, _user("ann@northwind.test").department_scope) == (
        m.UserRole.operator, "Finance")


@pytest.mark.parametrize("scope", ["", "  "])
def test_a_viewers_department_cannot_be_cleared(client, org, scope):
    _invite(client, org, role="dept_viewer", department_scope="Finance")
    ann = _user("ann@northwind.test").id
    assert client.patch(f"{org.url}/{ann}", headers=org.admin,
                        json={"department_scope": scope}).status_code == 422
    assert _user("ann@northwind.test").department_scope == "Finance"
    r = _invite(client, org, email="bea@northwind.test", role="dept_viewer", department_scope=scope)
    assert r.status_code == 422 and _user("bea@northwind.test") is None


def test_a_department_name_is_stored_without_stray_spaces_and_at_most_120_characters(client, org):
    _invite(client, org, role="dept_viewer", department_scope="  Finance ")
    ann = _user("ann@northwind.test")
    assert ann.department_scope == "Finance"
    assert client.patch(f"{org.url}/{ann.id}", headers=org.admin,
                        json={"department_scope": "F" * 121}).status_code == 422


def test_a_viewer_without_a_department_sees_nothing(client, org):
    """Fail closed: a viewer whose stored department is blank (made before
    this rule, or by hand) is refused everywhere instead of seeing every
    department."""
    viewer = make_user(org.tid, "dept_viewer", department_scope="Finance",
                       email="vic@northwind.test")
    headers = {"Authorization": f"Bearer {login(client, viewer)}"}
    summary = f"/api/v1/tenants/{org.tid}/dashboard/summary"
    assert client.get(summary, headers=headers).status_code == 200
    for blank in ("", "  ", None):
        with _db() as db:
            db.get(m.User, viewer["id"]).department_scope = blank
            db.commit()
        r = client.get(summary, headers=headers)
        assert r.status_code == 403, (blank, r.status_code)
        assert "department" in r.json()["detail"]


# --- sending ------------------------------------------------------------------
def _closed_smtp(monkeypatch):
    for name, value in (("SMTP_HOST", "127.0.0.1"), ("SMTP_PORT", 1), ("SMTP_TLS", "none"),
                        ("SMTP_FROM", "pa@northwind.test")):
        monkeypatch.setattr(settings, name, value)


def test_nothing_is_kept_when_the_invitation_cannot_be_sent(client, org, monkeypatch):
    _closed_smtp(monkeypatch)
    r = _invite(client, org)
    assert r.status_code == 502 and "invitation" in r.json()["detail"]
    assert _user("ann@northwind.test") is None
    assert _audit("invite_mail_failed") == [("boss@northwind.test", {"email": "ann@northwind.test"})]
    monkeypatch.setattr(settings, "ENV", "production")
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    assert _invite(client, org).status_code == 503


def _failing_save(monkeypatch, error):
    """The dev outbox write (the outermost I/O of a send) fails."""
    def save(msg):
        raise error
    monkeypatch.setattr(outbox, "save", save)


def test_nothing_is_kept_when_sending_fails_in_an_unexpected_way(client, org, monkeypatch):
    """Review SF-M2: only MailError was undone - any other failure (an outbox
    write error, a non-ASCII SMTP password) left the invited account behind,
    so a retry answered 409."""
    with monkeypatch.context() as failing:   # only the failure ends with it - not the test's outbox (FX115)
        _failing_save(failing, OSError("disk full"))
        r = _invite(TestClient(app, raise_server_exceptions=False), org)
    assert r.status_code == 500 and "could not be sent" in r.json()["detail"]
    assert "Nothing was created" in r.json()["detail"]
    assert _user("ann@northwind.test") is None
    assert _audit("invite_mail_failed") == [("boss@northwind.test", {"email": "ann@northwind.test"})]
    assert _invite(client, org).status_code == 201


def test_an_invitation_used_before_the_mail_server_reports_a_failure_is_kept(
        client, org, monkeypatch):
    """Review DB-L5: the mail left, the person set a password, THEN the mail
    server reported an error (e.g. at QUIT) - the undo must not delete the
    active account."""
    real_save = outbox.save

    def save(msg):
        real_save(msg)
        token = link_token({"body": msg.get_body().get_content()})
        assert client.post("/api/v1/account/link/complete",
                           json={"token": token, "password": GOOD}).status_code == 200
        raise mailer.MailDeliveryError("the server hung up after accepting the message")
    monkeypatch.setattr(outbox, "save", save)
    assert _invite(client, org).status_code == 201
    assert _user("ann@northwind.test").status == m.UserStatus.active
    assert _audit("invite_mail_failed") == []


def test_no_database_lock_is_held_while_the_invitation_is_sent(client, org, monkeypatch, fresh_db):
    other = create_engine(fresh_db.url, connect_args={"timeout": 0.2})
    real_save, seen, held = outbox.save, [], []

    def save(msg):
        with other.begin() as c:
            c.execute(text("UPDATE tenants SET name = name"))
            seen.append(c.execute(text("SELECT count(*) FROM users")).scalar())
        held.append(fresh_db.pool.checkedout())       # the request holds no connection
        return real_save(msg)
    monkeypatch.setattr(outbox, "save", save)
    try:
        assert _invite(client, org).status_code == 201
    finally:
        other.dispose()
    assert seen == [3] and held == [0]


def test_resending_sends_a_new_link_and_ends_the_old_one(client, org):
    _invite(client, org)
    ann = _user("ann@northwind.test").id
    first = link_token(sent_mail("ann@northwind.test")[0])
    r = client.post(f"{org.url}/{ann}/resend-invite", headers=org.admin)
    assert (r.status_code, r.json()) == (200, {"sent_to": "ann@northwind.test", "outbox": True})
    second = link_token(sent_mail("ann@northwind.test")[0])            # newest first
    assert second != first
    assert client.post("/api/v1/account/link/inspect", json={"token": first}).status_code == 400
    assert client.post("/api/v1/account/link/inspect", json={"token": second}).status_code == 200
    assert _audit("resend_invite") == [("boss@northwind.test", {"email": "ann@northwind.test"})]


def test_a_failed_resend_leaves_the_earlier_invitation_working(client, org, monkeypatch):
    _invite(client, org)
    ann = _user("ann@northwind.test").id
    first = link_token(sent_mail("ann@northwind.test")[0])
    _closed_smtp(monkeypatch)
    r = client.post(f"{org.url}/{ann}/resend-invite", headers=org.admin)
    assert r.status_code == 502 and "earlier invitation still works" in r.json()["detail"]
    assert client.post("/api/v1/account/link/inspect", json={"token": first}).status_code == 200
    with _db() as db:
        assert db.query(m.AccountLink).filter(m.AccountLink.revoked_at.is_(None)).count() == 1
    # review CR-L5: the audit trail says the resend failed, not only that it began
    assert _audit("resend_invite_mail_failed") == [
        ("boss@northwind.test", {"email": "ann@northwind.test"})]


def test_two_overlapping_resends_leave_a_working_invitation(client, org, monkeypatch):
    """Review DB-M2: each resend ended every link but its own after sending,
    so two resends in flight at once (a double click) ended each other's."""
    _invite(client, org)
    url = f"{org.url}/{_user('ann@northwind.test').id}/resend-invite"
    real_save, calls = outbox.save, []

    def save(msg):
        calls.append(msg)
        if len(calls) == 1:          # the first resend is still sending: a second one runs
            assert client.post(url, headers=org.admin).status_code == 200
        return real_save(msg)

    monkeypatch.setattr(outbox, "save", save)
    assert client.post(url, headers=org.admin).status_code == 200
    assert len(calls) == 2
    # the second resend's link is the newest: it always works (the first may
    # work too when both got the same clock tick - never neither)
    newest = link_token({"body": calls[1].get_body().get_content()})
    assert client.post("/api/v1/account/link/inspect", json={"token": newest}).status_code == 200


def test_a_resend_that_fails_unexpectedly_takes_its_link_back(client, org, monkeypatch):
    _invite(client, org)
    ann = _user("ann@northwind.test").id
    first = link_token(sent_mail("ann@northwind.test")[0])
    _failing_save(monkeypatch, OSError("disk full"))
    r = TestClient(app, raise_server_exceptions=False).post(
        f"{org.url}/{ann}/resend-invite", headers=org.admin)
    assert r.status_code == 500 and "earlier invitation still works" in r.json()["detail"]
    with _db() as db:
        assert db.query(m.AccountLink).count() == 1                  # only the first one
    assert client.post("/api/v1/account/link/inspect", json={"token": first}).status_code == 200
    assert _audit("resend_invite_mail_failed") == [
        ("boss@northwind.test", {"email": "ann@northwind.test"})]


def test_an_active_account_gets_no_invitation(client, org):
    boss = _user("boss@northwind.test").id
    assert client.post(f"{org.url}/{boss}/resend-invite", headers=org.root).status_code == 409


def test_an_org_admin_cannot_resend_an_org_admins_invitation(client, org):
    _invite(client, org, email="a2@northwind.test", role="org_admin", who="root")
    other_admin = _user("a2@northwind.test").id
    assert client.post(f"{org.url}/{other_admin}/resend-invite",
                       headers=org.admin).status_code == 403


def test_removing_an_invited_person_ends_their_link(client, org):
    _invite(client, org)
    token = link_token(sent_mail("ann@northwind.test")[0])
    assert client.delete(f"{org.url}/{_user('ann@northwind.test').id}",
                         headers=org.admin).status_code == 200
    assert client.post("/api/v1/account/link/inspect", json={"token": token}).status_code == 400


# --- sign-in --------------------------------------------------------------------
def test_invited_disabled_unknown_and_wrong_get_the_same_answer_at_the_same_cost(
        client, org, monkeypatch):
    _invite(client, org)                                   # invited: no password at all
    with _db() as db:
        disabled = db.query(m.User).filter_by(email="boss@northwind.test").one()
        disabled.status = m.UserStatus.disabled            # its password is still right
        db.commit()
    make_user(org.tid, "operator", email="op@northwind.test")
    real, calls = hashlib.pbkdf2_hmac, []

    def counted(*a, **kw):
        calls.append(1)
        return real(*a, **kw)
    monkeypatch.setattr(security.hashlib, "pbkdf2_hmac", counted)
    answers = set()
    for email, password in (("ann@northwind.test", GOOD), ("boss@northwind.test", PASSWORD),
                            ("nobody@northwind.test", PASSWORD),
                            ("op@northwind.test", "wrong-" + GOOD)):
        calls.clear()
        r = client.post(LOGIN, data={"username": email, "password": password})
        answers.add((r.status_code, r.text, len(calls)))
    assert answers == {(401, '{"detail":"incorrect email or password"}', 1)}


def test_sign_in_ignores_the_case_of_the_address_and_normalises_the_password(client, org):
    _invite(client, org)
    _accept(client, "ann@northwind.test")
    fullwidth = "".join(chr(ord(c) + 0xFEE0) for c in "violet") + "-harbor-ceramic-47"
    assert login_with(client, "ANN@northwind.TEST", GOOD)
    assert login_with(client, "ann@northwind.test", fullwidth)


def test_an_address_taken_at_the_same_moment_is_refused_cleanly(client, org, monkeypatch):
    """Review DB-M4: two invitations of one address at once - even in a
    different case - leave ONE account, and the loser gets 409, not a 500 -
    and has not used up a code. (On Postgres: test_postgres.py.)"""
    answers = invited_at_once(org.tid, [(org.admin, "ann@northwind.test"), (org.root, "Ann@Northwind.test")],
                              monkeypatch)
    assert sorted(status for status, _ in answers) == [201, 409]
    with _db() as db:
        assert [u.email for u in db.query(m.User).filter(m.User.email.ilike("ann@%"))] == [
            "ann@northwind.test"]
    assert len(sent_mail()) == 1
    [(who, code)] = [(who, code) for who, (status, code) in zip(("admin", "root"), answers, strict=True)
                     if status == 409]
    assert _invite(client, org, who=who, email="bea@northwind.test", code=code).status_code == 201


def test_changing_or_removing_an_account_says_who_and_what_in_the_audit_log(client, org):
    """The audit rows held only the account's id - once it was removed, nobody
    could tell whose account it had been, and a change did not say what
    changed (found in the 5b-1 preview walk)."""
    _invite(client, org)
    ann = _user("ann@northwind.test").id
    client.patch(f"{org.url}/{ann}", headers=org.admin,
                 json={"role": "dept_viewer", "department_scope": "Finance"})
    client.patch(f"{org.url}/{ann}", headers=org.admin, json={"department_scope": "Finance"})
    assert _audit("update_user") == [
        ("boss@northwind.test", {"id": ann, "email": "ann@northwind.test",
                                 "role": ["operator", "dept_viewer"],
                                 "department_scope": [None, "Finance"]}),
        ("boss@northwind.test", {"id": ann, "email": "ann@northwind.test"}),   # nothing changed
    ]
    client.delete(f"{org.url}/{ann}", headers=org.admin)
    assert _audit("delete_user") == [
        ("boss@northwind.test", {"id": ann, "email": "ann@northwind.test", "role": "dept_viewer",
                                 "status": "invited"})]
