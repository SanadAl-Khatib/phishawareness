"""Employee sign-in by account state (Phase 5c, Gate 1 Q1).

An account made before 5c never proved its address - whoever signed up
chose it (audit H3). At its next CORRECT sign-in it gets no session: a
confirmation link goes to the address (only for an active roster person),
and the link sets a new password. Its old tokens stop working at once.
"""
import hashlib

import pytest

import app.db as dbm
from app import models as m
from app import security
from app.accounts import signup
from app.config import settings
from app.mail import mailer, outbox
from app.tests.accounts import PASSWORD, make_employee, sign_in
from app.tests.conftest import auth

LOGIN = "/api/portal/auth/login"
# a sign-in and the sign-up worker use the DB at once: one connection per
# session, as in production (the in-memory DB can lose the worker's link)
pytestmark = pytest.mark.usefixtures("file_db")
PORTAL = "https://portal.example.test"


@pytest.fixture(autouse=True)
def mail_env(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "ENV", "development")
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "MAIL_OUTBOX_DIR", str(tmp_path / "outbox"))
    monkeypatch.setattr(settings, "PORTAL_URL", PORTAL)
    monkeypatch.setattr(signup, "_noticed", {})


def _unconfirm(uid):
    db = dbm.SessionLocal()
    try:
        db.get(m.PortalUser, uid).confirmed_at = None
        db.commit()
    finally:
        db.close()


def _login(client, email, password):
    r = client.post(LOGIN, json={"email": email, "password": password})
    assert signup.wait_until_done(10) and mailer.wait_until_sent(10)
    return r


def _mail():
    return [outbox.read(x["id"]) for x in outbox.list_messages()]


def test_a_confirmed_account_signs_in(client, fake_pa):
    make_employee(fake_pa, "ann@acme.test")
    r = _login(client, "ann@acme.test", PASSWORD)
    assert r.status_code == 200 and r.json()["access_token"]


def test_an_old_account_with_the_right_password_is_sent_its_confirmation(client, fake_pa):
    uid = make_employee(fake_pa, "old@acme.test")
    _unconfirm(uid)
    r = _login(client, "old@acme.test", PASSWORD)
    assert r.status_code == 403 and "access_token" not in r.text
    assert "confirm" in r.json()["detail"].lower() and "email" in r.json()["detail"].lower()
    [mail] = _mail()
    assert mail["to"] == "old@acme.test" and f"{PORTAL}/#link=" in mail["body"]
    token = mail["body"].split("#link=")[1].split()[0]
    new = "Lantern-Orchid-Quarry-58"
    done = client.post("/api/portal/account/link/complete", json={"token": token, "password": new})
    assert done.status_code == 200 and done.json()["purpose"] == "confirm"
    assert sign_in(client, "old@acme.test", new)


def test_the_confirmation_says_it_was_a_sign_in(client, fake_pa):
    """RF5: only this path may say "someone just signed in"."""
    _unconfirm(make_employee(fake_pa, "old@acme.test"))
    _login(client, "old@acme.test", PASSWORD)
    [mail] = _mail()
    assert "just signed in" in mail["body"] and "24 hours" in mail["body"]


def test_the_log_names_the_sign_in(client, fake_pa, monkeypatch):
    """RF5: the worker's log lines say which request they are about."""
    _unconfirm(make_employee(fake_pa, "old@acme.test"))
    fake_pa.emps["old@acme.test"]["active"] = False
    logged = []
    monkeypatch.setattr(signup.log, "info", lambda *a, **k: logged.append(a[0] % a[1:]))
    _login(client, "old@acme.test", PASSWORD)
    assert logged and all(line.startswith("sign-in: ") for line in logged)


