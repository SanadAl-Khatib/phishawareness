"""
First-run setup and super-admin recovery (Phase 5b-1, audit N6, decisions C/H,
Gate 1 Q5). While no ACTIVE super administrator exists, every start prints a
one-time code on the server console; the code + an email address create the
super administrator (invited) and email a 24 h setup link. The recovery
command prints a 1 h code that does the same for a replacement.
"""
import os

os.environ.setdefault("DATABASE_URL", "sqlite://")

import hashlib  # noqa: E402
import re  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

import app.db.base as base  # noqa: E402
from app import admin_recovery  # noqa: E402
from app.accounts import links, setup  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import models as m  # noqa: E402
from app.mail import outbox  # noqa: E402
from app.main import app  # noqa: E402
from app.tests.accounts import link_token, make_user, sent_mail, taken_meanwhile  # noqa: E402

CODE = re.compile(r"\b([2-9A-HJ-NP-Z]{4}-[2-9A-HJ-NP-Z]{4}-[2-9A-HJ-NP-Z]{4}-[2-9A-HJ-NP-Z]{4})\b")
EMAIL = "owner@acme.test"


@pytest.fixture
def client(fresh_db, dev_mail):
    return TestClient(app)


def _start(capsys) -> str:
    setup.on_startup()
    found = CODE.findall(capsys.readouterr().out)
    assert len(found) == 1
    return found[0]


def _db():
    return base.SessionLocal()


def _users():
    with _db() as db:
        return [(u.email, u.role, u.status, u.tenant_id, u.password_hash)
                for u in db.query(m.User).order_by(m.User.email)]


def _activate_super_admin(email=EMAIL):
    with _db() as db:
        user = m.User(email=email, role=m.UserRole.super_admin, status=m.UserStatus.active,
                      password_hash="pbkdf2$1$x$y")
        db.add(user)
        db.commit()


def _audit(action):
    with _db() as db:
        return [(a.tenant_id, a.actor, a.detail) for a in db.query(m.AuditLog).filter_by(action=action)]


# --- the code ---------------------------------------------------------------
def test_the_first_start_prints_a_code_on_the_console_and_nowhere_else(
        client, capsys, monkeypatch):
    logged = []
    for level in ("debug", "info", "warning", "error"):
        monkeypatch.setattr(setup.log, level, lambda *a, _l=level, **kw: logged.append(a))
    code = _start(capsys)
    assert not any(code in str(part) for entry in logged for part in entry)   # not in any log
    with _db() as db:
        row = db.get(m.SetupCode, m.SETUP_CODE_ROW)
        stored = " ".join(str(v) for v in db.execute(text("SELECT * FROM setup_codes")).one())
    assert row.purpose == m.SetupPurpose.first_run and row.expires_at is None
    assert row.code_hash == hashlib.sha256(code.replace("-", "").encode()).hexdigest()
    assert code not in stored and code.replace("-", "") not in stored
    assert client.get("/api/v1/setup/status").json() == {"needed": True}


def test_every_start_prints_a_new_code_and_the_old_one_stops_working(client, capsys):
    first = _start(capsys)
    second = _start(capsys)
    assert first != second
    assert client.post("/api/v1/setup", json={"code": first, "email": EMAIL}).status_code == 403
    assert client.post("/api/v1/setup", json={"code": second, "email": EMAIL}).status_code == 202


def test_the_code_may_be_typed_in_lower_case_with_spaces(client, capsys):
    code = _start(capsys).lower().replace("-", " ")
    assert client.post("/api/v1/setup", json={"code": f"  {code} ", "email": EMAIL}).status_code == 202


