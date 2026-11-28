"""Re-encrypting the portal's stored secrets under a new PORTAL_ENCRYPTION_KEY
(audit H16), the way scripts/make_local_secrets.py does it for a database
made under the published development key (Phase 5d, N8): only the tables and
columns the database really has (a portal.db is brought up to date only at
its next start); every secret checked with the new key ALONE in the same
transaction (otherwise nothing changes); with --backup a copy of a SQLite
file first - removed after a checked success, kept and named after any
failure."""
import contextlib
import importlib.util
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest
import sqlalchemy as sa
from cryptography.fernet import Fernet

from app import crypto
from app.config import settings
from app.db import ENGINE_OPTIONS, Base
from app.tests.side_files import names, passing

PORTAL =Path(__file__).resolve().parents[2]
SCRIPT = PORTAL / "scripts" / "rotate_encryption_key.py"
OLD, NEW = Fernet.generate_key().decode(), Fernet.generate_key().decode()


@pytest.fixture
def keys(monkeypatch):
    """The install's new key, with the key the secrets were saved under
    still listed as an old one - as make_local_secrets.py writes .env."""
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", NEW)
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", OLD)


def _under(key, value):
    return Fernet(key.encode()).encrypt(value.encode()).decode()


def _opens(key, token):
    return Fernet(key.encode()).decrypt(token.encode()).decode()


def _db(tmp_path, name="rekey.db"):
    path = tmp_path / name
    eng = sa.create_engine(f"sqlite:///{path.as_posix()}", future=True)
    Base.metadata.create_all(eng)
    return path, eng


def _store(eng, token=None, header=None):
    with eng.begin() as c:
        if token is not None:
            c.execute(sa.text("INSERT INTO settings (id, pa_service_token, updated_at) "
                              "VALUES ('singleton', :v, '2026-01-01 00:00:00')"), {"v": token})
        if header is not None:
            c.execute(sa.text("INSERT INTO ticket_config (id, enabled, system_label, "
                              "auth_header_value, updated_at) VALUES ('singleton', 0, 'Jira', :v, "
                              "'2026-01-01 00:00:00')"), {"v": header})


def _raw(eng, table="settings", col="pa_service_token"):
    with eng.connect() as c:
        return c.execute(sa.text(f"SELECT {col} FROM {table} WHERE id = 'singleton'")).scalar()


def _copies_left(folder):
    """Copies or half-written copies (the live database may keep its own
    journal files while it is open) - not the empty file a busy machine's
    scanner shows for a moment after a deletion (side_files, FX118)."""
    return sorted(p.name for p in folder.iterdir()
                  if (".bak" in p.name or ".tmp" in p.name) and not passing(p.name))


def _script(monkeypatch, eng):
    spec = importlib.util.spec_from_file_location("portal_rotate_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "engine", eng)
    return mod


# --- the database as it is ---------------------------------------------------
def test_a_database_older_than_todays_secret_columns_is_reencrypted(tmp_path, keys):
    """No ticket_config table yet, a settings table without newer columns."""
    eng = sa.create_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}", future=True)
    with eng.begin() as c:
        c.execute(sa.text("CREATE TABLE settings (id VARCHAR(36) PRIMARY KEY, pa_service_token TEXT)"))
        c.execute(sa.text("INSERT INTO settings VALUES ('singleton', :v)"), {"v": _under(OLD, "svc")})
    with sa.orm.Session(eng) as db:
        assert crypto.reencrypt_all(db) == 1
        assert crypto.unreadable(db) == []
        db.commit()
    assert _opens(NEW, _raw(eng)) == "svc"


def test_a_settings_table_without_the_secret_column_is_skipped(tmp_path, keys):
    eng = sa.create_engine(f"sqlite:///{(tmp_path / 'older.db').as_posix()}", future=True)
    with eng.begin() as c:
        c.execute(sa.text("CREATE TABLE settings (id VARCHAR(36) PRIMARY KEY, pa_base_url TEXT)"))
        c.execute(sa.text("INSERT INTO settings VALUES ('singleton', 'http://pa')"))
    with sa.orm.Session(eng) as db:
        assert crypto.reencrypt_all(db) == 0
        assert crypto.unreadable(db) == []


