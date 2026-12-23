"""What the portal did while its clock was ahead is no "done lately" once it is right again (the final
security review, py-4 and critic-8; design call N3784; the backend's twin:
backend/app/tests/test_clock_put_back.py). The upkeep job remembers when it last cleaned up and gave its
summary, and an email told next month held back every delayed one for a month. A row up to a minute ahead
still counts: another process's."""
from datetime import datetime, timedelta, timezone

import pytest

import app.db as dbm
from app import models as m
from app import upkeep
from app.tests import test_employee_sign_in_watch as w
from app.tests.accounts import make_employee

mail_env = w.mail_env                        # that module's mail outbox
DAY = timedelta(days=1)
AHEAD, A_LITTLE = 30 * DAY, timedelta(seconds=40)
T = datetime(2026, 6, 16, 12, tzinfo=timezone.utc)


@pytest.fixture
def ran(monkeypatch):
    """What the job's daily steps did, and when; its other steps do nothing."""
    done = []
    monkeypatch.setattr(upkeep, "_failures", {})
    for name in ("deliver", "tell_administrators", "read_sign_in_countries"):
        monkeypatch.setattr(upkeep, name, lambda now: 0)
    monkeypatch.setattr(upkeep, "cleanup", lambda now: done.append(("cleanup", now)) or {})
    monkeypatch.setattr(upkeep, "summarise", lambda now: done.append(("summary", now)) or 0)
    return done


def test_the_cleanup_and_the_summary_run_on_the_day_the_clock_is_right_again(ran):
    job = upkeep.Job(started=T - DAY)
    for when in (T, T + AHEAD, T + timedelta(hours=1), T + timedelta(hours=2), T + DAY + timedelta(hours=2)):
        job.run_once(when)
    assert [(what, when - T) for what, when in ran] == [
        (what, after) for after in (timedelta(0), AHEAD, timedelta(hours=1), DAY + timedelta(hours=2))
        for what in ("cleanup", "summary")]


def test_a_portal_started_while_the_clock_was_ahead_goes_on_too(ran):
    job = upkeep.Job(started=T + AHEAD)
    job.run_once(T)                                         # its first minutes, counted anew
    assert ran == []
    job.run_once(T + max(upkeep.FIRST_CLEANUP, upkeep.FIRST_SUMMARY))
    assert [what for what, _ in ran] == ["cleanup", "summary"]


def test_a_clock_a_few_seconds_back_changes_nothing(ran):
    job = upkeep.Job(started=T - DAY)
    job.run_once(T)
    job.run_once(T - A_LITTLE)
    assert len(ran) == 2


@pytest.mark.parametrize("ahead, sent", [(AHEAD, 1), (A_LITTLE, 0), (-timedelta(minutes=30), 0)])
def test_a_delayed_email_told_in_the_future_does_not_hold_back_todays(fake_pa, monkeypatch, ahead, sent):
    monkeypatch.setattr(upkeep, "_now", lambda: T)
    monkeypatch.setattr(upkeep.sign_in_watch, "still_news", lambda db, row: True)
    ann = make_employee(fake_pa, "ann@acme.test")
    with dbm.SessionLocal() as db:
        for told, due, age in ((T + ahead, None, DAY), (None, T, timedelta(minutes=30))):
            db.add(m.PortalSignInEvent(user_id=ann, kind="unfinished", created_at=T - age,
                                       notified_at=told, notify_after=due, detail={"step": "code"}))
        db.commit()
    assert upkeep.deliver(T) == sent


def test_a_failure_said_in_the_future_does_not_keep_todays_silent(monkeypatch):
    said = []
    monkeypatch.setattr(upkeep, "_failures", {})
    monkeypatch.setattr(upkeep.log, "log", lambda *a, **kw: said.append(a))
    for when in (T, T + AHEAD, T + timedelta(hours=1), T + timedelta(hours=2)):
        upkeep._failed("a step", when, "it broke")
    assert len(said) == 3