# --- starting setup -----------------------------------------------------------
def test_the_code_and_an_address_create_an_invited_super_admin_and_email_a_24_hour_link(
        client, capsys):
    code = _start(capsys)
    r = client.post("/api/v1/setup", json={"code": code, "email": "Owner@Acme.test"})
    assert r.status_code == 202
    assert r.json() == {"sent_to": EMAIL, "expires_hours": 24, "outbox": True}
    assert _users() == [(EMAIL, m.UserRole.super_admin, m.UserStatus.invited, None, None)]
    mail, = sent_mail(EMAIL)
    token = link_token(mail)
    assert token not in r.text
    assert mail["body"].count("https://console.example.test/#link=" + token) == 1
    with _db() as db:
        link = links.find(db, token)
        assert link.purpose == m.LinkPurpose.setup and link.user_id is not None
        assert link.expires_at - link.created_at == timedelta(hours=24)
    assert _audit("setup_started") == [(None, "setup-code", {"email": EMAIL})]


def test_sending_it_again_replaces_the_pending_address(client, capsys):
    code = _start(capsys)
    client.post("/api/v1/setup", json={"code": code, "email": "0wner@acme.test"})    # a typo
    first_token = link_token(sent_mail("0wner@acme.test")[0])
    assert client.post("/api/v1/setup", json={"code": code, "email": EMAIL}).status_code == 202
    assert [u[0] for u in _users()] == [EMAIL]
    with _db() as db, pytest.raises(links.LinkInvalid):
        links.find(db, first_token)                       # went with the replaced account


def test_wrong_codes_are_counted_and_logged_but_the_code_stays_valid(client, capsys, monkeypatch):
    """Review FA-L3 / SEC-L2: ten misses used to replace the code - anyone who
    can reach the server could keep the operator's printed code changing
    faster than it can be typed. 80 random bits need no rotation; the misses
    are counted and every tenth is logged for the operator."""
    code = _start(capsys)
    warned = []
    monkeypatch.setattr(setup.log, "warning", lambda *a, **k: warned.append(a[0] % a[1:]))
    answers = set()
    for _ in range(2 * setup.WARN_EVERY):
        r = client.post("/api/v1/setup", json={"code": "2222-2222-2222-2222", "email": EMAIL})
        answers.add((r.status_code, r.text))
    assert answers == {(403, '{"detail":"That code is not right - check the server console."}')}
    assert CODE.findall(capsys.readouterr().out) == []      # nothing new printed
    assert len(warned) == 2 and "20 wrong setup codes" in warned[1]
    assert client.post("/api/v1/setup", json={"code": code, "email": EMAIL}).status_code == 202
    assert _users()[0][0] == EMAIL


@pytest.mark.parametrize("typed", ["", "not a code", "0000-0000-0000-0000", "2222-2222-2222"])
def test_input_that_cannot_be_a_code_is_refused_without_counting(client, capsys, typed):
    _start(capsys)
    r = client.post("/api/v1/setup", json={"code": typed, "email": EMAIL})
    assert r.status_code == 403
    with _db() as db:
        assert db.get(m.SetupCode, m.SETUP_CODE_ROW).failed_attempts == 0


@pytest.mark.parametrize("email", ["not-an-address", "owner@acme.test\r\nBcc: x@evil.test",
                                   "owner@exa" + chr(0x0301) + "mple.test", "",
                                   "a" * 60 + "@" + ".".join(["b" * 50] * 3) + ".test"])
def test_a_bad_address_creates_nothing(client, capsys, email):
    code = _start(capsys)
    assert client.post("/api/v1/setup", json={"code": code, "email": email}).status_code == 422
    assert _users() == [] and sent_mail() == []


def test_an_address_that_already_has_an_account_is_refused(client, capsys):
    code = _start(capsys)
    with _db() as db:
        tenant = m.Tenant(name="Acme")
        db.add(tenant)
        db.commit()
        tid = tenant.id
    make_user(tid, "operator", email=EMAIL)
    r = client.post("/api/v1/setup", json={"code": code, "email": EMAIL.upper()})
    assert r.status_code == 409
    assert [u[1] for u in _users()] == [m.UserRole.operator] and sent_mail() == []


