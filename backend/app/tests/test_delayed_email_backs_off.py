"""A delayed sign-in email the mail server keeps refusing backs off, then is given up
(Phase 7a, FX32 - design call N131; the portal's twin is test_employee_delayed_email_backs_off.py).

* After a refused send (or no mail server set up) each event waits as long as it has
  already waited since it first came due (created_at + sign_in_watch.DELAY) - at least one
  run (upkeep.EVERY), at most the hourly rate (sign_in_watch.DELAYED_EVERY): a short outage
  is retried within minutes, a lasting one once an hour - not at every run for ever.
* Once an event is a day old (sign_in_watch.DELAYED_GIVE_UP), a refused send gives it up:
  never due again and not told (it was not) - but it keeps its place on the
  administrators' "To review" list where its kind is listed (unfinished, bad_code): the
  owner could not be told, the list is what is left. ONE error line names them.
* In one person's batch each event goes by its own age; a day-old event whose email IS
  sent is told as before.
Only the outermost I/O is replaced: the mail server (smtplib's connection class), the clock.
"""
from datetime import timedelta

import pytest

import app.db.base as base
from app.accounts import sign_in_watch, upkeep
from app.db import models as m
from app.tests import test_refused_mail_is_tried_again as refused
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user
from app.tests.test_delayed_emails import STOPPED, _stopped_part_way
from app.tests.test_upkeep_failure_names import _Heard

tid, clock, relay = watch.tid, watch.clock, refused.relay   # their fixtures: an organisation, a set clock,
                                                             # the mail server
K = m.SignInEventKind
DAY, HOUR, MINUTE = timedelta(days=1), timedelta(hours=1), timedelta(minutes=1)


@pytest.fixture
def heard(monkeypatch):
    said = _Heard()
    monkeypatch.setattr(upkeep, "log", said)
    return said


@pytest.fixture
def tries(relay):
    """How many times the mail server was asked."""
    asked = []
    relay.meanwhile = lambda: asked.append(1)
    return asked


def _unfinished(user, clock, *, created) -> str:
    """A real sign-in that stopped after the password - made `created`, due at once."""
    _stopped_part_way(user)
    with base.SessionLocal() as s:
        row = s.query(m.SignInEvent).filter_by(user_id=user["id"], kind=K.unfinished).one()
        row.created_at, row.notify_after = created, created + sign_in_watch.DELAY
        s.commit()
        return row.id


def _event(user, kind, *, created) -> str:
    """A delayed event of `kind`, due since created + DELAY."""
    with base.SessionLocal() as s:
        row = m.SignInEvent(user_id=user["id"], app=m.SessionApp.console, kind=kind, created_at=created,
                            ua_family="Chrome on Windows", ip_prefix="198.51.100.0/24",
                            notify_after=created + sign_in_watch.DELAY)
        s.add(row)
        s.commit()
        return row.id


def _columns(event_id):
    with base.SessionLocal() as s:
        row = s.get(m.SignInEvent, event_id)
        return row.notified_at, row.listed_at, row.notify_after


def test_the_give_up_age_is_a_day():
    assert sign_in_watch.DELAYED_GIVE_UP == DAY and sign_in_watch.DELAYED_EVERY == HOUR


@pytest.mark.parametrize(("past_due", "waits"), [
    (2 * HOUR, HOUR),                  # a lasting outage: once an hour (today: at every run)
    (20 * MINUTE, 20 * MINUTE),        # as long as it has waited
    (0 * MINUTE, upkeep.EVERY),        # just due: at least one run
])
def test_a_refused_email_waits_as_long_as_it_has_waited(tid, clock, relay, heard, past_due, waits):
    user = make_user(tid, "operator")
    now = clock[0] + DAY
    event = _event(user, K.network_paused, created=now - past_due - sign_in_watch.DELAY)
    assert upkeep.deliver(now) == 0
    assert _columns(event) == (None, None, now + waits)            # not told, not listed, due later
    assert upkeep.deliver(now + waits - timedelta(seconds=1)) == 0  # not before
    relay.refuses = lambda to: False
    assert upkeep.deliver(now + waits) == 1
    assert _columns(event)[0] == now + waits


