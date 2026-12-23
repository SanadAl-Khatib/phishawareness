"""The portal's account email (Phase 5c, decision E): its own mailer,
templates, dev outbox and dev-only outbox viewer - the backend's test_mail.py
adapted, so the two copies are held to the same rules.

The portal sends email only to its own employees - activation, address
confirmation and reset links, and security notices - never simulations.
SMTP comes from its own PORTAL_SMTP_* settings; without PORTAL_SMTP_HOST,
development saves each message as an .eml file (the dev outbox) and
production sends nothing at all.

SMTP delivery is exercised against a real SMTP conversation with a tiny
server on 127.0.0.1; only the TLS paths (no certificate here) replace the
outermost network class.
"""
import email
import email.policy
import os
import re
import socket
import socketserver
import ssl
import threading
import time

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.mail import mailer, outbox, templates
from app.mail.mailer import (
    InvalidMail,
    Mail,
    MailDeliveryError,
    MailNotConfigured,
    send,
)
from app.main import app

LINK = "https://portal.example.test/#link=AbC123-_xyz"
# anything a mail client could turn into a clickable link
URLISH = re.compile("(?i)://|www[.\u3002\uff0e\uff61]|[a-z0-9-][.\u3002\uff0e\uff61][a-z]{2,}")


@pytest.fixture(autouse=True)
def mail_env(monkeypatch, tmp_path):
    """Development, no SMTP, a private outbox folder per test."""
    monkeypatch.setattr(settings, "ENV", "development")
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "SMTP_PORT", None)
    monkeypatch.setattr(settings, "SMTP_TLS", "starttls")
    monkeypatch.setattr(settings, "SMTP_USER", "")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "")
    monkeypatch.setattr(settings, "SMTP_FROM", "")
    monkeypatch.setattr(settings, "MAIL_OUTBOX_DIR", str(tmp_path / "outbox"))
    monkeypatch.setattr(settings, "DEV_OUTBOX_VIEWER", True)
    monkeypatch.setattr(settings, "PORTAL_URL", "https://portal.example.test")
    return tmp_path / "outbox"


def _eml_files(folder):
    return sorted(folder.glob("*.eml")) if folder.exists() else []


def _parse(raw: bytes):
    return email.message_from_bytes(raw, policy=email.policy.default)


# --- a tiny real SMTP server ----------------------------------------------
class _SMTPHandler(socketserver.StreamRequestHandler):
    def handle(self):
        srv = self.server
        time.sleep(srv.greeting_delay)  # a slow server
        self.wfile.write(b"220 test ESMTP ready\r\n")
        data, lines = False, []
        while True:
            line = self.rfile.readline()
            if not line:
                return
            if data:
                if line in (b".\r\n", b".\n"):
                    data = False
                    srv.messages.append(b"".join(lines))
                    lines = []
                    self.wfile.write(b"250 2.0.0 queued\r\n")
                else:
                    lines.append(line[1:] if line.startswith(b"..") else line)
                continue
            cmd = line.strip().upper()
            srv.commands.append(line.strip().decode(errors="replace"))
            if cmd.startswith(b"EHLO"):
                self.wfile.write(b"250-test\r\n250 8BITMIME\r\n")
            elif cmd.startswith(b"HELO") or cmd.startswith(b"MAIL") or cmd in (b"RSET", b"NOOP"):
                self.wfile.write(b"250 2.0.0 ok\r\n")
            elif cmd.startswith(b"RCPT"):
                srv.rcpts.append(line.strip().decode().split(":", 1)[1])
                self.wfile.write(srv.rcpt_reply)
            elif cmd == b"DATA":
                data = True
                self.wfile.write(b"354 go ahead\r\n")
            elif cmd == b"QUIT":
                self.wfile.write(b"221 bye\r\n")
                return
            else:
                self.wfile.write(b"502 5.5.2 not implemented\r\n")


class _SMTPServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


@pytest.fixture
def smtp_server(monkeypatch):
    srv = _SMTPServer(("127.0.0.1", 0), _SMTPHandler)
    srv.messages, srv.rcpts, srv.rcpt_reply = [], [], b"250 2.1.5 ok\r\n"
    srv.commands, srv.greeting_delay = [], 0
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(settings, "SMTP_HOST", "127.0.0.1")
    monkeypatch.setattr(settings, "SMTP_PORT", srv.server_address[1])
    monkeypatch.setattr(settings, "SMTP_TLS", "none")
    monkeypatch.setattr(settings, "SMTP_FROM", "PhishAwareness <no-reply@corp.test>")
    yield srv
    srv.shutdown()
    srv.server_close()


def _invite(to="new.person@corp.test"):
    """A link email (the portal's activation)."""
    return templates.activation(to, link=LINK, expires_hours=72)


# --- transport choice -----------------------------------------------------
def test_dev_outbox_saves_the_message_when_no_smtp_host_is_set(mail_env):
    where = send(_invite())
    files = _eml_files(mail_env)
    assert len(files) == 1 and files[0].stem == where
    msg = _parse(files[0].read_bytes())
    assert msg["To"] == "new.person@corp.test"
    assert "confirm your email" in msg["Subject"].lower()
    assert msg["From"] and msg["Date"] and msg["Message-ID"]
    assert msg["Auto-Submitted"] == "auto-generated"
    assert msg.get_content().count(LINK) == 1


def test_a_saved_email_can_be_read_in_a_text_editor(mail_env):
    """Chat 75, H-1 (N3840): the file was quoted-printable, so an editor showed the link as "#link=3D..."
    and broke it in two when it was long; whoever copied it from there got a link that no server knows (a
    400). The file holds the text as it was written: the link whole, on a line of its own, and letters of
    any alphabet."""
    link = LINK + "=" + "A" * 80
    mail = templates.activation("new.person@corp.test", link=link, expires_hours=72)
    letters = "".join(map(chr, (0x0634, 0x0631, 0x0643, 0x0629))) + " & Soci" + chr(0xe9) + "t" + chr(0xe9)
    mail = Mail(to=mail.to, subject=mail.subject, body=f"{letters}\n\n{mail.body}", kind=mail.kind)
    where = send(mail)
    text = (mail_env / f"{where}.eml").read_bytes().decode("utf-8")
    assert link in text.splitlines() and "=3D" not in text
    assert mail.body in text.replace("\r\n", "\n")
    assert outbox.read(where)["body"] == mail.body + "\n"          # and the viewer reads it as before


