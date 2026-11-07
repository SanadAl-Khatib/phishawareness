"""The upkeep's failure lines name what failed (Phase 7a, FX28 - review SF3).

* The administrators' alerts (N85): a failure to tell PhishAwareness is kept by
  what it was - its kind and status - so a new one is news at once instead of
  waiting a day behind an old one: PhishAwareness restarting at 01:00 (no
  answer), then a 401 from 01:10 (the portal's token rotated in the console)
  are both said. The same failure again is said about once a day, and an
  answer from PhishAwareness makes the next one of every kind news again.
* A database error is called busy only when SQLite says so (SQLITE_BUSY,
  SQLITE_LOCKED and their extended codes) - or, from another driver, an
  OperationalError, as before. Any other - a read-only database, a full disk -
  is named as SQLite names it, never with its text (the SQL and its
  parameters) or a traceback: at the alerts' claim (a new one is news at
  once), at the delayed emails (the step's one line, not one a run for each
  employee) and at every step of a run (an ERROR, about once a day - N130's
  rule for a failure that comes back at every run).
"""
import sqlite3
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import update
from sqlalchemy.exc import OperationalError

import app.db as dbm
from app import models as m
from app import upkeep
from app.accounts import wrong_passwords
from app.tests import test_employee_alert_outbox as outbox_tests

# that module's fixtures: PhishAwareness's alert endpoint as httpx sees it; Ann's account
backend, ann = outbox_tests.backend, outbox_tests.ann
_event, _Answer, ANN, T0 = outbox_tests._event, outbox_tests._Answer, outbox_tests.ANN, outbox_tests.T0
TOKEN_ROTATED = {"detail": "Invalid portal token"}


@pytest.fixture(autouse=True)
def _fresh_job_state():
    upkeep.clear()
    yield
    upkeep.clear()


def _lines(caplog, words) -> list[str]:
    return [r.getMessage() for r in caplog.records if words in r.getMessage()]


# --- the alerts: a new kind of failure is news at once ------------------------------------------------
def test_a_new_kind_of_failure_to_tell_phishawareness_is_said_at_once(backend, ann, caplog):
    _event(ann, at=T0, after=T0)
    backend.answer = httpx.ConnectError("no answer")                 # 01:00: PhishAwareness restarts
    upkeep.tell_administrators(T0)
    backend.answer = _Answer(401, TOKEN_ROTATED)                     # from 01:10: the token was rotated
    for minutes in (10, 15, 20):                                     # each run claims it again, and fails
        upkeep.tell_administrators(T0 + timedelta(minutes=minutes))
    backend.answer = _Answer(503, {"detail": "busy"})               # another status: news at once too
    upkeep.tell_administrators(T0 + timedelta(minutes=25))
    assert len(backend.calls) == 5
    lines = _lines(caplog, "could not be told")
    assert len(lines) == 3                                           # each at once - then once a day
    assert "no answer" in lines[0] and "HTTP 401" in lines[1] and "HTTP 503" in lines[2]


def test_an_answer_makes_every_kind_of_failure_news_again(backend, ann, caplog):
    _event(ann, at=T0, after=T0)
    backend.answer = httpx.ConnectError("no answer")
    upkeep.tell_administrators(T0)
    backend.answer = _Answer(401, TOKEN_ROTATED)
    upkeep.tell_administrators(T0 + timedelta(minutes=10))
    backend.answer = _Answer(200, {"status": "sent", "admins": 1})   # it answers ...
    assert upkeep.tell_administrators(T0 + timedelta(minutes=20)) == 1
    _event(ann, "code_lock", at=T0 + timedelta(minutes=25), after=T0 + timedelta(minutes=25))
    backend.answer = httpx.ConnectError("no answer again")           # ... so either failure is news again
    upkeep.tell_administrators(T0 + timedelta(minutes=30))
    backend.answer = _Answer(401, TOKEN_ROTATED)
    upkeep.tell_administrators(T0 + timedelta(minutes=40))
    assert len(_lines(caplog, "could not be told")) == 4


# --- a database error: busy only when SQLite says so ---------------------------------------------------
def _read_only() -> sqlite3.OperationalError:
    """A real SQLite error that is not "busy": a write to a read-only database."""
    c = sqlite3.connect(":memory:")
    try:
        c.execute("PRAGMA query_only = 1")
        with pytest.raises(sqlite3.OperationalError) as caught:
            c.execute("CREATE TABLE t (x)")
    finally:
        c.close()
    assert caught.value.sqlite_errorname == "SQLITE_READONLY"
    return caught.value


def _locked_out(tmp_path) -> sqlite3.OperationalError:
    """A real SQLITE_BUSY: another connection holds the database's write lock."""
    path = str(tmp_path / "busy.db")
    holder = sqlite3.connect(path, isolation_level=None)
    other = sqlite3.connect(path, timeout=0, isolation_level=None)
    try:
        holder.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.OperationalError) as caught:
            other.execute("BEGIN IMMEDIATE")
    finally:
        holder.close()
        other.close()
    assert caught.value.sqlite_errorname == "SQLITE_BUSY"
    return caught.value


def _named(name: str, code: int, text: str) -> sqlite3.OperationalError:
    """SQLite's error as sqlite3 raises it - its code and name on it."""
    exc = sqlite3.OperationalError(text)
    exc.sqlite_errorcode, exc.sqlite_errorname = code, name
    return exc


def _full() -> sqlite3.OperationalError:
    return _named("SQLITE_FULL", 13, "database or disk is full")


def _from_sqlite(orig: Exception) -> OperationalError:
    """As SQLAlchemy raises it: its text holds the statement and its parameters - an address."""
    return OperationalError("UPDATE portal_sign_in_events SET notify_after=? WHERE email=?", (ANN,), orig)


