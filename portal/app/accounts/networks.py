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
  known (logged once). Phase 7b (N188): also known, for an employee - a
  network inside the organisation's trusted countries, on a device trusted
  until the end of the organisation's day (day_trusted). A right code typed
  from inside gives that trust: the sign-in's, or the code to go on's
  (routes_employee.confirm_network).
* Any other network PAUSES the session (security.require_known_network). The
  first paused request notes the network for the session (a row without
  confirmed_at) and, for an employee, the event the upkeep job tells them of
  when nobody answers (sign_in_watch.NETWORK_PAUSED_KIND) - the first
  NOTED_MAX networks of a session only (N123). The owner's code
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
from app.timeutil import as_utc

log = logging.getLogger(__name__)

TRIES = 5                                # wrong codes from one network end the session
NOTED_MAX = 10                           # networks noted per session - more still pause, unnoted (N123)
NO_ADDRESS = ("a request with no usable client address went on as from a known network - nothing to "
              "compare (N34); logged once per process: check what the server, or a proxy in front of "
              "it, gives as the client's address")
_no_address_said = False


def known(db: Session, session: m.PortalSession, network: str | None, *,
          now: datetime | None = None, device: str | None = None, family: str | None = None) -> bool:
    """May `session` be used from `network` without asking for the code? With
    no usable address (None) there is nothing to compare: yes - said once per
    process in the log (N34, review FX14). A network the three rules do not
    know is known on an employee's device trusted for the day (day_trusted,
    Phase 7b, N188)."""
    global _no_address_said
    if network is None:
        if not _no_address_said:
            _no_address_said = True
            log.warning(NO_ADDRESS)
        return True
    if network == session.ip_prefix:
        return True
    n = m.PortalSessionNetwork
    if db.execute(select(n.id).where(n.session_id == session.id, n.ip_prefix == network,
                                     n.confirmed_at.is_not(None)).limit(1)).first() is not None:
        return True
    when = now or sessions._now()
    if sign_in_watch.network_seen(db, session.subject, network, session.id, when,
                                  kind=session.kind, reported_at=session.reported_at):
        return True
    return day_trusted(db, session, network, device=device, family=family, now=when)


def day_trusted(db: Session, session: m.PortalSession, network: str, *, device: str | None,
                family: str | None, now: datetime) -> bool:
    """The day trust (Phase 7b, N188 - the backend's networks.day_trusted):
    `network` is known when ALL hold - the session is an employee's (an
    administrator's devices are PhishAwareness's, N5: none here); the
    organisation's countries setting is on; `network` is INSIDE its trusted
    countries by both sources NOW (trusted_countries.where_now: SKIPPED, no
    data, is not inside); and the request's device cookie (`device`) is the
    employee's device of the request's browser family (`family` - a copied
    cookie in another browser is no trust, N311), with its `trusted_until`
    still to come. Anything else: N19's rule as before."""
    from app.accounts import devices, trusted_countries
    if session.kind != sessions.EMPLOYEE:
        return False
    setting, where = trusted_countries.where_now(db, network)
    if not setting.on or where.where != trusted_countries.INSIDE:
        return False
    row = devices.of_browser(db, session.subject, device, family)
    return row is not None and row.trusted_until is not None and as_utc(row.trusted_until) > now


def note_pause(db: Session, session: m.PortalSession, network: str, *,
               now: datetime | None = None) -> None:
    """`session` was asked for the code on `network` - noted once, as a side
    write (db.side_write) of the paused request, which writes nothing else:
    the network for the session and, for an employee, the event the upkeep
    job tells them of when nobody answers (sign_in_watch.DELAY). Only that
    email needs it: when the database is busy, or two paused requests note it
    at once, it is skipped (logged; the unique index keeps one row). At most
    NOTED_MAX networks per session (N123, review S3): one stolen cookie
    replayed from a pool of networks is paused on every one of them, but
    writes no more rows, events or email lines - logged once, when the last
    is noted."""
    n = m.PortalSessionNetwork
    when = now or sessions._now()

    def write(conn) -> bool:
        noted = set(conn.execute(select(n.ip_prefix).where(n.session_id == session.id)).scalars())
        if network in noted or len(noted) >= NOTED_MAX:
            return False
        conn.execute(insert(n).values(session_id=session.id, ip_prefix=network,
                                      first_seen_at=when, misses=0))
        if session.kind == sessions.EMPLOYEE:
            conn.execute(insert(m.PortalSignInEvent).values(
                user_id=session.subject, kind=sign_in_watch.NETWORK_PAUSED_KIND, session_id=session.id,
                ua_family=session.ua_family, ip_prefix=network, created_at=when,
                notify_after=when + sign_in_watch.DELAY))
        return len(noted) + 1 == NOTED_MAX
    try:
        full = side_write(db, write, sessions.TOUCH_WAIT_MS)
    except SQLAlchemyError as exc:
        log.warning("a paused session's network was not noted: %s", type(exc).__name__)
        return
    if full:
        log.warning("session %s: paused on %d networks - more are still paused, but no longer noted (N123)",
                    session.id, NOTED_MAX)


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
