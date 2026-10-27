"""The portal's upkeep job (Phase 7a, N15) - the backend's app/accounts/upkeep.py,
for the portal. Its first part so far: telling an organisation's administrators,
through PhishAwareness, of an employee's high-risk sign-in events
(tell_administrators - the outbox of N12). The thread that runs the job every
few minutes, the 90-day cleanup, the delayed emails and the wrong-password
writer come with Phase 7a's upkeep step.

The portal does not know who an organisation's administrators are -
PhishAwareness does, and words the email (its POST .../portal/security-alerts).
A high-risk event (app/accounts/sign_in_watch.py) therefore waits on its row:
`admins_after` (due since) until `admins_told_at` (PhishAwareness took it).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError

from app import models as m
from app import pa_client as pa
from app import sessions
from app.db import SessionLocal

log = logging.getLogger(__name__)

BATCH = 50                             # events given to PhishAwareness per run
CLAIM_FOR = timedelta(minutes=5)       # a claimed event is due again after this (a failure, a run that died)
NOT_ON_ROSTER = 422                    # PhishAwareness: no active employee with that address - final


def tell_administrators(now: datetime | None = None) -> int:
    """Give PhishAwareness the high-risk events that wait for the
    administrators (N12): the oldest first, at most BATCH a run. Each is
    CLAIMED first - its admins_after moves CLAIM_FOR ahead, by an UPDATE only
    one process can win - and the claims are committed BEFORE PhishAwareness
    is asked: no database connection is held during the call. "sent" or
    "throttled": done (admins_told_at); 422 - the employee is not on the
    roster: done too, it never will be; anything else (no answer, an error,
    a PhishAwareness older than the endpoint): due again once its claim runs
    out, and this run stops - one failure says enough. Without a service
    token nothing is claimed. Returns how many are done; never raises (the
    next run tries again)."""
    now = now or sessions._now()
    try:
        conn, claimed = _claim(now)
    except SQLAlchemyError as exc:
        log.warning("administrators' alerts: the database is busy (%s) - the next run tries again",
                    type(exc).__name__)
        return 0
    done = 0
    for event_id, kind, email, family, network, at in claimed:
        try:
            pa.security_alert(conn, kind=kind, email=email, browser=family, network=network, at=at)
        except pa.PAError as exc:
            if exc.status != NOT_ON_ROSTER:
                log.warning("administrators' alerts: PhishAwareness could not be told (%s) - they "
                            "are tried again in a few minutes", pa.describe(exc))
                break
            log.warning("administrators' alert %s (%s) given up: PhishAwareness has no active "
                        "employee with that address on the roster", event_id, kind)
        done += _told(event_id, now)
    return done


def _claim(now: datetime) -> tuple[pa.PAConn, list]:
    """(this portal's PhishAwareness connection, the events this run claimed:
    id, kind, the employee's address, browser, network, when) - committed."""
    e, u = m.PortalSignInEvent, m.PortalUser
    with SessionLocal() as db:
        due = db.execute(select(e.id, e.admins_after).where(
            e.admins_told_at.is_(None), e.admins_after.is_not(None), e.admins_after <= now)
            .order_by(e.admins_after).limit(BATCH)).all()
        conn = pa.resolve_conn(db)
        if not due:
            return conn, []
        if not (conn.token and conn.tenant_id):
            log.warning("administrators' alerts: %d wait, but the PhishAwareness connection has no "
                        "service token or organisation", len(due))
            return conn, []
        claimed = [event_id for event_id, after in due if db.execute(
            update(e).where(e.id == event_id, e.admins_told_at.is_(None), e.admins_after == after)
            .values(admins_after=now + CLAIM_FOR)).rowcount == 1]
        rows = db.execute(select(e.id, e.kind, u.email, e.ua_family, e.ip_prefix, e.created_at)
                          .join(u, u.id == e.user_id).where(e.id.in_(claimed))
                          .order_by(e.created_at)).all()
        db.commit()
    return conn, rows


def _told(event_id: str, now: datetime) -> int:
    """Done with it - in its own short transaction, after the call. A busy
    database: logged; the claim runs out and it is sent again (PhishAwareness
    throttles a second one within the hour). 1 when this run marked it."""
    e = m.PortalSignInEvent
    try:
        with SessionLocal() as db:
            changed = db.execute(update(e).where(e.id == event_id, e.admins_told_at.is_(None))
                                 .values(admins_told_at=now)).rowcount
            db.commit()
    except SQLAlchemyError as exc:
        log.warning("administrators' alert %s: told, but not marked (%s) - it may be sent again",
                    event_id, type(exc).__name__)
        return 0
    return changed