def test_unreadable_names_every_secret_the_new_key_alone_does_not_open(tmp_path, keys):
    _, eng = _db(tmp_path)
    _store(eng, token=_under(OLD, "svc"), header="plain-header")
    with sa.orm.Session(eng) as db:
        assert sorted(crypto.unreadable(db)) == ["settings.pa_service_token (id singleton)",
                                                 "ticket_config.auth_header_value (id singleton)"]
    _, eng2 = _db(tmp_path, "ok.db")
    _store(eng2, token=_under(NEW, "svc"), header="")
    with sa.orm.Session(eng2) as db:
        assert crypto.unreadable(db) == []


# --- the script --------------------------------------------------------------
def test_nothing_is_committed_when_a_secret_would_stay_under_an_old_key(
        tmp_path, keys, monkeypatch, capsys):
    _, eng = _db(tmp_path)
    _store(eng, token=_under(OLD, "svc"), header=_under(OLD, "hdr"))
    before = (_raw(eng), _raw(eng, "ticket_config", "auth_header_value"))
    script = _script(monkeypatch, eng)
    real = script.reencrypt_all

    def misses_one(db):
        n = real(db)
        db.execute(sa.text("UPDATE ticket_config SET auth_header_value = :v"),
                   {"v": _under(OLD, "hdr")})
        return n
    monkeypatch.setattr(script, "reencrypt_all", misses_one)
    assert script.main([]) == 1
    err = capsys.readouterr().err
    assert "ticket_config.auth_header_value" in err and "nothing was changed" in err
    assert (_raw(eng), _raw(eng, "ticket_config", "auth_header_value")) == before


def test_backup_is_taken_before_any_change_and_removed_after_a_checked_success(
        tmp_path, keys, monkeypatch, capsys):
    _, eng = _db(tmp_path)
    _store(eng, token=_under(OLD, "svc"))
    script = _script(monkeypatch, eng)
    real, seen = script.reencrypt_all, []

    def watching(db):
        copies = list(tmp_path.glob("rekey.db.pre-rotation-*.bak"))
        assert len(copies) == 1
        with contextlib.closing(sqlite3.connect(copies[0])) as c:
            seen.append(c.execute("SELECT pa_service_token FROM settings").fetchone()[0])
        return real(db)
    monkeypatch.setattr(script, "reencrypt_all", watching)
    assert script.main(["--backup"]) == 0
    assert _opens(OLD, seen[0]) == "svc"                     # the copy: as it was before
    assert _opens(NEW, _raw(eng)) == "svc"
    assert _copies_left(tmp_path) == []
    out = capsys.readouterr().out
    assert "re-encrypted 1 stored secret" in out and "removed the copy" in out


def test_a_failed_rotation_keeps_the_copy_and_names_it(tmp_path, keys, monkeypatch, capsys):
    _, eng = _db(tmp_path)
    stranger = Fernet.generate_key().decode()                # neither the new nor the old key
    _store(eng, token=_under(OLD, "svc"), header=_under(stranger, "hdr"))
    before = _raw(eng)
    script = _script(monkeypatch, eng)
    assert script.main(["--backup"]) == 1
    copies = list(tmp_path.glob("rekey.db.pre-rotation-*.bak"))
    assert len(copies) == 1 and str(copies[0]) in capsys.readouterr().err
    assert _raw(eng) == before


def test_an_unexpected_failure_keeps_the_copy_too(tmp_path, keys, monkeypatch, capsys):
    _, eng = _db(tmp_path)
    _store(eng, token=_under(OLD, "svc"))
    script = _script(monkeypatch, eng)

    def breaks(db):
        raise RuntimeError("disk full")
    monkeypatch.setattr(script, "reencrypt_all", breaks)
    with pytest.raises(RuntimeError):
        script.main(["--backup"])
    copies = list(tmp_path.glob("rekey.db.pre-rotation-*.bak"))
    assert len(copies) == 1 and str(copies[0]) in capsys.readouterr().err


