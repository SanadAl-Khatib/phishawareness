"""Re-encrypting the stored secrets under a new ENCRYPTION_KEY (audit H16),
the way scripts/make_local_secrets.py does it for a database made under the
published development key (Phase 5d, N8): only the tables and columns the
database really has (the real one may be older than today's models); every
secret checked with the new key ALONE in the same transaction (otherwise
nothing changes); with --backup a copy of a SQLite file first - removed
after a checked success, kept and named after any failure."""
import os

os.environ["DATABASE_URL"] = "sqlite://"

import contextlib  # noqa: E402
import importlib.util  # noqa: E402
import sqlite3  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
import sqlalchemy as sa  # noqa: E402
from cryptography.fernet import Fernet  # noqa: E402

from app import crypto  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import models  # noqa: E402,F401  (registers every table)
from app.db.base import Base, engine_options  # noqa: E402
from app.tests.side_files import names, passing  # noqa: E402

BACKEND = Path(__file__).resolve().parents[2]
SCRIPT = BACKEND / "scripts" / "rotate_encryption_key.py"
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


def _tenant(eng, tid="t1", **secrets):
    cols = ", ".join(["id", "name", "created_at", *secrets])
    marks = ", ".join([":id", ":name", ":created_at", *(f":{k}" for k in secrets)])
    with eng.begin() as c:
        c.execute(sa.text(f"INSERT INTO tenants ({cols}) VALUES ({marks})"),
                  {"id": tid, "name": tid, "created_at": "2026-01-01 00:00:00", **secrets})


def _raw(eng, col, tid="t1"):
    with eng.connect() as c:
        return c.execute(sa.text(f"SELECT {col} FROM tenants WHERE id = :id"), {"id": tid}).scalar()


def _copies_left(folder):
    """Copies or half-written copies (the live database keeps its own -wal and
    -shm files while it is open) - not the empty file a busy machine's scanner
    shows for a moment after a deletion (side_files, FX118)."""
    return sorted(p.name for p in folder.iterdir()
                  if (".bak" in p.name or ".tmp" in p.name) and not passing(p.name))


def _script(monkeypatch, eng):
    spec = importlib.util.spec_from_file_location("rotate_encryption_key_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "engine", eng)
    return mod


# --- the database as it is ---------------------------------------------------
def test_a_database_older_than_todays_secret_columns_is_reencrypted(tmp_path, keys):
    """The real install's database still has the schema it was made with
    (it is migrated at the next start, after the keys are made)."""
    eng = sa.create_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}", future=True)
    with eng.begin() as c:
        c.execute(sa.text("CREATE TABLE tenants (id VARCHAR(36) PRIMARY KEY, name VARCHAR(200), "
                          "gophish_api_key TEXT)"))
        c.execute(sa.text("INSERT INTO tenants VALUES ('t1', 'T', :k)"), {"k": _under(OLD, "gp")})
    with eng.begin() as c:
        assert crypto.reencrypt_all(c) == 1
        assert crypto.unreadable(c) == []
    assert _opens(NEW, _raw(eng, "gophish_api_key")) == "gp"


def test_a_database_without_any_secret_table_has_nothing_to_reencrypt(tmp_path, keys):
    eng = sa.create_engine(f"sqlite:///{(tmp_path / 'other.db').as_posix()}", future=True)
    with eng.begin() as c:
        c.execute(sa.text("CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT)"))
    with eng.begin() as c:
        assert crypto.reencrypt_all(c) == 0
        assert crypto.unreadable(c) == []


def test_unreadable_names_every_secret_the_new_key_alone_does_not_open(tmp_path, keys):
    """The old key is still configured - a secret under it opens through the
    app but not with the new key alone, so it is named; so is plaintext."""
    _, eng = _db(tmp_path)
    _tenant(eng, "t1", gophish_api_key=_under(OLD, "a"), webhook_secret=_under(NEW, "b"),
            ingest_token="plain", ldap_bind_password="")
    _tenant(eng, "t2", entra_client_secret=_under(OLD, "c"), portal_service_token=_under(NEW, "d"))
    with eng.connect() as c:
        assert sorted(crypto.unreadable(c)) == sorted([
            "tenants.gophish_api_key (id t1)", "tenants.ingest_token (id t1)",
            "tenants.entra_client_secret (id t2)"])


