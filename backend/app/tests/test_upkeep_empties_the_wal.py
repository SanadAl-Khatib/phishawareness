"""B1b (Phase 7b's Gate 2, the manager's call N653): the backend's upkeep job empties the -wal at every
run - on SQLite in WAL mode `PRAGMA wal_checkpoint(TRUNCATE)`, the run's last step. The rows these tests
delete and commit - one person's ten recovery codes, one lookup answer - are then in no file of the database
after ONE run: B1 zeroed each where it lay; the checkpoint puts those pages in the database file and cuts the
-wal, whose earlier frames held them. (Not proved here, and not so in general: an earlier copy of a row that
a page rebuild left in a page's unused space stays - SECURITY.md section 5, R2-1.) The real engine
(fresh_db: the app on a migrated file, WAL mode, its pool), real files, the job's real run.
A reader holding an old snapshot keeps the checkpoint from finishing - SQLite says so in its answer row,
nothing is raised: the run goes on, nothing fails, a normal busy says nothing; with the reader gone the NEXT
run finishes it; a -wal no run could empty for a day is said, as a WARNING, once a day. The wait is short
and the checkpoint's own: while it waits for a reader it holds the write lock (measured), so it waits less
than the app's shortest writer. An error the database names is the job's ERROR about once a day, like any
step's, and the run goes on. Postgres: nothing is asked (test_postgres.py)."""
from __future__ import annotations

import os

os.environ.setdefault("DATABASE_URL", "sqlite://")      # as the suite runs: one in-memory database shared

import contextlib  # noqa: E402
import secrets  # noqa: E402
import sqlite3  # noqa: E402
import time  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
import sqlalchemy as sa  # noqa: E402

import app.db.base as base  # noqa: E402
from app.accounts import mfa, sessions, upkeep, wrong_passwords  # noqa: E402
from app.countries import refresh as country_data  # noqa: E402
from app.db import models as m  # noqa: E402
from app.tests.accounts import make_user, recovery_codes_for  # noqa: E402
from app.tests.test_upkeep_failure_names import _full, _Heard  # noqa: E402

T0 = datetime(2026, 11, 28, 9, 0, tzinfo=timezone.utc)
STEP = "the -wal's checkpoint"


@pytest.fixture
def heard(monkeypatch):
    monkeypatch.setattr(upkeep, "_failures", {}, raising=False)     # no other test's failures
    said = _Heard()
    monkeypatch.setattr(upkeep, "log", said)
    return said


@pytest.fixture
def other_steps(monkeypatch):
    """The run's other steps as stubs that say they ran - this run's checkpoint is the step looked at."""
    ran = []
    monkeypatch.setattr(wrong_passwords, "write", lambda now: ran.append("wrong passwords") or 0)
    monkeypatch.setattr(country_data, "upkeep_step", lambda now: ran.append("country data") or False)
    for name, done in (("deliver", 0), ("cleanup", {}), ("summarise", 0)):
        monkeypatch.setattr(upkeep, name, lambda now, name=name, done=done: ran.append(name) or done)
    return ran


def _files(path: Path) -> bytes:
    """Every file of the database as it is on disk: the file, its -wal, its -shm."""
    return b"".join(p.read_bytes() for p in path.parent.iterdir() if p.name.startswith(path.name))


def _codes(user_id: str) -> list[bytes]:
    """The person's recovery codes as stored: their SHA-256, in hex."""
    with base.SessionLocal() as s:
        return [r.code_hash.encode() for r in s.query(m.RecoveryCode).filter_by(user_id=user_id)]


def _codes_made(email: str = "root@example.test") -> tuple[str, list[bytes]]:
    root = make_user(None, "super_admin", email=email)
    recovery_codes_for(root)
    return root["id"], _codes(root["id"])


def _reset_two_step(user_id: str) -> None:
    """An administrator resets the person's two-step sign-in: the app deletes the authenticator and every
    recovery code (mfa.reset), committed."""
    with base.SessionLocal() as s:
        assert mfa.reset(s, user_id)
        s.commit()