def test_a_copy_that_cannot_be_removed_is_named_and_the_run_still_succeeds(
        tmp_path, keys, monkeypatch, capsys):
    _, eng = _db(tmp_path)
    _store(eng, token=_under(OLD, "svc"))
    script = _script(monkeypatch, eng)
    real_unlink = Path.unlink

    def held_open(self, *a, **k):
        if self.name.endswith(".bak"):
            raise PermissionError("in use")
        return real_unlink(self, *a, **k)
    monkeypatch.setattr(Path, "unlink", held_open)
    assert script.main(["--backup"]) == 0
    copies = list(tmp_path.glob("rekey.db.pre-rotation-*.bak"))
    assert len(copies) == 1 and copies[0].name in capsys.readouterr().out
    assert _opens(NEW, _raw(eng)) == "svc"


@pytest.mark.parametrize("argv", [[], ["--backup"]])
def test_no_database_yet_is_nothing_to_do_and_makes_no_file(tmp_path, keys, monkeypatch, capsys, argv):
    eng = sa.create_engine(f"sqlite:///{(tmp_path / 'none.db').as_posix()}", future=True)
    script = _script(monkeypatch, eng)
    assert script.main(argv) == 0
    assert list(tmp_path.iterdir()) == []
    assert "no database yet" in capsys.readouterr().out


def test_older_copies_beside_the_database_are_named(tmp_path, keys, monkeypatch, capsys):
    _, eng = _db(tmp_path)
    _store(eng, token=_under(OLD, "svc"))
    older = tmp_path / "rekey.db.pre-rotation-20260101T000000000000Z.bak"
    older.write_bytes(b"an older copy")
    (tmp_path / "unrelated.db.bak").write_bytes(b"another database")
    script = _script(monkeypatch, eng)
    assert script.main(["--backup"]) == 0
    out = capsys.readouterr().out
    assert older.name in out and "unrelated" not in out and older.exists()