def test_the_server_console_names_the_saved_file(monkeypatch, mail_env):
    """Chat 75, H-2 (N3841): the console's pages say that the server console names it."""
    said = []
    monkeypatch.setattr(mailer.log, "info", lambda *a, **k: said.append(a[0] % a[1:]))
    where = send(_invite())
    assert said == [f"mail: {_invite().kind} to n***@corp.test saved as a file, not sent: "
                    f"{mail_env / where}.eml"]


def test_what_goes_to_a_mail_server_is_as_it_was(mail_env, smtp_server):
    """The other half of H-1: a server gets plain ASCII in short lines (quoted-printable), whatever the
    text holds."""
    mail = Mail(to="new.person@corp.test", subject="Hello",
                body=f"Soci{chr(0xe9)}t{chr(0xe9)}\n\n{_invite().body}", kind="notice")
    assert send(mail) == "smtp"
    [raw] = smtp_server.messages
    assert raw.isascii() and max(map(len, raw.splitlines())) <= 78
    msg = _parse(raw)
    assert msg["Content-Transfer-Encoding"] == "quoted-printable"
    assert msg.get_content().replace("\r\n", "\n") == mail.body + "\n"

def _same_tick(monkeypatch):
    """The clock as Windows often gives it: every call in the same tick."""
    from datetime import datetime, timezone

    class _Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 11, 10, 12, 0, 0, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(outbox, "datetime", _Frozen)


def _saved(n):
    """`n` messages saved in turn; subjects "0", "1", ... in the order saved."""
    from email.message import EmailMessage
    for i in range(n):
        msg = EmailMessage()
        msg["To"], msg["Subject"] = "a@corp.test", str(i)
        msg.set_content("x")
        outbox.save(msg)


def test_mails_saved_in_the_same_clock_tick_are_listed_newest_first(monkeypatch, mail_env):
    """FX35: the names sort by age even when the clock has not moved - before, two
    mails of one tick were listed in the order of their random suffix."""
    _same_tick(monkeypatch)
    _saved(12)
    assert [m["subject"] for m in outbox.list_messages()] == [str(i) for i in reversed(range(12))]


def test_the_pruning_keeps_the_newest_mails_of_one_clock_tick(monkeypatch, mail_env):
    _same_tick(monkeypatch)
    monkeypatch.setattr(outbox, "MAX_KEPT", 3)
    _saved(12)
    assert [m["subject"] for m in outbox.list_messages()] == ["11", "10", "9"]


def test_production_never_uses_the_outbox(monkeypatch, mail_env):
    monkeypatch.setattr(settings, "ENV", "production")
    with pytest.raises(MailNotConfigured, match="SMTP_HOST"):
        send(_invite())
    with pytest.raises(RuntimeError):
        outbox.save(mailer.build_message(_invite()))
    assert _eml_files(mail_env) == []


@pytest.mark.parametrize("env", ["development", "production"])
def test_smtp_delivers_whenever_a_host_is_set(monkeypatch, mail_env, smtp_server, env):
    monkeypatch.setattr(settings, "ENV", env)
    assert send(_invite()) == "smtp"
    assert len(smtp_server.messages) == 1
    assert smtp_server.rcpts == ["<new.person@corp.test>"]
    msg = _parse(smtp_server.messages[0])
    assert msg["From"] == "PhishAwareness <no-reply@corp.test>"
    assert msg.get_content().count(LINK) == 1
    assert _eml_files(mail_env) == []  # SMTP set: the outbox is not a copy


# --- TLS modes (no certificate here: the network class is replaced) --------
class _FakeSMTP:
    calls: list = []
    contexts: list = []

    def __init__(self, host, port, timeout=None, context=None, local_hostname=None):
        type(self).calls.append(("connect", type(self).__name__, host, port, context is not None))
        if context is not None:
            _FakeSMTP.contexts.append(context)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        type(self).calls.append(("quit",))

    def starttls(self, context=None):
        type(self).calls.append(("starttls", context is not None))
        _FakeSMTP.contexts.append(context)

    def login(self, user, password):
        type(self).calls.append(("login", user, password))

    def send_message(self, msg):
        type(self).calls.append(("send", msg["To"]))
        return {}


class _FakeSMTP_SSL(_FakeSMTP):
    pass


@pytest.fixture
def fake_smtp(monkeypatch):
    _FakeSMTP.calls, _FakeSMTP.contexts = [], []
    monkeypatch.setattr(mailer.smtplib, "SMTP", _FakeSMTP)
    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", _FakeSMTP_SSL)
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.test")
    monkeypatch.setattr(settings, "SMTP_FROM", "no-reply@corp.test")
    monkeypatch.setattr(settings, "SMTP_USER", "mailer")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "s3cret")
    return _FakeSMTP.calls


def test_starttls_comes_before_the_password(fake_smtp):
    send(_invite())
    assert fake_smtp == [("connect", "_FakeSMTP", "smtp.example.test", 587, False),
                         ("starttls", True), ("login", "mailer", "s3cret"),
                         ("send", "new.person@corp.test"), ("quit",)]


def test_ssl_mode_connects_with_tls_on_465(monkeypatch, fake_smtp):
    monkeypatch.setattr(settings, "SMTP_TLS", "ssl")
    send(_invite())
    assert fake_smtp[0] == ("connect", "_FakeSMTP_SSL", "smtp.example.test", 465, True)
    assert ("starttls", True) not in fake_smtp


@pytest.mark.parametrize("user", ["mailer", ""])
def test_no_tls_only_to_a_relay_on_this_machine(monkeypatch, fake_smtp, user):
    """Account links are as good as a password while they last: without TLS
    they may only go to a relay on this machine (the SMTP-server tests above
    use one), whether or not a password is sent too."""
    monkeypatch.setattr(settings, "SMTP_TLS", "none")
    monkeypatch.setattr(settings, "SMTP_USER", user)
    with pytest.raises(MailNotConfigured, match="TLS"):
        send(_invite())
    assert fake_smtp == []


@pytest.mark.parametrize("name,value", [("SMTP_TLS", "tls1.3-please"), ("SMTP_FROM", ""),
                                        ("SMTP_FROM", "a@x.test, b@x.test")])
def test_bad_smtp_settings_are_configuration_errors(monkeypatch, fake_smtp, name, value):
    monkeypatch.setattr(settings, name, value)
    with pytest.raises(MailNotConfigured):
        send(_invite())
    assert fake_smtp == []


def _verifies(context) -> bool:
    return context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname


