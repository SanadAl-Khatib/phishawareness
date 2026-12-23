"""
Password resets without temporary passwords (Phase 5b-1 task 7): an
administrator sends a 1-hour reset link (N7 applies); anyone can ask for one
at "Forgot password?" and always gets the same answer - a real, active
account is emailed a link (at most 3 an hour), nothing else happens, and
nothing about the answer says which it was.
"""
import os

os.environ.setdefault("DATABASE_URL", "sqlite://")

import threading  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402
from types import SimpleNamespace  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

import app.db.base as base  # noqa: E402
from app.api import routes_account  # noqa: E402
from app.api.security import RESET_BY_OWNER  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import models as m  # noqa: E402
from app.mail import mailer, outbox  # noqa: E402
from app.main import app  # noqa: E402
from app.tests.accounts import (  # noqa: E402
    PASSWORD,
    link_token,
    login,
    login_with,
    make_user,
    own_code,
    sent_mail,
)

GOOD = "violet-harbor-ceramic-47"
FORGOT = "/api/v1/account/forgot"
# N120: how a reset email closes for an account whose password is set aside ("This wasn't me")
SET_ASIDE = "Your old password no longer works. Use the link above to choose a new one."
STAYS = "If you did not ask for this, ignore this email: your password stays as it is."
# an administrator's reset, the password still working: the owner did not ask (Gate 2, J1 - N177)
ADMIN_STAYS = ("The link works once. If you did not expect this, you can ignore this email: your password "
               "stays as it is. Ask your administrator if you are unsure.")
# the opening by cause (Gate 2, G2-F 4)
ASKED = "Hello,\n\nSomeone asked to reset the password of your PhishAwareness account.\n\n"
BY_ADMIN = ("Hello,\n\nAn administrator asked for a link to reset the password of your PhishAwareness "
            "account.\n\n")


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
    op = make_user(tid, "operator", email="op@northwind.test")
    return SimpleNamespace(
        tid=tid, url=f"/api/v1/tenants/{tid}/manage/users", op=op,
        admin={"Authorization": f"Bearer {login(client, admin)}"},
        root={"Authorization": f"Bearer {login(client, root)}"},
        admin_id=admin["id"])


def _complete(client, token, password=GOOD):
    return client.post("/api/v1/account/link/complete", json={"token": token, "password": password})


def _closed_smtp(monkeypatch):
    for name, value in (("SMTP_HOST", "127.0.0.1"), ("SMTP_PORT", 1), ("SMTP_TLS", "none"),
                        ("SMTP_FROM", "pa@northwind.test")):
        monkeypatch.setattr(settings, name, value)


def _set_aside(user_id):
    """As "This wasn't me" leaves an account (Phase 7a, N9): no working password."""
    with _db() as db:
        db.get(m.User, user_id).password_hash = RESET_BY_OWNER
        db.commit()


def _audit(action):
    with _db() as db:
        return [(a.actor, a.detail) for a in db.query(m.AuditLog).filter_by(action=action)]


# --- an administrator sends a reset link -----------------------------------------
def test_an_admin_sends_a_reset_link_and_the_old_password_works_until_it_is_used(client, org):
    r = client.post(f"{org.url}/{org.op['id']}/reset-password", headers=org.admin)
    assert (r.status_code, r.json()) == (200, {"sent_to": "op@northwind.test", "outbox": True})
    mail, = sent_mail("op@northwind.test")
    token = link_token(mail)
    with _db() as db:
        link = db.query(m.AccountLink).one()
        assert link.purpose == m.LinkPurpose.reset and link.created_by == "boss@northwind.test"
        assert (link.expires_at - link.created_at).total_seconds() == 3600
    assert login_with(client, "op@northwind.test", PASSWORD)          # still works
    assert _complete(client, token).status_code == 200
    assert login_with(client, "op@northwind.test", GOOD)
    bad = client.post("/api/v1/auth/login", data={"username": "op@northwind.test",
                                                  "password": PASSWORD})
    assert bad.status_code == 401
    assert _audit("send_reset_link") == [("boss@northwind.test", {"email": "op@northwind.test"})]


def test_only_a_set_up_active_account_gets_a_reset_link(client, org):
    client.post(org.url, headers=org.admin, json={"email": "new@northwind.test", "role": "operator",
                                                       "code": own_code(org.admin)})
    with _db() as db:
        invited = db.query(m.User).filter_by(email="new@northwind.test").one().id
        db.get(m.User, org.op["id"]).status = m.UserStatus.disabled
        db.commit()
    assert client.post(f"{org.url}/{invited}/reset-password", headers=org.admin).status_code == 409
    assert client.post(f"{org.url}/{org.op['id']}/reset-password",
                       headers=org.admin).status_code == 409


