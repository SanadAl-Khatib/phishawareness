"""A run's step names EVERY database error (Phase 7a, RS1 - the focused
re-review of FX34; design call N132 amended).

FX34 sent only an OperationalError through `_database`. Another error the
database driver raised - an IntegrityError from a real constraint, Postgres's
read-only transaction (SQLSTATE 25006, an InternalError; see test_postgres.py)
- fell to the general branch: logged WITH its traceback (the statement) and
keyed by the step alone, so another database error of that step waited a day
behind it. Now every `DBAPIError` is named: an ERROR without its text or
traceback, about once a day per step AND name; an error that is not the
database's keeps its traceback.
"""
from datetime import timedelta

import pytest
from sqlalchemy import update

import app.db.base as base
from app.accounts import upkeep
from app.db import models as m
from app.tests import test_upkeep_failure_names as names

ADDRESS, T0, _runs, _other_steps_work = names.ADDRESS, names.T0, names._runs, names._other_steps_work
heard, two_people = names.heard, names.two_people


@pytest.fixture
def tenant(fresh_db):
    with base.SessionLocal() as s:
        row = m.Tenant(name="Northwind")
        s.add(row)
        s.commit()
        return row.id


def _same_id(tid):
    """A REAL IntegrityError: a second tenant with the first one's id - its parameters hold an address."""
    def run(*args):
        with base.SessionLocal() as s:
            s.add(m.Tenant(id=tid, name=ADDRESS))
            s.commit()
    return run


def _no_name(tid):
    """Another REAL IntegrityError: a tenant's name set to NULL."""
    def run(*args):
        with base.SessionLocal() as s:
            s.execute(update(m.Tenant).where(m.Tenant.id == tid).values(name=None))
            s.commit()
    return run


def _in_turn(*runs):
    found = iter(runs)
    return lambda *args: next(found)(*args)


def _never_the_text(heard) -> None:
    """Neither the statement nor its parameters, nor a traceback that holds them."""
    assert heard.records
    for _level, line, exc_info in heard.records:
        assert ADDRESS not in line and "INSERT" not in line and "UPDATE" not in line and "tenants" not in line
        assert exc_info is None


def test_a_constraint_error_in_a_step_is_an_error_naming_it_about_once_a_day(tenant, monkeypatch, heard):
    _other_steps_work(monkeypatch)
    monkeypatch.setattr(upkeep, "deliver", _same_id(tenant))
    _runs(upkeep.Job(started=T0), 0, 5, 10)
    lines = heard.having("delayed sign-in emails")
    assert len(lines) == 1
    [(level, line, _)] = lines
    assert level == "ERROR" and "failed (SQLITE_CONSTRAINT_PRIMARYKEY)" in line and "busy" not in line
    _never_the_text(heard)


def test_another_database_error_of_the_step_is_news_at_once(tenant, monkeypatch, heard):
    """Keyed by the step AND the name: the second error does not wait a day behind the first."""
    _other_steps_work(monkeypatch)
    monkeypatch.setattr(upkeep, "deliver", _in_turn(_same_id(tenant), _same_id(tenant), _no_name(tenant)))
    _runs(upkeep.Job(started=T0), 0, 5, 10)
    lines = [(level, line) for level, line, _ in heard.having("delayed sign-in emails failed")]
    assert [level for level, _ in lines] == ["ERROR", "ERROR"]
    assert "(SQLITE_CONSTRAINT_PRIMARYKEY)" in lines[0][1] and "(SQLITE_CONSTRAINT_NOTNULL)" in lines[1][1]
    _never_the_text(heard)


def test_an_error_that_is_not_the_databases_keeps_its_traceback(monkeypatch, heard):
    def broken(now):
        raise ValueError("a bug")
    _other_steps_work(monkeypatch)
    monkeypatch.setattr(upkeep, "deliver", broken)
    _runs(upkeep.Job(started=T0), 0)
    [(level, line, exc_info)] = heard.having("delayed sign-in emails failed")
    assert level == "ERROR" and "(ValueError)" in line and isinstance(exc_info, ValueError)


def test_a_constraint_error_at_the_delayed_emails_is_the_steps_one_line(two_people, tenant, monkeypatch,
                                                                        heard):
    """Not one line a run for each person whose email waits, and not with the statement."""
    _other_steps_work(monkeypatch, but="deliver")                   # the real deliver
    monkeypatch.setattr(upkeep, "_deliver_to", _same_id(tenant))
    _runs(upkeep.Job(started=T0), 0, 5)
    lines = heard.having("delayed sign-in email")
    assert len(lines) == 1
    [(level, line, _)] = lines
    assert level == "ERROR" and "(SQLITE_CONSTRAINT_PRIMARYKEY)" in line and "busy" not in line
    _never_the_text(heard)


def test_the_step_going_through_makes_a_constraint_error_news_again(tenant, monkeypatch, heard):
    _other_steps_work(monkeypatch)
    job = upkeep.Job(started=T0)
    monkeypatch.setattr(upkeep, "deliver", _same_id(tenant))
    _runs(job, 0)
    monkeypatch.setattr(upkeep, "deliver", lambda now: 0)            # it works ...
    _runs(job, 5)
    monkeypatch.setattr(upkeep, "deliver", _same_id(tenant))        # ... so the same error is news again
    job.run_once(T0 + timedelta(minutes=10))
    assert len(heard.having("delayed sign-in emails failed (SQLITE_CONSTRAINT_PRIMARYKEY)")) == 2
