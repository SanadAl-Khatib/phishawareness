"""An email of the upkeep job or of an employee's alert counts as told only once it is sent
(Phase 7a, review SF1 - N127, FX26's upkeep and N12 parts; the request path's notices are
test_notice_not_delivered.py).

* The delayed emails (upkeep.deliver) go in the upkeep thread, after their claim is
  committed. Should the mail server refuse one (or none be set up), the claim is taken back
  in a short write of its own: the events are not told, not listed, and due again later
  (N131 - test_delayed_email_backs_off.py); the log names them.
* The administrators' daily summary (upkeep.summarise): an entry none of whose
  administrators could be emailed goes in the next summary; an entry one of them got stays
  summarised - the others are not sent it again - and the refused one is logged.
* An employee's alert (N12) is mailed before PhishAwareness answers: none of the
  administrators could be emailed - it comes off the record (the throttle reads it) and the
  answer is 503, so the portal's outbox tries again; one of them could - it is sent.
* The database - the organisation's lock included - is free while the mail server is asked
  (an SMTP server may take its whole timeout).
Only the outermost I/O is replaced: the mail server (smtplib's connection class).
"""
import smtplib
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

import app.db.base as base
from app.accounts import upkeep
from app.api import routes_portal
from app.config import settings
from app.db import models as m
from app.mail import mailer
from app.main import app
from app.tests import test_portal_security_alerts as alerts
from app.tests import test_review_list as review_list
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user
from app.tests.test_delayed_emails import STOPPED, _stopped_part_way
from app.tests.test_portal_security_alerts import _alert, _audited
from app.tests.test_sign_in_watch import _org

tid, clock, people, roster = watch.tid, watch.clock, review_list.people, alerts.roster   # their fixtures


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
        type(self).taken.append((msg["To"], msg["Subject"], msg.get_content()))
        return {}


class _Said:
    """A module's log, as heard here."""

    def __init__(self):
        self.lines = []

    def _note(self, msg, *args, **_kw):
        self.lines.append(msg % args)

    warning = error = info = exception = debug = _note

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


@pytest.fixture
def relay(dev_mail, monkeypatch):
    monkeypatch.setattr(mailer.smtplib, "SMTP", _Relay)
    for name, value in (("SMTP_HOST", "127.0.0.1"), ("SMTP_PORT", 2525), ("SMTP_TLS", "none"),
                        ("SMTP_USER", ""), ("SMTP_FROM", "PhishAwareness <no-reply@corp.test>")):
        monkeypatch.setattr(settings, name, value)
    _Relay.refuses, _Relay.taken, _Relay.meanwhile = (lambda to: True), [], None
    return _Relay


@pytest.fixture
def said(monkeypatch):
    heard = _Said()
    monkeypatch.setattr(upkeep, "log", heard)
    monkeypatch.setattr(routes_portal, "log", heard)
    return heard


def _another_writer(engine, statement: str, outcomes: list):
    """While the mail server is asked: can another connection write at once (busy_timeout 0)?"""
    def write():
        try:
            with engine.connect() as other:
                other.execute(text("PRAGMA busy_timeout = 0"))
                other.execute(text(statement))
                other.commit()
        except OperationalError:
            outcomes.append("held")
        else:
            outcomes.append("free")
    return write


def _busy_from_the_send_on(monkeypatch):
    """From the moment the mail server is asked, no transaction can commit."""
    def busy(self):
        raise OperationalError("COMMIT", {}, Exception("database is locked"))
    return lambda: monkeypatch.setattr(Session, "commit", busy)


def _unfinished(user) -> m.SignInEvent:
    with base.SessionLocal() as s:
        return s.query(m.SignInEvent).filter_by(user_id=user["id"], kind=m.SignInEventKind.unfinished).one()