@contextlib.contextmanager
def _reader(path: Path):
    """Another connection - a database viewer, say - holding the snapshot it read: a read transaction open on
    the -wal while the app goes on writing."""
    with contextlib.closing(sqlite3.connect(path, isolation_level=None)) as viewer:
        viewer.execute("BEGIN")
        viewer.execute("SELECT count(*) FROM recovery_codes").fetchone()
        yield
        viewer.execute("ROLLBACK")


# --- one run ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("lived", [False, True], ids=["short-lived", "lived a while"])
def test_after_one_run_the_ten_codes_a_reset_deleted_are_in_no_file_of_the_database(fresh_db, lived):
    """One person's ten recovery codes, deleted by an administrator's reset. `lived`: checkpointed into the
    database file before they were deleted - else only the -wal's frames hold them."""
    path = Path(fresh_db.url.database)
    user_id, old = _codes_made()
    if lived:
        with fresh_db.connect() as c:
            assert c.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)").one()[0] == 0
    _reset_two_step(user_id)
    assert len(old) == 10 and [h for h in old if h in _files(path)] == old     # deleted - and they stand
    upkeep.Job(started=T0).run_once(T0)                    # every step as it is
    assert [h for h in old if h in _files(path)] == []


def test_the_answer_the_runs_own_cleanup_deletes_is_in_no_file_after_that_run(fresh_db):
    """The checkpoint is the run's LAST step: the zeros of what the run itself deleted reach the file in
    that run - here the lookup's remembered answer of a week ago (the 90-day cleanup's NETWORK_KEEP), in no
    file after it."""
    path = Path(fresh_db.url.database)
    network = f"2001:db8:{secrets.token_hex(2)}::/48"
    with base.SessionLocal() as s:
        s.add(m.NetworkCountry(network=network, country="FR", answered_at=T0 - timedelta(days=8)))
        s.commit()
    assert network.encode() in _files(path)
    upkeep.Job(started=T0 - timedelta(minutes=2)).run_once(T0)      # the cleanup is due: it deletes it
    with base.SessionLocal() as s:
        assert s.get(m.NetworkCountry, network) is None
    assert network.encode() not in _files(path)


# --- a reader holding an old snapshot ---------------------------------------------------------------------
def test_a_reader_keeps_it_from_finishing_the_run_goes_on_and_the_next_run_finishes_it(
        fresh_db, heard, other_steps):
    path = Path(fresh_db.url.database)
    user_id, old = _codes_made()
    job = upkeep.Job(started=T0)
    with _reader(path):
        _reset_two_step(user_id)                           # after the reader's snapshot
        began = time.monotonic()
        job.run_once(T0)                                   # nothing raised ...
        took = time.monotonic() - began
        assert other_steps == ["wrong passwords", "deliver", "country data"]       # ... every step ran
        assert [h for h in old if h in _files(path)] == old                        # not finished: they stand
        assert took < 5                                   # its own short wait - not the engine's 30 s
    job.run_once(T0 + timedelta(minutes=5))                # the reader gone: the next run finishes it
    assert [h for h in old if h in _files(path)] == []
    assert heard.records == []                            # a normal busy says nothing, an emptying neither


def test_its_wait_is_its_own_shorter_than_any_writer_of_the_app_and_put_back(fresh_db, other_steps):
    """While it waits for a reader the checkpoint holds the write lock (measured: a writer waited 1.5 s behind
    a 1.5 s wait) - so it waits less than the app's shortest writer, a session's touch (TOUCH_WAIT_MS); the
    pooled connection it used gets the engine's own wait back."""
    seen = []

    @sa.event.listens_for(fresh_db, "before_cursor_execute")
    def _the_checkpoint(conn, cursor, statement, *args):
        if "wal_checkpoint" in statement:
            seen.append((cursor.connection, cursor.connection.execute("PRAGMA busy_timeout").fetchone()[0]))
    upkeep.Job(started=T0).run_once(T0)
    assert len(seen) == 1, "the run asked for no checkpoint"
    [(dbapi, wait)] = seen
    assert wait == upkeep.CHECKPOINT_WAIT_MS < sessions.TOUCH_WAIT_MS
    assert dbapi.execute("PRAGMA busy_timeout").fetchone()[0] == 30_000      # the engine's 30 s again