# --- when email fails -------------------------------------------------------
def test_nothing_is_kept_when_the_confirmation_cannot_be_sent(client, capsys, monkeypatch):
    code = _start(capsys)
    # a real SMTP attempt to a closed port on this machine
    monkeypatch.setattr(settings, "SMTP_HOST", "127.0.0.1")
    monkeypatch.setattr(settings, "SMTP_PORT", 1)
    monkeypatch.setattr(settings, "SMTP_TLS", "none")
    monkeypatch.setattr(settings, "SMTP_FROM", "pa@acme.test")
    r = client.post("/api/v1/setup", json={"code": code, "email": EMAIL})
    assert r.status_code == 502 and "could not be sent" in r.json()["detail"]
    assert _users() == []
    assert _audit("setup_mail_failed") == [(None, "setup-code", {"email": EMAIL})]
    monkeypatch.setattr(settings, "SMTP_HOST", "")                      # mail works again
    assert client.post("/api/v1/setup", json={"code": code, "email": EMAIL}).status_code == 202


def test_a_failed_confirmation_says_when_an_earlier_one_no_longer_works(
        client, capsys, monkeypatch):
    """Review SF-M2: sending the code again replaces the pending address - if
    that email then fails, "Nothing was created" alone is not the whole story."""
    code = _start(capsys)
    client.post("/api/v1/setup", json={"code": code, "email": "0wner@acme.test"})
    monkeypatch.setattr(settings, "SMTP_HOST", "127.0.0.1")
    monkeypatch.setattr(settings, "SMTP_PORT", 1)
    monkeypatch.setattr(settings, "SMTP_TLS", "none")
    monkeypatch.setattr(settings, "SMTP_FROM", "pa@acme.test")
    r = client.post("/api/v1/setup", json={"code": code, "email": EMAIL})
    assert r.status_code == 502
    assert "earlier setup email no longer works" in r.json()["detail"]
    assert _users() == []


def test_nothing_is_kept_when_the_confirmation_fails_in_an_unexpected_way(
        client, capsys, monkeypatch):
    code = _start(capsys)

    def save(msg):
        raise OSError("disk full")
    monkeypatch.setattr(outbox, "save", save)
    r = TestClient(app, raise_server_exceptions=False).post(
        "/api/v1/setup", json={"code": code, "email": EMAIL})
    assert r.status_code == 500 and "Nothing was created" in r.json()["detail"]
    assert _users() == []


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


def test_a_super_admin_set_up_before_the_failure_report_is_kept(client, capsys, monkeypatch):
    code = _start(capsys)
    _used_then_failed(client, monkeypatch, GOOD)
    assert client.post("/api/v1/setup", json={"code": code, "email": EMAIL}).status_code == 202
    assert [(u[0], u[2]) for u in _users()] == [(EMAIL, m.UserStatus.active)]
    assert _audit("setup_mail_failed") == []


def test_a_server_that_cannot_send_email_says_so(client, capsys, monkeypatch):
    code = _start(capsys)
    monkeypatch.setattr(settings, "ENV", "production")                  # no SMTP_HOST
    r = client.post("/api/v1/setup", json={"code": code, "email": EMAIL})
    assert r.status_code == 503 and "SMTP" in r.json()["detail"]
    assert _users() == []


def test_no_database_lock_is_held_while_the_email_is_sent(client, capsys, monkeypatch, fresh_db):
    """Plan change (d): save, THEN send. On SQLite a write transaction locks
    the whole database - every other writer (beacon events, webhooks) would
    wait for the mail server."""
    code = _start(capsys)
    other = create_engine(fresh_db.url, connect_args={"timeout": 0.2})
    real_save, seen, held = outbox.save, [], []

    def save(msg):
        with other.begin() as c:        # another writer, while the mail goes out
            c.execute(text("UPDATE setup_codes SET failed_attempts = failed_attempts"))
            seen.append(c.execute(text("SELECT count(*) FROM users")).scalar())
        held.append(fresh_db.pool.checkedout())       # the request holds no connection
        return real_save(msg)
    monkeypatch.setattr(outbox, "save", save)
    try:
        assert client.post("/api/v1/setup", json={"code": code, "email": EMAIL}).status_code == 202
    finally:
        other.dispose()
    assert seen == [1]                  # and the pending account was already saved
    assert held == [0]


