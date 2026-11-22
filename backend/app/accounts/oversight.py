"""The super administrator's visits are on the record (Phase 5b-1, Gate 1 Q1).

The super administrator may open any organisation's data (the console's
organisation picker). Each time they do, that organisation's own audit log
gets a row - once per sign-in (session) per organisation (Phase 6a-1), with
that session's id, IP address and browser, so browsing does not flood it.
It is written by the server when the request is authenticated
(app/api/security.py get_current_user), so no client can skip it.

How (5b-1 review DB-M3, FA-L1, CR-L4, SF-L2, DB-L7; focused re-review M2):
* a memory of the notes already written per (session, organisation), read
  first and without any lock: once noted, no query runs and nothing waits;
  it forgets sessions older than REMEMBER (no session lives longer);
* one lock per (super administrator, organisation) around check-and-write,
  waited for at most BUSY_WAIT_MS: the console's parallel requests write one
  row, and they fail TOGETHER when it cannot be written - never in a queue;
* a note that could not be written is remembered for RETRY_AFTER (the 503's
  Retry-After): requests for it are refused at once instead of waiting again;
* the row is written on the request's own connection and committed at once
  (base.side_write - no second pooled connection, review FX2), before the
  route's own work, waiting at most BUSY_WAIT_MS for the database's write
  lock (SQLite: a directory sync or roster import holds it for its whole
  run) - if it cannot be written, the
  request is refused (NoteNotWritten -> 503, fail closed: no data without the
  note) and the log says so. It is a Core insert, so it names its session,
  IP and browser itself (app/api/audit_context.py fills ORM rows only).
"""
from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import insert, select
from sqlalchemy.exc import SQLAlchemyError

from app.accounts import sessions
from app.db import models as m
from app.logging_config import get_logger
from app.timeutil import as_utc

log = get_logger(__name__)

OPENED = "super_admin_opened_organisation"
REMEMBER = sessions.ABSOLUTE                     # no session lives longer
BUSY_WAIT_MS = 2000
RETRY_AFTER = timedelta(seconds=5)               # the 503's Retry-After (security.py)
_UA_MAX = 300                                    # audit_log.user_agent

_noted: dict[tuple[str, str], datetime] = {}     # (session id, organisation id) -> noted at
_failed: dict[tuple[str, str], datetime] = {}    # -> when writing it last failed
_locks: dict[tuple[str, str], threading.Lock] = {}   # (super admin id, organisation id)
_locks_guard = threading.Lock()


class NoteNotWritten(Exception):
    """The visit could not be put on the record: refuse the request."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def note_opened(account_id: str, account_email: str, tenant_id: str, session_id: str, *,
                db, ip: str | None = None, user_agent: str | None = None) -> bool:
    """Record that the super administrator `account_id`, signed in as
    `session_id`, opened `tenant_id` - unless this sign-in already did. True
    when a row was written; raises NoteNotWritten when one was due but could
    not be written."""
    now = _now()
    key = (session_id, tenant_id)
    if key in _noted:                                # the usual case: no lock, no query
        return False
    with _locks_guard:
        lock = _locks.setdefault((account_id, tenant_id), threading.Lock())
    if not lock.acquire(timeout=BUSY_WAIT_MS / 1000):
        raise NoteNotWritten()                       # another request is waiting to write it
    try:
        if key in _noted:                            # written while this one waited
            return False
        if _recently(_failed, key, now, RETRY_AFTER):  # it just failed: do not wait again
            raise NoteNotWritten()
        try:
            as_of = _record(account_id, account_email, tenant_id, session_id,
                            ip, user_agent, now, db)
        except SQLAlchemyError as exc:
            _failed[key] = _now()
            log.error("the super administrator's visit to organisation %s could not be put on "
                      "its record (%s: %s) - the request was refused",
                      tenant_id, type(exc).__name__, getattr(exc, "orig", exc))
            raise NoteNotWritten() from exc
        _failed.pop(key, None)
        if as_of is not None:
            _forget_before(now - REMEMBER)
            _noted[key] = as_of
        return as_of == now
    finally:
        lock.release()


def _recently(memory: dict, key, now: datetime, within: timedelta) -> bool:
    at = memory.get(key)
    return at is not None and now - at < within


def _forget_before(cutoff: datetime) -> None:
    for key in [k for k, at in _noted.items() if at < cutoff]:
        _noted.pop(key, None)


def _record(account_id: str, account_email: str, tenant_id: str, session_id: str,
            ip: str | None, user_agent: str | None, now: datetime, db):
    """On the request's own connection, committed at once (base.side_write -
    no second pooled connection, review FX2): None for a made-up
    organisation; the time of this sign-in's earlier note; else writes one
    and returns `now`."""
    from app.db import base

    def write(conn):
        if conn.execute(select(m.Tenant.id).where(m.Tenant.id == tenant_id)).first() is None:
            return None
        earlier = _noted_before(conn, session_id, tenant_id)
        if earlier is not None:
            return earlier
        _insert(conn, account_id, account_email, tenant_id, session_id, ip, user_agent, now)
        return now
    return base.side_write(db, write, BUSY_WAIT_MS)


def _noted_before(conn, session_id: str, tenant_id: str) -> datetime | None:
    found = conn.execute(
        select(m.AuditLog.created_at)
        .where(m.AuditLog.tenant_id == tenant_id, m.AuditLog.action == OPENED,
               m.AuditLog.session_id == session_id).limit(1)).scalar()
    return as_utc(found) if found is not None else None


def _insert(conn, account_id: str, account_email: str, tenant_id: str, session_id: str,
            ip: str | None, user_agent: str | None, now: datetime) -> None:
    conn.execute(insert(m.AuditLog).values(
        tenant_id=tenant_id, actor=account_email, action=OPENED,
        detail={"super_admin_id": account_id}, created_at=now, session_id=session_id,
        ip=ip, user_agent=user_agent[:_UA_MAX] if user_agent else None))