@pytest.mark.parametrize("mode", ["starttls", "ssl"])
def test_the_server_certificate_is_always_verified(monkeypatch, fake_smtp, mode):
    """.env.example promises it: the context TLS runs with checks the
    certificate chain AND the host name."""
    monkeypatch.setattr(settings, "SMTP_TLS", mode)
    send(_invite())
    assert _FakeSMTP.contexts and all(_verifies(c) for c in _FakeSMTP.contexts)


def test_a_server_without_starttls_never_sees_the_password_or_the_message(monkeypatch, mail_env,
                                                                          smtp_server):
    """The test server offers no STARTTLS: with SMTP_TLS=starttls the
    conversation stops after EHLO - no downgrade to plain text."""
    monkeypatch.setattr(settings, "SMTP_TLS", "starttls")
    monkeypatch.setattr(settings, "SMTP_USER", "mailer")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "s3cret")
    with pytest.raises(MailDeliveryError):
        send(_invite())
    sent = " ".join(smtp_server.commands).upper()
    assert "AUTH" not in sent and "MAIL FROM" not in sent and "DATA" not in sent
    assert "S3CRET" not in sent and smtp_server.messages == []


@pytest.mark.parametrize("content", [None, b"this is not a certificate\n"])
def test_a_bad_ca_file_is_a_configuration_error(monkeypatch, fake_smtp, tmp_path, content):
    """Code review M1: it used to escape send() as FileNotFoundError/SSLError."""
    ca = tmp_path / "company-ca.pem"
    if content is not None:
        ca.write_bytes(content)
    monkeypatch.setattr(settings, "SMTP_CA_FILE", str(ca))
    with pytest.raises(MailNotConfigured, match="SMTP_CA_FILE"):
        send(_invite())
    assert fake_smtp == []
    warned = []
    monkeypatch.setattr(mailer.log, "warning", lambda *a, **k: warned.append(a[0] % a[1:]))
    mailer.log_configuration()
    assert any("SMTP_CA_FILE" in w for w in warned)


def test_a_relay_on_this_machine_needs_no_ca_file(monkeypatch, mail_env, smtp_server, tmp_path):
    monkeypatch.setattr(settings, "SMTP_CA_FILE", str(tmp_path / "missing.pem"))
    assert send(_invite()) == "smtp" and len(smtp_server.messages) == 1


# --- failures are raised, never swallowed ---------------------------------
def test_a_refused_message_is_raised_and_logged(monkeypatch, mail_env, smtp_server):
    # servers echo the recipient: it must not reach the log unmasked
    smtp_server.rcpt_reply = b"550 5.1.1 <New.Person@corp.test>: Recipient address rejected\r\n"
    logged = []
    monkeypatch.setattr(mailer.log, "error", lambda *a, **k: logged.append(a[0] % a[1:]))
    with pytest.raises(MailDeliveryError):
        send(_invite())
    assert smtp_server.messages == []
    assert _eml_files(mail_env) == []  # no silent fallback to the outbox
    assert len(logged) == 1 and "n***@corp.test" in logged[0]
    assert "new.person@" not in logged[0].lower()


def test_an_unreachable_server_is_raised(monkeypatch, mail_env):
    with socket.socket() as s:  # a port nothing listens on
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    monkeypatch.setattr(settings, "SMTP_HOST", "127.0.0.1")
    monkeypatch.setattr(settings, "SMTP_PORT", port)
    monkeypatch.setattr(settings, "SMTP_TLS", "none")
    monkeypatch.setattr(settings, "SMTP_FROM", "no-reply@corp.test")
    with pytest.raises(MailDeliveryError):
        send(_invite())
    assert _eml_files(mail_env) == []


# --- header injection -----------------------------------------------------
@pytest.mark.parametrize("to", [
    "a@corp.test\r\nBcc: evil@evil.test", "a@corp.test\nBcc: evil@evil.test",
    "a@corp.test, evil@evil.test", "a@corp.test; evil@evil.test",
    "Someone <a@corp.test>", "not-an-address", "a@corp.test\x00", "",
])
def test_a_bad_recipient_is_refused(mail_env, smtp_server, to):
    with pytest.raises(InvalidMail):
        send(Mail(to=to, subject="Hello", body="text", kind="notice"))
    assert smtp_server.messages == [] and smtp_server.rcpts == []


@pytest.mark.parametrize("subject", ["Hi\r\nBcc: evil@evil.test", "Hi\nX-Evil: 1", "Hi\rthere"])
def test_a_subject_with_a_line_break_is_refused(mail_env, subject):
    with pytest.raises(InvalidMail):
        send(Mail(to="a@corp.test", subject=subject, body="text", kind="notice"))
    assert _eml_files(mail_env) == []


def test_template_values_cannot_add_headers(mail_env):
    send(templates.security_notice("a@corp.test", headline="Hi\r\nBcc: evil@evil.test"))
    msg = _parse(_eml_files(mail_env)[0].read_bytes())
    assert msg["Bcc"] is None
    assert "\n" not in msg["Subject"] and "\r" not in msg["Subject"]


@pytest.mark.parametrize("subject", ["Hi\u2028there", "Hi\u2029there", "Hi\x85there",
                                     "Hi\x9bthere"])
def test_every_kind_of_line_break_in_a_subject_is_refused(mail_env, subject):
    """Reviews L1/L3: Unicode line breaks reached the email library, which
    refused them with a plain ValueError instead of InvalidMail."""
    with pytest.raises(InvalidMail):
        send(Mail(to="a@corp.test", subject=subject, body="text", kind="notice"))
    assert _eml_files(mail_env) == []


@pytest.mark.parametrize("to", [
    "a\x9b@corp.test", "\u00fc\u00e9@corp.test", "a@b\u00fcro.test", "a%b@corp.test",
    "a@-corp.test", "a@corp-.test", "a@corp..test", ".a@corp.test", "a.@corp.test",
    "a..b@corp.test", "a@corp.test.", "a@.corp.test", "a@corp", "a\x85@corp.test",
    # re-review: an RFC 2047 encoded word the email library would decode into
    # the To: header ("attacker@evil.example, x@victim.example")
    "=?utf-8?q?attacker=40evil=2Eexample=2C_x?=@victim.example",
])
def test_only_plain_ascii_addresses_are_accepted(mail_env, to):
    with pytest.raises(InvalidMail):
        send(Mail(to=to, subject="Hi", body="text", kind="notice"))


@pytest.mark.parametrize("to", ["first.last+tag@sub.corp-x.test", "o'brien@corp.test",
                                "A.B@Corp.Test", "x_1@a1.b2.test"])