@pytest.mark.parametrize("state", ["confirmed", "closed", "gone"])
def test_the_worker_sends_nothing_once_the_account_needs_no_confirmation(client, fake_pa,
                                                                        monkeypatch, state):
    """RF5: the sign-in job re-reads the account - confirmed, closed or deleted
    since the sign-in, it needs no confirmation link."""
    uid = make_employee(fake_pa, "old@acme.test")
    db = dbm.SessionLocal()
    try:
        u = db.get(m.PortalUser, uid)
        if state == "closed":
            u.confirmed_at, u.status = None, m.STATUS_DEPARTED
        if state == "gone":
            db.delete(u)
        db.commit()
    finally:
        db.close()
    logged = []
    monkeypatch.setattr(signup.log, "info", lambda *a, **k: logged.append(a[0] % a[1:]))
    assert signup.confirm_after_sign_in("old@acme.test")
    assert signup.wait_until_done(10) and mailer.wait_until_sent(10)
    assert _mail() == []
    assert len(logged) == 1 and "no account waiting for confirmation" in logged[0]


def test_a_malformed_address_is_logged_as_a_sign_in(client, monkeypatch):
    """RF5: the job names itself even for an address no account can have."""
    logged = []
    monkeypatch.setattr(signup.log, "info", lambda *a, **k: logged.append(a[0] % a[1:]))
    assert signup.confirm_after_sign_in("old@acme")
    assert signup.wait_until_done(10)
    assert len(logged) == 1 and logged[0].startswith("sign-in: ")


def test_three_confirmation_links_an_hour_per_address(client, fake_pa):
    """RF5: the sign-in job keeps the per-address limit of the other jobs."""
    _unconfirm(make_employee(fake_pa, "old@acme.test"))
    for _ in range(4):
        assert _login(client, "old@acme.test", PASSWORD).status_code == 403
    assert len(_mail()) == 3


def test_a_wrong_password_on_an_old_account_is_the_usual_answer_and_sends_nothing(client,
                                                                                 fake_pa):
    uid = make_employee(fake_pa, "old@acme.test")
    _unconfirm(uid)
    wrong = _login(client, "old@acme.test", "Not-The-Password-42")
    unknown = _login(client, "nobody@acme.test", "Not-The-Password-42")
    assert wrong.status_code == unknown.status_code == 401 and wrong.text == unknown.text
    assert _mail() == []


def test_an_old_account_off_the_roster_gets_the_same_answer_and_no_link(client, fake_pa):
    uid = make_employee(fake_pa, "old@acme.test")
    _unconfirm(uid)
    fake_pa.emps["old@acme.test"]["active"] = False
    left = _login(client, "old@acme.test", PASSWORD)
    del fake_pa.emps["old@acme.test"]
    gone = _login(client, "old@acme.test", PASSWORD)
    assert left.status_code == gone.status_code == 403 and left.text == gone.text
    assert _mail() == []


def test_an_old_accounts_tokens_stop_working(client, fake_pa):
    make_employee(fake_pa, "old@acme.test")
    tok = sign_in(client, "old@acme.test")["access_token"]
    assert client.get("/api/portal/me", headers=auth(tok)).status_code == 200
    db = dbm.SessionLocal()
    try:
        db.query(m.PortalUser).filter_by(email="old@acme.test").one().confirmed_at = None
        db.commit()
    finally:
        db.close()
    assert client.get("/api/portal/me", headers=auth(tok)).status_code == 401
    assert client.get("/api/portal/assignments", headers=auth(tok)).status_code == 401


def test_every_attempt_costs_exactly_one_password_hash(client, fake_pa, monkeypatch):
    """Timing must not tell unknown / wrong / old / confirmed apart."""
    make_employee(fake_pa, "ann@acme.test")
    _unconfirm(make_employee(fake_pa, "old@acme.test"))
    calls = []
    real = hashlib.pbkdf2_hmac
    monkeypatch.setattr(security.hashlib, "pbkdf2_hmac",
                        lambda *a, **k: calls.append(1) or real(*a, **k))
    for email, password in (("nobody@acme.test", PASSWORD), ("ann@acme.test", "Wrong-Pass-1234"),
                            ("ann@acme.test", PASSWORD), ("old@acme.test", PASSWORD)):
        calls.clear()
        client.post(LOGIN, json={"email": email, "password": password})
        assert calls == [1], (email, password, len(calls))
    # review RF23: the old account's confirmation email must not land in the
    # next test's outbox
    assert signup.wait_until_done(10) and mailer.wait_until_sent(10)


