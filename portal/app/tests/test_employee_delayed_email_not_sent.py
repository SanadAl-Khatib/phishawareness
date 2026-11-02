"""A delayed email counts as told only once it is sent - for employees (Phase 7a, review SF1 -
N127, FX26's upkeep part; the backend's test_refused_mail_is_tried_again.py, for the portal).

The upkeep job claims a delayed email's events (told, and an `unfinished` one listed for the
administrators) and commits that BEFORE the email goes - in the upkeep thread itself now, not
through the mail queue. Should the mail server refuse it (or none be set up), the claim is
taken back in a short write of its own: the events are not told, not listed, and due again
at the next run; the log names them. Only the outermost I/O is replaced: the mail server
(smtplib's connection class).
"""
import smtplib
from datetime import timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

import app.db as dbm
from app import models as m
from app import upkeep
from app.accounts import sign_in_watch as watch
from app.config import settings
from app.mail import mailer
from app.tests import test_employee_delayed_emails as delayed
from app.tests import test_employee_sign_in_watch as w
from app.tests.test_employee_alert_outbox import T0, make_employee_on

# that module's fixtures: the mail outbox (autouse), the sessions' clock, Ann's account
mail_env, clock, ann = w.mail_env, w.clock, w.ann
ANN, STOPPED, _events, _stopped = w.ANN, delayed.STOPPED, w._events, delayed._stopped


class _Relay:
    """The mail server: it refuses a message when `refuses(to)` says so - every one at
    first (a provider's per-minute limit, a relay restarting) - else takes it;
    `meanwhile` runs while it is asked."""
    refuses = None
    taken: list = []
    meanwhile = None

    def __init__(self, host, port, timeout=None, context=None, local_hostname=None):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return None

    def send_message(self, msg):
        if type(self).meanwhile is not None:
            type(self).meanwhile()
        if type(self).refuses(msg["To"]):
            raise smtplib.SMTPDataError(451, b"4.7.1 too many messages - try again later")
        type(self).taken.append((msg["To"], msg["Subject"]))
        return {}


@pytest.fixture
def relay(mail_env, monkeypatch):
    monkeypatch.setattr(mailer.smtplib, "SMTP", _Relay)
    for name, value in (("SMTP_HOST", "127.0.0.1"), ("SMTP_PORT", 2525), ("SMTP_TLS", "none"),
                        ("SMTP_USER", ""), ("SMTP_FROM", "Awareness Portal <no-reply@portal.test>")):
        monkeypatch.setattr(settings, name, value)
    _Relay.refuses, _Relay.taken, _Relay.meanwhile = (lambda to: True), [], None
    return _Relay


@pytest.mark.parametrize("failure", ["refused", "not_configured"])
def test_a_delayed_email_not_sent_is_due_again_at_the_next_run(ann, clock, relay, caplog, monkeypatch,
                                                               failure):
    """Review SF1: the mail server refuses the delayed email (or none is set up): its event
    is not told, not listed, and due again at the next run, where it goes (before: marked as
    told and listed for good - and the employee's next such email held back an hour)."""
    _stopped()
    due = clock.t + timedelta(minutes=20)
    if failure == "not_configured":
        monkeypatch.setattr(settings, "SMTP_HOST", "")
        monkeypatch.setattr(settings, "ENV", "production")
    sent = upkeep.deliver(due)
    assert mailer.wait_until_sent(10)                    # (before FX26 it went through the queue)
    [event] = _events(ann, "unfinished")
    assert (event.notified_at, event.listed_at, event.notify_after) == (None, None, due + upkeep.EVERY)
    assert sent == 0 and event.id in caplog.text
    relay.refuses = lambda to: False
    monkeypatch.setattr(settings, "SMTP_HOST", "127.0.0.1")
    monkeypatch.setattr(settings, "ENV", "development")
    assert upkeep.deliver(due + upkeep.EVERY) == 1
    assert [(to, subject.endswith(STOPPED)) for to, subject in relay.taken] == [(ANN, True)]
    [event] = _events(ann, "unfinished")
    assert event.notified_at == due + upkeep.EVERY == event.listed_at


def test_no_database_connection_is_held_while_the_mail_server_is_asked(file_db, relay):
    """On a database FILE (one connection per session, as in production): the claim is
    committed before the email goes - nothing is held, and another writer is not kept
    waiting (an SMTP server may take its whole timeout)."""
    user = make_employee_on(file_db)
    with dbm.SessionLocal() as db:                       # a pause nobody answered, due now
        db.add(m.PortalSignInEvent(user_id=user, kind=watch.NETWORK_PAUSED_KIND, session_id="ended-long-ago",
                                   ua_family="Chrome on Windows", ip_prefix="203.0.113.0/24",
                                   created_at=T0 - timedelta(minutes=15), notify_after=T0))
        db.commit()
    held = []

    def meanwhile():
        held.append(file_db.pool.checkedout())
        with file_db.connect() as other:
            other.execute(text("PRAGMA busy_timeout = 0"))
            other.execute(text("UPDATE portal_sign_in_events SET kind = kind"))
            other.commit()
    relay.refuses, relay.meanwhile = (lambda to: False), meanwhile
    assert upkeep.deliver(T0) == 1
    assert mailer.wait_until_sent(10) and held == [0] and relay.taken != []


def test_events_whose_claim_cannot_be_taken_back_are_said_to_stay_told(ann, clock, relay, caplog,
                                                                       monkeypatch):
    _stopped()

    def busy(self):
        raise OperationalError("COMMIT", {}, Exception("database is locked"))
    relay.meanwhile = lambda: monkeypatch.setattr(Session, "commit", busy)       # from the send on
    assert upkeep.deliver(clock.t + timedelta(minutes=20)) == 0
    [event] = _events(ann, "unfinished")
    assert event.notified_at is not None                                         # told, though not sent: lost
    assert [r for r in caplog.records if event.id in r.getMessage() and "stay" in r.getMessage()] != []