def test_an_authenticators_secrets_are_rekeyed_with_the_rest(tmp_path, keys):
    """Phase 6b: a person's authenticator secret - and one still waiting to
    be confirmed - are stored secrets like the integrations': named while
    only the old key opens them, re-encrypted, and then open with the new key
    alone. A key rotation must never lock anyone out of two-step sign-in."""
    _, eng = _db(tmp_path)
    with eng.begin() as c:
        c.execute(sa.text("INSERT INTO users (id, email, role, status, created_at) VALUES "
                          "('u1', 'a@acme.test', 'operator', 'active', '2026-01-01 00:00:00')"))
        c.execute(sa.text(
            "INSERT INTO user_totp (id, user_id, secret, pending_secret, failed_count, "
            "created_at) VALUES ('k1', 'u1', :s, :p, 0, '2026-01-01 00:00:00')"),
            {"s": _under(OLD, "CONFIRMED"), "p": _under(OLD, "WAITING")})
    with eng.connect() as c:
        assert sorted(crypto.unreadable(c)) == ["user_totp.pending_secret (id k1)",
                                                "user_totp.secret (id k1)"]
    with eng.begin() as c:
        assert crypto.reencrypt_all(c) == 2
        assert crypto.unreadable(c) == []
    with eng.connect() as c:
        row = c.execute(sa.text("SELECT secret, pending_secret FROM user_totp")).one()
    assert (_opens(NEW, row.secret), _opens(NEW, row.pending_secret)) == ("CONFIRMED", "WAITING")


def test_the_ai_providers_key_is_rekeyed_with_the_rest(tmp_path, keys):
    """Phase 9c, S1 (section 3): the install's Claude key is a stored secret like the others - named while
    only the old key opens it, re-encrypted, then opened with the new key alone; read by its row's id, the
    fixed "install" (crypto.py reads every secret table by its id)."""
    _, eng = _db(tmp_path)
    with eng.begin() as c:
        c.execute(sa.text("INSERT INTO ai_provider (id, api_key, updated_at) "
                          "VALUES ('install', :k, '2026-01-01 00:00:00')"),
                  {"k": _under(OLD, "sk-ant-api03-x")})
    with eng.connect() as c:
        assert crypto.unreadable(c) == ["ai_provider.api_key (id install)"]
    with eng.begin() as c:
        assert crypto.reencrypt_all(c) == 1
        assert crypto.unreadable(c) == []
    with eng.connect() as c:
        assert _opens(NEW, c.execute(sa.text("SELECT api_key FROM ai_provider")).scalar()) == "sk-ant-api03-x"


# --- the script --------------------------------------------------------------
def test_nothing_is_committed_when_a_secret_would_stay_under_an_old_key(
        tmp_path, keys, monkeypatch, capsys):
    """A re-encryption that misses a secret (here: one put back under the old
    key) is caught by the check, and the whole transaction is undone."""
    _, eng = _db(tmp_path)
    _tenant(eng, gophish_api_key=_under(OLD, "gp"), webhook_secret=_under(OLD, "wh"))
    before = (_raw(eng, "gophish_api_key"), _raw(eng, "webhook_secret"))
    script = _script(monkeypatch, eng)
    real = script.reencrypt_all

    def misses_one(conn):
        n = real(conn)
        conn.execute(sa.text("UPDATE tenants SET webhook_secret = :v"), {"v": _under(OLD, "wh")})
        return n
    monkeypatch.setattr(script, "reencrypt_all", misses_one)
    assert script.main([]) == 1
    err = capsys.readouterr().err
    assert "tenants.webhook_secret (id t1)" in err and "nothing was changed" in err
    assert (_raw(eng, "gophish_api_key"), _raw(eng, "webhook_secret")) == before