# --- the delayed emails --------------------------------------------------------------------------------
@pytest.mark.parametrize("failure", ["refused", "not_configured"])
def test_a_delayed_email_not_sent_is_due_again_at_the_next_run(tid, clock, relay, said, monkeypatch, failure):
    """Review SF1: the mail server refuses the delayed email (or none is set up): its event
    is not told, not listed, and due again soon, where it goes (before: marked as told and
    listed for good - and the person's next such email held back an hour). Due again as long
    after as it had waited since it came due (N131, FX32): here 6 minutes."""
    user = make_user(tid, "operator")
    _stopped_part_way(user)
    clock[0] += timedelta(minutes=21)
    if failure == "not_configured":
        monkeypatch.setattr(settings, "SMTP_HOST", "")
        monkeypatch.setattr(settings, "ENV", "production")
    sent = upkeep.deliver(clock[0])
    assert mailer.wait_until_sent()                      # (before FX26 it went through the queue)
    row = _unfinished(user)
    again = clock[0] + timedelta(minutes=6)               # created 21 minutes ago: due since 6 (N131)
    assert (row.notified_at, row.listed_at, row.notify_after) == (None, None, again)
    assert sent == 0 and row.id in said.text
    relay.refuses = lambda to: False
    monkeypatch.setattr(settings, "SMTP_HOST", "127.0.0.1")
    monkeypatch.setattr(settings, "ENV", "development")
    assert upkeep.deliver(again) == 1
    assert [(to, subject) for to, subject, _ in relay.taken] == [(user["email"], STOPPED)]
    row = _unfinished(user)
    assert row.notified_at == again == row.listed_at


def test_the_database_is_free_while_the_delayed_email_goes(tid, clock, relay, fresh_db):
    user = make_user(tid, "operator")
    _stopped_part_way(user)
    outcomes = []
    relay.refuses = lambda to: False
    relay.meanwhile = _another_writer(fresh_db, "UPDATE sign_in_events SET kind = kind", outcomes)
    assert upkeep.deliver(clock[0] + timedelta(minutes=21)) == 1
    assert mailer.wait_until_sent() and outcomes == ["free"]


def test_events_whose_claim_cannot_be_taken_back_are_said_to_stay_told(tid, clock, relay, said, monkeypatch):
    user = make_user(tid, "operator")
    _stopped_part_way(user)
    relay.meanwhile = _busy_from_the_send_on(monkeypatch)
    assert upkeep.deliver(clock[0] + timedelta(minutes=21)) == 0
    row = _unfinished(user)
    assert row.notified_at is not None                                   # told, though not sent: lost
    assert [line for line in said.lines if row.id in line and "stay" in line] != []


# --- the administrators' daily summary ----------------------------------------------------------------
def _unsummarised() -> set[str]:
    """The entries on the "To review" list that wait for a summary."""
    e = m.SignInEvent
    with base.SessionLocal() as s:
        waiting = s.query(e.id).filter(e.listed_at.is_not(None), e.summarised_at.is_(None))
        return {row_id for (row_id,) in waiting}


def test_a_summary_no_administrator_got_goes_in_the_next_one(people, clock, relay, said):
    """Review SF1: the mail server refuses every summary - no entry counts as summarised
    (before: every entry marked for good, and never told), and the next summary carries them."""
    sent = upkeep.summarise(clock[0])
    assert mailer.wait_until_sent()                      # (before FX26 they went through the queue)
    waiting = {people[f"{name}_event"] for name in ("operator", "admin2", "admin", "foreign", "alone")}
    assert _unsummarised() == waiting                    # the boss's own is nobody else's to hear of
    assert sent == 0 and all(event in said.text for event in waiting)
    relay.refuses = lambda to: False
    assert upkeep.summarise(clock[0] + timedelta(days=1)) == 3
    admins = sorted(people[name]["email"] for name in ("admin", "admin2", "boss"))
    assert sorted(to for to, *_ in relay.taken) == admins
    assert _unsummarised() == set()


