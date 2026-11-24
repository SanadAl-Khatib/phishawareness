"""
Startup schema management (Phase 4b-2): the app brings any database to the
newest migration - an empty one, one Alembic manages, and (once) one built
by the old create_all startup - so schema changes live in migrations only.
"""
import os
from pathlib import Path

os.environ["DATABASE_URL"] = "sqlite://"

from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.pool import StaticPool

import app.db.base as base
from app.db.migrate import LEGACY_TABLES, alembic_config, migrate_to_head
from app.tests.legacy import boot_like_the_old_startup
from app.tests.side_files import passing


def _engine(tmp_path, **kw):
    return create_engine(f"sqlite:///{tmp_path / 'app.db'}", **kw)


def _revision(eng):
    with eng.connect() as c:
        return c.execute(text("SELECT version_num FROM alembic_version")).scalar()


def _head():
    return ScriptDirectory.from_config(alembic_config(None)).get_current_head()


def _no_drift(eng):
    with eng.connect() as c:
        command.check(alembic_config(c))          # raises on any difference from the models


def test_an_empty_database_is_migrated_to_head(tmp_path):
    eng = _engine(tmp_path)
    assert migrate_to_head(eng) == "upgraded"
    assert _revision(eng) == _head()
    _no_drift(eng)
    assert migrate_to_head(eng) == "upgraded" and _revision(eng) == _head()


def test_a_create_all_database_is_converted_once_and_keeps_its_data(tmp_path):
    eng = _engine(tmp_path)
    boot_like_the_old_startup(eng)                 # the old startup path, frozen
    with eng.begin() as c:
        c.execute(text("INSERT INTO tenants (id, name, created_at) "
                       "VALUES ('t-legacy', 'Legacy', '2026-01-01 00:00:00.000000')"))
    assert "alembic_version" not in inspect(eng).get_table_names()
    assert migrate_to_head(eng) == "converted"
    assert _revision(eng) == _head()
    _no_drift(eng)
    with eng.connect() as c:
        assert c.execute(text("SELECT name FROM tenants WHERE id = 't-legacy'")).scalar() == "Legacy"
    assert migrate_to_head(eng) == "upgraded"      # converted only once


def test_a_managed_database_is_upgraded(tmp_path):
    eng = _engine(tmp_path)
    with eng.connect() as c:
        command.upgrade(alembic_config(c), "a3b4c5d6e7f8")
        c.commit()
    assert migrate_to_head(eng) == "upgraded"
    assert _revision(eng) == _head()
    _no_drift(eng)


def test_foreign_keys_stay_enforced_on_the_connection_it_used(tmp_path):
    """env.py turns SQLite foreign keys off for batch table rebuilds; the
    app's pooled connection must get them back."""
    eng = _engine(tmp_path, poolclass=StaticPool)  # one connection, reused
    migrate_to_head(eng)
    with eng.connect() as c:
        assert c.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1


