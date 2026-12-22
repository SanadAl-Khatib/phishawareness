"""Wrong passwords on existing accounts (Phase 7a; design calls N8, N55-N60 and the
user's Gate 1 answer Q5): noted off the request path, written by the upkeep job,
never mailed.

* The sign-in that refuses a wrong password for an existing, active account
  NOTES it (note) - in memory only: the 401 makes no database write and takes
  no longer - the same answer, in the same time, as for an unknown address
  (which notes nothing, like an account that cannot sign in).
* What is noted waits as ONE entry per person, app and minute: a count and the
  minute's first browser and network. At most MAX_KEYS entries wait - a new
  one beyond that is dropped and logged (at most once a DROPPED_LOG_EVERY), so
  a flood fills neither the memory nor the log.
* The upkeep job writes them (write): ONE sign_in_events row per person, app and
  minute - a later run adds to its minute's row (two processes may each write
  one: the counts add up either way - a later count goes to one of them, review
  PY2). A write that fails - a busy database or
  anything else - keeps them waiting for the next run; an account removed
  meanwhile is skipped. The person's Security page lists them; nobody is mailed.
* Heavy guessing (Q5): HEAVY wrong passwords on one account within HEAVY_WINDOW,
  in any app, put ONE entry on the administrators' "To review" list (N20) - at
  most one per account in HEAVY_EVERY. Not high risk.
* The portal's admin sign-in (/verify) comes from the portal server: the
  admin's own browser and network are what the organisation's portal forwards,
  proved by its portal token - a database read the 401 must not make. So a
  wrong password there notes the CLAIM (and a digest of the token it carried),
  and the job believes it only when the digest is the organisation's token's;
  else the caller's own browser is recorded and NO network - the caller is
  the portal server, its network is no admin's (N66, N124 / RS4).
"""
from __future__ import annotations

import hashlib
import hmac
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app.accounts import sessions
from app.db import base
from app.db import models as m
from app.logging_config import get_logger
from app.timeutil import AHEAD

log = get_logger(__name__)
K = m.SignInEventKind

MAX_KEYS = 10_000                        # person / app / minute entries waiting, at most
DROPPED_LOG_EVERY = timedelta(minutes=1)
HEAVY = 20                               # wrong passwords on one account ...
HEAVY_WINDOW = timedelta(hours=1)        # ... within this long: heavy guessing (Q5)
HEAVY_EVERY = timedelta(days=1)          # at most one "To review" entry per account


TENANT_ID_MAX = 36                       # an organisation's id: a longer claim names none


@dataclass
class _Minute:
    count: int
    family: str | None
    network: str | None
    vouched: tuple[str | None, str | None, str, bytes] | None = None   # claimed browser, network, org, digest


_lock = threading.Lock()
_waiting: dict[tuple[str, m.SessionApp, datetime], _Minute] = {}
_dropped = 0
_dropped_logged: datetime | None = None


def _now() -> datetime:
    return sessions._now()


def _digest(token: str) -> bytes:
    return hashlib.sha256(token.encode("utf-8", "surrogateescape")).digest()


def note(user_id: str, app: m.SessionApp, *, family: str | None, network: str | None,
         claim: tuple[str, str | None, str, str] | None = None) -> None:
    """A wrong password for `user_id`'s account in `app`, from that browser
    and network - or, if proved later, those a portal forwarding claims
    (security.forwarded_claim: address, User-Agent, organisation, token).
    Memory only: it never waits and never writes."""
    global _dropped, _dropped_logged
    vouched = None
    if claim is not None and len(claim[2]) <= TENANT_ID_MAX:
        vouched = (sessions.ua_family(claim[1]), sessions.ip_prefix(claim[0]), claim[2], _digest(claim[3]))
    now = _now()
    key = (user_id, app, now.replace(second=0, microsecond=0))
    with _lock:
        minute = _waiting.get(key)
        if minute is not None:
            minute.count += 1
            return
        if len(_waiting) < MAX_KEYS:
            _waiting[key] = _Minute(1, family, network, vouched)
            return
        _dropped += 1
        if _dropped_logged is not None and now - _dropped_logged < DROPPED_LOG_EVERY:
            return
        dropped, _dropped, _dropped_logged = _dropped, 0, now
    log.warning("wrong passwords: %d not recorded - %d entries already wait for the upkeep job",
                dropped, MAX_KEYS)


def clear() -> None:
    """Forget what waits (the tests: one test's notes are not another's)."""
    global _dropped, _dropped_logged
    with _lock:
        _waiting.clear()
        _dropped, _dropped_logged = 0, None


def _take() -> dict[tuple[str, m.SessionApp, datetime], _Minute]:
    global _waiting
    with _lock:
        taken, _waiting = _waiting, {}
    return taken