def test_backup_is_taken_before_any_change_and_removed_after_a_checked_success(
        tmp_path, keys, monkeypatch, capsys):
    path, eng = _db(tmp_path)
    _tenant(eng, gophish_api_key=_under(OLD, "gp"))
    script = _script(monkeypatch, eng)
    real, seen = script.reencrypt_all, []

    def watching(conn):
        copies = list(tmp_path.glob("rekey.db.pre-rotation-*.bak"))
        assert len(copies) == 1
        with contextlib.closing(sqlite3.connect(copies[0])) as c:
            seen.append(c.execute("SELECT gophish_api_key FROM tenants").fetchone()[0])
        return real(conn)
    monkeypatch.setattr(script, "reencrypt_all", watching)
    assert script.main(["--backup"]) == 0
    assert _opens(OLD, seen[0]) == "gp"                      # the copy: as it was before
    assert _opens(NEW, _raw(eng, "gophish_api_key")) == "gp"
    assert _copies_left(tmp_path) == []
    out = capsys.readouterr().out
    assert "re-encrypted 1 stored secret" in out and "removed the copy" in out


def test_a_failed_rotation_keeps_the_copy_and_names_it(tmp_path, keys, monkeypatch, capsys):
    path, eng = _db(tmp_path)
    stranger = Fernet.generate_key().decode()                # neither the new nor the old key
    _tenant(eng, gophish_api_key=_under(OLD, "gp"), webhook_secret=_under(stranger, "wh"))
    before = _raw(eng, "gophish_api_key")
    script = _script(monkeypatch, eng)
    assert script.main(["--backup"]) == 1
    copies = list(tmp_path.glob("rekey.db.pre-rotation-*.bak"))
    assert len(copies) == 1 and str(copies[0]) in capsys.readouterr().err
    assert _raw(eng, "gophish_api_key") == before


def test_an_unexpected_failure_keeps_the_copy_too(tmp_path, keys, monkeypatch, capsys):
    path, eng = _db(tmp_path)
    _tenant(eng, gophish_api_key=_under(OLD, "gp"))
    script = _script(monkeypatch, eng)

    def breaks(conn):
        raise RuntimeError("disk full")
    monkeypatch.setattr(script, "reencrypt_all", breaks)
    with pytest.raises(RuntimeError):
        script.main(["--backup"])
    copies = list(tmp_path.glob("rekey.db.pre-rotation-*.bak"))
    assert len(copies) == 1 and str(copies[0]) in capsys.readouterr().err


def test_a_copy_that_cannot_be_removed_is_named_and_the_run_still_succeeds(
        tmp_path, keys, monkeypatch, capsys):
    """Held open by an antivirus scan, say: the secrets are already moved."""
    path, eng = _db(tmp_path)
    _tenant(eng, gophish_api_key=_under(OLD, "gp"))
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
    assert _opens(NEW, _raw(eng, "gophish_api_key")) == "gp"


@pytest.mark.parametrize("argv", [[], ["--backup"]])
def test_no_database_yet_is_nothing_to_do_and_makes_no_file(tmp_path, keys, monkeypatch, capsys, argv):
    """A fresh install: the keys are made before the first start."""
    eng = sa.create_engine(f"sqlite:///{(tmp_path / 'none.db').as_posix()}", future=True)
    script = _script(monkeypatch, eng)
    assert script.main(argv) == 0
    assert list(tmp_path.iterdir()) == []
    assert "no database yet" in capsys.readouterr().out


def test_older_copies_beside_the_database_are_named(tmp_path, keys, monkeypatch, capsys):
    """Copies taken before (by a migration) still hold the secrets under the
    published key - the script cannot re-encrypt them, so it names them."""
    path, eng = _db(tmp_path)
    _tenant(eng, gophish_api_key=_under(OLD, "gp"))
    older = tmp_path / "rekey.db.pre-d6e7f8a9b0c1-20260101T000000Z.bak"
    older.write_bytes(b"an older copy")
    (tmp_path / "unrelated.db.bak").write_bytes(b"another database")
    script = _script(monkeypatch, eng)
    assert script.main(["--backup"]) == 0
    out = capsys.readouterr().out
    assert older.name in out and "unrelated" not in out and older.exists()


