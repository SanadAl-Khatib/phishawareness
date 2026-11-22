"""The backend's upkeep names what failed (Phase 7a, FX34 - review SF3's twin of
the portal's FX28; design call N132).

* A database error is called busy only when the database says so: SQLite's
  SQLITE_BUSY / SQLITE_LOCKED and their extended codes; Postgres's SQLSTATE
  class 40 (a serialization failure, a deadlock) and 55P03 (a lock not
  available) - see test_postgres.py; another driver's OperationalError (or a
  fake without those names) stays busy, as before. A busy database is a
  WARNING at every run, naming it.
* Any other - a read-only database, a full disk - is an ERROR naming it, about
  once a day per step and name (a new one is news at once; the step going
  through makes it news again), never with the error's text (the SQL and its
  parameters) or a traceback. At the delayed emails it is the step's ONE line,
  not one for each person whose email waits.
"""
import logging
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.exc import OperationalError

import app.db.base as base
from app.accounts import upkeep, wrong_passwords
from app.db import models as m
from app.tests.accounts import make_user

T0 = datetime(2026, 11, 10, 9, 0, tzinfo=timezone.utc)
ADDRESS = "ann@example.test"


class _Heard:
    """upkeep's log as heard here: records with their level, message and exc_info."""

    def __init__(self):
        self.records: list[tuple[str, str, object]] = []

    def _say(self, level, msg, args, exc_info):
        self.records.append((level, msg % args if args else msg, exc_info))

    def warning(self, msg, *args, exc_info=None, **_kw):
        self._say("WARNING", msg, args, exc_info)

    def error(self, msg, *args, exc_info=None, **_kw):
        self._say("ERROR", msg, args, exc_info)

    def info(self, msg, *args, exc_info=None, **_kw):
        self._say("INFO", msg, args, exc_info)

    def log(self, level, msg, *args, exc_info=None, **_kw):
        self._say(logging.getLevelName(level), msg, args, exc_info)

    def exception(self, msg, *args, **_kw):
        self._say("ERROR", msg, args, True)

    def having(self, words: str) -> list[tuple[str, str, object]]:
        return [r for r in self.records if words in r[1]]


@pytest.fixture
def heard(monkeypatch):
    monkeypatch.setattr(upkeep, "_failures", {}, raising=False)     # no other test's failures
    said = _Heard()
    monkeypatch.setattr(upkeep, "log", said)
    return said


# --- real SQLite errors ----------------------------------------------------------------------------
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


def _as_sqlalchemy(orig: Exception) -> OperationalError:
    """As SQLAlchemy raises it: its text holds the statement and its parameters - an address."""
    return OperationalError("UPDATE sign_in_events SET notify_after=? WHERE email=?", (ADDRESS,), orig)


def _raising(*errors):
    found = iter(errors)

    def run(*args):
        raise _as_sqlalchemy(next(found))
    return run


def _never_the_text(heard: _Heard) -> None:
    """Neither the SQL nor its parameters, nor a traceback that holds them."""
    assert heard.records
    for _level, line, exc_info in heard.records:
        assert ADDRESS not in line and "UPDATE" not in line and exc_info is None


def _other_steps_work(monkeypatch, but: str = "") -> None:
    monkeypatch.setattr(wrong_passwords, "write", lambda now: 0)
    for name, done in (("deliver", 0), ("cleanup", {}), ("summarise", 0)):
        if name != but:
            monkeypatch.setattr(upkeep, name, lambda now, done=done: done)


def _runs(job, *minutes):
    for n in minutes:
        job.run_once(T0 + timedelta(minutes=n))


# --- a run's step ----------------------------------------------------------------------------------
def test_a_step_on_a_read_only_database_is_an_error_naming_it_about_once_a_day(monkeypatch, heard):
    _other_steps_work(monkeypatch)
    monkeypatch.setattr(upkeep, "deliver", _raising(_read_only(), _read_only(), _read_only()))
    _runs(upkeep.Job(started=T0), 0, 5, 10)
    lines = heard.having("delayed sign-in emails")
    assert len(lines) == 1
    [(level, line, _)] = lines
    assert level == "ERROR"
    assert "(SQLITE_READONLY)" in line and "busy" not in line
    _never_the_text(heard)


def test_another_database_error_in_a_step_is_news_at_once(monkeypatch, heard):
    _other_steps_work(monkeypatch)
    monkeypatch.setattr(upkeep, "deliver", _raising(_read_only(), _read_only(), _full()))
    _runs(upkeep.Job(started=T0), 0, 5, 10)
    lines = [line for _, line, _ in heard.having("delayed sign-in emails failed")]
    assert len(lines) == 2 and "(SQLITE_READONLY)" in lines[0] and "(SQLITE_FULL)" in lines[1]