def test_an_org_admin_cannot_reset_an_org_admin_but_the_super_admin_can(client, org):
    other = make_user(org.tid, "org_admin", email="a2@northwind.test")
    assert client.post(f"{org.url}/{other['id']}/reset-password",
                       headers=org.admin).status_code == 403
    assert client.post(f"{org.url}/{other['id']}/reset-password",
                       headers=org.root).status_code == 200


def test_an_operator_cannot_send_reset_links(client, org):
    headers = {"Authorization": f"Bearer {login(client, org.op)}"}
    assert client.post(f"{org.url}/{org.op['id']}/reset-password",
                       headers=headers).status_code == 403


def test_a_failed_reset_email_leaves_the_earlier_link_working(client, org, monkeypatch):
    client.post(f"{org.url}/{org.op['id']}/reset-password", headers=org.admin)
    first = link_token(sent_mail("op@northwind.test")[0])
    _closed_smtp(monkeypatch)
    r = client.post(f"{org.url}/{org.op['id']}/reset-password", headers=org.admin)
    assert r.status_code == 502 and "earlier reset link" in r.json()["detail"]
    with _db() as db:
        assert db.query(m.AccountLink).count() == 1                    # the failed one is gone
    assert [a[:2] for a in _audit("reset_mail_failed")] == [("boss@northwind.test",
                                                             {"email": "op@northwind.test"})]
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    assert _complete(client, first).status_code == 200


def test_a_reset_link_used_before_the_failure_report_is_kept(client, org, monkeypatch):
    real_save = outbox.save

    def save(msg):
        real_save(msg)
        token = link_token({"body": msg.get_body().get_content()})
        assert _complete(client, token).status_code == 200
        raise mailer.MailDeliveryError("the server hung up after accepting the message")
    monkeypatch.setattr(outbox, "save", save)
    r = client.post(f"{org.url}/{org.op['id']}/reset-password", headers=org.admin)
    assert r.status_code == 200
    assert _audit("reset_mail_failed") == []
    assert login_with(client, "op@northwind.test", GOOD)


def test_a_second_reset_link_ends_the_first(client, org):
    client.post(f"{org.url}/{org.op['id']}/reset-password", headers=org.admin)
    first = link_token(sent_mail("op@northwind.test")[0])
    client.post(f"{org.url}/{org.op['id']}/reset-password", headers=org.admin)
    assert _complete(client, first).status_code == 400


def test_no_connection_is_held_while_the_reset_email_is_sent(client, org, monkeypatch, fresh_db):
    real_save, held = outbox.save, []

    def save(msg):
        held.append(fresh_db.pool.checkedout())
        return real_save(msg)
    monkeypatch.setattr(outbox, "save", save)
    assert client.post(f"{org.url}/{org.op['id']}/reset-password",
                       headers=org.admin).status_code == 200
    assert held == [0]


def test_an_admins_reset_email_says_so_when_the_old_password_no_longer_works(client, org):
    """N120 (the 7a browser check's D1): an account set aside by "This wasn't me" has no working
    password - its reset email must not say the password stays as it is; another account's
    email stays as it was."""
    other = make_user(org.tid, "operator", email="op2@northwind.test")
    _set_aside(org.op["id"])
    for who in (org.op["id"], other["id"]):
        assert client.post(f"{org.url}/{who}/reset-password", headers=org.admin).status_code == 200
    [aside] = sent_mail("op@northwind.test")
    [normal] = sent_mail("op2@northwind.test")
    assert SET_ASIDE in aside["body"] and "ignore this email" not in aside["body"]
    assert "Ask your administrator" not in aside["body"]
    # J1 (N177): the owner did not ask - an administrator did
    assert ADMIN_STAYS in normal["body"] and SET_ASIDE not in normal["body"]
    assert "did not ask" not in normal["body"]
    assert aside["body"].startswith(BY_ADMIN) and normal["body"].startswith(BY_ADMIN)      # G2-F 4


# --- "Forgot password?" --------------------------------------------------------
def _forgot(client, email):
    r = client.post(FORGOT, json={"email": email})
    assert mailer.wait_until_sent(10)
    return r