def test_a_normal_busy_says_nothing_and_a_wal_not_emptied_for_a_day_is_said_once_a_day(
        fresh_db, heard, other_steps):
    path = Path(fresh_db.url.database)
    user_id, _ = _codes_made()
    job = upkeep.Job(started=T0)
    with _reader(path):
        _reset_two_step(user_id)
        for at in (timedelta(0), timedelta(minutes=5), timedelta(hours=23)):
            job.run_once(T0 + at)
        assert heard.records == []                        # busy for less than a day: nothing
        for at in (timedelta(days=1), timedelta(days=1, minutes=5), timedelta(days=2)):
            job.run_once(T0 + at)
    lines = heard.having("-wal")
    assert [level for level, _, _ in lines] == ["WARNING", "WARNING"]            # at a day, then a day later
    assert all("since 2026-11-28T09:00:00+00:00" in line for _, line, _ in lines)
    job.run_once(T0 + timedelta(days=2, minutes=5))        # the reader gone: emptied
    recovery_codes_for({"id": user_id})                    # written again, then read and held again
    with _reader(path):
        recovery_codes_for({"id": user_id})
        job.run_once(T0 + timedelta(days=3, minutes=1))    # a day since the last emptying: not yet
        assert len(heard.having("-wal")) == 2
        job.run_once(T0 + timedelta(days=3, minutes=6))    # past a day since it: said again
    lines = heard.having("-wal")
    assert len(lines) == 3 and "since 2026-11-30T09:05:00+00:00" in lines[2][1]


# --- an error -----------------------------------------------------------------------------------------
def test_an_error_the_database_names_is_the_jobs_error_once_a_day_and_the_run_goes_on(
        fresh_db, heard, other_steps, monkeypatch):
    """A full disk at the checkpoint: the job's ERROR naming it, as any step's (`_step`), about once a day -
    never the run's end. Played at the driver's cursor, the outermost I/O."""
    real = sqlite3.dbapi2.connect

    class _FullCursor(sqlite3.Cursor):
        def execute(self, sql, *args):
            if "wal_checkpoint" in sql:
                raise _full()
            return super().execute(sql, *args)

    class _FullDisk(sqlite3.Connection):
        def cursor(self, factory=_FullCursor):
            return super().cursor(factory)

    monkeypatch.setattr(sqlite3.dbapi2, "connect", lambda *a, **k: real(*a, factory=_FullDisk, **k))
    fresh_db.dispose()                                     # every connection from here on is a new one
    job = upkeep.Job(started=T0)
    job.run_once(T0)
    job.run_once(T0 + timedelta(minutes=5))
    first = ["wrong passwords", "deliver", "country data"]
    then = ["wrong passwords", "deliver", "cleanup", "country data", "summarise"]     # those two due by then
    assert other_steps == first + then
    lines = heard.having(STEP)
    assert len(lines) == 1, f"the step's lines: {lines}"
    [(level, line, exc_info)] = lines
    assert (level, "(SQLITE_FULL)" in line, exc_info) == ("ERROR", True, None)


# --- what is not asked --------------------------------------------------------------------------------
def test_a_database_without_a_wal_is_asked_for_no_checkpoint(other_steps):
    """The tests' shared in-memory database (journal_mode "memory") - or a file someone switched to another
    journal mode: there is no -wal to empty, and the run asks for no checkpoint."""
    asked = []

    @sa.event.listens_for(base.engine, "before_cursor_execute")
    def _seen(conn, cursor, statement, *args):
        asked.append(statement)
    try:
        with base.engine.connect() as c:
            assert c.exec_driver_sql("PRAGMA journal_mode").scalar() == "memory"
        upkeep.Job(started=T0).run_once(T0)
    finally:
        sa.event.remove(base.engine, "before_cursor_execute", _seen)
    assert [s for s in asked if "wal_checkpoint" in s] == []