def test_ordinary_addresses_still_work(mail_env, to):
    assert send(Mail(to=to, subject="Hi", body="text", kind="notice"))


def test_the_delivery_error_does_not_carry_the_refused_address(mail_env, smtp_server):
    """Security review L1: `raise ... from exc` kept SMTPRecipientsRefused
    (with the full address) on the error for any handler to log."""
    smtp_server.rcpt_reply = b"550 5.1.1 no such user\r\n"
    with pytest.raises(MailDeliveryError) as caught:
        send(_invite())
    assert caught.value.__cause__ is None and caught.value.__suppress_context__
    assert "new.person" not in repr(caught.value)


# --- templates ------------------------------------------------------------
@pytest.mark.parametrize("make,hours", [
    (lambda: templates.activation("e@corp.test", link=LINK, expires_hours=72), "72 hours"),
    (lambda: templates.address_confirmation("e@corp.test", link=LINK, expires_hours=24,
                                            reason="sign_in"), "24 hours"),
    (lambda: templates.address_confirmation("e@corp.test", link=LINK, expires_hours=24,
                                            reason="request"), "24 hours"),
    (lambda: templates.password_reset("e@corp.test", link=LINK, expires_hours=1), "1 hour"),
])
def test_link_emails_carry_exactly_one_link(make, hours):
    mail = make()
    assert mail.body.count(LINK) == 1
    assert mail.body.count("://") == 1  # nothing else a client could open
    assert hours in mail.body
    assert "works once" in mail.body


def test_a_reset_email_says_the_password_stays_only_while_it_does():
    """The 7a browser check's D1: after "This wasn't me" the password has already stopped
    working - ignored, the account would stay locked out, so that reset email must not tell
    its reader to ignore it because the password stays as it is. Only the closing differs."""
    stays = ("The link works once. If you did not ask for this, ignore this email: your password "
             "stays as it is.")
    aside = ("The link works once. Your old password no longer works. Use the link above to "
             "choose a new one.")
    normal = templates.password_reset("e@corp.test", link=LINK, expires_hours=1)
    set_aside = templates.password_reset("e@corp.test", link=LINK, expires_hours=1, set_aside=True)
    assert normal.body.count(stays) == 1
    assert set_aside.body == normal.body.replace(stays, aside)
    assert "ignore" not in set_aside.body
    assert (set_aside.subject, set_aside.kind) == (normal.subject, normal.kind)


@pytest.mark.parametrize("link", [
    "javascript:alert(1)", "ftp://portal.example.test/x", "https://", "//portal.example.test/x",
    "https://portal.example.test/a b", "https://portal.example.test/\r\nBcc: x",
    # security review M2: another origin (a reset link built from a request's
    # Host header), userinfo, the backslash browsers and Python read
    # differently, non-ASCII, a bad port, a broken IPv6 literal
    "https://evil.example/account/link#k=x", "http://portal.example.test/account/link",
    "https://portal.example.test:8443/account/link", "https://portal.example.test.evil.example/",
    "https://portal.example.test@evil.example/", "https://good:pw@portal.example.test/x",
    "https://evil.example\\@portal.example.test/", "https://portal.example.test/\u202ex",
    "https://portal.example.test:99999/x", "https://[::1",
    "https://portal.example.test/account\\link",
])
def test_a_link_must_be_one_url_on_the_portal(link):
    with pytest.raises(InvalidMail):
        templates.password_reset("op@corp.test", link=link, expires_hours=1)


def test_the_portal_origin_is_compared_exactly(monkeypatch):
    monkeypatch.setattr(settings, "PORTAL_URL", "https://Portal.Example.test:443/")
    mail = templates.password_reset("op@corp.test", link=LINK, expires_hours=1)
    assert mail.body.count(LINK) == 1


def test_links_must_be_https_in_production(monkeypatch):
    monkeypatch.setattr(settings, "ENV", "production")
    monkeypatch.setattr(settings, "PORTAL_URL", "http://portal.example.test")
    with pytest.raises(InvalidMail):
        templates.password_reset("op@corp.test", link="http://portal.example.test/x",
                                 expires_hours=1)
    monkeypatch.setattr(settings, "PORTAL_URL", "https://portal.example.test")
    assert templates.password_reset("op@corp.test", link=LINK, expires_hours=1)


@pytest.mark.parametrize("env", ["staging", "production", ""])
def test_links_must_be_https_outside_development(monkeypatch, env):
    """Re-review: the same allow-list as the outbox - "staging" is not
    development, so its real emails must not carry http links."""
    monkeypatch.setattr(settings, "ENV", env)
    monkeypatch.setattr(settings, "PORTAL_URL", "http://portal.example.test")
    with pytest.raises(InvalidMail):
        templates.password_reset("op@corp.test", link="http://portal.example.test/x",
                                 expires_hours=1)


def test_a_local_http_portal_is_fine_in_development(monkeypatch):
    monkeypatch.setattr(settings, "PORTAL_URL", "http://localhost:8100")
    link = "http://localhost:8100/#link=x"
    assert templates.activation("a@corp.test", link=link,
                                expires_hours=72).body.count(link) == 1


def test_startup_warns_when_production_links_would_not_be_https(monkeypatch):
    warned = []
    monkeypatch.setattr(mailer.log, "warning", lambda *a, **k: warned.append(a[0] % a[1:]))
    monkeypatch.setattr(settings, "ENV", "production")
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.test")
    monkeypatch.setattr(settings, "SMTP_FROM", "no-reply@corp.test")
    monkeypatch.setattr(settings, "PORTAL_URL", "http://portal.example.test")
    mailer.log_configuration()
    assert any("PORTAL_URL" in w for w in warned)
    warned.clear()
    monkeypatch.setattr(settings, "PORTAL_URL", "https://portal.example.test")
    mailer.log_configuration()
    assert warned == []


def test_the_address_confirmation_sets_a_new_password():
    """Gate 1 Q1: whoever made an unconfirmed account chose its password -
    confirming must not hand the account to them."""
    for reason in ("sign_in", "request"):
        mail = templates.address_confirmation("e@corp.test", link=LINK, expires_hours=24,
                                              reason=reason)
        assert "new password" in mail.body and "nobody can sign in" in mail.body
        assert mail.kind == "confirm"


@pytest.mark.parametrize("reason,says,never", [
    ("sign_in", "just signed in", "asked for"),
    ("request", "asked for", "signed in"),
])
def test_the_address_confirmation_says_what_happened(reason, says, never):
    """RF5: a sign-up or "forgot password" is not a sign-in - the email must
    not tell its reader that someone knows their password when nobody used it."""
    mail = templates.address_confirmation("e@corp.test", link=LINK, expires_hours=24,
                                          reason=reason)
    assert says in mail.body and never not in mail.body