# --- once set up ------------------------------------------------------------
def test_setup_is_closed_once_a_super_admin_is_active(client, capsys):
    code = _start(capsys)
    _activate_super_admin()
    assert client.get("/api/v1/setup/status").json() == {"needed": False}
    assert client.post("/api/v1/setup", json={"code": code, "email": "x@acme.test"}).status_code == 404
    setup.on_startup()
    assert CODE.findall(capsys.readouterr().out) == []
    with _db() as db:
        assert db.get(m.SetupCode, m.SETUP_CODE_ROW) is None          # dead forever


def test_setup_without_an_open_code_asks_for_a_restart(client, monkeypatch):
    """Review SF-L4: no active super administrator but no code either (it was
    removed while the server ran) - the answer says what to do and the log
    says it too, instead of a bare 404 that nothing explains."""
    from app.api import routes_setup
    warned = []
    monkeypatch.setattr(routes_setup.log, "warning", lambda *a, **k: warned.append(a[0] % a[1:]))
    assert client.get("/api/v1/setup/status").json() == {"needed": True}
    r = client.post("/api/v1/setup", json={"code": "2222-2222-2222-2222", "email": EMAIL})
    assert r.status_code == 409 and "restart the server" in r.json()["detail"]
    assert warned and "restart" in warned[0]
    assert _users() == []


def test_a_setup_code_with_no_console_to_print_on_is_reported(client, monkeypatch):
    """Review SF-L3: with no stdout (a service, pythonw) print() does nothing -
    the code went nowhere while the log said it was on the console."""
    from types import SimpleNamespace
    errors, warnings = [], []
    monkeypatch.setattr(setup, "sys", SimpleNamespace(stdout=None))
    monkeypatch.setattr(setup.log, "error", lambda *a, **k: errors.append(a[0] % a[1:]))
    monkeypatch.setattr(setup.log, "warning", lambda *a, **k: warnings.append(a[0] % a[1:]))
    setup.on_startup()
    assert errors and "no console" in errors[0]
    assert CODE.findall(" ".join(errors + warnings)) == []          # never the code itself
    assert not any("printed on the server console" in w for w in warnings)


# --- recovery (Q5) -----------------------------------------------------------
def test_recovery_prints_a_one_hour_code_for_a_replacement_super_admin(client, capsys):
    _activate_super_admin("lost@acme.test")
    assert admin_recovery.main([]) == 0
    code, = CODE.findall(capsys.readouterr().out)
    with _db() as db:
        row = db.get(m.SetupCode, m.SETUP_CODE_ROW)
        assert row.purpose == m.SetupPurpose.recovery
        assert row.expires_at - row.created_at == timedelta(hours=1)
    assert client.get("/api/v1/setup/status").json() == {"needed": True}
    r = client.post("/api/v1/setup", json={"code": code, "email": "new-owner@acme.test"})
    assert r.status_code == 202
    assert [(u[0], u[2]) for u in _users()] == [("lost@acme.test", m.UserStatus.active),
                                                ("new-owner@acme.test", m.UserStatus.invited)]
    assert link_token(sent_mail("new-owner@acme.test")[0])
    assert _audit("recovery_code_issued") == [(None, "server-console", None)]
    assert _audit("recovery_started") == [(None, "setup-code", {"email": "new-owner@acme.test"})]


def test_a_recovery_code_dies_after_an_hour(client, capsys):
    _activate_super_admin("lost@acme.test")
    admin_recovery.main([])
    code, = CODE.findall(capsys.readouterr().out)
    with _db() as db:
        row = db.get(m.SetupCode, m.SETUP_CODE_ROW)
        row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    assert client.get("/api/v1/setup/status").json() == {"needed": False}
    assert client.post("/api/v1/setup", json={"code": code, "email": "n@acme.test"}).status_code == 404
    setup.on_startup()                                          # and startup clears it
    with _db() as db:
        assert db.get(m.SetupCode, m.SETUP_CODE_ROW) is None