def test_the_script_as_the_installer_runs_it(tmp_path):
    """The real script in its own process, keys from the environment."""
    path, eng = _db(tmp_path)
    _tenant(eng, gophish_api_key=_under(OLD, "gp"))
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{path.as_posix()}",
           "ENCRYPTION_KEY": NEW, "ENCRYPTION_OLD_KEYS": OLD}
    run = subprocess.run([sys.executable, str(SCRIPT), "--backup"], cwd=BACKEND, env=env,
                         capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    assert _opens(NEW, _raw(eng, "gophish_api_key")) == "gp"
    assert _copies_left(tmp_path) == []


@pytest.mark.parametrize("built_with", ["ON", "OFF"])
def test_no_old_ciphertext_is_left_in_the_database_file(tmp_path, keys, monkeypatch, built_with):
    """Review SEC-F1: SQLite keeps replaced and deleted values in free pages
    and in the -wal until it rewrites the file - a copy of the .db would still
    give them up to the published key. A checked rotation compacts the file.
    Whether a deleted value keeps its bytes is SQLite's secure_delete: every
    connection of the app sets it ON since B1 (N650), but what was deleted
    before (a database from an older version) or by another program keeps
    them - SQLite's own default comes with the build (Ubuntu's zero-fills, the
    one Python bundles on Windows keeps them). `built_with` plays both on the
    script's connections (its listener runs after the app's); the connection
    that deletes keeps the bytes on both, and a checkpoint puts
    them in the file itself, so the deleted tenant's secrets are there for the
    VACUUM to remove wherever the test runs - not only in the -wal's older
    frames, which the TRUNCATE checkpoint alone empties (FX56)."""
    path, eng = _db(tmp_path)
    eng.dispose()                                    # every connection from here on is a new one

    @sa.event.listens_for(eng, "connect")
    def _as_built(dbapi_conn, _record):
        dbapi_conn.execute(f"PRAGMA secure_delete = {built_with}")
    old_tokens, deleted = [], []
    for i in range(20):
        secrets = {c: _under(OLD, f"{c}-{i}") for c in ("gophish_api_key", "webhook_secret", "ingest_token")}
        old_tokens += secrets.values()
        deleted += secrets.values() if i == 3 else []
        _tenant(eng, f"t{i}", **secrets)
    with eng.begin() as c:
        c.exec_driver_sql("PRAGMA secure_delete = OFF")             # the deleted values keep their bytes
        c.execute(sa.text("DELETE FROM tenants WHERE id = 't3'"))   # a deleted tenant's too
    with eng.connect() as c:
        assert c.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)").one()[0] == 0
    assert [t for t in deleted if t.encode() not in path.read_bytes()] == []   # they are really there
    script = _script(monkeypatch, eng)
    assert script.main(["--backup"]) == 0
    eng.dispose()
    blob = b"".join(p.read_bytes() for p in tmp_path.iterdir() if p.name.startswith("rekey.db"))
    assert [t for t in old_tokens if t.encode() in blob] == []


def test_a_database_that_cannot_be_compacted_is_reported_and_the_copy_removed(
        tmp_path, keys, monkeypatch, capsys):
    """The secrets ARE moved and checked: a distinct exit status (the generator
    then keeps the old key listed and the next run compacts again - review
    SEC-F1), and the copy goes - it holds every secret under the old,
    published key, worse than the free pages (re-review RR2)."""
    import sqlite3 as driver
    path, eng = _db(tmp_path)
    _tenant(eng, gophish_api_key=_under(OLD, "gp"))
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
    assert _opens(NEW, _raw(eng, "gophish_api_key")) == "gp"


def test_a_reader_that_keeps_the_wal_from_being_emptied_is_reported(tmp_path, keys, monkeypatch, capsys):
    """A database viewer with a query open: in WAL mode VACUUM still runs, but
    the TRUNCATE checkpoint cannot empty the -wal - and SQLite says so in the
    pragma's result row instead of raising. The old pages stay in the file, so
    this is no success (re-review RR3). A real held read transaction, no fake."""
    path, eng = _db(tmp_path)
    old = _under(OLD, "gp")
    _tenant(eng, gophish_api_key=old)
    url = f"sqlite:///{path.as_posix()}"
    script = _script(monkeypatch, sa.create_engine(url, **engine_options(url)))   # its 30 s busy wait
    with contextlib.closing(sqlite3.connect(path, isolation_level=None)) as viewer:
        viewer.execute("BEGIN")
        viewer.execute("SELECT count(*) FROM tenants").fetchone()
        started = time.monotonic()
        assert script.main(["--backup"]) == script.NOT_COMPACTED
        assert time.monotonic() - started < 20          # not the 30 s at every launch (final review)
        wal = path.with_name(path.name + "-wal")
        assert old.encode() in path.read_bytes() + wal.read_bytes()   # the old pages are still there
        viewer.execute("ROLLBACK")
    said = capsys.readouterr()
    assert "could not be compacted (another program is reading the database)" in said.err
    assert _copies_left(tmp_path) == []
    assert _opens(NEW, _raw(eng, "gophish_api_key")) == "gp"


