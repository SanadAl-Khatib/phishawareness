"""SQLAlchemy engine/session for the portal's own database."""
from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone

from sqlalchemy import DateTime, create_engine, event, inspect, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.types import TypeDecorator

from app.config import settings
from app.timeutil import as_utc


@event.listens_for(Engine, "connect")
def _sqlite_foreign_keys(dbapi_conn, _record):
    """SQLite ignores FOREIGN KEY clauses unless each connection turns them
    on (audit H15). Registered on every Engine so tests behave the same."""
    if isinstance(dbapi_conn, sqlite3.Connection):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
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
# malformed value (main.py; Phase 8, review S56-2, N1806; as the backend's)
NUL_REFUSED = "The request holds a NUL character (0x00), which cannot be accepted - remove it and try again."
# ... and what a request is answered when the NUL was in a text it did NOT bring - one
# kept from before this guard, or one another system sent while it ran (main.py; Phase 8,
# N1816, review C56b-3; as the backend's): never the request's sentence above
NUL_ELSEWHERE = ("This could not be done: a text that did not come with the request - one kept from before, "
                 "or one another system sent - holds a NUL character (0x00). The server log says where it "
                 "was met.")


class NulInText(Exception):
    """A text bound for the database holds a NUL character (0x00). Postgres's
    driver refuses such a text with a ValueError - a 500; SQLite keeps it, and
    its own functions cut it short. No engine is given one: a request is
    refused (main.py), the sync passes over the one person whose text held it
    (N1816). `where` names the statement and the value - never the value - for
    a log line, with a NUL of it shown as "?": the statement's first word is
    taken as written, and its own text may hold one there (a log line never
    does - N2027). As the backend's app/db/base.py."""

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


class TZDateTime(TypeDecorator):
    """A timestamp written as UTC and always read back aware UTC (audit M8).
    SQLite has no time-zone type: it returned naive values and stored an
    aware one by dropping its offset. The column is still
    DateTime(timezone=True), so the schema is unchanged."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return as_utc(value)

    def process_result_value(self, value, dialect):
        return as_utc(value)


# SQLite: wait up to 30 s for another writer (the default is 5 s) - a sign-up's
# link write must outlast the sync's short writes (review DB-1)
_connect_args = (
    {"check_same_thread": False, "timeout": 30}
    if settings.DATABASE_URL.startswith("sqlite") else {}
)

# hide_parameters: a failed statement's message (and so any traceback) must
# not print the bound values - addresses, token hashes, password hashes -
# past every masked log line (re-review RR4)
ENGINE_OPTIONS = {"connect_args": _connect_args, "future": True, "hide_parameters": True}

engine = create_engine(settings.DATABASE_URL, **ENGINE_OPTIONS)
SessionLocal = sessionmaker(
    bind=engine, autoflush=False, autocommit=False, future=True)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def short_lock_wait(conn, ms: int):
    """Wait at most `ms` for the database's write lock on this connection (a
    session's last-seen time must not queue behind a sync); returns the
    function that puts the connection's own setting back. As the backend's
    app/db/base.py."""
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
    side write (a session's last-seen time) runs before the request's own
    work and never asks the pool for a second connection while the request
    holds one (the backend's review FX2). Raises RuntimeError when the session
    has changes pending (they would be committed with it); on a database
    error it rolls the session back and re-raises."""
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
    """As the backend's app/db/base.give_back: the request gives its
    connection back to the pool before it waits for the lookup service (the
    database review's D3, N444) - no connection held, no transaction open,
    while it waits. Only where it has written nothing: changes pending
    raise, as in side_write. What it read is expired (this app's sessions
    expire on commit): it reads again, under its lock, what it decides on."""
    if db.new or db.dirty or db.deleted:
        raise RuntimeError("the request has changes pending - it cannot give its connection back")
    db.commit()


def init_db() -> None:
    from app import models  # noqa: F401  (register mappers)
    _refuse_case_duplicates()      # before anything is created or changed
    _end_sessions_before_two_step()   # before create_all makes the 6c tables (see there)
    Base.metadata.create_all(bind=engine)
    _patch_schema()


def _end_sessions_before_two_step() -> None:
    """Phase 6c (Gate 1 Q3): at the first start with two-step sign-in - its
    portal_user_totp table is not there yet - every running employee session
    ends once (two_step_required), so every employee meets the set-up at
    their next sign-in, not up to 8 hours later. It runs BEFORE create_all
    makes that table: a start that fails in between does it again.
    Administrators' sessions stay (their second step is PhishAwareness's); a
    new portal (no sessions table yet) has nothing to end."""
    from app import models as m
    from app import sessions
    found = inspect(engine)
    if found.has_table("portal_user_totp") or not found.has_table("portal_sessions"):
        return
    table = m.PortalSession.__table__
    with engine.begin() as conn:
        conn.execute(update(table)
                     .where(table.c.kind == sessions.EMPLOYEE, table.c.revoked_at.is_(None))
                     .values(revoked_at=datetime.now(timezone.utc),
                             revoked_reason=sessions.TWO_STEP_REQUIRED))