def test_the_address_confirmation_needs_a_known_reason():
    with pytest.raises(ValueError):
        templates.address_confirmation("e@corp.test", link=LINK, expires_hours=24,
                                       reason="other")


def test_security_notices_contain_no_link():
    mail = templates.security_notice(
        "op@corp.test", headline="New sign-in to your account",
        facts=[("When", "2026-09-27 14:00 UTC"),
               ("Browser", "Mozilla/5.0 (compatible; +http://evil.example/bot) Chrome/120.0.0.0"),
               ("Network", "203.0.113.0/24"), ("Note", "visit www.evil.example or evil.example"),
               ("Other", "HTTPS://EVIL.EXAMPLE and evil\u3002example")])
    assert not URLISH.search(mail.body), URLISH.search(mail.body)
    assert not URLISH.search(mail.subject)
    assert "tell your administrator" in mail.body
    # every inner dot is defanged, IP addresses and versions included
    assert "203[.]0[.]113[.]0/24" in mail.body and "Chrome/120[.]0[.]0[.]0" in mail.body
    assert mail.kind == "notice"


# Anything a mail client could open: a dot (or look-alike) between two
# non-spaces, a backslash (UNC path: Outlook opens \\host\share and sends
# the user's NTLM hash), a scheme right before its address (tel:, https:),
# and invisible/bidi format characters.
STRICT = re.compile("(?<=[^\\s\\[])[.\u3002\uff0e\uff61\u2024\ufe52](?=[^\\s\\]])|\\\\"
                    "|(?<=[^\\s\\[]):(?=[^\\s\\d])"
                    "|[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u00ad\ufeff]", re.IGNORECASE)


@pytest.mark.parametrize("value", [
    "\\\\203.0.113.5\\share", "203.0.113.5:8080/login", "\u0928\u092e\u0938\u094d\u0924\u0947.com/login",
    "evil\u0301.com", "evil\u200b.com", "evil\u00ad.com", "i\u2764.ws", "evil\u2024com",
    "evil\ufe52com", "evil\uff0ecom", "tel:+18005550100", "HTTPS://EVIL.EXAMPLE",
    "moc.live\u202e", "sms:+18005550100", "evil\u2026com", "\u24d4vil.com",
    # re-review M1: a scheme right after a digit, "_" or a non-ASCII letter
    "1https://1249763213/x", "_https://1249763213/x", "\u0430https://1249763213/x",
    "Acme 1https://1249763213/login",
])
def test_notice_values_are_defanged_for_mail_clients(value):
    """Security review M1: each of these came through the first defanger."""
    mail = templates.security_notice("op@corp.test", headline=value, facts=[("Note", value)])
    for text in (mail.subject, mail.body):
        assert not STRICT.search(text), (value, STRICT.search(text), text)


def test_the_fixed_notice_text_itself_has_no_link():
    mail = templates.security_notice("op@corp.test", headline="Your password was changed")
    assert not URLISH.search(mail.body) and not URLISH.search(mail.subject)


# --- dev outbox + viewer --------------------------------------------------
def _local(**kw):
    """A browser on this machine: loopback client, local Host header."""
    return TestClient(app, client=("127.0.0.1", 50000), base_url="http://localhost:8100", **kw)


def _viewer_paths(mid):
    return ("/dev/api/outbox", f"/dev/api/outbox/{mid}", "/dev/outbox", f"/dev/outbox/{mid}")


def test_outbox_viewer_lists_and_shows_messages_in_development(mail_env):
    mid = send(_invite())
    c = _local()
    listing = c.get("/dev/api/outbox")
    assert listing.status_code == 200
    [row] = listing.json()
    assert row["id"] == mid and row["to"] == "new.person@corp.test"
    one = c.get(f"/dev/api/outbox/{mid}").json()
    assert one["body"].count(LINK) == 1 and one["to"] == "new.person@corp.test"

    page = c.get("/dev/outbox")
    assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
    assert f"/dev/outbox/{mid}" in page.text
    assert "default-src 'none'" in page.headers["content-security-policy"]
    detail = c.get(f"/dev/outbox/{mid}")
    assert detail.status_code == 200
    assert f'href="{LINK}"' in detail.text  # the one link is clickable for local testing
    assert "default-src 'none'" in detail.headers["content-security-policy"]


def test_outbox_viewer_escapes_what_it_shows(mail_env):
    mid = send(templates.security_notice("new.person@corp.test",
                                         headline="<script>alert(1)</script>"))
    c = _local()
    page, detail = c.get("/dev/outbox"), c.get(f"/dev/outbox/{mid}")
    for r in (page, detail):
        assert r.status_code == 200
        assert "<script>" not in r.text and "&lt;script&gt;" in r.text


@pytest.mark.parametrize("env", ["production", "Production ", "staging", "prod", ""])
def test_outbox_viewer_is_404_outside_development(monkeypatch, mail_env, env):
    """Security review H1: an allow-list, not "anything but production"."""
    mid = send(_invite())
    monkeypatch.setattr(settings, "ENV", env)
    c = _local()
    for path in _viewer_paths(mid):
        r = c.get(path)
        assert r.status_code == 404 and LINK not in r.text, path


def test_outbox_viewer_is_off_unless_switched_on(monkeypatch, mail_env):
    mid = send(_invite())
    monkeypatch.setattr(settings, "DEV_OUTBOX_VIEWER", False)
    for path in _viewer_paths(mid):
        assert _local().get(path).status_code == 404, path


def test_outbox_viewer_is_404_off_this_machine(mail_env):
    mid = send(_invite())
    c = TestClient(app, client=("203.0.113.9", 50000), base_url="http://localhost:8000")
    for path in _viewer_paths(mid):
        assert c.get(path).status_code == 404, path


@pytest.mark.parametrize("host", ["attacker.example:8000", "attacker.example", "127.0.0.1.nip.io",
                                  "testserver", "192.168.1.5:5173"])
def test_outbox_viewer_refuses_other_host_names(mail_env, host):
    """DNS rebinding: a page on attacker.example whose name now points at
    127.0.0.1 connects from loopback but still sends its own Host."""
    mid = send(_invite())
    for path in _viewer_paths(mid):
        assert _local().get(path, headers={"Host": host}).status_code == 404, (host, path)