def _upkeep_records(caplog) -> list:
    return [r for r in caplog.records if r.name == upkeep.log.name]


def _never_the_text(caplog) -> None:
    """Neither the SQL nor its parameters, nor a traceback that holds them."""
    for r in _upkeep_records(caplog):
        assert ANN not in r.getMessage() and "UPDATE" not in r.getMessage() and r.exc_info is None


def _raising(*errors):
    found = iter(errors)

    def run(*args):
        raise _from_sqlite(next(found))
    return run


def test_a_read_only_database_at_the_alerts_is_named_not_called_busy(monkeypatch, caplog):
    monkeypatch.setattr(upkeep, "_claim", _raising(_read_only()))
    assert upkeep.tell_administrators(T0) == 0
    [line] = _lines(caplog, "administrators' alerts: the database")
    assert "(SQLITE_READONLY)" in line and "busy" not in line
    _never_the_text(caplog)


def test_another_database_failure_at_the_alerts_is_news_at_once(monkeypatch, caplog):
    monkeypatch.setattr(upkeep, "_claim", _raising(_read_only(), _read_only(), _full(), _full()))
    for minutes in (0, 5, 10, 15):
        upkeep.tell_administrators(T0 + timedelta(minutes=minutes))
    lines = _lines(caplog, "administrators' alerts: the database")
    assert len(lines) == 2 and "(SQLITE_READONLY)" in lines[0] and "(SQLITE_FULL)" in lines[1]


def _other_steps_work(monkeypatch, but: str = "") -> None:
    monkeypatch.setattr(wrong_passwords, "write", lambda now: 0)
    for name, done in (("deliver", 0), ("tell_administrators", 0), ("cleanup", {})):
        if name != but:
            monkeypatch.setattr(upkeep, name, lambda now, done=done: done)


def test_a_step_on_a_read_only_database_is_an_error_naming_it_about_once_a_day(monkeypatch, caplog):
    _other_steps_work(monkeypatch)
    monkeypatch.setattr(upkeep, "deliver", _raising(_read_only(), _read_only(), _read_only()))
    job = upkeep.Job(started=T0)
    for minutes in (0, 5, 10):
        job.run_once(T0 + timedelta(minutes=minutes))
    lines = [r for r in _upkeep_records(caplog) if "delayed sign-in emails" in r.getMessage()]
    assert len(lines) == 1
    [line] = lines
    assert line.levelname == "ERROR"
    assert "(SQLITE_READONLY)" in line.getMessage() and "busy" not in line.getMessage()
    _never_the_text(caplog)


def test_another_database_error_in_a_step_is_news_at_once(monkeypatch, caplog):
    _other_steps_work(monkeypatch)
    monkeypatch.setattr(upkeep, "deliver", _raising(_read_only(), _read_only(), _full()))
    job = upkeep.Job(started=T0)
    for minutes in (0, 5, 10):
        job.run_once(T0 + timedelta(minutes=minutes))
    lines = _lines(caplog, "delayed sign-in emails failed")
    assert len(lines) == 2 and "(SQLITE_READONLY)" in lines[0] and "(SQLITE_FULL)" in lines[1]


def _due_email(user_id: str) -> None:
    event_id = _event(user_id, at=T0 - timedelta(minutes=30), after=None)
    with dbm.SessionLocal() as db:
        db.execute(update(m.PortalSignInEvent).where(m.PortalSignInEvent.id == event_id)
                   .values(notify_after=T0 - timedelta(minutes=10)))
        db.commit()


def test_a_read_only_database_at_the_delayed_emails_is_the_steps_one_line(ann, monkeypatch, caplog):
    """Not one line a run for each employee whose email waits: it is not theirs."""
    _due_email(ann)
    _other_steps_work(monkeypatch, but="deliver")                   # the real deliver
    monkeypatch.setattr(upkeep, "_deliver_to", _raising(_read_only(), _read_only()))
    job = upkeep.Job(started=T0)
    for minutes in (0, 5):
        job.run_once(T0 + timedelta(minutes=minutes))
    lines = [r for r in _upkeep_records(caplog) if "delayed sign-in email" in r.getMessage()]
    assert len(lines) == 1
    [line] = lines
    assert line.levelname == "ERROR"
    assert "(SQLITE_READONLY)" in line.getMessage() and "busy" not in line.getMessage()
    _never_the_text(caplog)


@pytest.mark.parametrize("trouble", ["SQLITE_BUSY", "SQLITE_LOCKED", "SQLITE_BUSY_SNAPSHOT",
                                     "another driver's"])
def test_a_busy_database_is_still_said_at_every_run_as_a_warning(monkeypatch, caplog, tmp_path, trouble):
    orig = {"SQLITE_BUSY": lambda: _locked_out(tmp_path),
            "SQLITE_LOCKED": lambda: _named("SQLITE_LOCKED", 6, "database table is locked"),
            "SQLITE_BUSY_SNAPSHOT": lambda: _named("SQLITE_BUSY_SNAPSHOT", 517, "database is locked"),
            "another driver's": lambda: Exception("could not obtain lock")}[trouble]()
    _other_steps_work(monkeypatch)
    monkeypatch.setattr(upkeep, "deliver", _raising(orig, orig))
    job = upkeep.Job(started=T0)
    for minutes in (0, 5):
        job.run_once(T0 + timedelta(minutes=minutes))
    lines = [r for r in _upkeep_records(caplog) if "the database was busy" in r.getMessage()]
    assert [r.levelname for r in lines] == ["WARNING"] * 2
