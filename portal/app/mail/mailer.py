"""Delivering the portal's account email - its OWN copy of the backend's
mailer (decision E: the portal has its own SMTP settings and dev outbox and
never relays through PhishAwareness). Keep the two in step.

Where a message goes:
  * PORTAL_SMTP_HOST set (any environment): that SMTP server - STARTTLS
    (default) or implicit TLS; PORTAL_SMTP_TLS=none only to a relay on this
    machine, because activation/reset links are as good as a password while
    they last.
  * no PORTAL_SMTP_HOST in development (settings.is_development()): the dev
    outbox (.eml files, outbox.py).
  * no PORTAL_SMTP_HOST anywhere else (production, staging...): nothing -
    MailNotConfigured.
A message the server does not accept raises MailDeliveryError (and is
logged); it never falls back to the outbox, so the caller can tell the user.
A bad recipient or a line break in a header raises InvalidMail before
anything is sent.

send() blocks on the network: call it from a `def` route or a worker
thread, never directly inside an async handler. enqueue() hands a message
to one background sender and returns at once - for a request whose answer
must not depend on the email or its timing (sign-up, forgot password); its
failures are only logged - and told to the message's own `not_sent`, when it has
one (Phase 7a, N127).
"""
from __future__ import annotations

import functools
import ipaddress
import logging
import queue
import re
import smtplib
import socket
import ssl
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formatdate, getaddresses, make_msgid, parseaddr
from pathlib import Path

from app.config import settings

log = logging.getLogger(__name__)

_TIMEOUT = 20  # seconds, per SMTP operation
QUEUE_MAX = 200  # messages waiting for the background sender
_PORTS = {"starttls": 587, "ssl": 465, "none": 25}
DEV_FROM = "Awareness Portal <no-reply@portal.invalid>"
# A plain ASCII address: dot-atom local part without "%" (routing) or "?"
# (an RFC 2047 "=?utf-8?q?...?=" word the email library would decode into a
# different To: header), host-name labels that neither start nor end with
# "-", at least two of them.
_LOCAL = r"[A-Za-z0-9!#$&'*+/=^_`{|}~-]+(?:\.[A-Za-z0-9!#$&'*+/=^_`{|}~-]+)*"
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_ADDRESS = re.compile(rf"(?P<local>{_LOCAL})@{_LABEL}(?:\.{_LABEL})+", re.ASCII)
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")  # incl. every line break


class MailError(Exception):
    """Base class of every mail failure."""


class InvalidMail(MailError, ValueError):
    """A recipient, header or link that must not be sent."""


class MailNotConfigured(MailError):
    """The settings do not allow sending (no SMTP in production, bad SMTP_*)."""


class MailDeliveryError(MailError):
    """The SMTP server could not be reached or did not accept the message."""


@dataclass(frozen=True)
class Mail:
    to: str
    subject: str
    body: str   # plain text
    kind: str   # "activation" | "confirm" | "reset" | "notice" (logs)
    # called when the message will NOT be delivered - it could not be queued (invalid, the queue
    # full), or the server refused it or sending it failed - so its sender can say so (Phase 7a,
    # N127: a security notice counts as told only once it is sent); never part of the message
    not_sent: Callable[[], None] | None = field(default=None, compare=False, repr=False)