@pytest.mark.parametrize("host", ["localhost:8000", "localhost", "127.0.0.1:8000", "[::1]:8000"])
def test_outbox_viewer_answers_local_host_names(mail_env, host):
    mid = send(_invite())
    assert _local().get(f"/dev/outbox/{mid}", headers={"Host": host}).status_code == 200


# every header that a proxy, a load balancer or a CDN is known to add, one of them alone (the final security
# review, po-auth-7; N3769): the list of the landing page's tests (the backend's test_local_run_landing.py)
FORWARDED = ("Forwarded", "Via", "X-Forwarded-For", "X-Forwarded-Host", "X-Forwarded-Proto", "X-Real-IP",
             "X-Forwarded-Port", "X-Forwarded-Server", "X-Forwarded-Prefix", "X-Forwarded-Anything",
             "X-Original-Forwarded-For", "X-Original-Host", "X-Client-IP", "X-Cluster-Client-IP",
             "X-ARR-ClientIP", "True-Client-IP", "CF-Connecting-IP", "CF-Connecting-IPv6", "CF-Ray",
             "CDN-Loop", "Fastly-Client-IP", "Fly-Client-IP", "X-Azure-ClientIP",
             "X-Envoy-External-Address", "X-Amzn-Trace-Id")


@pytest.mark.parametrize("header", FORWARDED)
def test_outbox_viewer_refuses_forwarded_requests(mail_env, header):
    """A proxy on this machine (or a trusted X-Forwarded-For) must not make
    a remote visitor look local."""
    mid = send(_invite())
    for path in _viewer_paths(mid):
        assert _local().get(path, headers={header: "127.0.0.1"}).status_code == 404, (header, path)


@pytest.mark.parametrize("site,code", [("cross-site", 404), ("same-site", 404),
                                       ("none", 200), ("same-origin", 200)])
def test_outbox_viewer_refuses_requests_from_other_sites(mail_env, site, code):
    mid = send(_invite())
    assert _local().get(f"/dev/outbox/{mid}", headers={"Sec-Fetch-Site": site}).status_code == code


def test_outbox_viewer_is_not_under_the_api_prefix(mail_env):
    """Like the backend's: the viewer lives outside /api, so nothing that
    forwards the API (a proxy, a dev server) makes it reachable."""
    mid = send(_invite())
    assert _local().get("/api/portal/dev/outbox").status_code == 404
    assert _local().get(f"/api/portal/dev/outbox/{mid}").status_code == 404
    assert not any(p.startswith("/api") for p in _viewer_paths(mid))


@pytest.mark.parametrize("env", ["production", " Production ", "staging", ""])
def test_the_outbox_is_never_written_outside_development(monkeypatch, mail_env, env):
    monkeypatch.setattr(settings, "ENV", env)
    with pytest.raises(MailNotConfigured, match="SMTP_HOST"):
        send(_invite())
    with pytest.raises(RuntimeError):
        outbox.save(mailer.build_message(_invite()))
    assert _eml_files(mail_env) == []


@pytest.mark.parametrize("mid", ["..%2F..%2Fconfig", "abc", "20260927T140000000000Z-zzzzzzzz",
                                 "20260927T140000000000Z-0123abcd"])
def test_outbox_viewer_rejects_unknown_or_malformed_ids(mail_env, mid):
    send(_invite())
    assert _local().get(f"/dev/api/outbox/{mid}").status_code == 404
    assert _local().get(f"/dev/outbox/{mid}").status_code == 404


def test_outbox_reads_only_its_own_files(mail_env, tmp_path):
    """An id is checked before it becomes a file name: nothing outside the
    outbox folder is ever read ("\\" separates folders on Windows)."""
    send(_invite())
    (tmp_path / "secret.eml").write_bytes(b"To: x@corp.test\nSubject: secret\n\nsecret\n")
    assert outbox.read("../secret") is None
    assert outbox.read("..\\secret") is None
    assert _local().get("/dev/api/outbox/..%5Csecret").status_code == 404


def test_outbox_ids_must_match_exactly(mail_env):
    """Reviews L2/L4: `$` also matched before a trailing newline - on
    Windows the file name was then invalid and the viewer answered 500."""
    mid = send(_invite())
    assert outbox.read(mid) is not None
    for bad in (mid + "\n", mid.replace("2", "\u0662", 1)):
        assert outbox.read(bad) is None
    assert _local().get(f"/dev/outbox/{mid}%0A").status_code == 404
    assert _local().get(f"/dev/api/outbox/{mid}%0A").status_code == 404


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_outbox_files_are_readable_only_by_their_owner(mail_env):
    """Security review L5: they hold live account links."""
    mid = send(_invite())
    assert (mail_env.stat().st_mode & 0o777) == 0o700
    assert ((mail_env / f"{mid}.eml").stat().st_mode & 0o777) == 0o600


def test_outbox_keeps_only_the_newest_messages(monkeypatch, mail_env):
    monkeypatch.setattr(outbox, "MAX_KEPT", 3)
    ids = [send(_invite(to=f"p{i}@corp.test")) for i in range(5)]
    assert [f.stem for f in _eml_files(mail_env)] == sorted(ids)[-3:]


# --- startup --------------------------------------------------------------
def test_startup_says_where_mail_goes(monkeypatch, mail_env):
    said = []
    monkeypatch.setattr(mailer.log, "info", lambda *a, **k: said.append(("info", a[0] % a[1:])))
    monkeypatch.setattr(mailer.log, "warning",
                        lambda *a, **k: said.append(("warning", a[0] % a[1:])))
    mailer.log_configuration()
    assert said[-1][0] == "info" and "outbox" in said[-1][1]

    monkeypatch.setattr(settings, "ENV", "production")
    mailer.log_configuration()
    assert said[-1][0] == "warning" and "SMTP_HOST" in said[-1][1]

    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.test")
    monkeypatch.setattr(settings, "SMTP_FROM", "no-reply@corp.test")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "s3cret")
    mailer.log_configuration()
    assert said[-1][0] == "info" and "smtp.example.test:587" in said[-1][1]
    assert all("s3cret" not in text for _, text in said)


# --- background sending (security review M3) ------------------------------
def test_enqueue_answers_at_once_and_sends_in_the_background(mail_env, smtp_server):
    """A request that must not reveal whether an account exists (forgot
    password) hands the message over and answers immediately, however slow
    the mail server is."""
    smtp_server.greeting_delay = 1.0
    started = time.monotonic()
    assert mailer.enqueue(_invite()) is True
    assert time.monotonic() - started < 0.3
    assert mailer.wait_until_sent(timeout=15)
    assert len(smtp_server.messages) == 1