def test_forgot_emails_a_reset_link_to_an_active_account(client, org):
    r = _forgot(client, "OP@northwind.test ")
    assert (r.status_code, r.json()) == (202, {"message": routes_account.FORGOT_ANSWER})
    mail, = sent_mail("op@northwind.test")
    assert _complete(client, link_token(mail)).status_code == 200
    assert login_with(client, "op@northwind.test", GOOD)
    with _db() as db:
        assert db.query(m.AccountLink).one().created_by == "self-service"


def test_forgot_answers_the_same_whatever_the_address(client, org):
    client.post(org.url, headers=org.admin, json={"email": "new@northwind.test", "role": "operator",
                                                       "code": own_code(org.admin)})
    with _db() as db:
        db.get(m.User, org.admin_id).status = m.UserStatus.disabled
        db.commit()
    before = len(sent_mail())
    answers = set()
    for email in ("nobody@northwind.test", "new@northwind.test", "boss@northwind.test",
                  "not an address", "op@northwind.test"):
        r = _forgot(client, email)
        answers.add((r.status_code, r.text))
    assert len(answers) == 1
    new = sent_mail()[: len(sent_mail()) - before]
    assert [msg["to"] for msg in new] == ["op@northwind.test"]        # only the active account


def test_forgot_sends_at_most_three_links_an_hour(client, org):
    for _ in range(5):
        assert _forgot(client, "op@northwind.test").status_code == 202
    assert len(sent_mail("op@northwind.test")) == 3


def test_forgot_hides_a_stored_address_the_mailer_refuses(client, org):
    with _db() as db:                      # a legacy row the strict check would refuse
        db.execute(text("UPDATE users SET email = :e WHERE id = :i"),
                   {"e": "op?x@northwind.test", "i": org.op["id"]})
        db.commit()
    r = _forgot(client, "op?x@northwind.test")
    assert (r.status_code, r.json()) == (202, {"message": routes_account.FORGOT_ANSWER})
    assert sent_mail() == []
    with _db() as db:
        assert db.query(m.AccountLink).count() == 0               # nothing left behind


def test_forgot_never_reaches_an_account_whose_password_was_locked(client, org):
    """Review CR-M1 backstop: a hash that is not a password (an earlier
    downgrade locked the account) never gets a reset link, even if the
    account somehow reads as active."""
    with _db() as db:
        db.execute(text("UPDATE users SET password_hash = '!locked-by-downgrade' WHERE id = :i"),
                   {"i": org.op["id"]})
        db.commit()
    r = _forgot(client, "op@northwind.test")
    assert (r.status_code, r.json()) == (202, {"message": routes_account.FORGOT_ANSWER})
    assert sent_mail() == []
    with _db() as db:
        assert db.query(m.AccountLink).count() == 0


def test_forgot_says_so_when_the_old_password_no_longer_works(client, org):
    """N120: "Forgot password?" serves an account set aside by "This wasn't me" (N42) - its
    email must not say the password stays as it is; another account's email stays as it was."""
    make_user(org.tid, "operator", email="op2@northwind.test")
    _set_aside(org.op["id"])
    assert _forgot(client, "op@northwind.test").status_code == 202
    assert _forgot(client, "op2@northwind.test").status_code == 202
    [aside] = sent_mail("op@northwind.test")
    [normal] = sent_mail("op2@northwind.test")
    assert SET_ASIDE in aside["body"] and "ignore this email" not in aside["body"]
    assert STAYS in normal["body"] and SET_ASIDE not in normal["body"]
    assert aside["body"].startswith(ASKED) and normal["body"].startswith(ASKED)            # G2-F 4


def test_forgot_leaves_a_reset_link_an_admin_sent_working(client, org):
    """Review SF-M3 / SEC-L7: anyone who knows the address could end the link
    an administrator had just sent (forgot's own email goes in the background
    and may never arrive)."""
    client.post(f"{org.url}/{org.op['id']}/reset-password", headers=org.admin)
    admin_link = link_token(sent_mail("op@northwind.test")[0])
    assert _forgot(client, "op@northwind.test").status_code == 202
    assert _complete(client, admin_link).status_code == 200