def test_a_summary_one_administrator_did_not_get_keeps_what_the_others_got(people, clock, relay, said):
    """N127 for several administrators: the super administrator's summary refused, the
    organisation administrators' taken - an entry one of them got stays summarised (they are
    not sent it again); the two only the super administrator sees go in the next summary,
    to them; the refused one is logged."""
    boss = people["boss"]["email"]
    relay.refuses = lambda to: to == boss
    sent = upkeep.summarise(clock[0])
    assert mailer.wait_until_sent()
    assert _unsummarised() == {people["foreign_event"], people["alone_event"]}
    assert sent == 2 and mailer.mask(boss) in said.text
    relay.refuses = lambda to: False
    relay.taken.clear()
    assert upkeep.summarise(clock[0] + timedelta(days=1)) == 1
    [(to, _, body)] = relay.taken
    assert to == boss and "2 entries about 2 accounts" in body


def test_the_database_is_free_while_the_summaries_go(people, clock, relay, fresh_db):
    outcomes = []
    relay.refuses = lambda to: False
    relay.meanwhile = _another_writer(fresh_db, "UPDATE sign_in_events SET kind = kind", outcomes)
    assert upkeep.summarise(clock[0]) == 3
    assert mailer.wait_until_sent() and outcomes == ["free"] * 3


def test_entries_whose_claim_cannot_be_taken_back_are_said_to_stay_summarised(people, clock, relay, said,
                                                                              monkeypatch):
    relay.meanwhile = _busy_from_the_send_on(monkeypatch)
    assert upkeep.summarise(clock[0]) == 0
    assert _unsummarised() == set()                                      # summarised, though not sent
    assert [line for line in said.lines if people["alone_event"] in line and "stay" in line] != []


# --- an employee's alert (N12) -------------------------------------------------------------------------
def test_an_alert_no_administrator_got_is_off_the_record_and_tried_again(roster, clock, relay, said):
    """Review SF1: no administrator could be emailed - the alert is not on the record and
    the answer is 503, so the portal's outbox tries again, and that try is not throttled
    (before: on the record as sent, answered "sent" - the portal done with it)."""
    people = _org(roster)
    r = _alert(roster, client=TestClient(app, raise_server_exceptions=False))
    assert mailer.wait_until_sent()                      # (before FX26 it went through the queue)
    assert _audited(roster) == []
    assert r.status_code == 503 and "could not be emailed" in r.json()["detail"]
    assert "copied_device" in said.text
    relay.refuses = lambda to: False
    assert _alert(roster).json() == {"status": "sent", "admins": 2}
    assert sorted(to for to, *_ in relay.taken) == sorted(people[n]["email"] for n in ("admin", "admin2"))


def test_an_alert_one_administrator_got_counts_as_sent(roster, clock, relay, said):
    """N127 for several administrators: one refused, another took it - it is sent; a try
    within the hour is throttled, so the one who got it is not sent it again; the refused
    one is logged."""
    people = _org(roster)
    refused, other = sorted(people[name]["email"] for name in ("admin", "admin2"))      # the first asked
    relay.refuses = lambda to: to == refused
    assert _alert(roster).json() == {"status": "sent", "admins": 1}
    assert [to for to, *_ in relay.taken] == [other] and len(_audited(roster)) == 1
    assert mailer.mask(refused) in said.text
    relay.refuses = lambda to: False
    assert _alert(roster).json() == {"status": "throttled", "admins": 0, "why": "hour"}


def test_the_organisation_is_free_while_the_mail_server_is_asked(roster, clock, relay, fresh_db):
    _org(roster)
    outcomes = []
    relay.refuses = lambda to: False
    lock = f"UPDATE tenants SET name = name WHERE id = '{roster}'"         # what _lock_organisation takes
    relay.meanwhile = _another_writer(fresh_db, lock, outcomes)
    assert _alert(roster).json() == {"status": "sent", "admins": 2}
    assert mailer.wait_until_sent() and outcomes == ["free", "free"]


def test_an_alert_that_cannot_come_off_the_record_is_said_to_stay(roster, clock, relay, said, monkeypatch):
    _org(roster)
    relay.meanwhile = _busy_from_the_send_on(monkeypatch)
    r = _alert(roster, client=TestClient(app, raise_server_exceptions=False))
    assert r.status_code == 503
    assert len(_audited(roster)) == 1 and "stays on the record" in said.text
