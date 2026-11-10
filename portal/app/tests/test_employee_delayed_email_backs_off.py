"""An employee's delayed sign-in email the mail server keeps refusing backs off, then is
given up (Phase 7a, FX32 - design call N131; the backend's twin is
test_delayed_email_backs_off.py).

* After a refused send (or no mail server set up) each event waits as long as it has
  already waited since it first came due (created_at + sign_in_watch.DELAY) - at least one
  run (upkeep.EVERY), at most the hourly rate (sign_in_watch.DELAYED_EVERY).
* Once an event is a day old (sign_in_watch.DELAYED_GIVE_UP), a refused send gives it up:
  never due again and not told - but an `unfinished` one keeps its place on the
  administrators' Activity list (listed). ONE error line names them.
* Each event goes by its own age; a day-old event whose email IS sent is told as before.
Only the outermost I/O is replaced: the mail server (smtplib's connection class), the clock.
"""
import logging
from datetime import timedelta

import pytest

import app.db as dbm
from app import models as m
from app import upkeep
from app.accounts import sign_in_watch
from app.tests import test_employee_delayed_email_not_sent as not_sent
from app.tests import test_employee_sign_in_watch as w
from app.tests.test_employee_delayed_emails import STOPPED, _stopped

# that module's fixtures: the mail outbox (autouse), the sessions' clock, Ann's account
mail_env, clock, ann = w.mail_env, w.clock, w.ann
relay = not_sent.relay                   # the mail server
DAY, HOUR, MINUTE = timedelta(days=1), timedelta(hours=1), timedelta(minutes=1)


@pytest.fixture
def tries(relay):
    """How many times the mail server was asked."""
    asked = []
    relay.meanwhile = lambda: asked.append(1)
    return asked


def _unfinished(user_id, *, created) -> str:
    """A real sign-in that stopped after the password - made `created`, due at once."""
    _stopped()
    with dbm.SessionLocal() as db:
        row = db.query(m.PortalSignInEvent).filter_by(user_id=user_id, kind="unfinished").one()
        row.created_at, row.notify_after = created, created + sign_in_watch.DELAY
        db.commit()
        return row.id


def _paused(user_id, *, created) -> str:
    """A session paused on a new network, the code never typed - due since created + DELAY."""
    with dbm.SessionLocal() as db:
        row = m.PortalSignInEvent(user_id=user_id, kind="network_paused", ua_family="Chrome on Windows",
                                  ip_prefix="203.0.113.0/24", created_at=created,
                                  notify_after=created + sign_in_watch.DELAY)
        db.add(row)
        db.commit()
        return row.id


def _columns(event_id):
    with dbm.SessionLocal() as db:
        row = db.get(m.PortalSignInEvent, event_id)
        return row.notified_at, row.listed_at, row.notify_after


def _errors(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records
            if r.name == upkeep.log.name and r.levelno == logging.ERROR]


def test_the_give_up_age_is_a_day():
    assert sign_in_watch.DELAYED_GIVE_UP == DAY and sign_in_watch.DELAYED_EVERY == HOUR


@pytest.mark.parametrize(("past_due", "waits"), [
    (2 * HOUR, HOUR),                  # a lasting outage: once an hour (today: at every run)
    (20 * MINUTE, 20 * MINUTE),        # as long as it has waited
    (0 * MINUTE, upkeep.EVERY),        # just due: at least one run
])
def test_a_refused_email_waits_as_long_as_it_has_waited(ann, clock, relay, past_due, waits):
    now = clock.t + DAY
    event = _paused(ann, created=now - past_due - sign_in_watch.DELAY)
    assert upkeep.deliver(now) == 0
    assert _columns(event) == (None, None, now + waits)            # not told, not listed, due later
    assert upkeep.deliver(now + waits - timedelta(seconds=1)) == 0  # not before
    relay.refuses = lambda to: False
    assert upkeep.deliver(now + waits) == 1
    assert _columns(event)[0] == now + waits


def test_a_day_old_event_refused_is_given_up_and_stays_listed_where_its_kind_is(ann, clock, relay, tries,
                                                                              caplog):
    now = clock.t + 2 * DAY
    created = now - DAY
    unfinished, paused = _unfinished(ann, created=created), _paused(ann, created=created)
    assert upkeep.deliver(now) == 0 and len(tries) == 1               # one email, refused
    assert _columns(unfinished) == (None, now, None)                 # not told, listed, never due again
    assert _columns(paused) == (None, None, None)                    # not a listed kind
    [error] = _errors(caplog)
    assert unfinished in error and paused in error and "given up" in error
    for later in (HOUR, 2 * HOUR, DAY):                              # never sent again - even once it works
        upkeep.deliver(now + later)
        relay.refuses = lambda to: False
    assert len(tries) == 1 and relay.taken == []


def test_a_given_up_event_reads_true_everywhere(ann, clock, relay):
    """Not told: it holds back no later email (the hour's rate reads notified_at); listed: it
    is on the administrators' Activity list, to review."""
    now = clock.t + 2 * DAY
    given_up = _unfinished(ann, created=now - DAY)
    upkeep.deliver(now)
    assert _columns(given_up) == (None, now, None)
    later = _paused(ann, created=now)
    relay.refuses = lambda to: False
    assert upkeep.deliver(now + sign_in_watch.DELAY) == 1            # at once, not an hour later
    assert [subject.endswith(STOPPED) for _, subject in relay.taken] == [True]
    assert _columns(later)[0] == now + sign_in_watch.DELAY


def test_in_one_batch_each_event_goes_by_its_own_age(ann, clock, relay, caplog):
    now = clock.t + 2 * DAY
    old = _unfinished(ann, created=now - DAY - MINUTE)
    young = _paused(ann, created=now - 20 * MINUTE - sign_in_watch.DELAY)
    assert upkeep.deliver(now) == 0
    assert _columns(old) == (None, now, None)                        # given up, listed
    assert _columns(young) == (None, None, now + 20 * MINUTE)        # due again, not listed
    [error] = _errors(caplog)
    assert old in error and young not in error


def test_a_day_old_event_whose_email_is_sent_is_told(ann, clock, relay, caplog):
    now = clock.t + 2 * DAY
    event = _unfinished(ann, created=now - 2 * DAY)
    relay.refuses = lambda to: False
    assert upkeep.deliver(now) == 1
    assert _columns(event) == (now, now, None)
    assert _errors(caplog) == []


def test_the_job_backs_off_too(ann, clock, relay, tries, monkeypatch):
    """Through Job.run_once, as the thread runs it: five-minute runs, an outage of hours."""
    monkeypatch.setattr(upkeep, "tell_administrators", lambda now: 0)    # PhishAwareness is not asked here
    start = clock.t + DAY
    _paused(ann, created=start - sign_in_watch.DELAY)
    job = upkeep.Job(started=start)
    for minutes in range(0, 4 * 60, 5):                               # four hours of runs
        job.run_once(start + minutes * MINUTE)
    # asked at 0, 5, 10, 20, 40, 80, 140, 200 - not at all 48 runs
    assert len(tries) == 8