def test_a_day_old_event_refused_is_given_up_and_stays_listed_where_its_kind_is(tid, clock, relay, heard,
                                                                              tries):
    user = make_user(tid, "operator")
    now = clock[0] + 2 * DAY
    created = now - DAY
    events = {"unfinished": _unfinished(user, clock, created=created),
              "bad_code": _event(user, K.bad_code, created=created),
              "network_paused": _event(user, K.network_paused, created=created)}
    assert upkeep.deliver(now) == 0 and len(tries) == 1               # one email, refused
    assert _columns(events["unfinished"]) == (None, now, None)       # not told, listed, never due again
    assert _columns(events["bad_code"]) == (None, now, None)
    assert _columns(events["network_paused"]) == (None, None, None)  # not a listed kind
    errors = [line for level, line, _ in heard.records if level == "ERROR"]
    assert len(errors) == 1 and all(event in errors[0] for event in events.values())
    assert "given up" in errors[0]
    for later in (HOUR, 2 * HOUR, DAY):                              # never sent again - even once it works
        upkeep.deliver(now + later)
        relay.refuses = lambda to: False
    assert len(tries) == 1 and relay.taken == []


def test_a_given_up_event_reads_true_everywhere(tid, clock, relay, heard):
    """Not told: it holds back no later email (the hour's rate reads notified_at); listed: it
    goes in the administrators' summary."""
    user = make_user(tid, "operator")
    now = clock[0] + 2 * DAY
    given_up = _event(user, K.bad_code, created=now - DAY)
    upkeep.deliver(now)
    assert _columns(given_up) == (None, now, None)
    later = _event(user, K.network_paused, created=now)
    relay.refuses = lambda to: False
    assert upkeep.deliver(now + sign_in_watch.DELAY) == 1            # at once, not an hour later
    assert [subject for _, subject, _ in relay.taken] == [STOPPED]
    assert _columns(later)[0] == now + sign_in_watch.DELAY
    with base.SessionLocal() as s:
        assert given_up in upkeep._claim_for_summary(s, now + sign_in_watch.DELAY)
        s.rollback()


def test_in_one_batch_each_event_goes_by_its_own_age(tid, clock, relay, heard):
    user = make_user(tid, "operator")
    now = clock[0] + 2 * DAY
    old = _event(user, K.bad_code, created=now - DAY - MINUTE)
    young = _event(user, K.network_paused, created=now - 20 * MINUTE - sign_in_watch.DELAY)
    assert upkeep.deliver(now) == 0
    assert _columns(old) == (None, now, None)                        # given up, listed
    assert _columns(young) == (None, None, now + 20 * MINUTE)        # due again, not listed
    [error] = [line for level, line, _ in heard.records if level == "ERROR"]
    assert old in error and young not in error


def test_a_day_old_event_whose_email_is_sent_is_told(tid, clock, relay, heard):
    user = make_user(tid, "operator")
    now = clock[0] + 2 * DAY
    event = _event(user, K.bad_code, created=now - 2 * DAY)
    relay.refuses = lambda to: False
    assert upkeep.deliver(now) == 1
    assert _columns(event) == (now, now, None)
    assert [level for level, _, _ in heard.records if level == "ERROR"] == []


def test_the_job_backs_off_too(tid, clock, relay, heard, tries):
    """Through Job.run_once, as the thread runs it: five-minute runs, an outage of hours."""
    user = make_user(tid, "operator")
    start = clock[0] + DAY
    _event(user, K.network_paused, created=start - sign_in_watch.DELAY)
    job = upkeep.Job(started=start)
    for minutes in range(0, 4 * 60, 5):                               # four hours of runs
        job.run_once(start + minutes * MINUTE)
    # due at 0; each wait as long as it has waited (at least 5, at most 60 minutes):
    # asked at 0, 5, 10, 20, 40, 80, 140, 200 - not at all 48 runs
    assert len(tries) == 8