def test_startup_migrates_the_database(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.config import settings
    from app.main import app
    eng = _engine(tmp_path)
    monkeypatch.setattr(base, "engine", eng)
    # the lifespan's later steps (the first-run setup code) use sessions: they
    # must see this database too, not whatever the shared test engine holds
    monkeypatch.setitem(base.SessionLocal.kw, "bind", eng)
    monkeypatch.setattr(settings, "USE_ALEMBIC", False)
    with TestClient(app):                           # runs the lifespan
        pass
    assert _revision(eng) == _head()


# --- Phase 4 closing review: the legacy conversion ------------------------

FIXTURES = Path(__file__).parent / "fixtures"


def _statements(dialect: str) -> list[str]:
    sql = (FIXTURES / f"legacy_main_{dialect}.sql").read_text(encoding="utf-8")
    sql = "\n".join(ln for ln in sql.splitlines() if not ln.startswith("--"))
    return [s.strip() for s in sql.split(";") if s.strip()]


def _main_shaped(eng):
    """A database exactly as main's (cb5707f) create_all startup built it -
    from a frozen DDL fixture, never from today's code - with some rows the
    conversion must keep or repair: two spellings of one address (merged
    into the older record) and an audit row naming a deleted tenant."""
    with eng.begin() as c:
        for stmt in _statements("sqlite"):
            c.exec_driver_sql(stmt)
        c.execute(text("INSERT INTO tenants (id, name, created_at) "
                       "VALUES ('t1', 'Legacy', '2026-01-01 00:00:00.000000')"))
        for eid, email, created in (("e-old", "Ann@Acme.test", "2026-01-01"),
                                    ("e-new", "ann@acme.test", "2026-02-01")):
            c.execute(text(
                "INSERT INTO employees (id, tenant_id, full_name, email, department, job_title,"
                " created_at, needs_inperson_awareness) VALUES (:id, 't1', 'Ann', :email, 'IT',"
                " 'Dev', :created, 0)"), {"id": eid, "email": email, "created": created})
        c.execute(text("INSERT INTO audit_log (id, tenant_id, action, created_at) "
                       "VALUES ('a1', 't-gone', 'x', '2026-01-01 00:00:00')"))


def _schema(eng) -> dict:
    """Everything a migration could trip over, per table (column order
    aside: migrations append columns, create_all follows the model)."""
    insp = inspect(eng)
    out = {}
    for t in sorted(set(insp.get_table_names()) - {"alembic_version"}):
        out[t] = {
            "columns": sorted((c["name"], str(c["type"]), c["nullable"], c.get("default"))
                              for c in insp.get_columns(t)),
            "pk": insp.get_pk_constraint(t)["constrained_columns"],
            "fks": sorted((tuple(f["constrained_columns"]), f["referred_table"])
                          for f in insp.get_foreign_keys(t)),
            "indexes": sorted((i["name"], tuple(i["column_names"]), bool(i["unique"]))
                              for i in insp.get_indexes(t)),
            "uniques": sorted(tuple(u["column_names"]) for u in insp.get_unique_constraints(t)),
        }
    return out


def test_the_frozen_baseline_is_exactly_what_the_migrations_build(tmp_path):
    """The conversion creates missing tables from app.db.legacy_schema: it
    must be the schema `alembic upgrade LEGACY_BASELINE` produces, so a
    converted database continues through later migrations like any other."""
    from app.db import legacy_schema
    migrated = create_engine(f"sqlite:///{tmp_path / 'migrated.db'}")
    with migrated.connect() as c:
        command.upgrade(alembic_config(c), legacy_schema.LEGACY_BASELINE)
        c.commit()
        assert legacy_schema.differences(c) == []
    frozen = create_engine(f"sqlite:///{tmp_path / 'frozen.db'}")
    legacy_schema.metadata.create_all(frozen)
    assert _schema(frozen) == _schema(migrated)
    assert set(_schema(migrated)) == set(LEGACY_TABLES)


def test_a_database_built_by_main_is_converted_with_its_data(tmp_path):
    eng = _engine(tmp_path)
    _main_shaped(eng)
    assert migrate_to_head(eng) == "converted"
    assert _revision(eng) == _head()
    _no_drift(eng)
    with eng.connect() as c:
        assert c.execute(text("SELECT name FROM tenants")).scalar() == "Legacy"
        assert c.execute(text("SELECT id, email FROM employees")).all() == [
            ("e-old", "ann@acme.test")]                      # merged into the oldest
        assert c.execute(text("SELECT tenant_id FROM audit_log WHERE id = 'a1'")).scalar() is None
        assert c.exec_driver_sql("PRAGMA foreign_key_check").all() == []
    assert migrate_to_head(eng) == "upgraded"


def test_missing_tables_come_from_the_frozen_baseline_not_todays_models(tmp_path, monkeypatch):
    """Database review: main's database has no beacon_pending. Built from
    today's models, it would get any column a LATER migration adds - and
    that migration then fails with "duplicate column" on every start."""
    import sqlalchemy as sa
    moved_on = sa.MetaData()
    for table in base.Base.metadata.sorted_tables:
        table.to_metadata(moved_on)
    moved_on.tables["beacon_pending"].append_column(sa.Column("added_later", sa.Integer()))
    monkeypatch.setattr(base.Base, "metadata", moved_on)     # a model changed after b4c5
    eng = _engine(tmp_path)
    _main_shaped(eng)
    migrate_to_head(eng)
    assert "added_later" not in {c["name"] for c in inspect(eng).get_columns("beacon_pending")}


def test_a_database_the_conversion_cannot_match_is_not_stamped(tmp_path):
    """Only a database that matches the baseline exactly is stamped;
    anything else would fail later migrations in confusing ways."""
    import pytest
    eng = _engine(tmp_path)
    _main_shaped(eng)
    with eng.begin() as c:
        c.exec_driver_sql("ALTER TABLE users DROP COLUMN department_scope")
    with pytest.raises(RuntimeError, match="department_scope"):
        migrate_to_head(eng)
    assert "alembic_version" not in inspect(eng).get_table_names()


def test_the_conversion_never_stamps_over_another_process(tmp_path, monkeypatch):
    """Database review: two processes starting on one SQLite file can both
    see "no migration history"; the one that finishes second must not
    stamp the baseline over the other's (possibly newer) revision."""
    import app.db.migrate as migrate
    eng = _engine(tmp_path)
    _main_shaped(eng)
    real_convert = migrate._convert_legacy

    def convert_while_another_process_finishes(engine):
        real_convert(engine)
        with engine.connect() as c:                     # the other process, meanwhile
            command.stamp(alembic_config(c), "head")
            c.commit()

    stamps = []
    real_stamp = command.stamp
    monkeypatch.setattr(migrate, "_convert_legacy", convert_while_another_process_finishes)
    monkeypatch.setattr(migrate.command, "stamp",
                        lambda cfg, rev, **kw: (stamps.append(rev), real_stamp(cfg, rev, **kw)))
    migrate_to_head(eng)
    assert stamps == ["head"]                           # only the other process's
    assert _revision(eng) == _head()


def test_a_percent_sign_in_the_database_url_does_not_stop_startup(tmp_path, monkeypatch):
    """Code review: env.py gave DATABASE_URL to configparser, which reads `%`
    as interpolation - an URL-encoded password (p%40ss) stopped EVERY start
    with a ValueError quoting the whole URL, password included, into the
    logs. Startup (a connection passed in) and the command line
    (USE_ALEMBIC=1, env.py's own engine) must both take such a URL."""
    import subprocess
    import sys

    from app.config import settings
    url = f"sqlite:///{(tmp_path / 'p%40ss.db').as_posix()}"
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    eng = create_engine(url)
    assert migrate_to_head(eng) == "upgraded"
    assert _revision(eng) == _head()

    cli_url = f"sqlite:///{(tmp_path / 'cli%40ss.db').as_posix()}"
    backend = Path(__file__).resolve().parents[2]
    run = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=backend,
                         env={**os.environ, "DATABASE_URL": cli_url, "USE_ALEMBIC": "1"},
                         capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, run.stderr[-2000:]
    assert _revision(create_engine(cli_url)) == _head()


def test_migrations_run_under_the_ddl_limits(tmp_path, monkeypatch):
    """Database review: every migration run gets the same limits as the
    ensure_* steps - no statement time limit, a bounded lock wait (on
    Postgres, where test_postgres.py checks them in force; a no-op here) -
    whether startup or the command line runs it."""
    from app.db import maintenance
    seen = []
    real = maintenance.ddl_limits
    monkeypatch.setattr(maintenance, "ddl_limits",
                        lambda conn: (seen.append(conn.dialect.name), real(conn)))
    migrate_to_head(_engine(tmp_path))
    assert seen == ["sqlite"]


# --- SQLite: schema changes cannot be rolled back (database review) -------

def _at_revision(tmp_path, rev):
    eng = _engine(tmp_path)
    with eng.connect() as c:
        command.upgrade(alembic_config(c), rev)
        c.commit()
    with eng.begin() as c:
        c.execute(text("INSERT INTO tenants (id, name, created_at) "
                       "VALUES ('t1', 'Kept', '2026-01-01 00:00:00.000000')"))
    return eng


def _backup_of(tmp_path):
    """The copy of an attempt that has not succeeded (yet)."""
    return tmp_path / f"app.db.pre-{_head()}.bak"


def _kept_copy(tmp_path):
    """After a successful migration the copy is kept under a timestamped
    name, so a later attempt never mistakes it for its own."""
    copies = list(tmp_path.glob(f"app.db.pre-{_head()}-*.bak"))
    assert len(copies) == 1 and not _backup_of(tmp_path).exists(), list(tmp_path.iterdir())
    return copies[0]


def _read(path, sql):
    import sqlite3
    con = sqlite3.connect(path)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_a_sqlite_file_is_copied_before_migrations_change_it(tmp_path):
    """pysqlite DDL is not transactional: a migration failing halfway leaves
    half its changes, and every later start fails. A copy taken before any
    change lets the operator put the database back."""
    eng = _at_revision(tmp_path, "a3b4c5d6e7f8")
    assert migrate_to_head(eng) == "upgraded"
    bak = _kept_copy(tmp_path)
    assert _read(bak, "SELECT version_num FROM alembic_version") == [("a3b4c5d6e7f8",)]
    assert _read(bak, "SELECT name FROM tenants") == [("Kept",)]


def test_no_copy_when_nothing_changes(tmp_path):
    eng = _engine(tmp_path)
    migrate_to_head(eng)                          # empty: nothing to lose
    migrate_to_head(eng)                          # at head: nothing to apply
    assert not list(tmp_path.glob("*.bak"))


def test_the_legacy_conversion_is_copied_first(tmp_path):
    eng = _engine(tmp_path)
    _main_shaped(eng)
    migrate_to_head(eng)
    assert _read(_kept_copy(tmp_path), "SELECT count(*) FROM employees") == [(2,)]


def test_a_failed_migration_names_the_copy_and_an_earlier_copy_is_kept(tmp_path, monkeypatch,
                                                                      caplog):
    """After a failed start the file may be half-migrated: the copy made
    before the FIRST attempt is the good one, so a retry never replaces it."""
    import pytest

    import app.db.migrate as migrate
    eng = _at_revision(tmp_path, "a3b4c5d6e7f8")

    def fails_halfway(cfg, rev):
        cfg.attributes["connection"].exec_driver_sql("DROP INDEX ix_employees_tenant_id")
        raise RuntimeError("a migration failed")

    monkeypatch.setattr(migrate.command, "upgrade", fails_halfway)
    with pytest.raises(RuntimeError, match="a migration failed"):
        migrate_to_head(eng)
    bak = _backup_of(tmp_path)
    assert str(bak) in caplog.text
    # a WAL left behind would be replayed onto the copy once put back
    wal = tmp_path / "app.db-wal"
    assert not wal.exists() or wal.stat().st_size == 0
    first = bak.read_bytes()
    with pytest.raises(Exception, match="no such index"):
        migrate_to_head(eng)                      # half applied: every retry fails
    assert bak.read_bytes() == first
    assert ("ix_employees_tenant_id",) in _read(
        bak, "SELECT name FROM sqlite_master WHERE type = 'index'")


def test_rows_left_without_their_parent_are_reported_after_migrating(tmp_path, caplog):
    """Migrations run with SQLite foreign keys off (batch table rebuilds):
    afterwards any row pointing at a missing parent is reported."""
    eng = _at_revision(tmp_path, "a3b4c5d6e7f8")
    with eng.connect() as c:
        c.exec_driver_sql("PRAGMA foreign_keys=OFF")
        c.execute(text("INSERT INTO campaigns (id, tenant_id, name, tier, attack_vector, status,"
                       " created_at) VALUES ('c1', 't-gone', 'x', 1, 'link_only', 'draft',"
                       " '2026-01-01 00:00:00')"))
        c.commit()
        c.exec_driver_sql("PRAGMA foreign_keys=ON")
    migrate_to_head(eng)
    assert "campaigns" in caplog.text and "missing" in caplog.text


def test_alembic_in_process_does_not_silence_the_apps_loggers(tmp_path, monkeypatch):
    """env.py's logging setup (for the command line) used fileConfig's
    default, which disables every logger that already exists: Alembic run
    in-process - a script, a test - silenced the app's own logs, e.g. the
    startup migration's warnings."""
    import logging

    from alembic.config import Config

    from app.config import settings
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite:///{(tmp_path / 'x.db').as_posix()}")
    ours = logging.getLogger("app.db.migrate")
    command.upgrade(Config(str(Path(__file__).resolve().parents[2] / "alembic.ini")), "head")
    assert not ours.disabled


def test_an_interrupted_copy_is_never_taken_for_a_good_one(tmp_path, monkeypatch):
    """Both re-reviews: the copy was written straight to its final name, so
    a start killed mid-copy left an empty or partial .bak that every later
    start kept as "the copy from an earlier attempt" - and the log would
    have the operator put back an empty database."""
    import os

    import pytest

    from app.db.migrate import _backup_sqlite
    eng = _at_revision(tmp_path, "a3b4c5d6e7f8")
    eng.dispose()
    db = tmp_path / "app.db"

    def killed(*_a, **_k):
        raise KeyboardInterrupt("stopped mid-copy")

    real_replace = os.replace
    monkeypatch.setattr(os, "replace", killed)
    with pytest.raises(KeyboardInterrupt):
        _backup_sqlite(db, _head())
    assert not _backup_of(tmp_path).exists()
    monkeypatch.setattr(os, "replace", real_replace)
    bak = _backup_sqlite(db, _head())                   # the next start
    assert _read(bak, "SELECT name FROM tenants") == [("Kept",)]
    # the copy's own temporary file and its journal (copy_sqlite: <copy>.tmp, <copy>.tmp-journal) - not
    # the empty file a busy machine's scanner shows for a moment after a deletion: "APP.DB-SHM.tmp"
    # (FX54), or "<COPY>.TMP.tmp" after copy_sqlite deletes a half-made copy - which this glob,
    # blind to case on Windows, would take for the copy's own (side_files, FX118)
    assert [p.name for p in tmp_path.glob(bak.name + ".tmp*") if not passing(p.name)] == []


def test_an_empty_migration_history_counts_as_none(tmp_path):
    """DB re-review: `alembic upgrade head` run once by hand on a create_all
    database fails, but SQLite has already kept the new, empty
    alembic_version table - after which every start tried to create the
    tables again ("table audit_log already exists")."""
    eng = _engine(tmp_path)
    _main_shaped(eng)
    with eng.begin() as c:
        c.exec_driver_sql("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL, "
                          "CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num))")
    assert migrate_to_head(eng) == "converted"
    assert _revision(eng) == _head()


def test_a_database_that_is_not_ours_is_refused(tmp_path):
    """DB re-review: any non-empty database without migration history was
    "converted" - DATABASE_URL pointed at another application's file (say
    GoPhish's gophish.db) got all our tables added and a stamp."""
    import pytest
    eng = _engine(tmp_path)
    with eng.begin() as c:
        c.exec_driver_sql("CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT)")
    with pytest.raises(RuntimeError, match="PhishAwareness"):
        migrate_to_head(eng)
    assert set(inspect(eng).get_table_names()) == {"notes"}


def test_an_extra_object_of_the_operators_does_not_stop_the_conversion(tmp_path, caplog):
    """DB re-review: an index a DBA added (nothing a later migration needs
    or removes) made every start refuse - and restart forever under
    compose. Extras are kept and logged; only missing or changed objects
    refuse the stamp."""
    eng = _engine(tmp_path)
    _main_shaped(eng)
    with eng.begin() as c:
        c.exec_driver_sql("CREATE INDEX dba_events_occurred ON interaction_events (occurred_at)")
    assert migrate_to_head(eng) == "converted"
    assert _revision(eng) == _head()
    assert "dba_events_occurred" in {i["name"] for i in inspect(eng).get_indexes(
        "interaction_events")}
    assert "dba_events_occurred" in caplog.text


def test_a_successful_start_is_not_failed_by_the_copy_rename(tmp_path, monkeypatch, caplog):
    """Focused re-review: renaming the copy after a successful migration was
    unguarded - a file briefly held open (Windows antivirus) failed a start
    whose migration had succeeded."""
    import os
    eng = _at_revision(tmp_path, "a3b4c5d6e7f8")
    real = os.replace

    def held_open(src, dst):
        if str(src).endswith(".bak"):
            raise PermissionError("in use by another process")
        return real(src, dst)

    monkeypatch.setattr(os, "replace", held_open)
    assert migrate_to_head(eng) == "upgraded"
    assert "in use by another process" in caplog.text


def test_no_migration_needs_to_run_outside_a_transaction():
    """On Postgres the legacy conversion runs every migration inside its one
    transaction, where Alembic's autocommit_block() (CREATE INDEX
    CONCURRENTLY, ALTER TYPE ... ADD VALUE) cannot work. A migration that
    needs it must first change app.db.migrate's conversion."""
    versions = Path(__file__).resolve().parents[2] / "migrations" / "versions"
    assert [p.name for p in versions.glob("*.py")
            if "autocommit_block" in p.read_text(encoding="utf-8")] == []
