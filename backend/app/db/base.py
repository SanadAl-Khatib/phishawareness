"""SQLAlchemy engine, session factory, and declarative base.

Works against Postgres (production, via Docker) and SQLite (tests/local).
We avoid Postgres-only column types so the same models run on both.
"""

from __future__ import annotations

import re
import sqlite3

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    pass


@event.listens_for(Engine, "connect")
def _sqlite_foreign_keys(dbapi_conn, _record):
    """SQLite ignores FOREIGN KEY clauses unless each connection turns them
    on (audit H15); Postgres always enforces them. Registered on every
    Engine so test and migration engines behave the same way."""
    if isinstance(dbapi_conn, sqlite3.Connection):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        # WAL: readers never wait for a writer (a directory sync or CSV import
        # holds the write lock for its whole run). Kept by the file; an
        # in-memory database answers "memory" and is unaffected.
        cur.execute("PRAGMA journal_mode=WAL")
        # secure_delete: a delete overwrites the row where it lies - its cell,
        # its index entries, the pages it frees - with zeros, whatever SQLite's
        # build (the one Python bundles on Windows leaves them). Not an earlier
        # copy that a page rebuild left in a page's unused space (SECURITY.md
        # section 5 says what still stands). A connection's setting, not the
        # file's: every connection sets it (B1, N650)
        cur.execute("PRAGMA secure_delete=ON")
        cur.close()


NUL = "\x00"
# what a request whose text holds a NUL is answered - 422, as the house refuses a
# malformed value (main.py; Phase 8, review S56-2, N1806)
NUL_REFUSED = "The request holds a NUL character (0x00), which cannot be accepted - remove it and try again."
# ... and what a request is answered when the NUL was in a text it did NOT bring - one
# kept from before this guard, or one another system sent while it ran (main.py; Phase 8,
# N1816, review C56b-3): never the request's sentence above
NUL_ELSEWHERE = ("This could not be done: a text that did not come with the request - one kept from before, "
                 "or one another system sent - holds a NUL character (0x00). The server log says where it "
                 "was met.")


class NulInText(Exception):
    """A text bound for the database holds a NUL character (0x00). Postgres's
    driver refuses such a text with a ValueError - a 500 - and a json column
    keeps it as the escape, which every ->> read of the row then fails on;
    SQLite keeps it, and its own functions cut it short. No engine is given
    one: a request is refused (main.py), a job passes over the one item that
    held it (N1816). `where` names the statement and the value - never the
    value - for a log line, with a NUL of it shown as "?": the statement's
    first word is taken as written, and its own text may hold one there (a
    log line never does - N2027)."""

    def __init__(self, where: str):
        where = where.replace(NUL, "?")
        super().__init__(f"a text bound for the database holds a NUL character (0x00): {where}")
        self.where = where


# a statement's first table: the name after its first FROM, INTO or UPDATE
_TABLE = re.compile(r"\b(?:FROM|INTO|UPDATE)\s+(\w+)")


def _where(statement: str, values) -> str:
    """Where a NUL was met, for a log line (N1816): the statement's verb, its
    first table and the name of the value that held it - a column, a bound
    parameter, a driver statement's place - or "its own text"; never a value
    (the statement's text holds none: values are bound). `values` as the
    guard reads them: a list of rows, or one row of the driver's."""
    named = statement.split(None, 1)[0]
    table = _TABLE.search(statement)
    if table:
        named += " " + table.group(1)
    if NUL in statement:
        return f"{named}, in its own text"
    for row in values if isinstance(values, list) else [values]:
        pairs = row.items() if isinstance(row, dict) else enumerate(row) if isinstance(row, tuple) else ()
        for name, value in pairs:
            if _holds_nul(value):
                return f"{named}, in {name}"
    return named


def _holds_nul(value) -> bool:
    """Does `value` - a bound value as Python has it: a text, or the dict or
    list a JSON column stores, its keys too - hold a NUL? Bytes are not text."""
    if isinstance(value, str):
        return NUL in value
    if isinstance(value, dict):
        return any(_holds_nul(key) or _holds_nul(item) for key, item in value.items())
    if isinstance(value, (list, tuple, set, frozenset)):
        return any(_holds_nul(item) for item in value)
    return False


@event.listens_for(Engine, "before_cursor_execute")
def _refuse_nul(conn, cursor, statement, parameters, context, executemany):
    """No text with a NUL reaches a database (S56-2, N1806) - on every Engine,
    as the listener above: the statement's own text, and every value bound
    into it - as Python has them when the statement was compiled (a JSON
    column's dict, not its text), else as the driver is given them (a
    statement sent as the driver's own text). SQLAlchemy calls this before
    its own error handling: NulInText goes up as raised, nothing was sent,
    and the request's session is rolled back when it closes (get_db).
    A large INSERT is sent in batches of 1,000 rows ("insertmanyvalues"),
    and this is called for each batch with the same context, whose compiled
    values hold every row of the execution: they are read at its first batch
    only - once, not once per batch (review C56b-1)."""
    compiled = getattr(context, "compiled", None)
    if compiled is not None:
        if getattr(context, "_nul_read", False):
            return
        context._nul_read = True
    values = context.compiled_parameters if compiled is not None else parameters
    if NUL in statement or _holds_nul(values):
        raise NulInText(_where(statement, values))