def test_wrong_recovery_codes_do_not_end_the_recovery(client, capsys):
    """Review FA-L3 / SEC-L2: ten misses used to END a recovery - anyone could
    block the replacement of a lost super admin. Cancel it with --cancel."""
    _activate_super_admin("lost@acme.test")
    admin_recovery.main([])
    code, = CODE.findall(capsys.readouterr().out)
    for _ in range(setup.WARN_EVERY):
        client.post("/api/v1/setup", json={"code": "2222-2222-2222-2222", "email": EMAIL})
    assert CODE.findall(capsys.readouterr().out) == []           # no new code is printed
    assert client.post("/api/v1/setup", json={"code": code, "email": EMAIL}).status_code == 202


def test_recovery_needs_an_active_super_admin(client, capsys):
    assert admin_recovery.main([]) == 3
    told = capsys.readouterr()
    assert CODE.findall(told.out + told.err) == [] and "setup code" in told.err


# --- an ended recovery replaces nobody (review SEC-M1) -------------------------
GOOD = "violet-harbor-ceramic-47"


def _recovery_link(client, capsys, new="new-owner@acme.test") -> str:
    _activate_super_admin("lost@acme.test")
    assert admin_recovery.main([]) == 0
    code, = CODE.findall(capsys.readouterr().out)
    assert client.post("/api/v1/setup", json={"code": code, "email": new}).status_code == 202
    return link_token(sent_mail(new)[0])


def _expire_the_code():
    with _db() as db:
        db.get(m.SetupCode, m.SETUP_CODE_ROW).expires_at = (
            datetime.now(timezone.utc) - timedelta(seconds=1))
        db.commit()


def _complete(client, token):
    return client.post("/api/v1/account/link/complete", json={"token": token, "password": GOOD})


def test_a_recovery_link_lives_only_as_long_as_the_recovery_code(client, capsys):
    token = _recovery_link(client, capsys)
    with _db() as db:
        code_ends = db.get(m.SetupCode, m.SETUP_CODE_ROW).expires_at
        assert links.find(db, token).expires_at == code_ends
    assert "within 1 hour" in sent_mail("new-owner@acme.test")[0]["body"]


def test_an_expired_recovery_cannot_replace_the_super_admin(client, capsys):
    """A leaked recovery code: the operator waits it out - the address the
    attacker gave must not take over later with its setup link."""
    token = _recovery_link(client, capsys)
    _expire_the_code()
    inspect = client.post("/api/v1/account/link/inspect", json={"token": token})
    assert inspect.status_code == 400
    # refused before any password check: no password advice for a dead link
    weak = client.post("/api/v1/account/link/complete", json={"token": token, "password": "short"})
    assert weak.status_code == 400
    assert _complete(client, token).status_code == 400
    assert [(u[0], u[2]) for u in _users()] == [("lost@acme.test", m.UserStatus.active),
                                                ("new-owner@acme.test", m.UserStatus.invited)]
    setup.on_startup()                         # the next start tidies the pending account away
    assert [(u[0], u[2]) for u in _users()] == [("lost@acme.test", m.UserStatus.active)]
    assert _audit("recovery_ended") == [
        (None, "system", {"reason": "expired", "removed": ["new-owner@acme.test"]})]


def test_the_recovery_command_can_cancel_a_recovery(client, capsys):
    token = _recovery_link(client, capsys)
    assert admin_recovery.main(["--cancel"]) == 0
    out = capsys.readouterr().out
    assert "cancelled" in out and "new-owner@acme.test" in out
    assert _complete(client, token).status_code == 400
    assert [(u[0], u[2]) for u in _users()] == [("lost@acme.test", m.UserStatus.active)]
    assert client.get("/api/v1/setup/status").json() == {"needed": False}
    assert _audit("recovery_ended") == [
        (None, "server-console", {"reason": "cancelled", "removed": ["new-owner@acme.test"]})]
    assert admin_recovery.main(["--cancel"]) == 3                  # nothing left to cancel
    assert "No recovery is open" in capsys.readouterr().err


