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
to do. SQLite has no such lock: run ONE backend process per SQLite file (a
second one starting at the same moment may fail its start). USE_ALEMBIC=1
skips all of this (an operator runs Alembic).
"""
from __future__ import annotations

import logging
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config

# The head when the create_all startup path was retired, and its tables.
from app.db.legacy_schema import LEGACY_BASELINE, LEGACY_TABLES  # noqa: F401

log = logging.getLogger(__name__)

BACKEND = Path(__file__).resolve().parents[2]
# a database without these (and without migration history) is not ours
_CORE_TABLES = frozenset({"tenants", "employees", "campaigns"})
MIGRATION_LOCK_KEY = 7_154_302_981          # arbitrary, fixed: "phishawareness schema"


def alembic_config(connection) -> Config:
    """An Alembic config that runs on `connection` (migrations/env.py)."""
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    cfg.attributes["connection"] = connection
    return cfg


def _convert_legacy(bind) -> None:
    """Bring a create_all database to LEGACY_BASELINE, or refuse. Missing
    tables come from the frozen baseline, never from today's models: a
    later migration that alters such a table would otherwise find its
    change already made and fail on every start (database review).

    `bind` is the Engine on SQLite (each step commits; the pre-migration
    copy is the way back) or, on Postgres, the locked Connection - every
    step then runs in its one transaction, so a refusal changes nothing.
    The stamp and every later migration join that transaction too, so no
    migration may need Alembic's autocommit_block() (a test guards this)."""
    from app.db import legacy_schema
    from app.db import maintenance as mt
    if isinstance(bind, sa.engine.Connection):
        # bounded lock waits from the first statement on (SET LOCAL: until the
        # one commit) - CREATE TABLE ... REFERENCES tenants queues behind a
        # long transaction on tenants and holds up every write to it meanwhile
        mt.ddl_limits(bind)
    legacy_schema.metadata.create_all(bind=bind)            # only the missing tables
    for step in (mt.ensure_roster_integrity, mt.ensure_recipient_binding,
                 mt.ensure_score_cache_unique, mt.ensure_audit_tenant_fk,
                 mt.ensure_employee_lifecycle, mt.ensure_no_redundant_indexes):
        step(bind)
    if isinstance(bind, sa.engine.Connection):
        diffs = legacy_schema.differences(bind)
    else:
        with bind.connect() as conn:
            diffs = legacy_schema.differences(conn)
    stop, extra = legacy_schema.blocking(diffs)
    for d in extra:
        log.warning("keeping an object the baseline schema does not have: %s", d)
    if stop:
        way_back = ("Nothing was changed (the conversion was rolled back)"
                    if isinstance(bind, sa.engine.Connection)
                    else "The pre-migration copy beside the file holds the database as it was")
        raise RuntimeError(
            f"this database has no migration history and could not be brought to revision "
            f"{LEGACY_BASELINE}, so it was not stamped. Missing or different: {stop}. "
            f"{way_back}; correct these by hand, then start again.")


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


def sqlite_file(engine) -> Path | None:
    """The database file of a SQLite engine (None for anything else)."""
    if engine.dialect.name != "sqlite":
        return None
    name = engine.url.database
    if not name or name == ":memory:" or name.startswith("file:"):
        return None
    return Path(name)


def copy_sqlite(path: Path, dest: Path) -> None:
    """A consistent copy of a SQLite file (the online backup API - safe with
    a WAL and with readers), written to a temporary file and moved into place
    only when complete: a run killed mid-copy never leaves a partial copy
    under the final name."""
    import sqlite3
    tmp = dest.with_name(dest.name + ".tmp")
    leftovers = (tmp, tmp.with_name(tmp.name + "-journal"))
    for leftover in leftovers:
        leftover.unlink(missing_ok=True)
    src = sqlite3.connect(path)
    try:
        # every connection sets secure_delete (B1, N650) - though a copy deletes
        # nothing: the backup copies the pages as they are, free space and all
        src.execute("PRAGMA secure_delete=ON")
        dst = sqlite3.connect(tmp)
        try:
            dst.execute("PRAGMA secure_delete=ON")
            src.backup(dst)
        finally:
            dst.close()
        with open(tmp, "rb+") as fh:
            os.fsync(fh.fileno())
        os.replace(tmp, dest)
    except BaseException:
        for leftover in leftovers:          # a half-written copy holds the secrets too (SEC-F5)
            leftover.unlink(missing_ok=True)
        raise
    finally:
        src.close()