def test_forgot_skips_an_address_that_was_never_confirmed(client, org):
    """Review SEC-L4: an account made before invitations (confirmed_at NULL)
    kept an address nobody ever checked - a typo or a placeholder at a domain
    someone else controls. Self-service would mail THAT mailbox a working
    reset link; an administrator, who can see the address, still can."""
    with _db() as db:
        db.get(m.User, org.op["id"]).confirmed_at = None
        db.commit()
    r = _forgot(client, "op@northwind.test")
    assert (r.status_code, r.json()) == (202, {"message": routes_account.FORGOT_ANSWER})
    assert sent_mail() == []
    with _db() as db:
        assert db.query(m.AccountLink).count() == 0
    assert client.post(f"{org.url}/{org.op['id']}/reset-password",
                       headers=org.admin).status_code == 200
    assert len(sent_mail("op@northwind.test")) == 1
    assert _complete(client, link_token(sent_mail("op@northwind.test")[0])).status_code == 200
    with _db() as db:
        assert db.get(m.User, org.op["id"]).confirmed_at is not None   # the link confirmed it


def test_forgot_answers_the_same_when_mail_cannot_be_sent(client, org, monkeypatch):
    _closed_smtp(monkeypatch)
    r = _forgot(client, "op@northwind.test")
    assert (r.status_code, r.json()) == (202, {"message": routes_account.FORGOT_ANSWER})


def test_links_an_admin_sent_do_not_count_against_the_hourly_limit(client, org):
    for _ in range(3):
        client.post(f"{org.url}/{org.op['id']}/reset-password", headers=org.admin)
    before = len(sent_mail("op@northwind.test"))
    _forgot(client, "op@northwind.test")
    assert len(sent_mail("op@northwind.test")) == before + 1


def test_the_hourly_limit_forgets_links_older_than_an_hour(client, org):
    for _ in range(3):
        _forgot(client, "op@northwind.test")
    with _db() as db:
        db.execute(text("UPDATE account_links SET created_at = :t"),
                   {"t": datetime.now(timezone.utc) - timedelta(minutes=61)})
        db.commit()
    _forgot(client, "op@northwind.test")
    assert len(sent_mail("op@northwind.test")) == 4


def test_an_unexpected_failure_still_gets_the_same_answer_and_is_logged(client, org, monkeypatch):
    logged = []
    monkeypatch.setattr(routes_account.log, "exception",
                        lambda *a, **kw: logged.append(a[0] % a[1:]))

    def broken(*a, **kw):
        raise RuntimeError("database went away")
    monkeypatch.setattr(routes_account.links, "issue", broken)
    r = _forgot(client, "op@northwind.test")
    assert (r.status_code, r.json()) == (202, {"message": routes_account.FORGOT_ANSWER})
    # review SF-L6: which request failed - masked like every other log line
    assert logged == ["forgot password: a reset link for o***@northwind.test could not be prepared"]


def test_forgot_never_waits_for_the_mail_server(client, org, monkeypatch):
    real_save, senders = outbox.save, []

    def save(msg):
        senders.append(threading.current_thread().name)
        return real_save(msg)
    monkeypatch.setattr(outbox, "save", save)
    _forgot(client, "op@northwind.test")
    assert senders == ["mail-sender"]           # the background sender, not the request


def test_simultaneous_forgot_requests_are_counted_one_after_another(client, org, monkeypatch):
    """Review DB-L9: the hourly count was read before anything was written, so
    requests arriving together each saw fewer than three - each sent a link."""
    from app.tests.accounts import forgot_at_once, slow_link_issue
    slow_link_issue(monkeypatch)
    assert forgot_at_once("op@northwind.test") == [202] * 6
    with _db() as db:
        assert db.query(m.AccountLink).filter_by(
            created_by="self-service").count() == routes_account.FORGOT_PER_HOUR


def test_a_failure_log_never_carries_what_a_stranger_typed(client, org, monkeypatch):
    """Focused review L2: the failure line showed the typed address masked -
    but the mask keeps everything after the last "@", line breaks included,
    so anyone could write a forged line into the log."""
    logged = []
    monkeypatch.setattr(routes_account.log, "exception",
                        lambda *a, **kw: logged.append(a[0] % a[1:]))

    def locked(*a, **kw):                  # an import holds the database: the write times out
        raise RuntimeError("database is locked")
    monkeypatch.setattr(routes_account, "_hold", locked)
    typed = "x@evil.test\n2026-09-28 12:00:00 ERROR phishawareness: forged line"
    assert _forgot(client, typed).status_code == 202
    assert _forgot(client, "op@northwind.test").status_code == 202
    assert logged == [
        "forgot password: a reset link for an address that is not valid could not be prepared",
        "forgot password: a reset link for o***@northwind.test could not be prepared"]
