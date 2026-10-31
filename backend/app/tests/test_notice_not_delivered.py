"""A security notice counts as told only once it is sent (Phase 7a, review SF1 - N127).

The sign-in watch marks an event as told (`notified_at`) when it writes it - the
throttles read that mark: one new-device email a day per browser, one
new-network email a day per account, one tries-used-up email an hour - and the
notice itself goes later, through the mail queue. A notice the mail server
refuses (or the queue drops) now takes its event's mark away again, so the
next such event still mails; the log names the event. Only the outermost I/O is
replaced here: the mail server (smtplib's connection class).
"""
import smtplib
from datetime import timedelta

import pytest

import app.db.base as base
from app.accounts import sign_in_watch
from app.config import settings
from app.db import models as m
from app.mail import mailer
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user
from app.tests.test_session_browser import _thief
from app.tests.test_session_networks import _confirm, _from
from app.tests.test_sign_in_watch import AWAY, CHROME, NOTICE, _browser, _sign_in, _wrong_codes

tid, clock = watch.tid, watch.clock      # its fixtures: an organisation with a portal token, a set clock


class _Relay:
    """The mail server: it refuses every message while `refusing` (a provider's
    per-minute limit, say), else takes it."""
    refusing = True
    taken: list = []

    def __init__(self, host, port, timeout=None, context=None, local_hostname=None):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return None

    def send_message(self, msg):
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
def relay(dev_mail, monkeypatch):
    monkeypatch.setattr(mailer.smtplib, "SMTP", _Relay)
    for name, value in (("SMTP_HOST", "127.0.0.1"), ("SMTP_PORT", 2525), ("SMTP_TLS", "none"),
                        ("SMTP_USER", ""), ("SMTP_FROM", "PhishAwareness <no-reply@corp.test>")):
        monkeypatch.setattr(settings, name, value)
    _Relay.refusing, _Relay.taken = True, []
    return _Relay


def _rows(user, kind) -> list[m.SignInEvent]:
    with base.SessionLocal() as s:
        return s.query(m.SignInEvent).filter_by(user_id=user["id"], kind=m.SignInEventKind(kind)).all()


def test_a_refused_new_device_notice_does_not_silence_the_next_one(tid, clock, relay, monkeypatch):
    """Review SF1: the server refuses the first new-device notice; a second new-device
    sign-in from that browser within the day still mails (before: silenced for 24 hours by
    the lost notice's mark)."""
    said = _Said()
    monkeypatch.setattr(sign_in_watch, "log", said, raising=False)
    user = make_user(tid, "operator")
    _sign_in(user, clock, _browser())                              # the first sign-in: quiet
    _sign_in(user, clock, _browser(ua=CHROME))                     # a new device - refused
    assert mailer.wait_until_sent()
    [refused] = _rows(user, "new_device")
    assert refused.notified_at is None
    assert [line for line in said.lines if refused.id in line] != []   # the log names the event
    relay.refusing = False
    clock[0] += timedelta(hours=1)
    _sign_in(user, clock, _browser(ua=CHROME))                     # another new Chrome, within the day
    assert mailer.wait_until_sent()
    assert relay.taken == [(user["email"], NOTICE + sign_in_watch.NEW_DEVICE)]


# --- every notice of an event marked as told -----------------------------------------------------
def _new_device(user, clock):
    _sign_in(user, clock, _browser())
    _sign_in(user, clock, _browser(ua=CHROME))


def _new_network(user, clock):
    home = _browser()
    _sign_in(user, clock, home)
    _sign_in(user, clock, _browser(ip=AWAY, device=home.cookies.get("pa_device")))


def _copied_device(user, clock):
    home = _browser()
    _sign_in(user, clock, home)
    _sign_in(user, clock, _browser(ua=CHROME, device=home.cookies.get("pa_device")))


def _tries_used_up(user, clock):
    _wrong_codes(user, _browser(), 5)


def _code_lock(user, clock):
    with base.SessionLocal() as s:                                 # nine wrong codes a moment ago
        row = s.query(m.UserTotp).filter_by(user_id=user["id"]).one()
        row.failed_count, row.failed_since = 9, clock[0]
        s.commit()
    _wrong_codes(user, _browser(), 1)                              # the tenth locks the code checks


def _different_browser(user, clock):
    home = _browser()
    _sign_in(user, clock, home)
    _thief(home.cookies.get("pa_session"), ua=CHROME).get("/api/v1/auth/session")


def _network_code_failed(user, clock):
    home = _browser()
    _sign_in(user, clock, home)
    away = _from(home, AWAY)
    for _ in range(5):
        _confirm(away, "000000")


def _wasnt_me(user, clock):
    home = _browser()
    _sign_in(user, clock, home)
    home.post("/api/v1/security/wasnt-me", headers={"X-CSRF-Token": home.cookies.get("pa_csrf")})


@pytest.mark.parametrize("kind, trigger", [
    ("new_device", _new_device), ("new_network", _new_network), ("copied_device", _copied_device),
    ("tries_used_up", _tries_used_up), ("code_lock", _code_lock), ("different_browser", _different_browser),
    ("network_code_failed", _network_code_failed), ("wasnt_me", _wasnt_me)])
def test_a_refused_notice_leaves_its_event_not_told(tid, clock, relay, kind, trigger):
    user = make_user(tid, "operator")
    trigger(user, clock)
    assert mailer.wait_until_sent()
    assert [row.notified_at for row in _rows(user, kind)] == [None]


def test_a_delivered_notice_keeps_its_event_told(tid, clock, relay):
    relay.refusing = False
    user = make_user(tid, "operator")
    _new_device(user, clock)
    assert mailer.wait_until_sent()
    assert [row.notified_at is not None for row in _rows(user, "new_device")] == [True]