def test_the_script_as_the_installer_runs_it(tmp_path):
    """The real script in its own process, keys from the environment."""
    path, eng = _db(tmp_path)
    _store(eng, token=_under(OLD, "svc"))
    env = {**os.environ, "PORTAL_DATABASE_URL": f"sqlite:///{path.as_posix()}",
           "PORTAL_ENCRYPTION_KEY": NEW, "PORTAL_ENCRYPTION_OLD_KEYS": OLD}
    run = subprocess.run([sys.executable, str(SCRIPT), "--backup"], cwd=PORTAL, env=env,
                         capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    assert _opens(NEW, _raw(eng)) == "svc"
    assert _copies_left(tmp_path) == []


@pytest.mark.parametrize("built_with", ["ON", "OFF"])
def test_no_old_ciphertext_is_left_in_the_database_file(tmp_path, keys, monkeypatch, built_with):
    """Review SEC-F1: an earlier ticketing auth header too long for one page
    (a long API token) leaves its overflow pages on SQLite's free list when a
    shorter one replaces it - a copy of the .db would still give it up to the
    published key. A checked rotation compacts the file.
    Whether freed pages keep their bytes is SQLite's secure_delete: every
    connection of the app sets it ON since B1 (N650), but what was freed
    before (a database from an older version) or by another program keeps
    them - SQLite's own default comes with the build (Ubuntu's zero-fills, the
    one Python bundles on Windows keeps them). `built_with` plays both on the
    script's connections (its listener runs after the app's); the connection
    that replaces the header keeps the bytes on both, so the
    remnant is there to be removed wherever the test runs (FX56)."""
    _, eng = _db(tmp_path)
    eng.dispose()                                    # every connection from here on is a new one

    @sa.event.listens_for(eng, "connect")
    def _as_built(dbapi_conn, _record):
        dbapi_conn.execute(f"PRAGMA secure_delete = {built_with}")
    earlier = _under(OLD, "Bearer " + "x" * 6000)
    _store(eng, token=_under(OLD, "svc"), header=earlier)
    with eng.begin() as c:
        c.exec_driver_sql("PRAGMA secure_delete = OFF")              # the freed pages keep their bytes
        c.execute(sa.text("UPDATE ticket_config SET auth_header_value = :v"), {"v": _under(OLD, "hdr")})
    pieces =[earlier[i:i + 80].encode() for i in range(0, len(earlier) - 80, 400)]
    blob = (tmp_path / "rekey.db").read_bytes()
    assert any(p in blob for p in pieces)                        # the remnant is really there
    script = _script(monkeypatch, eng)
    assert script.main(["--backup"]) == 0
    eng.dispose()
    blob = b"".join(p.read_bytes() for p in tmp_path.iterdir() if p.name.startswith("rekey.db"))
    assert [p for p in pieces if p in blob] == []


def test_a_database_that_cannot_be_compacted_is_reported_and_the_copy_removed(
        tmp_path, keys, monkeypatch, capsys):
    """The secrets ARE moved and checked: a distinct exit status (the generator
    then keeps the old key listed and the next run compacts again - review
    SEC-F1), and the copy goes - it holds every secret under the old,
    published key, worse than the free pages (re-review RR2)."""
    import sqlite3 as driver
    path, eng = _db(tmp_path)
    _store(eng, token=_under(OLD, "svc"))
    script = _script(monkeypatch, eng)

    @sa.event.listens_for(eng, "before_cursor_execute")
    def _no_room(conn, cursor, statement, *a):
        if statement.strip().upper() == "VACUUM":
            raise driver.OperationalError("database or disk is full")
    # 75 (EX_TEMPFAIL): not 3 - a Windows C runtime abort() may exit with 3 (final review L1)
    assert script.main(["--backup"]) == script.NOT_COMPACTED == 75
    said = capsys.readouterr()
    assert "could not be compacted" in said.err and "removed the copy" in said.out
    assert _copies_left(tmp_path) == []
    assert _opens(NEW, _raw(eng)) == "svc"


def test_a_reader_that_keeps_the_wal_from_being_emptied_is_reported(tmp_path, keys, monkeypatch, capsys):
    """The portal keeps a rollback journal today (a held reader blocks the
    re-key itself); a database switched to WAL - by hand, or by a later
    version - gets the backend's check: a viewer's open read transaction keeps
    the -wal from being emptied, which SQLite reports in the checkpoint's
    result row instead of raising (re-review RR3). A real held read transaction."""
    path, eng = _db(tmp_path)
    eng.dispose()
    with contextlib.closing(sqlite3.connect(path)) as c:
        assert c.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
    _store(eng, token=_under(OLD, "svc"))
    script = _script(monkeypatch, sa.create_engine(f"sqlite:///{path.as_posix()}", **ENGINE_OPTIONS))
    with contextlib.closing(sqlite3.connect(path, isolation_level=None)) as viewer:
        viewer.execute("BEGIN")
        viewer.execute("SELECT count(*) FROM settings").fetchone()
        started = time.monotonic()
        assert script.main(["--backup"]) == script.NOT_COMPACTED
        # the app's engine waits 30 s for a lock: not at every launch (final review)
        assert time.monotonic() - started < 20
        viewer.execute("ROLLBACK")
    said = capsys.readouterr()
    assert "could not be compacted (another program is reading the database)" in said.err
    assert _copies_left(tmp_path) == []
    assert _opens(NEW, _raw(eng)) == "svc"


def test_a_failed_copy_leaves_no_half_written_file(tmp_path, monkeypatch):
    """A copy that fails half-way must not leave <copy>.tmp behind: it would
    hold the secrets under the old key and nothing names it (review SEC-F5)."""
    import sqlite3
    broken = tmp_path / "broken.db"
    broken.write_bytes(b"this is not a database " * 400)
    with pytest.raises(sqlite3.DatabaseError):
        _script(monkeypatch, None)._copy_sqlite(broken, tmp_path / "broken.db.pre-rotation-1.bak")
    assert names(tmp_path) == ["broken.db"]


def test_a_copy_left_half_written_by_a_killed_run_is_named(tmp_path, keys, monkeypatch, capsys):
    """A run killed during its copy leaves <db>.pre-rotation-<time>.bak.tmp:
    it holds the secrets under the old key, so it is named too."""
    path, eng = _db(tmp_path)
    _store(eng, token=_under(OLD, "svc"))
    leftover = tmp_path / "rekey.db.pre-rotation-20260101T000000000000Z.bak.tmp"
    leftover.write_bytes(b"a half-written copy")
    script = _script(monkeypatch, eng)
    assert script.main(["--backup"]) == 0
    assert leftover.name in capsys.readouterr().out