def test_the_old_ciphertext_is_gone_even_with_another_connection_open(tmp_path, keys, monkeypatch):
    """With a second connection open (a database viewer, say) closing the
    script's own does not checkpoint the -wal: the rewritten pages would stay
    there and the file keep the old ones - unless the script checkpoints."""
    import contextlib
    import sqlite3 as driver
    path, eng = _db(tmp_path)
    with contextlib.closing(driver.connect(path)) as c:
        assert c.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"   # as the app's engine sets it
    old_tokens = []
    for i in range(10):
        token = _under(OLD, f"gp-{i}")
        old_tokens.append(token)
        _tenant(eng, f"t{i}", gophish_api_key=token)
    with contextlib.closing(driver.connect(path)) as viewer:
        viewer.execute("SELECT count(*) FROM tenants").fetchone()     # open, idle
        script = _script(monkeypatch, eng)
        assert script.main([]) == 0
        eng.dispose()
        wal = path.with_name(path.name + "-wal")
        blob = path.read_bytes() + (wal.read_bytes() if wal.exists() else b"")
        assert [t for t in old_tokens if t.encode() in blob] == []


def test_a_failing_update_never_prints_the_stored_secrets(tmp_path):
    """Development shows SQL parameters in errors (the app's engine): the
    script's own engine never does - a failed UPDATE would print the stored
    value, readable with the published key (review CR-M1 / PY-L4 / SEC-F4)."""
    path, eng = _db(tmp_path)
    token = _under(OLD, "the-gophish-api-key")
    _tenant(eng, gophish_api_key=token)
    with eng.begin() as c:
        c.execute(sa.text("CREATE TRIGGER refuse BEFORE UPDATE ON tenants "
                          "BEGIN SELECT RAISE(ABORT, 'disk I/O error'); END"))
    env = {**os.environ, "ENV": "development", "DATABASE_URL": f"sqlite:///{path.as_posix()}",
           "ENCRYPTION_KEY": NEW, "ENCRYPTION_OLD_KEYS": OLD}
    run = subprocess.run([sys.executable, str(SCRIPT)], cwd=BACKEND, env=env,
                         capture_output=True, text=True, timeout=60)
    said = run.stdout + run.stderr
    assert run.returncode != 0 and "disk I/O error" in said
    assert token not in said and "the-gophish-api-key" not in said


def test_a_failed_copy_leaves_no_half_written_file(tmp_path, monkeypatch):
    """A copy that fails half-way must not leave <copy>.tmp behind: it would
    hold the secrets under the old key and nothing names it (review SEC-F5)."""
    import sqlite3

    from app.db.migrate import copy_sqlite
    broken = tmp_path / "broken.db"
    broken.write_bytes(b"this is not a database " * 400)
    with pytest.raises(sqlite3.DatabaseError):
        copy_sqlite(broken, tmp_path / "broken.db.pre-rotation-1.bak")
    assert names(tmp_path) == ["broken.db"]


def test_a_copy_left_half_written_by_a_killed_run_is_named(tmp_path, keys, monkeypatch, capsys):
    """A run killed during its copy leaves <db>.pre-rotation-<time>.bak.tmp:
    it holds the secrets under the old key, so it is named too."""
    path, eng = _db(tmp_path)
    _tenant(eng, gophish_api_key=_under(OLD, "gp"))
    leftover = tmp_path / "rekey.db.pre-rotation-20260101T000000000000Z.bak.tmp"
    leftover.write_bytes(b"a half-written copy")
    script = _script(monkeypatch, eng)
    assert script.main(["--backup"]) == 0
    assert leftover.name in capsys.readouterr().out