def _refuse_case_duplicates() -> None:
    """One account per address whatever its case (Phase 5c): an existing
    portal.db holding two spellings of one address cannot get the unique
    index, so the start stops - naming them and changing nothing - and the
    operator decides which account stays. Sign-up has always stored the
    address lower-cased, so only a hand-made row can trip this."""
    if not inspect(engine).has_table("portal_users"):
        return
    with engine.connect() as conn:
        rows = conn.exec_driver_sql(
            "SELECT email FROM portal_users WHERE lower(email) IN ("
            "SELECT lower(email) FROM portal_users GROUP BY lower(email) "
            "HAVING count(*) > 1) ORDER BY lower(email), email").fetchall()
    if rows:
        raise RuntimeError(
            "portal_users holds addresses that differ only in case: "
            + ", ".join(r[0] for r in rows) + " - the portal now allows one account per "
            "address. Keep one account of each and remove the others, then start the "
            "portal again. Nothing was changed.")


def _patch_schema() -> None:
    """create_all() only creates TABLES that don't exist yet - it never adds
    a column to a table that's already on disk. This patches in columns
    added to the model after a table already existed (Setting.pa_service_token,
    replacing the old pa_service_email/pa_service_password; the Assignment
    dwell-clock and failed-attempt columns), so an existing portal.db doesn't
    need to be deleted when the schema grows. SQLite-only (its ALTER TABLE ADD
    COLUMN needs no batch/rebuild dance); a non-SQLite deployment needs a real
    migration tool, which is out of scope for this self-contained service.

    Not atomic (review RF22): pysqlite commits each DDL statement as it runs,
    so the engine.begin() below does not undo an ALTER TABLE if a later step
    fails. That is why every step is guarded (a column added only if missing,
    IF NOT EXISTS, blanking only what is set): a start after a failed one
    simply finishes the job."""
    if not settings.DATABASE_URL.startswith("sqlite"):
        return
    with engine.begin() as conn:
        # an empty result means the table isn't there at all (nothing to patch)
        acols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(assignments)")}
        if acols and "last_heartbeat_at" not in acols:
            conn.exec_driver_sql("ALTER TABLE assignments ADD COLUMN last_heartbeat_at DATETIME")
        if acols and "failed_attempts" not in acols:
            conn.exec_driver_sql(
                "ALTER TABLE assignments ADD COLUMN failed_attempts INTEGER NOT NULL DEFAULT 0")

        ucols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(portal_users)")}
        if ucols and "escalation_attempted_at" not in ucols:
            conn.exec_driver_sql(
                "ALTER TABLE portal_users ADD COLUMN escalation_attempted_at DATETIME")
        # Phase 5c: accounts made before it stay unconfirmed (NULL) and
        # confirm at their next sign-in; one account per address whatever
        # its case (init_db refused case duplicates before this point)
        if ucols and "confirmed_at" not in ucols:
            conn.exec_driver_sql("ALTER TABLE portal_users ADD COLUMN confirmed_at DATETIME")
        # Phase 9b (N2920): how many campaigns PhishAwareness says the person engaged with - a
        # portal_users table made before it has no such column (NULL: not known - the account's
        # first sync goes by the old rule, remediation.sync_user)
        if ucols and "last_campaigns_engaged" not in ucols:
            conn.exec_driver_sql("ALTER TABLE portal_users ADD COLUMN last_campaigns_engaged INTEGER")
        if ucols:
            conn.exec_driver_sql(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_portal_users_email_lower "
                "ON portal_users (lower(email))")

        # review RF21: links looked up by account (and the ON DELETE CASCADE) -
        # a portal.db made at the 5c build has the table without this index
        lcols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(portal_account_links)")}
        if lcols:
            conn.exec_driver_sql(
                "CREATE INDEX IF NOT EXISTS ix_portal_account_links_user_id "
                "ON portal_account_links (user_id)")

        # review SEC-L2: an admin session keeps which PhishAwareness it is at -
        # a portal_sessions table made at the 6a-2 build has no such column
        # (its admin rows then end at their next check)
        scols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(portal_sessions)")}
        if scols and "pa_base_url" not in scols:
            conn.exec_driver_sql("ALTER TABLE portal_sessions ADD COLUMN pa_base_url VARCHAR(500)")
        # Phase 6c: an unfinished sign-in counts its wrong codes
        if scols and "mfa_failures" not in scols:
            conn.exec_driver_sql(
                "ALTER TABLE portal_sessions ADD COLUMN mfa_failures INTEGER NOT NULL DEFAULT 0")
        # Phase 7a (N129): an admin session keeps when PhishAwareness says the
        # admin last said "This wasn't me" (earlier rows: none until their next check)
        if scols and "reported_at" not in scols:
            conn.exec_driver_sql("ALTER TABLE portal_sessions ADD COLUMN reported_at DATETIME")
        # Phase 7b (N342): an admin session keeps the admin's allowances from the last check
        # (earlier rows: none read until their next check)
        if scols and "allowed" not in scols:
            conn.exec_driver_sql("ALTER TABLE portal_sessions ADD COLUMN allowed JSON")

        # Phase 7b (N188): a device trusted until the end of the organisation's day -
        # a portal_devices table made at the 7a build has no such column (none trusted)
        dcols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(portal_devices)")}
        if dcols and "trusted_until" not in dcols:
            conn.exec_driver_sql("ALTER TABLE portal_devices ADD COLUMN trusted_until DATETIME")

        # Phase 7a review DB5 (FX11): the Activity list, open or reviewed, newest
        # first - a portal_sign_in_events table made at the 7a build has no such index
        ecols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(portal_sign_in_events)")}
        if ecols:
            conn.exec_driver_sql(
                "CREATE INDEX IF NOT EXISTS ix_portal_sign_in_events_listed "
                "ON portal_sign_in_events (created_at) WHERE listed_at IS NOT NULL")
        # Phase 7b (N200): an Activity entry keeps when it went into the administrators'
        # daily summary - a table made before it has no such column (its open entries
        # are in the next summary)
        if ecols and "summarised_at" not in ecols:
            conn.exec_driver_sql("ALTER TABLE portal_sign_in_events ADD COLUMN summarised_at DATETIME")
        # Phase 7b (FX88, N622): ... and by which summary run - a table made before it has none
        if ecols and "summary_run" not in ecols:
            conn.exec_driver_sql("ALTER TABLE portal_sign_in_events ADD COLUMN summary_run VARCHAR(36)")

        # the final review's po-app-4: a ticket's row kept the HTTP library's refusal of the
        # auth header, which names its whole value - and operators read the ticket log.
        # Such rows keep what happened, without the value (nothing writes one any more)
        if {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(ticket_log)")}:
            conn.exec_driver_sql(
                "UPDATE ticket_log SET response_snippet = 'error: the auth header holds a character "
                "that cannot be sent' WHERE response_snippet LIKE 'error: Illegal header %'")

        cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(settings)")}
        if "pa_service_token" not in cols:
            conn.exec_driver_sql("ALTER TABLE settings ADD COLUMN pa_service_token TEXT")
        # Phase 7b (N194): the copy of the organisation's trusted countries - a
        # settings table made before it has neither column (Off until the next read)
        if "sign_in_countries" not in cols:
            conn.exec_driver_sql("ALTER TABLE settings ADD COLUMN sign_in_countries JSON")
        if "sign_in_countries_at" not in cols:
            conn.exec_driver_sql("ALTER TABLE settings ADD COLUMN sign_in_countries_at DATETIME")
        if "sign_in_countries_gone_at" not in cols:      # S5 (N426): PhishAwareness's own 404, since when
            conn.exec_driver_sql("ALTER TABLE settings ADD COLUMN sign_in_countries_gone_at DATETIME")

        # Scrub the credentials the token replaced. A portal.db created before
        # the service-token change still holds the operator's PhishAwareness
        # email and *plaintext password* in these columns - the automation
        # credential that used to be rewritten on every admin login. Nothing
        # reads them any more, and ensure_secrets_encrypted() only backfills
        # columns still in the model, so without this they would survive the
        # upgrade indefinitely. Blanking beats DROP COLUMN here: it works on
        # every SQLite version (DROP COLUMN only landed in 3.35) and doesn't
        # rewrite the table.
        # Written out literally rather than interpolated from a loop variable:
        # the statements are fixed, and a formatted SQL string here reads as an
        # injection sink to both a linter and a reviewer even when it isn't one.
        if "pa_service_email" in cols:
            conn.exec_driver_sql(
                "UPDATE settings SET pa_service_email = NULL "
                "WHERE pa_service_email IS NOT NULL")
        if "pa_service_password" in cols:
            conn.exec_driver_sql(
                "UPDATE settings SET pa_service_password = NULL "
                "WHERE pa_service_password IS NOT NULL")