def _put_back(taken: dict[tuple[str, m.SessionApp, datetime], _Minute]) -> None:
    """What a failed write kept from being written waits again - before what
    was noted meanwhile, within MAX_KEYS."""
    lost = 0
    with _lock:
        for key, minute in taken.items():
            there = _waiting.get(key)
            if there is not None:                # noted meanwhile: the taken one came first
                _waiting[key] = _Minute(minute.count + there.count, minute.family, minute.network,
                                        minute.vouched)
            elif len(_waiting) < MAX_KEYS:
                _waiting[key] = minute
            else:
                lost += minute.count
    if lost:
        log.warning("wrong passwords: %d not recorded - %d entries already wait for the upkeep job",
                    lost, MAX_KEYS)


def write(now: datetime) -> int:
    """Write what waits; how many wrong passwords. An account removed while
    they are written (the foreign key's IntegrityError, review DB4): written
    again, once, in a new transaction - which skips the accounts that are gone.
    Should it fail - a busy database (OperationalError) or anything else - it
    all waits again for the next run, and the error is raised."""
    taken = _take()
    if not taken:
        return 0
    try:
        try:
            return _write_all(taken, now)
        except IntegrityError:               # an account removed meanwhile: once more, without it
            return _write_all(taken, now)
    except Exception:                        # deliberate: whatever stopped it, nothing noted is lost (PY3)
        _put_back(taken)
        raise


def _write_all(taken: dict[tuple[str, m.SessionApp, datetime], _Minute], now: datetime) -> int:
    with base.SessionLocal() as db:
        written = _write(db, taken, now)
        db.commit()
    return written


def _write(db, taken: dict[tuple[str, m.SessionApp, datetime], _Minute], now: datetime) -> int:
    e = m.SignInEvent
    exists: dict[str, bool] = {}
    tokens: dict[str, bytes | None] = {}
    latest: dict[str, tuple[datetime, m.SessionApp, _Minute]] = {}
    written = 0
    for (user_id, app, at), minute in taken.items():
        if user_id not in exists:
            exists[user_id] = db.get(m.User, user_id) is not None
        if not exists[user_id]:                  # the account was removed meanwhile
            continue
        minute = _believed(db, minute, tokens)
        row = db.execute(select(e.id).where(e.user_id == user_id, e.app == app, e.kind == K.wrong_password,
                                            e.created_at == at).limit(1)).scalar()
        if row is None:
            db.add(e(user_id=user_id, app=app, kind=K.wrong_password, ua_family=minute.family,
                     ip_prefix=minute.network, count=minute.count, created_at=at))
        else:                                    # ONE row: two processes may each have written one (PY2)
            db.execute(update(e).where(e.id == row).values(count=e.count + minute.count)
                       .execution_options(synchronize_session=False))
        written += minute.count
        if user_id not in latest or at > latest[user_id][0]:
            latest[user_id] = (at, app, minute)
    db.flush()
    for user_id, (at, app, minute) in latest.items():
        _heavy_guessing(db, user_id, at, app, minute, now)
    return written


def _token_digest(db, tenant_id: str) -> bytes | None:
    """The digest of the organisation's portal token - None: no such
    organisation, no token, or unreadable under this server's key."""
    from app.crypto import CryptoError
    try:
        tenant = db.get(m.Tenant, tenant_id)
        token = tenant.portal_service_token if tenant is not None else None
    except CryptoError:
        return None
    return _digest(token) if token else None


def _believed(db, minute: _Minute, tokens: dict[str, bytes | None]) -> _Minute:
    """The minute with the browser and network to record: those its portal
    forwarding claimed when it carried that organisation's portal token (one
    read per organisation per run - `tokens`), else the caller's own (as
    noted: /verify notes no network of its caller's - RS4)."""
    if minute.vouched is None:
        return minute
    family, network, tenant_id, digest = minute.vouched
    if tenant_id not in tokens:
        tokens[tenant_id] = _token_digest(db, tenant_id)
    stored = tokens[tenant_id]
    if stored is not None and hmac.compare_digest(stored, digest):
        return _Minute(minute.count, family, network)
    return _Minute(minute.count, minute.family, minute.network)


def _heavy_guessing(db, user_id: str, at: datetime, app: m.SessionApp, minute: _Minute,
                    now: datetime) -> None:
    """HEAVY wrong passwords on the account in the HEAVY_WINDOW up to its latest
    minute `at` - any app: on the "To review" list, unless it went there within
    HEAVY_EVERY."""
    e = m.SignInEvent
    total = db.execute(select(func.sum(e.count)).where(
        e.user_id == user_id, e.kind == K.wrong_password,
        e.created_at > at - HEAVY_WINDOW, e.created_at <= at)).scalar() or 0
    if total < HEAVY:
        return
    if db.execute(select(e.id).where(e.user_id == user_id, e.kind == K.heavy_guessing,
                                     e.created_at > now - HEAVY_EVERY,
                                     e.created_at <= now + AHEAD).limit(1)).first() is not None:      # N3784
        return
    db.add(e(user_id=user_id, app=app, kind=K.heavy_guessing, ua_family=minute.family,
             ip_prefix=minute.network, count=total, created_at=now, listed_at=now))