def _backup_sqlite(path: Path, head: str) -> Path:
    """A consistent copy of the file (SQLite's online backup API) before
    anything changes it, as <db>.pre-<head>.bak. That name exists only
    while an attempt has not succeeded (_keep_backup renames it after
    success), so an existing one is from an earlier FAILED attempt - taken
    before the file was half-migrated - and is kept. copy_sqlite makes the
    copy complete or not at all."""
    bak = path.with_name(f"{path.name}.pre-{head}.bak")
    if bak.exists():
        log.warning("keeping the existing copy %s from an earlier attempt", bak)
        return bak
    copy_sqlite(path, bak)
    log.warning("copied the database to %s before migrating it", bak)
    return bak


def _keep_backup(bak: Path) -> None:
    """After a successful migration: keep the copy under a timestamped name,
    so a later attempt never mistakes it for its own."""
    kept = bak.with_name(f"{bak.stem}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.bak")
    try:
        os.replace(bak, kept)
    except OSError as e:      # held open (antivirus, say): never fail a good start
        log.warning("migrated, but the copy %s could not be renamed to %s (%s) - rename it "
                    "by hand, or a later failed start would take it for its own copy",
                    bak, kept, e)
        return
    log.warning("migrated; the copy taken before is kept as %s", kept)


def _release_wal(conn) -> None:
    """After a failed migration: move the WAL into the file and empty it -
    a WAL left beside the file would be replayed onto the copy once the
    operator puts it back. Best effort."""
    try:
        conn.rollback()
        conn.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
    except Exception:  # noqa: BLE001 - the migration's own error is what matters
        log.exception("could not checkpoint the SQLite WAL after the failure")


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
        # an empty alembic_version counts as no history: a failed manual
        # `alembic upgrade` on SQLite leaves one behind (DDL is not rolled back)
        legacy = bool(tables - {"alembic_version"}) and not _has_history(conn)
        if legacy and not _CORE_TABLES <= tables:
            raise RuntimeError(
                "this database has tables but none of PhishAwareness's own "
                f"({', '.join(sorted(_CORE_TABLES))}) and no migration history - is "
                "DATABASE_URL pointing at another application's database? Nothing was changed. "
                "(If they belong to a database extension such as PostGIS, give PhishAwareness "
                "a database or schema of its own, or run the migrations with USE_ALEMBIC=1.)")
        cfg = alembic_config(conn)
        head = ScriptDirectory.from_config(cfg).get_current_head()
        changes = legacy or (bool(tables)
                             and MigrationContext.configure(conn).get_current_revision() != head)
        conn.commit()                  # end the read: the conversion writes elsewhere
        # SQLite cannot roll back schema changes: copy the file first
        path = sqlite_file(engine)
        backup = _backup_sqlite(path, head) if path and changes else None
        try:
            if legacy:
                log.warning("database has no migration history: bringing it to revision %s "
                            "and stamping it (once)", LEGACY_BASELINE)
                if conn.dialect.name == "postgresql":
                    # conversion, stamp and upgrade in the locked connection's
                    # one transaction (Alembic joins a transaction it finds open)
                    _convert_legacy(conn)
                    command.stamp(cfg, LEGACY_BASELINE)
                else:
                    _convert_legacy(engine)
                    # two processes on one SQLite file (no advisory lock) can
                    # both get here: the second must not stamp over the first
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
                _release_wal(conn)
                log.error("migrating the database failed and SQLite may have kept part of "
                          "it. The copy taken before is %s: stop the application, delete "
                          "%s-wal and %s-shm if present, then put the copy in place of %s "
                          "before retrying", backup, path, path, path)
            raise
        if backup:
            _keep_backup(backup)
        if path and changes:
            _report_orphans(conn)
            conn.commit()
    return "converted" if legacy else "upgraded"
