"""Bring the database schema to the newest Alembic revision at startup
(Phase 4b-2): schema changes live in one place - the migrations.

* An empty database, or one Alembic already manages: `upgrade head`.
* A database built by the old create_all startup (tables, no
  alembic_version): converted once - the tables it lacks are created as
  they were at LEGACY_BASELINE (app.db.legacy_schema, frozen), the frozen
  ensure_* helpers bring the rest to that schema, and only a database that
  then matches it exactly is stamped; `upgrade head` applies anything newer.

On Postgres a session advisory lock (migration_lock, also taken by the
`alembic` command line) keeps two instances that start at the
same time from migrating together; the second waits, then finds nothing
to do. USE_ALEMBIC=1 skips all of this (an operator runs Alembic).
"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config

# The head when the create_all startup path was retired, and its tables.
from app.db.legacy_schema import LEGACY_BASELINE, LEGACY_TABLES  # noqa: F401

log = logging.getLogger(__name__)

BACKEND = Path(__file__).resolve().parents[2]
MIGRATION_LOCK_KEY = 7_154_302_981          # arbitrary, fixed: "phishawareness schema"


def alembic_config(connection) -> Config:
    """An Alembic config that runs on `connection` (migrations/env.py)."""
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    cfg.attributes["connection"] = connection
    return cfg


def _convert_legacy(engine) -> None:
    """Bring a create_all database to LEGACY_BASELINE, or refuse. Missing
    tables come from the frozen baseline, never from today's models: a
    later migration that alters such a table would otherwise find its
    change already made and fail on every start (database review)."""
    from app.db import legacy_schema
    from app.db import maintenance as mt
    legacy_schema.metadata.create_all(bind=engine)          # only the missing tables
    for step in (mt.ensure_roster_integrity, mt.ensure_recipient_binding,
                 mt.ensure_score_cache_unique, mt.ensure_audit_tenant_fk,
                 mt.ensure_employee_lifecycle, mt.ensure_no_redundant_indexes):
        step(engine)
    with engine.connect() as conn:
        left = legacy_schema.differences(conn)
    if left:
        raise RuntimeError(
            f"this database has no migration history and could not be brought to revision "
            f"{LEGACY_BASELINE}, so it was not stamped. Still different: {left}")


def _has_history(conn) -> bool:
    if "alembic_version" not in sa.inspect(conn).get_table_names():
        return False
    return conn.execute(sa.text("SELECT count(*) FROM alembic_version")).scalar() > 0


@contextmanager
def migration_lock(conn):
    """Postgres: one process migrates at a time - a session advisory lock on
    `conn`, taken by startup and by the `alembic` command line (env.py)
    alike; the others wait, then find nothing to do. A no-op elsewhere."""
    if conn.dialect.name != "postgresql":
        yield
        return
    # a pool connection carries the app's per-statement limit (audit L6):
    # waiting for another instance's migration, or one long migration
    # step, must not be cancelled by it
    conn.execute(sa.text("SET statement_timeout = 0"))
    conn.execute(sa.text("SELECT pg_advisory_lock(:k)"), {"k": MIGRATION_LOCK_KEY})
    conn.commit()
    try:
        yield
    finally:
        # after a failure the transaction is aborted: unlocking in it would
        # fail too and hide the real error
        conn.rollback()
        conn.execute(sa.text("SELECT pg_advisory_unlock(:k)"), {"k": MIGRATION_LOCK_KEY})
        conn.execute(sa.text("RESET statement_timeout"))        # back to the app's limit
        conn.commit()


def _sqlite_file(engine) -> Path | None:
    if engine.dialect.name != "sqlite":
        return None
    name = engine.url.database
    if not name or name == ":memory:" or name.startswith("file:"):
        return None
    return Path(name)


def _backup_sqlite(path: Path, head: str) -> Path:
    """A consistent copy of the file (SQLite's online backup API) before
    anything changes it. An existing copy is kept: after a failed start the
    file may be half-migrated, and the copy made before the first attempt
    is the good one."""
    import sqlite3
    bak = path.with_name(f"{path.name}.pre-{head}.bak")
    if bak.exists():
        log.warning("keeping the existing copy %s from an earlier attempt", bak)
        return bak
    src, dst = sqlite3.connect(path), sqlite3.connect(bak)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    log.warning("copied the database to %s before migrating it", bak)
    return bak


def _report_orphans(conn) -> None:
    """Migrations run with SQLite foreign keys off (batch table rebuilds):
    report rows left pointing at a missing parent. Reported, not fixed -
    databases from before foreign keys were enforced (audit H15) may have
    some already."""
    rows = conn.exec_driver_sql("PRAGMA foreign_key_check").all()
    if rows:
        tables = sorted({r[0] for r in rows})
        log.warning("%d rows in %s point at a missing parent row (PRAGMA foreign_key_check)",
                    len(rows), ", ".join(tables))


def migrate_to_head(engine=None) -> str:
    """Run at startup. Returns what it did: "upgraded" or "converted"."""
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory
    if engine is None:
        from app.db import base
        engine = base.engine
    with engine.connect() as conn, migration_lock(conn):
        tables = set(sa.inspect(conn).get_table_names())
        legacy = bool(tables) and "alembic_version" not in tables
        cfg = alembic_config(conn)
        head = ScriptDirectory.from_config(cfg).get_current_head()
        changes = legacy or (bool(tables)
                             and MigrationContext.configure(conn).get_current_revision() != head)
        conn.commit()                  # end the read: the conversion writes elsewhere
        # SQLite cannot roll back schema changes: copy the file first
        path = _sqlite_file(engine)
        backup = _backup_sqlite(path, head) if path and changes else None
        try:
            if legacy:
                log.warning("database has no migration history: bringing it to revision %s "
                            "and stamping it (once)", LEGACY_BASELINE)
                _convert_legacy(engine)
                # two processes on one SQLite file (no advisory lock) can both
                # get here: the second must not stamp over the first's revision
                stamped = _has_history(conn)
                conn.commit()
                if stamped:
                    log.warning("another process converted the database meanwhile")
                else:
                    command.stamp(cfg, LEGACY_BASELINE)
            command.upgrade(cfg, "head")
            conn.commit()
        except Exception:
            if backup:
                log.error("migrating the database failed and SQLite may have kept part of "
                          "it; the copy taken before is %s - put it back before retrying",
                          backup)
            raise
        if path and changes:
            _report_orphans(conn)
            conn.commit()
    return "converted" if legacy else "upgraded"
