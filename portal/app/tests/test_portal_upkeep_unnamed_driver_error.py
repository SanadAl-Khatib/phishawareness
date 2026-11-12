"""A driver error the database did not name keeps its traceback (Phase 7a, FR1 -
the small final review of RS1; design call N132 amended, N86 / N130 for the
portal).

RS1 sent every `DBAPIError` through `_database`, named and without its
traceback. But sqlite3 raises some errors of its own, without SQLite's
`sqlite_errorname`: a ProgrammingError for a value of a type it cannot bind,
a wrong number of bindings, a closed database; an InterfaceError. Those are
bugs in our own code, and lost their traceback ("<step> failed
(ProgrammingError)" once a day). Now only an error SQLite named - or an
OperationalError, as before - is named without its traceback; any other
keeps it, keyed by the step. The bound values stay hidden
(`hide_parameters`). The cases RS1 pinned stay as they are: see
test_portal_upkeep_any_database_error.py.
"""
from datetime import timedelta

from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

import app.db as dbm
from app import upkeep
from app.tests import test_portal_upkeep_failure_names as names

_fresh_job_state = names._fresh_job_state
ANN, T0, _upkeep_records = names.ANN, names.T0, names._upkeep_records
_other_steps_work = names._other_steps_work


class _Unbindable:
    """A value sqlite3 cannot bind - its repr would be an address."""

    def __repr__(self):
        return ANN


def _unbindable(*args):
    """A REAL sqlite3.ProgrammingError - a bug in our code, not the database's - from an engine made as the
    app makes its own (app/db.py ENGINE_OPTIONS: the tests' engine does not hide the bound values)."""
    engine = create_engine(dbm.engine.url, **dbm.ENGINE_OPTIONS)
    try:
        with sessionmaker(bind=engine)() as db:
            db.execute(text("SELECT :value"), {"value": _Unbindable()})
    finally:
        engine.dispose()


def _runs(*minutes):
    job = upkeep.Job(started=T0)
    for n in minutes:
        job.run_once(T0 + timedelta(minutes=n))


def test_a_driver_error_the_database_did_not_name_keeps_its_traceback(monkeypatch, caplog):
    _other_steps_work(monkeypatch)
    monkeypatch.setattr(upkeep, "deliver", _unbindable)
    _runs(0)
    [line] = [r for r in _upkeep_records(caplog) if "delayed sign-in emails" in r.getMessage()]
    assert line.levelname == "ERROR"
    assert "failed (ProgrammingError)" in line.getMessage() and "busy" not in line.getMessage()
    assert line.exc_info is not None                                 # the traceback goes with the line
    error = line.exc_info[1]
    assert isinstance(error, DBAPIError) and getattr(error.orig, "sqlite_errorname", None) is None
    assert "Error binding parameter" in str(error)
    assert ANN not in str(error)                                     # the bound value stays hidden


def test_it_is_logged_about_once_a_day_keyed_by_the_step(monkeypatch, caplog):
    _other_steps_work(monkeypatch)
    monkeypatch.setattr(upkeep, "deliver", _unbindable)
    _runs(0, 5, 10)
    lines = [r for r in _upkeep_records(caplog) if "delayed sign-in emails" in r.getMessage()]
    assert len(lines) == 1
    assert set(upkeep._failures) == {"the delayed sign-in emails"}   # the step's key, not `step:name`