def is_loopback_host(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_address(value: str) -> str:
    """One bare address - no display name, no list, nothing that could
    become a second header or recipient."""
    m = _ADDRESS.fullmatch(value) if isinstance(value, str) and len(value) <= 254 else None
    if m is None or len(m.group("local")) > 64:
        raise InvalidMail("the recipient must be one plain email address")
    return value


def _check_subject(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 250 or _CONTROL.search(value):
        raise InvalidMail("the subject must be one line of text")
    return value


# what an address may contain (RFC 5322 atext, dots, @); anything else is dropped
_NOT_IN_AN_ADDRESS = re.compile("[^A-Za-z0-9.!#$%&'*+/=?^_`{|}~@-]")


def _mask(address: str) -> str:
    """For logs: n***@corp.test. Only characters an address can have, at most
    200: a crafted "address" cannot break a log line or forge the next one
    (review S2)."""
    local, _, domain = _NOT_IN_AN_ADDRESS.sub("", str(address))[:200].rpartition("@")
    return f"{local[:1]}***@{domain}" if local else "***"


mask = _mask            # the same masking for other modules' log lines


def _transport() -> str:
    if settings.SMTP_HOST:
        return "smtp"
    if not settings.is_development():
        raise MailNotConfigured(
            "PORTAL_SMTP_HOST is not set: the portal cannot send account email (activation, "
            f"password resets) outside development (PORTAL_ENV={settings.ENV!r}) - set the "
            "PORTAL_SMTP_* settings")
    return "outbox"


def _smtp_settings() -> tuple[str, int, str, ssl.SSLContext | None]:
    """Host, port, TLS mode and the TLS context (None for mode none), or
    MailNotConfigured - also for an SMTP_CA_FILE that cannot be used."""
    host, mode = settings.SMTP_HOST, settings.SMTP_TLS
    if mode not in _PORTS:
        raise MailNotConfigured(f"PORTAL_SMTP_TLS must be starttls, ssl or none, not {mode!r}")
    if mode == "none" and not is_loopback_host(host):
        raise MailNotConfigured(
            f"PORTAL_SMTP_TLS=none is only allowed for a relay on this machine, not {host}: "
            "account links would cross the network unencrypted - use starttls or ssl")
    context = None
    if mode != "none":
        try:  # verifies the chain and the host name; a CA file replaces the system store
            context = ssl.create_default_context(cafile=settings.SMTP_CA_FILE or None)
        except (OSError, ValueError) as exc:  # missing file, not PEM (ssl.SSLError is an OSError)
            raise MailNotConfigured(
                f"PORTAL_SMTP_CA_FILE {settings.SMTP_CA_FILE!r} cannot be used: {exc}") from None
    return host, settings.SMTP_PORT or _PORTS[mode], mode, context


def _sender() -> str:
    if not settings.SMTP_HOST:
        return DEV_FROM
    raw = settings.SMTP_FROM
    pairs = getaddresses([raw]) if raw else []
    if len(pairs) != 1 or _CONTROL.search(raw) or not _ADDRESS.fullmatch(pairs[0][1]):
        raise MailNotConfigured(
            "PORTAL_SMTP_FROM must be one sender address, e.g. Awareness Portal "
            "<no-reply@example.com>")
    return raw


def build_message(mail: Mail) -> EmailMessage:
    to = check_address(mail.to)
    subject = _check_subject(mail.subject)
    sender = _sender()
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = formatdate(usegmt=True)
    msg["Message-ID"] = make_msgid(domain=parseaddr(sender)[1].rpartition("@")[2])
    msg["Auto-Submitted"] = "auto-generated"  # RFC 3834: no auto-replies to this
    msg["X-Auto-Response-Suppress"] = "All"   # nor Exchange out-of-office notes
    msg.set_content(mail.body)
    return msg


def _reason(exc: Exception, to: str) -> str:
    """What went wrong, for the log - with the recipient masked (servers
    echo it: "<name@corp.com>: Recipient address rejected")."""
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        code, text = next(iter(exc.recipients.values()), (None, b""))
        reason = f"recipient refused: {code} {text!r}"
    elif isinstance(exc, smtplib.SMTPResponseException):
        reason = f"{exc.smtp_code} {exc.smtp_error!r}"
    else:
        reason = f"{type(exc).__name__}: {exc}"
    return re.sub(re.escape(to), _mask(to), reason, flags=re.IGNORECASE)[:300]


def _deliver_smtp(msg: EmailMessage, kind: str) -> None:
    host, port, mode, context = _smtp_settings()
    to = msg["To"]
    try:
        if mode == "ssl":
            conn = smtplib.SMTP_SSL(host, port, timeout=_TIMEOUT, context=context,
                                    local_hostname=_helo_name())
        else:
            conn = smtplib.SMTP(host, port, timeout=_TIMEOUT, local_hostname=_helo_name())
        with conn:
            if mode == "starttls":
                conn.starttls(context=context)
            if settings.SMTP_USER:
                conn.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            conn.send_message(msg)
    except (smtplib.SMTPException, OSError) as exc:
        log.error("mail: %s to %s not delivered by %s:%s: %s",
                  kind, _mask(to), host, port, _reason(exc, to))
        # from None: the SMTP error holds the full address; the log line above
        # has what an operator needs
        raise MailDeliveryError("the mail server did not accept the message") from None


@functools.lru_cache(maxsize=1)
def _helo_name() -> str:
    """This host's name for EHLO, looked up once: smtplib would otherwise call
    socket.getfqdn() - a DNS lookup with no timeout - on every connection."""
    return socket.getfqdn() or "localhost"


def send(mail: Mail) -> str:
    """Deliver `mail`. Returns "smtp", or the dev outbox id of the saved copy.
    Raises InvalidMail, MailNotConfigured or MailDeliveryError."""
    where = _transport()
    if where == "smtp":
        _smtp_settings()  # refuse bad settings before building anything
    msg = build_message(mail)
    if where == "outbox":
        from app.mail import outbox
        mid = outbox.save(msg)
        log.info("mail: %s to %s saved as a file, not sent: %s", mail.kind, _mask(mail.to),
                 Path(settings.MAIL_OUTBOX_DIR) / f"{mid}.eml")
        return mid
    _deliver_smtp(msg, mail.kind)
    log.info("mail: %s to %s sent", mail.kind, _mask(mail.to))
    return "smtp"


_queue: queue.Queue = queue.Queue(maxsize=QUEUE_MAX)
_worker: threading.Thread | None = None
_worker_lock = threading.Lock()


def enqueue(mail: Mail) -> bool:
    """Send `mail` in the background and return at once. A bad recipient or
    subject still raises InvalidMail here; everything that goes wrong later
    is logged. False (logged) when QUEUE_MAX messages are already waiting.
    Whenever it will not be delivered, its `not_sent` is called (N127)."""
    try:
        check_address(mail.to)
        _check_subject(mail.subject)
    except InvalidMail:
        _not_sent(mail)
        raise
    try:
        _queue.put_nowait(mail)
    except queue.Full:
        log.error("mail: %s messages already waiting - %s to %s dropped",
                  QUEUE_MAX, mail.kind, _mask(mail.to))
        _not_sent(mail)
        return False
    _start_worker()
    return True


def _not_sent(mail: Mail) -> None:
    """`mail` will not be delivered: its sender hears of it (Mail.not_sent).
    Nothing that raises reaches the caller or stops the background sender."""
    if mail.not_sent is None:
        return
    try:
        mail.not_sent()
    except Exception:  # deliberate: the next message must still go
        log.exception("mail: %s to %s not sent - and telling its sender failed", mail.kind, _mask(mail.to))


def _start_worker() -> None:
    global _worker
    with _worker_lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_send_queued, name="mail-sender", daemon=True)
            _worker.start()


def _send_queued() -> None:
    while True:
        mail = _queue.get()
        sent = False
        try:
            send(mail)
            sent = True
        except MailDeliveryError:
            pass  # send() has logged it
        except MailError as exc:
            log.error("mail: %s to %s not sent: %s", mail.kind, _mask(mail.to), exc)
        except Exception:  # the sender must outlive any one message
            log.exception("mail: %s to %s failed", mail.kind, _mask(mail.to))
        finally:
            if not sent:
                _not_sent(mail)       # before task_done: wait_until_sent() waits for it too
            _queue.task_done()


def pending() -> int:
    """Emails queued or being sent (the shutdown log)."""
    return _queue.unfinished_tasks


def wait_until_sent(timeout: float = 30) -> bool:
    """True once every message queued so far has been handled (tests, shutdown)."""
    deadline = time.monotonic() + timeout
    while _queue.unfinished_tasks:
        if time.monotonic() > deadline:
            return False
        time.sleep(0.01)
    return True


_memo: tuple | None = None       # (settings it was worked out for, status)


def status() -> str:
    """For /health (review SF-4): "ok" (the SMTP settings can be used),
    "outbox" (development: the dev outbox) or "unconfigured" (this portal
    cannot send account email - the startup log says why). Worked out once
    per settings: a TLS context reads the CA store (~35 ms) and /health is
    public. A CA file changed on disk is seen after a restart."""
    global _memo
    key = (settings.ENV, settings.SMTP_HOST, settings.SMTP_TLS, settings.SMTP_CA_FILE,
           settings.SMTP_FROM, settings.PORTAL_URL)
    memo = _memo
    if memo is None or memo[0] != key:
        memo = _memo = (key, _status())
    return memo[1]


def _status() -> str:
    try:
        if _transport() == "outbox":
            return "outbox"
        _smtp_settings()
        _sender()
    except MailNotConfigured:
        return "unconfigured"
    if not settings.is_development() and not settings.PORTAL_URL.lower().startswith("https://"):
        return "unconfigured"          # every account link would be refused
    return "ok"


def log_configuration() -> None:
    """One startup line saying where account email goes (never the password)."""
    try:
        if _transport() == "outbox":
            log.info("mail: no PORTAL_SMTP_HOST - account email is saved in the dev outbox "
                     "%s (%s)", settings.MAIL_OUTBOX_DIR,
                     f"read it at {settings.PORTAL_URL.rstrip('/')}/dev/outbox on this machine"
                     if settings.DEV_OUTBOX_VIEWER else
                     "set PORTAL_DEV_OUTBOX_VIEWER=1 to read it in a browser on this machine")
            return
        host, port, mode, _ = _smtp_settings()
        log.info("mail: account email goes to %s:%s (%s) from %s", host, port, mode, _sender())
    except MailNotConfigured as exc:
        log.warning("mail: %s", exc)
    if not settings.is_development() and not settings.PORTAL_URL.lower().startswith("https://"):
        log.warning("mail: PORTAL_URL %r is not https - account links (activation, reset) "
                    "are refused outside development", settings.PORTAL_URL)