@pytest.mark.parametrize("argv", [["--help"], ["--bogus"], ["now"]])
def test_the_recovery_command_issues_nothing_for_help_or_unknown_arguments(client, capsys, argv):
    _activate_super_admin("lost@acme.test")
    with pytest.raises(SystemExit):
        admin_recovery.main(argv)
    assert CODE.findall(capsys.readouterr().out) == []
    with _db() as db:
        assert db.get(m.SetupCode, m.SETUP_CODE_ROW) is None
    assert _audit("recovery_code_issued") == []


def test_the_recovery_command_names_the_database_without_its_password(client, capsys, monkeypatch):
    _activate_super_admin("lost@acme.test")
    assert admin_recovery.main([]) == 0
    out = capsys.readouterr().out
    assert f"Database: {base.engine.url.render_as_string(hide_password=True)}" in out


def test_a_restart_during_first_run_setup_keeps_the_emailed_link_working(client, capsys):
    code = _start(capsys)
    client.post("/api/v1/setup", json={"code": code, "email": EMAIL})
    token = link_token(sent_mail(EMAIL)[0])
    _start(capsys)                              # a new code printed; the link is still good
    assert _complete(client, token).status_code == 200
    assert _users()[0][2] == m.UserStatus.active


class _Answer:
    status = 200

    def read(self, n=-1):
        return b"0000000000000000000000000000000000A:1\r\n"

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_a_recovery_that_ends_while_the_password_is_checked_replaces_nobody(
        client, capsys, monkeypatch):
    """The window between reading the link and using it (Have I Been Pwned is
    asked in between, with no transaction open): the check is repeated inside
    the write."""
    from app.accounts import breach
    token = _recovery_link(client, capsys)

    class Opener:
        handlers = []

        def open(self, req, timeout=None):
            _expire_the_code()                  # the recovery ends meanwhile
            return _Answer()
    monkeypatch.setattr(settings, "PASSWORD_BREACH_CHECK", "hibp")
    monkeypatch.setattr(breach, "_OPENER", Opener())
    assert _complete(client, token).status_code == 400
    assert [(u[0], u[2]) for u in _users()] == [("lost@acme.test", m.UserStatus.active),
                                                ("new-owner@acme.test", m.UserStatus.invited)]


def test_an_address_taken_at_the_same_moment_is_refused_cleanly(client, capsys):
    code = _start(capsys)
    with taken_meanwhile("Owner@Acme.test", tenant_id=None) as taken:
        r = TestClient(app, raise_server_exceptions=False).post(
            "/api/v1/setup", json={"code": code, "email": EMAIL})
    assert taken and r.status_code == 409
    assert [u[0] for u in _users()] == ["Owner@Acme.test"]


def test_a_second_recovery_code_ends_the_first_recovery(client, capsys):
    """Focused review M1: running the recovery command AGAIN (instead of
    --cancel) replaced the code but left the replacement the first recovery
    had invited - and its setup link still took over."""
    token = _recovery_link(client, capsys, new="attacker@evil.test")
    assert admin_recovery.main([]) == 0                         # the operator reacts
    capsys.readouterr()
    assert _complete(client, token).status_code == 400
    assert [(u[0], u[2]) for u in _users()] == [("lost@acme.test", m.UserStatus.active)]
    assert _audit("recovery_ended") == [
        (None, "server-console", {"reason": "replaced", "removed": ["attacker@evil.test"]})]


def test_a_setup_link_older_than_the_open_recovery_code_is_refused(client, capsys):
    """Belt and braces for M1: whatever issued the newer recovery code, a
    setup link from before it belongs to an earlier recovery."""
    token = _recovery_link(client, capsys, new="attacker@evil.test")
    with _db() as db:                       # a newer recovery code, the pending account left
        setup.issue(db, m.SetupPurpose.recovery,
                    now=datetime.now(timezone.utc) + timedelta(seconds=1))
        db.commit()
    assert client.post("/api/v1/account/link/inspect", json={"token": token}).status_code == 400
    assert _complete(client, token).status_code == 400
    assert [(u[0], u[2]) for u in _users()] == [("attacker@evil.test", m.UserStatus.invited),
                                                ("lost@acme.test", m.UserStatus.active)]