def test_the_step_going_through_makes_its_database_error_news_again(monkeypatch, heard):
    _other_steps_work(monkeypatch)
    job = upkeep.Job(started=T0)
    monkeypatch.setattr(upkeep, "deliver", _raising(_read_only()))
    _runs(job, 0)
    monkeypatch.setattr(upkeep, "deliver", lambda now: 0)            # it works ...
    _runs(job, 5)
    monkeypatch.setattr(upkeep, "deliver", _raising(_read_only()))  # ... so the same error is news again
    _runs(job, 10)
    assert len(heard.having("delayed sign-in emails failed (SQLITE_READONLY)")) == 2


@pytest.mark.parametrize("trouble", ["SQLITE_BUSY", "SQLITE_LOCKED", "SQLITE_BUSY_SNAPSHOT",
                                     "another driver's"])
def test_a_busy_database_is_still_said_at_every_run_as_a_warning(monkeypatch, heard, tmp_path, trouble):
    orig = {"SQLITE_BUSY": lambda: _locked_out(tmp_path),
            "SQLITE_LOCKED": lambda: _named("SQLITE_LOCKED", 6, "database table is locked"),
            "SQLITE_BUSY_SNAPSHOT": lambda: _named("SQLITE_BUSY_SNAPSHOT", 517, "database is locked"),
            "another driver's": lambda: Exception("could not obtain lock")}[trouble]()
    _other_steps_work(monkeypatch)
    monkeypatch.setattr(upkeep, "deliver", _raising(orig, orig))
    _runs(upkeep.Job(started=T0), 0, 5)
    lines = heard.having("the database was busy")
    assert [level for level, _, _ in lines] == ["WARNING"] * 2
    name = "OperationalError" if trouble == "another driver's" else trouble
    assert all(f"({name})" in line for _, line, _ in lines)
    assert heard.having(" failed ") == []
    _never_the_text(heard)


# --- the delayed emails ----------------------------------------------------------------------------
@pytest.fixture
def two_people(fresh_db):
    """Two people, each with a delayed email due at T0."""
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind")
        s.add(tenant)
        s.commit()
        tid = tenant.id
    people = [make_user(tid, "operator")["id"] for _ in range(2)]
    with base.SessionLocal() as s:
        for at, user_id in enumerate(people):
            s.add(m.SignInEvent(user_id=user_id, app=m.SessionApp.console, kind=m.SignInEventKind.unfinished,
                                created_at=T0 - timedelta(minutes=30 - at),
                                notify_after=T0 - timedelta(minutes=10)))
        s.commit()
    return people


def test_a_read_only_database_at_the_delayed_emails_is_the_steps_one_line(two_people, monkeypatch, heard):
    """Not one line a run for each person whose email waits: it is not theirs."""
    _other_steps_work(monkeypatch, but="deliver")                   # the real deliver
    monkeypatch.setattr(upkeep, "_deliver_to", _raising(*[_read_only()] * 4))
    _runs(upkeep.Job(started=T0), 0, 5)
    lines = heard.having("delayed sign-in email")
    assert len(lines) == 1
    [(level, line, _)] = lines
    assert level == "ERROR" and "(SQLITE_READONLY)" in line and "busy" not in line
    _never_the_text(heard)


def test_a_busy_database_at_the_delayed_emails_is_that_persons_and_the_others_go_on(two_people, monkeypatch,
                                                                                   heard, tmp_path):
    busy, went = _locked_out(tmp_path), []

    def deliver_to(user_id, ids, now):
        if user_id == two_people[0]:
            raise _as_sqlalchemy(busy)
        went.append(user_id)
        return 1
    monkeypatch.setattr(upkeep, "_deliver_to", deliver_to)
    assert upkeep.deliver(T0) == 1
    assert went == [two_people[1]]
    [(level, line, _)] = heard.records
    assert level == "WARNING" and "database was busy (SQLITE_BUSY)" in line
    _never_the_text(heard)


# --- the claim put back after a refused send -----------------------------------------------------
def test_a_claim_that_cannot_be_put_back_is_named_without_the_errors_text(monkeypatch, heard):
    class _Broken:
        def __enter__(self):
            raise _as_sqlalchemy(_read_only())

        def __exit__(self, *exc):
            return False
    monkeypatch.setattr(base, "SessionLocal", lambda: _Broken())
    upkeep._put_back(["ev-1", "ev-2"], "they are due again at the next run", notified_at=None)
    [(level, line, _)] = heard.records
    assert level == "ERROR" and "ev-1, ev-2" in line and "(SQLITE_READONLY)" in line
    _never_the_text(heard)
