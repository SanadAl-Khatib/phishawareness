"""B1 (Phase 7b's Gate 2, the manager's call N650), the portal: every SQLite connection of the portal sets
`PRAGMA secure_delete = ON` - a delete overwrites the row where it lies (its cell, its index entries, the
pages it frees) with zeros, whatever SQLite's build (its default is OFF in the one Python bundles on
Windows and ON in Ubuntu's - FX56). These tests play a build that keeps them (`build_keeps`), so they hold
on both. Each place
that connects: the app's engine (file_db - the app on its own file, its pool; the key rotation uses that
engine too) and the online-backup copy taken before a key rotation (the script's _copy_sqlite).
What then holds - measured: the portal runs in SQLite's default rollback-journal mode (journal_mode
"delete": it sets no other). The delete's pages go into the main file at the commit, and the -journal that
held their earlier image is deleted at the commit - once the delete is committed, neither file holds the
rows these tests delete (where the deleted -journal's disk blocks are is the file system's, not the
database's). Not proved here, and not so in general: an earlier copy of a row that a page rebuild left in a
page's unused space stays (SECURITY.md section 5, R2-1)."""
from __future__ import annotations

import contextlib
import importlib.util
import sqlite3
from pathlib import Path

import pytest

from app import db as dbm
from app import models as m
from app.accounts import mfa
from app.tests.accounts import make_employee, recovery_codes_for

PORTAL = Path(__file__).resolve().parents[2]
ROTATION = PORTAL / "scripts" / "rotate_encryption_key.py"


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


def _pragma(eng, name: str):
    with eng.connect() as c:
        return c.exec_driver_sql(f"PRAGMA {name}").scalar()


def _codes(user_id: str) -> list[bytes]:
    """The employee's recovery codes as stored: their SHA-256, in hex."""
    with dbm.SessionLocal() as db:
        return [r.code_hash.encode() for r in db.query(m.PortalRecoveryCode).filter_by(user_id=user_id)]


# --- every place the portal connects to SQLite ------------------------------------------------------------
def test_the_apps_engine_zero_fills_what_it_deletes_and_keeps_its_rollback_journal(file_db, build_keeps):
    file_db.dispose()                                      # every connection from here on is a new one
    assert (_pragma(file_db, "secure_delete"), _pragma(file_db, "journal_mode")) == (1, "delete")


def test_the_key_rotations_engine_is_the_apps():
    """The script makes no engine of its own: what the app's engine does, it does."""
    spec = importlib.util.spec_from_file_location("rotate_encryption_key_under_test_b1", ROTATION)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    assert script.engine is dbm.engine


def test_the_copy_before_a_key_rotation_sets_it_on_both_its_connections(tmp_path, build_keeps):
    """Every connection (N650) - though a copy deletes nothing: the backup API copies the pages as they are,
    free space and all (measured), so what keeps a deleted row out of a copy is that the file had zeroed
    it before."""
    spec = importlib.util.spec_from_file_location("rotate_encryption_key_under_test_b1", ROTATION)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    live = tmp_path / "live.db"
    with contextlib.closing(sqlite3.connect(live)) as c:
        c.execute("CREATE TABLE t (v TEXT)")
        c.commit()
    build_keeps.clear()
    script._copy_sqlite(live, tmp_path / "live.db.bak")
    assert build_keeps == [1, 1]                           # the copy's connection, then the live file's


# --- what then holds, in the rollback-journal mode the portal runs in (measured) --------------------------
def test_the_ten_codes_a_reset_deletes_are_in_no_file_once_it_is_committed(file_db, fake_pa, build_keeps):
    path = Path(file_db.url.database)
    file_db.dispose()
    ann = make_employee(fake_pa, "ann@acme.test")
    recovery_codes_for(ann)
    old = _codes(ann)
    assert len(old) == 10 and all(h in path.read_bytes() for h in old)
    with dbm.SessionLocal() as db:                         # an administrator's reset of two-step sign-in:
        assert mfa.reset(db, ann)                          # the authenticator and every code deleted
        db.commit()
    assert [h for h in old if h in path.read_bytes()] == []
    assert not path.with_name(path.name + "-journal").exists()     # deleted at the commit
