"""B1 (Phase 7b's Gate 2, the manager's call N650): every SQLite connection of the backend sets
`PRAGMA secure_delete = ON` - a delete overwrites the row where it lies (its cell, its index entries, the
pages it frees) with zeros, whatever SQLite's build (its default is OFF in the one Python bundles on
Windows and ON in Ubuntu's - FX56). These tests play a build that keeps them (`build_keeps`), so they hold
on both. Each place
that connects: the app's engine (fresh_db - the app on a migrated file: WAL, its pool), Alembic's own
engine (the command line), the key rotation's engine, and the online-backup copy taken before a migration
or a rotation (migrate.copy_sqlite).
What then holds in the WAL mode the backend runs in - measured - until its upkeep job's next run empties
the -wal (B1b, test_upkeep_empties_the_wal.py): the page the delete wrote reaches the main file at the next
checkpoint, and until then the main file keeps a row that was in it; the -wal's frames written BEFORE the
delete keep the row until they are written over after a checkpoint, or the -wal is emptied (a TRUNCATE
checkpoint) or removed (its last connection closed)."""
from __future__ import annotations

import contextlib
import importlib.util
import sqlite3
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

import app.db.base as base
from app.accounts import mfa
from app.config import settings
from app.db import migrate
from app.db import models as m
from app.tests.accounts import make_user, recovery_codes_for

BACKEND = Path(__file__).resolve().parents[2]
ROTATION = BACKEND / "scripts" / "rotate_encryption_key.py"


@pytest.fixture
def build_keeps(monkeypatch):
    """SQLite built as the one Python bundles on Windows: secure_delete OFF on every new connection - the
    driver's connect under both its names (SQLAlchemy calls sqlite3.dbapi2.connect, the backup copy calls
    sqlite3.connect). Returns the secure_delete each of those connections had when it was closed - after
    whatever the code set."""
    real, closed = sqlite3.dbapi2.connect, []

    class Watched(sqlite3.Connection):
        def close(self):
            with contextlib.suppress(sqlite3.ProgrammingError):         # closed already: nothing to see
                closed.append(self.execute("PRAGMA secure_delete").fetchone()[0])
            super().close()

    def connect(*args, **kwargs):
        kwargs.setdefault("factory", Watched)
        con = real(*args, **kwargs)
        con.execute("PRAGMA secure_delete = OFF")
        return con
    monkeypatch.setattr(sqlite3.dbapi2, "connect", connect)
    monkeypatch.setattr(sqlite3, "connect", connect)
    return closed


def _secure_delete(eng) -> int:
    with eng.connect() as c:
        return c.exec_driver_sql("PRAGMA secure_delete").scalar()


def _checkpoint(eng, kind: str) -> None:
    with eng.connect() as c:
        busy = c.exec_driver_sql(f"PRAGMA wal_checkpoint({kind})").one()[0]
    assert busy == 0, kind


def _codes(user_id: str) -> list[bytes]:
    """The person's recovery codes as stored: their SHA-256, in hex."""
    with base.SessionLocal() as s:
        return [r.code_hash.encode() for r in s.query(m.RecoveryCode).filter_by(user_id=user_id)]


def _reset_two_step(user_id: str) -> None:
    """An administrator resets the person's two-step sign-in: the app deletes the authenticator and every
    recovery code (mfa.reset) - and writes nothing in their place."""
    with base.SessionLocal() as s:
        assert mfa.reset(s, user_id)
        s.commit()


def _files(path: Path) -> tuple[bytes, bytes]:
    """(the main file, the -wal) as they are on disk."""
    wal = path.with_name(path.name + "-wal")
    return path.read_bytes(), wal.read_bytes() if wal.exists() else b""


# --- every place the backend connects to SQLite ----------------------------------------------------------
def test_the_apps_engine_zero_fills_what_it_deletes(fresh_db, build_keeps):
    fresh_db.dispose()                                     # every connection from here on is a new one
    assert _secure_delete(fresh_db) == 1


