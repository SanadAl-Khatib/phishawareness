"""The code again on an unknown network (Phase 7a, design call N19 - the user's
Gate 1 answer Q1): the networks a portal session may be used from - the
backend's app/accounts/networks.py, for the portal.

* KNOWN: the session's own network (its sign-in's - portal_sessions.ip_prefix),
  one THIS session confirmed with the owner's code, or one a completed sign-in
  of the same person came from in the last sign_in_watch.LOOK_BACK (a password
  alone does not count) after they last said "This wasn't me" - an employee
  here, an administrator at PhishAwareness, which tells the session when
  (portal_sessions.reported_at - N121, N129). Networks are compared as
  sessions.ip_prefix makes them (/24, /48 - never the exact address: IPv6
  privacy addresses change daily). No address at all: nothing to compare -
  known.
* Any other network PAUSES the session (security.require_known_network). The
  first paused request notes the network for the session (a row without
  confirmed_at) and, for an employee, the event the upkeep job tells them of
  when nobody answers (sign_in_watch.NETWORK_PAUSED_KIND). The owner's code
  typed FROM there confirms it for this session only - per network, so the
  owner's own browser is never interrupted and the owner typing a code
  elsewhere never lets another network in. TRIES wrong codes from one network
  end the whole session (routes_employee.confirm_network).
"""
from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import insert, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import models as m
from app import sessions
from app.accounts import sign_in_watch
from app.db import side_write

log = logging.getLogger(__name__)

TRIES = 5                                # wrong codes from one network end the session


def known(db: Session, session: m.PortalSession, network: str | None, *,
          now: datetime | None = None) -> bool:
    """May `session` be used from `network` without asking for the code?"""
    if network is None or network == session.ip_prefix:
        return True
    n = m.PortalSessionNetwork
    if db.execute(select(n.id).where(n.session_id == session.id, n.ip_prefix == network,
                                     n.confirmed_at.is_not(None)).limit(1)).first() is not None:
        return True
    return sign_in_watch.network_seen(db, session.subject, network, session.id, now or sessions._now(),
                                      kind=session.kind, reported_at=session.reported_at)


def note_pause(db: Session, session: m.PortalSession, network: str, *,
               now: datetime | None = None) -> None:
    """`session` was asked for the code on `network` - noted once, as a side
    write (db.side_write) of the paused request, which writes nothing else:
    the network for the session and, for an employee, the event the upkeep
    job tells them of when nobody answers (sign_in_watch.DELAY). Only that
    email needs it: when the database is busy, or two paused requests note it
    at once, it is skipped (logged; the unique index keeps one row)."""
    n = m.PortalSessionNetwork
    when = now or sessions._now()

    def write(conn):
        if conn.execute(select(n.id).where(n.session_id == session.id,
                                           n.ip_prefix == network)).first() is None:
            conn.execute(insert(n).values(session_id=session.id, ip_prefix=network,
                                          first_seen_at=when, misses=0))
            if session.kind == sessions.EMPLOYEE:
                conn.execute(insert(m.PortalSignInEvent).values(
                    user_id=session.subject, kind=sign_in_watch.NETWORK_PAUSED_KIND, session_id=session.id,
                    ua_family=session.ua_family, ip_prefix=network, created_at=when,
                    notify_after=when + sign_in_watch.DELAY))
    try:
        side_write(db, write, sessions.TOUCH_WAIT_MS)
    except SQLAlchemyError as exc:
        log.warning("a paused session's network was not noted: %s", type(exc).__name__)


def _row(db: Session, session_id: str, network: str, now: datetime) -> m.PortalSessionNetwork:
    """The session's row for `network`, made when there is none (the caller
    holds the person's lock - mfa.check takes it)."""
    n = m.PortalSessionNetwork
    row = db.execute(select(n).where(n.session_id == session_id, n.ip_prefix == network)
                     .execution_options(populate_existing=True)).scalar_one_or_none()
    if row is None:
        row = n(session_id=session_id, ip_prefix=network, first_seen_at=now, misses=0)
        db.add(row)
    return row


def confirmed(db: Session, session_id: str, network: str, *, now: datetime | None = None) -> None:
    """The owner's code came from `network`: the session may be used from it."""
    when = now or sessions._now()
    _row(db, session_id, network, when).confirmed_at = when


def missed(db: Session, session_id: str, network: str, *, now: datetime | None = None) -> int:
    """A wrong code from `network`; how many there have been from it."""
    row = _row(db, session_id, network, now or sessions._now())
    row.misses = (row.misses or 0) + 1
    return row.misses