def test_enqueue_refuses_a_bad_recipient_at_once(mail_env, smtp_server):
    with pytest.raises(InvalidMail):
        mailer.enqueue(Mail(to="a@corp.test, b@corp.test", subject="Hi", body="x", kind="reset"))
    assert mailer.wait_until_sent(timeout=5) and smtp_server.rcpts == []


def test_background_failures_are_logged_and_the_next_message_still_goes(monkeypatch, mail_env,
                                                                        smtp_server):
    logged = []
    monkeypatch.setattr(mailer.log, "error", lambda *a, **k: logged.append(a[0] % a[1:]))
    smtp_server.rcpt_reply = b"550 5.1.1 no such user\r\n"
    assert mailer.enqueue(_invite(to="gone@corp.test"))
    assert mailer.wait_until_sent(timeout=15)
    assert len(logged) == 1 and "g***@corp.test" in logged[0]
    smtp_server.rcpt_reply = b"250 2.1.5 ok\r\n"
    assert mailer.enqueue(_invite(to="next@corp.test"))
    assert mailer.wait_until_sent(timeout=15)
    assert len(smtp_server.messages) == 1


def test_background_configuration_errors_are_logged(monkeypatch, mail_env):
    logged = []
    monkeypatch.setattr(mailer.log, "error", lambda *a, **k: logged.append(a[0] % a[1:]))
    monkeypatch.setattr(settings, "ENV", "production")  # no SMTP_HOST: cannot send
    assert mailer.enqueue(_invite())
    assert mailer.wait_until_sent(timeout=15)
    assert len(logged) == 1 and "SMTP_HOST" in logged[0] and "n***@corp.test" in logged[0]


def _nothing_left():
    """The test's own queue, which nothing takes messages out of: emptied before the test ends, so the
    teardown's wait for the mail a test queued (FX115) finds none waiting - and does not fail it (FX129)."""
    while not mailer._queue.empty():
        mailer._queue.get_nowait()
        mailer._queue.task_done()


def test_a_full_queue_drops_the_message_and_says_so(monkeypatch, mail_env):
    import queue
    logged = []
    monkeypatch.setattr(mailer.log, "error", lambda *a, **k: logged.append(a[0] % a[1:]))
    monkeypatch.setattr(mailer, "_queue", queue.Queue(maxsize=1))
    monkeypatch.setattr(mailer, "_start_worker", lambda: None)  # nothing takes messages out
    assert mailer.enqueue(_invite(to="first@corp.test")) is True
    assert mailer.enqueue(_invite(to="second@corp.test")) is False
    assert len(logged) == 1 and "s***@corp.test" in logged[0]
    _nothing_left()


def test_the_ehlo_name_is_looked_up_once(monkeypatch, mail_env, smtp_server):
    """smtplib would call socket.getfqdn() - a DNS lookup without a timeout -
    on every connection."""
    calls = []
    monkeypatch.setattr(mailer.socket, "getfqdn", lambda *a: calls.append(1) or "mailer.corp.test")
    mailer._helo_name.cache_clear()
    try:
        send(_invite())
        send(_invite())
    finally:
        mailer._helo_name.cache_clear()
    assert calls == [1]
    assert [c for c in smtp_server.commands if c.upper().startswith("EHLO")] == [
        "ehlo mailer.corp.test"] * 2


def test_the_formatted_facts_stay_readable():
    """Times and plain text keep their colons; only something glued to a
    scheme is defanged."""
    mail = templates.security_notice("op@corp.test", headline="New sign-in",
                                     facts=[("When", "2026-09-27 14:00 UTC"),
                                            ("Browser", "Chrome on Windows")])
    assert "When: 2026-09-27 14:00 UTC" in mail.body
    assert "Browser: Chrome on Windows" in mail.body


def test_startup_logs_the_mail_settings_and_shutdown_waits_for_queued_mail(monkeypatch):
    """The backend's re-review: the sender is a daemon thread - a restart
    dropped resets still in the queue. The shutdown waits for them."""
    import app.main as main_module
    waited, said = [], []
    monkeypatch.setattr(main_module, "log_mail_configuration", lambda: said.append(1))
    monkeypatch.setattr(main_module, "wait_for_queued_mail",
                        lambda timeout: waited.append(timeout) or True)
    with TestClient(app):
        assert said == [1] and waited == []
    assert waited and waited[0] > 0


# --- /health: can this portal send account email? (review RF10) -----------------
_GOOD_SMTP = {"SMTP_HOST": "smtp.corp.test",
              "SMTP_FROM": "Awareness Portal <no-reply@corp.test>"}


@pytest.mark.parametrize("env,changes,mail", [
    ("development", {}, "outbox"),
    ("production", {}, "unconfigured"),                               # no PORTAL_SMTP_HOST
    ("production", _GOOD_SMTP, "ok"),
    ("production", {**_GOOD_SMTP, "SMTP_FROM": "a@corp.test, b@corp.test"}, "unconfigured"),
    ("production", {**_GOOD_SMTP, "SMTP_TLS": "none"}, "unconfigured"),  # not this machine
    ("production", {**_GOOD_SMTP, "SMTP_TLS": "tls"}, "unconfigured"),
    ("production", {**_GOOD_SMTP, "SMTP_CA_FILE": "no-such-ca.pem"}, "unconfigured"),
    ("production", {**_GOOD_SMTP, "PORTAL_URL": "http://portal.corp.test"}, "unconfigured"),
    ("development", {**_GOOD_SMTP, "PORTAL_URL": "http://localhost:8110"}, "ok"),
])
def test_health_says_whether_account_email_can_be_sent(monkeypatch, env, changes, mail):
    """RF10 (review SF-4): /health answered "ok" for a production portal that
    could not send a single activation or reset email. Only the verdict is
    public - the startup log says why."""
    monkeypatch.setattr(settings, "ENV", env)
    for name, value in changes.items():
        monkeypatch.setattr(settings, name, value)
    body = TestClient(app).get("/health").json()
    assert body["mail"] == mail
    assert body["status"] == ("degraded" if mail == "unconfigured" else "ok")
    assert "corp.test" not in str(body) and "PORTAL_" not in str(body)


