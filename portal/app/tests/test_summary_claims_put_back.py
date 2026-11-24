"""FX83 (Phase 7b re-review: RS6; design call N522): when a LATER claim batch
of the portal's daily summary fails (a busy database, a full disk), this
run's earlier batches - each committed at once since FX28 - are put back,
the run's own claims only (FX55: the entries its UPDATEs answered), so the
next summary counts them; the error goes on to the step's own line. Before,
they stayed claimed for good: never told, and no later summary counted them.
A put-back that fails too is logged. Only httpx and the database's answers
(a statement refused, another writer's lock) are played."""
from __future__ import annotations

import logging
import sqlite3

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

import app.db as dbm
from app import upkeep
from app.db import Base
from app.seed import ensure_seed
from app.tests import test_portal_summary_job as job_tests
from app.tests.test_portal_summary_job import NOTHING, T0, _entry, _summarised, _told

backend, people = job_tests.backend, job_tests.people
CLAIM = "UPDATE PORTAL_SIGN_IN_EVENTS SET SUMMARISED_AT"
BUSY = "the administrators' summary waits for the next run - the database was busy (%s)"   # as the Job


def _five(people):
    return [_entry(people["ann"] if n % 2 else people["bob"], entry_id=f"e{n}") for n in range(5)]


def _summary_step():
    return upkeep._step("the administrators' summary", BUSY, upkeep.summarise, T0)


def test_a_later_batch_that_fails_puts_the_earlier_ones_back(backend, people, monkeypatch):
    monkeypatch.setattr(upkeep, "CLEANUP_BATCH", 2)
    ids = _five(people)
    seen = []

    def refuse_the_second_batch(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith(CLAIM):
            seen.append(statement)
            if len(seen) == 2:                                   # the first batch is committed by now
                raise sqlite3.OperationalError("database or disk is full")
    event.listen(dbm.engine, "before_cursor_execute", refuse_the_second_batch)
    try:
        assert _summary_step() is None                           # the step failed; the run goes on
    finally:
        event.remove(dbm.engine, "before_cursor_execute", refuse_the_second_batch)
    assert _told(backend) == [] and [_summarised(i) for i in ids] == [None] * 5    # all of them back
    assert upkeep.summarise(T0) == 5                             # the next run tells every one
    assert _told(backend) == [{**NOTHING, "entries": 5, "high": 5, "employees": 2}]


@pytest.fixture
def short_file_db(tmp_path):
    """The portal on a database FILE whose driver waits only 0.3 s for a lock
    (the reviewer's proof's setup): another connection can hold its lock."""
    memory = dbm.engine
    path = tmp_path / "portal.db"
    engine = create_engine(f"sqlite:///{path}", future=True,
                           connect_args={"check_same_thread": False, "timeout": 0.3})
    Base.metadata.create_all(bind=engine)
    dbm.engine = engine
    dbm.SessionLocal.configure(bind=engine)
    try:
        db = dbm.SessionLocal()
        try:
            ensure_seed(db)
        finally:
            db.close()
        yield path
    finally:
        dbm.engine = memory
        dbm.SessionLocal.configure(bind=memory)
        engine.dispose()


def test_a_put_back_that_fails_too_is_logged(short_file_db, backend, people, monkeypatch, caplog):
    """Another writer takes the write lock once the first batch is committed and
    keeps it: the second batch is busy, and so is putting the first one back."""
    monkeypatch.setattr(upkeep, "CLEANUP_BATCH", 2)
    _five(people)
    other = sqlite3.connect(str(short_file_db), timeout=0.1, isolation_level=None)
    claims = []

    def take_the_lock(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith(CLAIM):
            claims.append(statement)
            if len(claims) == 2:
                other.execute("BEGIN IMMEDIATE")
    event.listen(dbm.engine, "before_cursor_execute", take_the_lock)
    try:
        with caplog.at_level(logging.WARNING, logger="app.upkeep"):
            assert _summary_step() is None
    finally:
        event.remove(dbm.engine, "before_cursor_execute", take_the_lock)
        other.execute("ROLLBACK")
        other.close()
    lines = [r.getMessage() for r in caplog.records]
    assert ("administrators' summary: 2 new Activity entries were not told, and could not be put back "
            "(OperationalError) - no summary tells them") in lines
    assert "upkeep: " + BUSY % "SQLITE_BUSY" in lines


def test_a_batch_whose_commit_fails_lets_go_before_it_puts_back(short_file_db, backend, people, monkeypatch):
    """The second batch's UPDATE went through and its commit failed (a disk I/O error, say): the run's own
    session holds the write lock then - it lets go first, so putting the first batch back is not refused by
    its own lock."""
    monkeypatch.setattr(upkeep, "CLEANUP_BATCH", 2)
    ids = _five(people)
    real, commits = Session.commit, []

    def commit(self):
        commits.append(1)
        if len(commits) == 2:                                   # the second batch's commit
            raise sqlite3.OperationalError("disk I/O error")
        return real(self)
    monkeypatch.setattr(Session, "commit", commit)
    assert _summary_step() is None
    monkeypatch.setattr(Session, "commit", real)
    assert [_summarised(i) for i in ids] == [None] * 5
