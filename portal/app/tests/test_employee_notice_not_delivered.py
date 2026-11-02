"""A security notice counts as told only once it is sent - for employees (Phase 7a, review
SF1 - N127; the backend's test_notice_not_delivered.py, for the portal).

The portal's sign-in watch marks an event as told (`notified_at`) when it writes it - the
throttles read that mark - and the notice goes later, through the mail queue. A notice the
mail server refuses (or the queue drops) now takes its event's mark away again, so the next
such event still mails; the log names the event. Only the outermost I/O is replaced: the
mail server (smtplib's connection class).
"""
import smtplib
import threading

import pytest

import app.db as dbm
from app import models as m
from app.accounts import mfa
from app.accounts import sign_in_watch as watch
from app.config import settings
from app.mail import mailer
from app.tests import test_employee_session_networks as nets
from app.tests import test_employee_sign_in_watch as w

# that module's fixtures: the mail outbox (autouse), the sessions' clock, Ann's account
mail_env, clock, ann = w.mail_env, w.clock, w.ann
ANN, CHROME, CAFE, HOME = w.ANN, w.CHROME, w.CAFE, w.HOME
_browser, _sign_in, _wrong_codes, _events = w._browser, w._sign_in, w._wrong_codes, w._events


class _Relay:
    """The mail server: it refuses every message while `refusing` (a provider's
    per-minute limit, say), else takes it."""
    refusing = True
    taken: list = []
    go = threading.Event()

    def __init__(self, host, port, timeout=None, context=None, local_hostname=None):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return None

    def send_message(self, msg):
        type(self).go.wait(10)
        if type(self).refusing:
            raise smtplib.SMTPDataError(451, b"4.7.1 too many messages - try again later")
        type(self).taken.append((msg["To"], msg["Subject"]))
        return {}


class _Said:
    """The watch's log, as heard here."""

    def __init__(self):
        self.lines = []

    def warning(self, msg, *args, **_kw):
        self.lines.append(msg % args)


@pytest.fixture
def relay(mail_env, monkeypatch):
    """The mail server answers only once the test lets it (`go`): the portal's test database is ONE
    connection every thread shares (StaticPool), so the mail sender's write must not run while a
    request on the test's thread still holds it - its teardown would roll that write back."""
    monkeypatch.setattr(mailer.smtplib, "SMTP", _Relay)
    for name, value in (("SMTP_HOST", "127.0.0.1"), ("SMTP_PORT", 2525), ("SMTP_TLS", "none"),
                        ("SMTP_USER", ""), ("SMTP_FROM", "Awareness Portal <no-reply@portal.test>")):
        monkeypatch.setattr(settings, name, value)
    _Relay.refusing, _Relay.taken, _Relay.go = True, [], threading.Event()
    return _Relay


def test_a_refused_new_device_notice_does_not_silence_the_next_one(ann, clock, relay, monkeypatch):
    """Review SF1: the server refuses the first new-device notice; a second new-device
    sign-in from that browser within the day still mails (before: silenced for 24 hours by
    the lost notice's mark)."""
    said = _Said()
    monkeypatch.setattr(watch, "log", said, raising=False)
    _sign_in(_browser())                                           # the first sign-in: quiet
    _sign_in(_browser(ua=CHROME))                                  # a new device - refused
    relay.go.set()
    assert mailer.wait_until_sent(10)
    [refused] = _events(ann, "new_device")
    assert refused.notified_at is None
    assert [line for line in said.lines if refused.id in line] != []   # the log names the event
    relay.refusing = False
    clock.advance(hours=1)
    _sign_in(_browser(ua=CHROME))                                  # another new Chrome, within the day
    assert mailer.wait_until_sent(10)
    assert [(to, subject.endswith(w.NEW_DEVICE)) for to, subject in relay.taken] == [(ANN, True)]


# --- every notice of an event marked as told -----------------------------------------------------
def _new_device(ann, clock):
    _sign_in(_browser())
    _sign_in(_browser(ua=CHROME))


def _new_network(ann, clock):
    device = w._device(_sign_in(_browser()))
    _sign_in(_browser(ip=CAFE, cookie=device))


def _copied_device(ann, clock):
    device = w._device(_sign_in(_browser()))
    _sign_in(_browser(ua=CHROME, cookie=device))


def _tries_used_up(ann, clock):
    _wrong_codes(_browser(), mfa.TRIES_PER_SIGN_IN)


def _code_lock(ann, clock):
    with dbm.SessionLocal() as db:                                 # nine wrong codes a moment ago
        row = db.query(m.PortalUserTotp).filter_by(user_id=ann).one()
        row.failed_count, row.failed_since = 9, clock.t
        db.commit()
    _wrong_codes(_browser(), 1)                                    # the tenth locks the code checks


def _different_browser(ann, clock):
    home = _browser()
    _sign_in(home)
    nets._from(home, HOME, ua=CHROME).get(nets.SESSION)


def _network_code_failed(ann, clock):
    home = _browser()
    _sign_in(home)
    away = nets._from(home, CAFE)
    for _ in range(5):
        nets._confirm(away, "000000")


def _wasnt_me(ann, clock):
    home = _browser()
    _sign_in(home)
    nets._report(home)


@pytest.mark.parametrize("kind, trigger", [
    ("new_device", _new_device), ("new_network", _new_network), ("copied_device", _copied_device),
    ("tries_used_up", _tries_used_up), ("code_lock", _code_lock), ("different_browser", _different_browser),
    ("network_code_failed", _network_code_failed), ("wasnt_me", _wasnt_me)])
def test_a_refused_notice_leaves_its_event_not_told(ann, clock, relay, kind, trigger):
    trigger(ann, clock)
    relay.go.set()
    assert mailer.wait_until_sent(10)
    assert [row.notified_at for row in _events(ann, kind)] == [None]


def test_a_delivered_notice_keeps_its_event_told(ann, clock, relay):
    relay.refusing = False
    _new_device(ann, clock)
    relay.go.set()
    assert mailer.wait_until_sent(10)
    assert [row.notified_at is not None for row in _events(ann, "new_device")] == [True]