def engine_options(url: str) -> dict:
    """create_engine() keyword arguments for this database URL. Postgres gets
    a bounded pool and a statement time limit (audit L6), beside what the
    address says itself (?options=...). Outside development
    a failed statement's error (and so the log) never shows its bound values -
    email addresses among them (review SF-L6)."""
    hide = not settings.is_development()
    if url.startswith("sqlite"):
        # timeout: wait up to 30 s for SQLite's write lock (the driver's
        # default is 5 s) - roster writers hold it for a whole sync or import
        return {"connect_args": {"check_same_thread": False, "timeout": 30},
                "pool_pre_ping": True, "future": True, "hide_parameters": hide}
    connect_args = {}
    if url.startswith("postgresql"):
        # what is given here replaces the address's own options - a search_path, say, without which its tables
        # are not found (N3981). They go first: of two values for one setting Postgres takes the last, ours
        options = [*make_url(url).normalized_query.get("options", ())]
        # A time comes back in the connection's zone, by default the server's, and the driver cannot read the
        # last hours of year 9999, or the first of year 1, in every zone: one such event stopped its
        # organisation's scores (N3864). GMT by that name, which is built in: "UTC" needs the server to have
        # its zone files
        options.append("-c timezone=GMT")
        if settings.DB_STATEMENT_TIMEOUT_MS > 0:
            options.append(f"-c statement_timeout={settings.DB_STATEMENT_TIMEOUT_MS}")
        connect_args["options"] = " ".join(options)
    return {"connect_args": connect_args, "pool_size": settings.DB_POOL_SIZE,
            "max_overflow": settings.DB_MAX_OVERFLOW, "pool_pre_ping": True, "future": True,
            "hide_parameters": hide}


def short_lock_wait(conn, ms: int):
    """Wait at most `ms` for the database's write lock on this connection
    (a side write that must not queue behind a directory sync or roster
    import); returns the function that puts the connection's own setting
    back. Postgres: for the current transaction only."""
    if conn.dialect.name == "sqlite":
        before = int(conn.exec_driver_sql("PRAGMA busy_timeout").scalar())
        conn.exec_driver_sql(f"PRAGMA busy_timeout = {int(ms)}")
        return lambda: conn.exec_driver_sql(f"PRAGMA busy_timeout = {before}")
    if conn.dialect.name == "postgresql":
        conn.exec_driver_sql(f"SET LOCAL lock_timeout = '{int(ms)}ms'")   # ends with the txn
    return lambda: None


def side_write(db, write, ms: int):
    """`write(connection)` on the SESSION'S OWN connection, committed at once,
    waiting at most `ms` for the database's write lock; returns its result. A
    side write (a session's last-seen time, a token's last use, the super
    admin's visit note) runs before the request's own work: it must not ask
    the pool for a second connection while the request holds one - a burst
    of requests could hold the whole pool, each waiting for one more (review
    FX2). Raises RuntimeError when the session has changes pending (they
    would be committed with it); on a database error it rolls the session
    back and re-raises."""
    from sqlalchemy.exc import SQLAlchemyError
    if db.new or db.dirty or db.deleted:
        raise RuntimeError("a side write commits the session - do it before the request's own changes")
    try:
        conn = db.connection()
        restore = short_lock_wait(conn, ms)
        try:
            result = write(conn)
        finally:
            restore()
        db.commit()
        return result
    except SQLAlchemyError:
        db.rollback()
        raise


def give_back(db) -> None:
    """The request gives its connection back to the pool before it waits for
    something outside the database - the lookup service, a few seconds at
    most (the database review's D3, N444): no connection is held, and no
    transaction stays open ("idle in transaction" on Postgres), while it
    waits. Only where it has written nothing: changes pending raise, as in
    side_write. What it read is kept (expire_on_commit=False) - a sign-in
    compares the password it checked; what it decides on, it reads again
    under its lock after the wait."""
    if db.new or db.dirty or db.deleted:
        raise RuntimeError("the request has changes pending - it cannot give its connection back")
    db.commit()


engine = create_engine(settings.DATABASE_URL, **engine_options(settings.DATABASE_URL))

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    """FastAPI dependency: yields a session and always closes it."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db(bind=None):
    """Create all tables from today's models, then run the frozen ensure_*
    steps - for tests only. The application itself migrates at startup
    (app.db.migrate.migrate_to_head); a schema change is a migration.

    create_all() only ever creates missing TABLES, so a constraint added to a
    model never reaches a table that already exists; ensure_roster_integrity()
    applies the one-employee-per-email rule (merging any duplicates into the
    oldest record first) to such databases, and is a no-op afterwards."""
    from app.db import models  # noqa: F401  (ensure models are imported)
    from app.db.maintenance import (
        ensure_audit_tenant_fk,
        ensure_employee_lifecycle,
        ensure_no_redundant_indexes,
        ensure_recipient_binding,
        ensure_roster_integrity,
        ensure_score_cache_unique,
    )
    bind = bind or engine
    Base.metadata.create_all(bind=bind)
    ensure_roster_integrity(bind)
    ensure_recipient_binding(bind)
    ensure_score_cache_unique(bind)
    ensure_audit_tenant_fk(bind)
    ensure_employee_lifecycle(bind)
    ensure_no_redundant_indexes(bind)