def test_a_confirmed_account_signs_in_with_any_spelling_of_its_password(client, fake_pa):
    """Passwords are set in one normal form (NFKC): a full-width spelling of
    the same password is the same password, as in the backend."""
    make_employee(fake_pa, "ann@acme.test")
    wide = "".join(chr(ord(c) + 0xFEE0) if "!" <= c <= "~" else c for c in PASSWORD)
    assert _login(client, "ann@acme.test", wide).status_code == 200


def test_the_address_is_matched_whatever_its_case(client, fake_pa):
    make_employee(fake_pa, "ann@acme.test")
    assert _login(client, "  ANN@Acme.test ", PASSWORD).status_code == 200


def test_a_closed_account_is_still_closed(client, fake_pa):
    uid = make_employee(fake_pa, "gone@acme.test")
    db = dbm.SessionLocal()
    try:
        db.get(m.PortalUser, uid).status = m.STATUS_DEPARTED
        db.commit()
    finally:
        db.close()
    r = _login(client, "gone@acme.test", PASSWORD)
    assert r.status_code == 403 and "closed" in r.json()["detail"]


def test_a_token_from_before_the_confirmation_never_works_again(client, fake_pa, monkeypatch):
    """Review S1: an impersonator's token from before 5c came back to life
    once the real owner confirmed the account "to take it over"."""
    from datetime import datetime, timedelta

    uid = make_employee(fake_pa, "old@acme.test")

    class _FiveMinutesAgo(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) - timedelta(minutes=5)
    db = dbm.SessionLocal()
    try:
        user = db.get(m.PortalUser, uid)
        monkeypatch.setattr(security, "datetime", _FiveMinutesAgo)
        old = security.make_employee_token(user)          # issued before the upgrade
        monkeypatch.setattr(security, "datetime", datetime)
    finally:
        db.close()
    _unconfirm(uid)
    assert client.get("/api/portal/me", headers=auth(old)).status_code == 401
    _login(client, "old@acme.test", PASSWORD)             # 403 + the confirmation link
    token = _mail()[0]["body"].split("#link=")[1].split()[0]
    new = "Lantern-Orchid-Quarry-58"
    assert client.post("/api/portal/account/link/complete",
                       json={"token": token, "password": new}).status_code == 200
    assert client.get("/api/portal/me", headers=auth(old)).status_code == 401
    fresh = sign_in(client, "old@acme.test", new)["access_token"]
    assert client.get("/api/portal/me", headers=auth(fresh)).status_code == 200


def test_a_token_without_an_issue_time_is_refused(client, fake_pa):
    """Every portal token carries `iat`; one without it cannot prove it was
    issued after the address was confirmed."""
    from datetime import datetime, timedelta, timezone

    import jwt
    uid = make_employee(fake_pa, "ann@acme.test")
    bare = jwt.encode({"sub": uid, "kind": "employee",
                       "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
                      settings.SECRET_KEY, algorithm="HS256")
    assert client.get("/api/portal/me", headers=auth(bare)).status_code == 401



def test_an_account_stored_in_mixed_case_is_still_found(client, fake_pa):
    """Review RF23: every lookup compares lower(email) with the typed address
    in lower case - an account row stored in mixed case (before 5c the portal
    kept the address as typed) is found by sign-in and by the worker."""
    uid = make_employee(fake_pa, "ann@acme.test")
    db = dbm.SessionLocal()
    try:
        db.get(m.PortalUser, uid).email = "Ann@Acme.Test"
        db.commit()
    finally:
        db.close()
    assert sign_in(client, "ANN@acme.test", PASSWORD)["access_token"]
    client.post("/api/portal/auth/register", json={"email": "ann@acme.test"})
    assert signup.wait_until_done(10) and mailer.wait_until_sent(10)
    [mail] = _mail()                    # the account was found: a notice, no link
    assert "security notice" in mail["subject"].lower() and "#link=" not in mail["body"]
