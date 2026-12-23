"""Shared pieces of the Manage API: role gates, the audit helper and
tenant checks used by every Manage module."""

from __future__ import annotations

from collections.abc import Sequence

from fastapi import HTTPException
from sqlalchemy import String, and_, select, type_coerce
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError
from sqlalchemy.sql import Select

from app.api.security import require_roles
from app.api.two_step import BUSY
from app.db import models as m
from app.tenancy import lock_roster

_MANAGE = require_roles("org_admin", "operator")
_ADMIN = require_roles("org_admin")
_ANY = require_roles("org_admin", "operator", "dept_viewer")


def _audit(db, tenant_id, actor, action, detail=None):
    db.add(m.AuditLog(tenant_id=tenant_id, actor=actor, action=action, detail=detail))


def _require_tenant(db, tenant_id):
    """404 unless the organisation exists - checked by its id alone (N2984, as
    Recompute's F1 check)."""
    if not db.query(m.Tenant.id).filter_by(id=tenant_id).first():
        raise HTTPException(404, "tenant not found")


def _secrets_set(db, tenant_id: str, *columns) -> tuple[bool, ...]:
    """Whether each of the organisation's secret `columns` holds a value -
    404 when there is no such organisation. Read from what the columns
    store, never decrypted (N3050, the second review's R1): one this server
    cannot read (another ENCRYPTION_KEY) fails no page that only says whether
    it is set - the page its new value is entered on among them. A
    secret not set is stored as NULL or "" (crypto.encrypt passes both
    through, and never encrypts an empty value); a set one as its
    ciphertext - one this server cannot read is a value set, which a new one
    replaces."""
    flags = [and_(stored.is_not(None), stored != "")
             for stored in (type_coerce(column, String()) for column in columns)]
    row = db.execute(select(*flags).where(m.Tenant.id == tenant_id)).first()
    if row is None:
        raise HTTPException(404, "tenant not found")
    return tuple(bool(flag) for flag in row)


HOLD_TRIES = 5      # a delete's tries for a row other requests hold; then 503 "busy"


def hold_for_delete(db: Session, tenant_id: str, row: Select, targets: Select, gone: str,
                    first: Sequence[Select] = ()) -> None:
    """Every row a delete of a campaign, or of a person, takes, held before its first DELETE (Phase 9c, D-b;
    F-d) - 404 `gone` when it is not there. `row`: the campaign's or the person's, by its id; `targets`: its
    target rows, by their ids; `first`: rows taken before those. Postgres: without it an event stored between
    the delete's statements failed the last one's foreign key (a 500).

    The order: the organisation's row, as every roster writer, a run's create and send, the sync and the
    recompute take it first (tenancy.lock_roster); `first`; the targets, as a landing hit and the inbox's Open
    and Report (recipients.record_landing_events) take theirs before the campaign's and the person's rows,
    which their event refers to (a webhook and an edit of the link hold the campaign's first, N3783: this
    never waits for it while it holds another, below); then the row - from there on nothing new can refer to
    it. Then the targets once more: one recorded after the first look at them was not held, and its person's
    next event could be holding it while it waits for the row (N3605). Any not to be had at once: all is let
    go, as below.

    It never WAITS for the row while it holds another (N3528): who holds it may ask for one of those next - a
    draft's store has the campaign's row before the run's (sim_runs._hold_unsent, N3492). Held by another
    request, everything is let go, the row waited for alone, and the whole asked again - HOLD_TRIES times,
    then 503. SQLite: the organisation's lock is the database's write lock, held from the first statement: the
    rest are reads, and a second delete finds the row gone (N3606)."""
    for _ in range(HOLD_TRIES):
        lock_roster(db, tenant_id)
        for rows in (*first, targets):
            db.execute(rows.with_for_update()).all()
        if db.execute(row.with_for_update(skip_locked=True)).first() is not None:
            held = db.execute(targets.with_for_update(skip_locked=True)).all()
            if len(held) == len(db.execute(targets).all()):
                return
        db.rollback()
        there = db.execute(row.with_for_update()).first() is not None       # held by nothing of ours
        db.rollback()
        if not there:
            raise HTTPException(404, gone)
    raise HTTPException(503, BUSY, headers={"Retry-After": "5"})


def written_or_gone(db: Session, row: Select, gone: str) -> None:
    """An edit of a campaign or of a person written, and its row (`row`: by its id) held until the commit -
    or the 404 `gone`, nothing kept, when a delete of it ended since the edit read it (Phase 9c, D-b, H-b;
    N3529). The row is asked for whether or not the edit changed one of its values: one that changes none
    writes no row that could be missed (N3607)."""
    try:
        db.flush()
        there = db.execute(row.with_for_update(key_share=True)).first() is not None
    except StaleDataError:
        there = False
    if not there:
        db.rollback()
        raise HTTPException(404, gone)


def _vec(v):
    return v.value if hasattr(v, "value") else v


def _allowed_host(url: str, tenant) -> None:
    """Integration URLs a tenant admin types may only name hosts the operator
    allows - otherwise they probe the operator's network (audit H8)."""
    from app.integrations.outbound import HostNotAllowed, check_url
    try:
        check_url(url, tenant)
    except HostNotAllowed as e:
        raise HTTPException(400, str(e)) from e
