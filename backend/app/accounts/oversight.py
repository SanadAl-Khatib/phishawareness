"""The super administrator's visits are on the record (Phase 5b-1, Gate 1 Q1).

The super administrator may open any organisation's data (the console's
organisation picker). Each time they do, that organisation's own audit log
gets a row - at most once per WINDOW per organisation, so browsing does not
flood it. It is written by the server when the request is authenticated
(app/api/security.py get_current_user), so no client can skip it. (Phase 6:
once per session instead.)

How (5b-1 review DB-M3, FA-L1, CR-L4, SF-L2, DB-L7; focused re-review M2):
* a memory of the last note per (super administrator, organisation), read
  first and without any lock: within WINDOW no query runs and nothing waits;
* one lock per (super administrator, organisation) around check-and-write,
  waited for at most BUSY_WAIT_MS: the console's parallel requests write one
  row, and they fail TOGETHER when it cannot be written - never in a queue;
* a note that could not be written is remembered for RETRY_AFTER (the 503's
  Retry-After): requests for it are refused at once instead of waiting again;
* the row is written on its OWN connection, never the request's, waiting at
  most BUSY_WAIT_MS for the database's write lock (SQLite: a directory sync or
  roster import holds it for its whole run) - if it cannot be written, the
  request is refused (NoteNotWritten -> 503, fail closed: no data without the
  note) and the log says so.
"""
from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import insert, select
from sqlalchemy.exc import SQLAlchemyError

from app.db import models as m
from app.logging_config import get_logger
from app.timeutil import as_utc

log = get_logger(__name__)

OPENED = "super_admin_opened_organisation"
WINDOW = timedelta(minutes=30)
BUSY_WAIT_MS = 2000
RETRY_AFTER = timedelta(seconds=5)               # the 503's Retry-After (security.py)

_noted: dict[tuple[str, str], datetime] = {}     # (super admin id, organisation id) -> noted at
_failed: dict[tuple[str, str], datetime] = {}    # -> when writing it last failed
_locks: dict[tuple[str, str], threading.Lock] = {}
_locks_guard = threading.Lock()


class NoteNotWritten(Exception):
    """The visit could not be put on the record: refuse the request."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def note_opened(account_id: str, account_email: str, tenant_id: str) -> bool:
    """Record that the super administrator `account_id` opened `tenant_id`,
    unless it already did within WINDOW. True when a row was written; raises
    NoteNotWritten when one was due but could not be written."""
    now = _now()
    key = (account_id, tenant_id)
    if _recently(_noted, key, now, WINDOW):          # the usual case: no lock, no query
        return False
    with _locks_guard:
        lock = _locks.setdefault(key, threading.Lock())
    if not lock.acquire(timeout=BUSY_WAIT_MS / 1000):
        raise NoteNotWritten()                       # another request is waiting to write it
    try:
        if _recently(_noted, key, now, WINDOW):      # written while this one waited
            return False
        if _recently(_failed, key, now, RETRY_AFTER):  # it just failed: do not wait again
            raise NoteNotWritten()
        try:
            as_of = _record(account_id, account_email, tenant_id, now)
        except SQLAlchemyError as exc:
            _failed[key] = _now()
            log.error("the super administrator's visit to organisation %s could not be put on "
                      "its record (%s: %s) - the request was refused",
                      tenant_id, type(exc).__name__, getattr(exc, "orig", exc))
            raise NoteNotWritten() from exc
        _failed.pop(key, None)
        if as_of is not None:
            _noted[key] = as_of
        return as_of == now
    finally:
        lock.release()


def _recently(memory: dict, key, now: datetime, within: timedelta) -> bool:
    at = memory.get(key)
    return at is not None and now - at < within


def _record(account_id: str, account_email: str, tenant_id: str, now: datetime):
    """On its own connection: None for a made-up organisation; the time of a
    row still within WINDOW; else writes one and returns `now`."""
    from app.db import base
    with base.engine.connect() as conn:
        restore = _short_wait(conn)
        try:
            if conn.execute(select(m.Tenant.id).where(m.Tenant.id == tenant_id)).first() is None:
                return None
            recent = _recent(conn, account_email, tenant_id, now)
            if recent is not None:
                return recent
            _insert(conn, account_id, account_email, tenant_id, now)
            conn.commit()
            return now
        finally:
            restore()


def _recent(conn, account_email: str, tenant_id: str, now: datetime) -> datetime | None:
    found = conn.execute(
        select(m.AuditLog.created_at)
        .where(m.AuditLog.tenant_id == tenant_id, m.AuditLog.actor == account_email,
               m.AuditLog.action == OPENED, m.AuditLog.created_at > now - WINDOW)
        .order_by(m.AuditLog.created_at.desc()).limit(1)).scalar()
    return as_utc(found) if found is not None else None


def _insert(conn, account_id: str, account_email: str, tenant_id: str, now: datetime) -> None:
    conn.execute(insert(m.AuditLog).values(
        tenant_id=tenant_id, actor=account_email, action=OPENED,
        detail={"super_admin_id": account_id}, created_at=now))


def _short_wait(conn):
    """Wait at most BUSY_WAIT_MS for the write lock on this connection; returns
    the function that puts the connection's own setting back."""
    if conn.dialect.name == "sqlite":
        before = int(conn.exec_driver_sql("PRAGMA busy_timeout").scalar())
        conn.exec_driver_sql(f"PRAGMA busy_timeout = {BUSY_WAIT_MS}")
        return lambda: conn.exec_driver_sql(f"PRAGMA busy_timeout = {before}")
    if conn.dialect.name == "postgresql":
        conn.exec_driver_sql(f"SET LOCAL lock_timeout = '{BUSY_WAIT_MS}ms'")   # ends with the txn
    return lambda: None