def test_the_mail_check_is_worked_out_once_per_settings(monkeypatch):
    """/health is public and unthrottled: a TLS context reads the CA store
    (~35 ms), so it is built once per settings, not on every request."""
    from types import SimpleNamespace
    made = []
    real = ssl.create_default_context
    monkeypatch.setattr(mailer, "ssl", SimpleNamespace(
        create_default_context=lambda **k: made.append(k) or real(**k),
        SSLContext=ssl.SSLContext))
    monkeypatch.setattr(mailer, "_memo", None)
    monkeypatch.setattr(settings, "ENV", "production")
    for name, value in _GOOD_SMTP.items():
        monkeypatch.setattr(settings, name, value)
    client = TestClient(app)
    assert [client.get("/health").json()["mail"] for _ in range(3)] == ["ok"] * 3
    assert len(made) == 1
    monkeypatch.setattr(settings, "SMTP_FROM", "not an address")      # new settings
    assert client.get("/health").json()["mail"] == "unconfigured"


@pytest.mark.parametrize("env,url,name,value", [
    ("development", "http://localhost:8110", "ENV", "production"),
    ("production", "https://portal.corp.test", "SMTP_HOST", ""),
    ("production", "https://portal.corp.test", "SMTP_TLS", "tls"),
    ("production", "https://portal.corp.test", "SMTP_CA_FILE", "no-such-ca.pem"),
    ("production", "https://portal.corp.test", "SMTP_FROM", "not an address"),
    ("production", "https://portal.corp.test", "PORTAL_URL", "http://portal.corp.test"),
])
def test_a_changed_setting_is_checked_again(monkeypatch, env, url, name, value):
    """Every setting the mail check reads is part of what it is remembered for."""
    monkeypatch.setattr(mailer, "_memo", None)
    monkeypatch.setattr(settings, "ENV", env)
    monkeypatch.setattr(settings, "PORTAL_URL", url)
    for setting, good in _GOOD_SMTP.items():
        monkeypatch.setattr(settings, setting, good)
    assert mailer.status() == "ok"
    monkeypatch.setattr(settings, name, value)
    assert mailer.status() == "unconfigured"


@pytest.mark.parametrize("address", [
    "ann@acme.test" + chr(13) + chr(10) + "2026-09-29 WARNING forged",
    "a b@c d.test",
    "ann@acme.test" + chr(27) + "[31m",
    chr(0x2028) + "@x.test",
    "a@" + "b" * 500,
])
def test_a_masked_address_is_one_plain_word(address):
    """Review RF16 (security S2): mask() kept everything after the @, so a
    crafted address could break a log line and forge the next one."""
    out = mailer.mask(address)
    assert out.isascii() and all(c.isprintable() and not c.isspace() for c in out)
    assert len(out) <= 210


def test_a_real_address_is_masked_as_before():
    assert mailer.mask("ann.archer@acme.test") == "a***@acme.test"



def test_the_startup_line_names_the_viewer_where_the_portal_runs(monkeypatch, tmp_path):
    """Review RF25 (browser check F1): the line said localhost:<PORT> (8100)
    while the preview portal ran on 8110 - the address comes from PORTAL_URL.
    The line names the outbox's folder too, and a run's temporary folder may
    hold the port's digits (pytest's own are named pytest-<N>; the house's
    jobs name theirs by the clock): the folder is so named here, and the
    check reads the address, never the digits alone (N1809)."""
    monkeypatch.setattr(settings, "PORT", 8100)
    monkeypatch.setattr(settings, "PORTAL_URL", "http://localhost:8110/")
    monkeypatch.setattr(settings, "MAIL_OUTBOX_DIR", str(tmp_path / "pytest-8100" / "outbox"))
    said = []
    monkeypatch.setattr(mailer.log, "info", lambda *a, **k: said.append(a[0] % a[1:]))
    mailer.log_configuration()
    assert len(said) == 1 and "http://localhost:8110/dev/outbox" in said[0]
    assert "localhost:8100" not in said[0]


# --- a message that is not delivered tells its sender (Phase 7a, N127) --------------------------
def _watched(heard, to="watched@corp.test"):
    """A security notice whose sender wants to hear when it is not delivered."""
    return Mail(to=to, subject="Security notice", body="x", kind="notice", not_sent=lambda: heard.append(to))


def test_a_refused_message_tells_its_sender_once(monkeypatch, mail_env, smtp_server):
    failed = []
    monkeypatch.setattr(mailer.log, "exception", lambda *a, **k: failed.append(a[0] % a[1:]))
    smtp_server.rcpt_reply = b"451 4.7.1 try again later\r\n"
    heard = []
    assert mailer.enqueue(_watched(heard))
    assert mailer.enqueue(_invite())                      # refused too - and it has nobody to tell
    assert mailer.wait_until_sent(timeout=15)
    assert heard == ["watched@corp.test"] and failed == []
    smtp_server.rcpt_reply = b"250 2.1.5 ok\r\n"
    assert mailer.enqueue(_watched(heard, to="next@corp.test"))
    assert mailer.wait_until_sent(timeout=15)
    assert heard == ["watched@corp.test"] and len(smtp_server.messages) == 1   # delivered: nothing said


def test_a_message_that_cannot_be_queued_tells_its_sender(monkeypatch, mail_env):
    import queue
    heard = []
    with pytest.raises(InvalidMail):
        mailer.enqueue(_watched(heard, to="not an address"))
    monkeypatch.setattr(mailer, "_queue", queue.Queue(maxsize=1))
    monkeypatch.setattr(mailer, "_start_worker", lambda: None)  # nothing takes messages out
    assert mailer.enqueue(_invite(to="first@corp.test")) is True
    assert mailer.enqueue(_watched(heard, to="second@corp.test")) is False
    assert heard == ["not an address", "second@corp.test"]
    _nothing_left()


def test_a_sender_that_cannot_hear_it_is_logged_and_the_next_message_still_goes(monkeypatch, mail_env,
                                                                                smtp_server):
    logged = []
    monkeypatch.setattr(mailer.log, "exception", lambda *a, **k: logged.append(a[0] % a[1:]))
    smtp_server.rcpt_reply = b"451 4.7.1 try again later\r\n"

    def deaf():
        raise RuntimeError("the database is gone")
    assert mailer.enqueue(Mail(to="watched@corp.test", subject="Notice", body="x", kind="notice",
                               not_sent=deaf))
    assert mailer.wait_until_sent(timeout=15)
    assert len(logged) == 1 and "w***@corp.test" in logged[0]
    smtp_server.rcpt_reply = b"250 2.1.5 ok\r\n"
    assert mailer.enqueue(_invite())
    assert mailer.wait_until_sent(timeout=15)
    assert len(smtp_server.messages) == 1
