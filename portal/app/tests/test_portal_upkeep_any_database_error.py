"""A run's step names EVERY database error (Phase 7a, RS1 - the focused
re-review of FX28; design call N86 / N130 / N132 amended).

FX28 sent only an OperationalError through `_database`. Another error the
database driver raised - an IntegrityError from a real constraint - fell to
the general branch: logged WITH its traceback (the statement) and keyed by
the step alone, so another database error of that step waited a day behind
it. Now every `DBAPIError` is named: an ERROR without its text or traceback,
about once a day per step AND name; an error that is not the database's keeps
its traceback.
"""
from datetime import timedelta

from sqlalchemy import update

import app.db as dbm
from app import models as m
from app import upkeep
from app.tests import test_portal_upkeep_failure_names as names

backend, ann, _fresh_job_state = names.backend, names.ann, names._fresh_job_state
ANN, T0, _lines, _upkeep_records = names.ANN, names.T0, names._lines, names._upkeep_records
_other_steps_work, _due_email = names._other_steps_work, names._due_email


def _same_id(user_id):
    """A REAL IntegrityError: a second employee with the first one's id - its parameters hold an address."""
    def run(*args):
        with dbm.SessionLocal() as db:
            db.add(m.PortalUser(id=user_id, email="other-" + ANN, full_name="Other", password_hash="x"))
            db.commit()
    return run


def _no_name(user_id):
    """Another REAL IntegrityError: an employee's name set to NULL."""
    def run(*args):
        with dbm.SessionLocal() as db:
            db.execute(update(m.PortalUser).where(m.PortalUser.id == user_id).values(full_name=None))
            db.commit()
    return run


def _in_turn(*runs):
    found = iter(runs)
    return lambda *args: next(found)(*args)


def _never_the_text(caplog) -> None:
    """Neither the statement nor its parameters, nor a traceback that holds them."""
    records = _upkeep_records(caplog)
    assert records
    for r in records:
        line = r.getMessage()
        assert ANN not in line and "INSERT" not in line and "UPDATE" not in line
        assert "portal_users" not in line and r.exc_info is None


def _runs(*minutes):
    job = upkeep.Job(started=T0)
    for n in minutes:
        job.run_once(T0 + timedelta(minutes=n))


def test_a_constraint_error_in_a_step_is_an_error_naming_it_about_once_a_day(ann, monkeypatch, caplog):
    _other_steps_work(monkeypatch)
    monkeypatch.setattr(upkeep, "deliver", _same_id(ann))
    _runs(0, 5, 10)
    lines = [r for r in _upkeep_records(caplog) if "delayed sign-in emails" in r.getMessage()]
    assert len(lines) == 1
    [line] = lines
    assert line.levelname == "ERROR"
    assert "failed (SQLITE_CONSTRAINT_PRIMARYKEY)" in line.getMessage() and "busy" not in line.getMessage()
    _never_the_text(caplog)


def test_another_database_error_of_the_step_is_news_at_once(ann, monkeypatch, caplog):
    """Keyed by the step AND the name: the second error does not wait a day behind the first."""
    _other_steps_work(monkeypatch)
    monkeypatch.setattr(upkeep, "deliver", _in_turn(_same_id(ann), _same_id(ann), _no_name(ann)))
    _runs(0, 5, 10)
    lines = [r for r in _upkeep_records(caplog) if "delayed sign-in emails failed" in r.getMessage()]
    assert [r.levelname for r in lines] == ["ERROR", "ERROR"]
    assert "(SQLITE_CONSTRAINT_PRIMARYKEY)" in lines[0].getMessage()
    assert "(SQLITE_CONSTRAINT_NOTNULL)" in lines[1].getMessage()
    _never_the_text(caplog)


def test_an_error_that_is_not_the_databases_keeps_its_traceback(monkeypatch, caplog):
    def broken(now):
        raise ValueError("a bug")
    _other_steps_work(monkeypatch)
    monkeypatch.setattr(upkeep, "deliver", broken)
    _runs(0)
    [line] = [r for r in _upkeep_records(caplog) if "delayed sign-in emails failed" in r.getMessage()]
    assert line.levelname == "ERROR" and "(ValueError)" in line.getMessage() and line.exc_info is not None


def test_a_constraint_error_at_the_delayed_emails_is_the_steps_one_line(ann, monkeypatch, caplog):
    """Not one line a run for each employee whose email waits, and not with the statement."""
    _due_email(ann)
    _other_steps_work(monkeypatch, but="deliver")                   # the real deliver
    monkeypatch.setattr(upkeep, "_deliver_to", _same_id(ann))
    _runs(0, 5)
    lines = [r for r in _upkeep_records(caplog) if "delayed sign-in email" in r.getMessage()]
    assert len(lines) == 1
    assert lines[0].levelname == "ERROR" and "(SQLITE_CONSTRAINT_PRIMARYKEY)" in lines[0].getMessage()
    _never_the_text(caplog)