def test_alembics_own_engine_zero_fills_what_its_migrations_delete(tmp_path, monkeypatch, build_keeps):
    """The command line (USE_ALEMBIC=1): env.py makes its own engine. A batch migration rebuilds a table by
    copy, drop and rename - the dropped table's pages are freed."""
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite:///{(tmp_path / 'cli.db').as_posix()}")
    command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")
    assert build_keeps and set(build_keeps) == {1}


def test_the_key_rotations_own_engine_zero_fills_what_it_rewrites(fresh_db, monkeypatch, build_keeps):
    monkeypatch.setattr(settings, "DATABASE_URL", fresh_db.url.render_as_string(hide_password=False))
    spec = importlib.util.spec_from_file_location("rotate_encryption_key_under_test_b1", ROTATION)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)                        # its engine, built from DATABASE_URL
    try:
        assert _secure_delete(script.engine) == 1
    finally:
        script.engine.dispose()


def test_the_copy_before_a_migration_or_a_key_rotation_sets_it_on_both_its_connections(tmp_path, build_keeps):
    """Every connection (N650) - though a copy deletes nothing: the backup API copies the pages as they are,
    free space and all (measured), so what keeps a deleted row out of a copy is that the file had zeroed
    it before."""
    live = tmp_path / "live.db"
    with contextlib.closing(sqlite3.connect(live)) as c:
        c.execute("CREATE TABLE t (v TEXT)")
        c.commit()
    build_keeps.clear()
    migrate.copy_sqlite(live, tmp_path / "live.db.bak")
    assert build_keeps == [1, 1]                           # the copy's connection, then the live file's


# --- what then holds, in the WAL mode the backend runs in (measured) -------------------------------------
def test_the_ten_codes_a_reset_deletes_leave_the_main_file_at_the_next_checkpoint(fresh_db, build_keeps):
    """One person's ten codes that have lived a while are in the main file. Deleted, the pages the delete
    writes hold none of their bytes; the main file keeps them until a checkpoint puts those pages in it -
    then neither file holds them."""
    path = Path(fresh_db.url.database)
    fresh_db.dispose()
    root = make_user(None, "super_admin", email="root@example.test")
    recovery_codes_for(root)
    old = _codes(root["id"])
    _checkpoint(fresh_db, "TRUNCATE")                      # they have lived a while: in the main file
    assert len(old) == 10 and all(h in _files(path)[0] for h in old)
    _reset_two_step(root["id"])
    main, wal = _files(path)
    assert [h for h in old if h in wal] == []             # the delete's own pages: zeros where they were
    assert all(h in main for h in old)                     # the main file keeps them until the checkpoint
    _checkpoint(fresh_db, "PASSIVE")
    assert [h for h in old if h in b"".join(_files(path))] == []


def test_codes_made_and_deleted_since_the_last_checkpoint_stay_in_the_wal_until_it_is_emptied(
        fresh_db, build_keeps):
    """Why the upkeep job empties the -wal (B1b): its frames that WROTE them still hold them after a
    checkpoint - until they are written over, or the -wal is emptied (a TRUNCATE checkpoint) or removed (its
    last connection closed)."""
    path = Path(fresh_db.url.database)
    fresh_db.dispose()
    _checkpoint(fresh_db, "TRUNCATE")
    root = make_user(None, "super_admin", email="root@example.test")
    recovery_codes_for(root)
    old = _codes(root["id"])
    _reset_two_step(root["id"])
    _checkpoint(fresh_db, "PASSIVE")
    main, wal = _files(path)
    assert [h for h in old if h in main] == []            # the main file: none
    assert len(old) == 10 and all(h in wal for h in old)   # the -wal's earlier frames: every one
    _checkpoint(fresh_db, "TRUNCATE")
    assert [h for h in old if h in b"".join(_files(path))] == []
    recovery_codes_for(root)                               # written again ...
    fresh_db.dispose()                                     # ... then its last connection closed:
    assert not path.with_name(path.name + "-wal").exists()     # the -wal is removed
