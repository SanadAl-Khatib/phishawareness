"""A driver error the database did not name keeps its traceback (Phase 7a, FR1 -
the small final review of RS1; design call N132 amended).

RS1 sent every `DBAPIError` through `_database`, named and without its
traceback. But the driver raises some errors of its own, with neither
SQLite's `sqlite_errorname` nor psycopg2's `pgcode`: sqlite3's
ProgrammingError for a value of a type it cannot bind, a wrong number of
bindings, a closed database; an InterfaceError. Those are bugs in our own
code, and lost their traceback ("<step> failed (ProgrammingError)" once a
day). Now only an error the database named - or an OperationalError, as
before - is named without its traceback; any other keeps it, keyed by the
step. The cases RS1 pinned (a named constraint error) stay as they are: see
test_upkeep_any_database_error.py.
"""
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

import app.db.base as base
from app.accounts import upkeep
from app.tests import test_upkeep_failure_names as names

ADDRESS, T0, _runs, _other_steps_work = names.ADDRESS, names.T0, names._runs, names._other_steps_work
heard = names.heard


class _Unbindable:
    """A value sqlite3 cannot bind - its repr would be an address."""

    def __repr__(self):
        return ADDRESS


def _unbindable(*args):
    """A REAL sqlite3.ProgrammingError through the app's own engine: a bug in our code, not the database's."""
    with base.SessionLocal() as s:
        s.execute(text("SELECT :value"), {"value": _Unbindable()})


def test_a_driver_error_the_database_did_not_name_keeps_its_traceback(fresh_db, monkeypatch, heard):
    _other_steps_work(monkeypatch)
    monkeypatch.setattr(upkeep, "deliver", _unbindable)
    _runs(upkeep.Job(started=T0), 0)
    [(level, line, exc_info)] = heard.having("delayed sign-in emails")
    assert level == "ERROR" and "failed (ProgrammingError)" in line and "busy" not in line
    assert isinstance(exc_info, DBAPIError)                         # the traceback goes with the line
    assert getattr(exc_info.orig, "sqlite_errorname", None) is None  # really one the database did not name
    assert "Error binding parameter" in str(exc_info)


def test_it_is_logged_about_once_a_day_keyed_by_the_step(fresh_db, monkeypatch, heard):
    _other_steps_work(monkeypatch)
    monkeypatch.setattr(upkeep, "deliver", _unbindable)
    _runs(upkeep.Job(started=T0), 0, 5, 10)
    lines = heard.having("delayed sign-in emails")
    assert len(lines) == 1
    assert set(upkeep._failures) == {"the delayed sign-in emails"}   # the step's key, not `step:name`
