"""An organisation's trusted countries (Phase 7b, N185-N188, N196): the one
module the sign-in checks ask.

- `effective(db, tenant_id)`: the setting that applies now - OFF when the
  organisation has no row, when its mode is off, or when the install's
  switch SIGN_IN_COUNTRIES is off (N196); else its mode, countries, time
  zone and tick (`second_source`, N209).
- `stored(db, tenant_id)`: the row as it was saved (OFF without one) - what
  the setting page shows and changes, whatever the install's switch says.
- `inside(setting, network)`: is a network inside the trusted countries, by
  the registries' table (app/countries)? INSIDE, OUTSIDE or SKIPPED (no
  country data: N184 - the check is skipped, which is NOT inside).
- `end_of_day(time_zone, now)`: the next midnight in the organisation's time
  zone, as a UTC time (N188's "trusted until the end of the day").
- `note_portal_read(db, tenant_id, setting, now)`: the organisation's portal
  read its setting - noted on the row (FX18, N501), for the setting page and
  the daily summary.
A sign-in or a request that reaches the check with no client address while
the setting is on goes on unchecked (N34) - and is said in the log at once,
then about once a day while it lasts (the early review's S2).
"""
from __future__ import annotations

import threading
import zoneinfo
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone
from functools import lru_cache

from sqlalchemy import or_, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import countries
from app.accounts import sessions
from app.countries import lookup, refresh, standing
from app.db import models as m
from app.logging_config import get_logger

log = get_logger(__name__)
MAX_COUNTRIES = 30
NO_ADDRESS_LOG_EVERY = timedelta(days=1)
PORTAL_READ_EVERY = timedelta(minutes=1)    # the portal's read is noted at most this often (FX18, N501)
INSIDE, OUTSIDE, SKIPPED = standing.INSIDE, standing.OUTSIDE, standing.SKIPPED


@dataclass(frozen=True)
class Setting:
    """`mode`: "off" | "alert" | "block"; `countries`: codes, as saved."""
    mode: str = "off"
    countries: tuple[str, ...] = ()
    time_zone: str | None = None
    second_source: bool = False
    updated_at: datetime | None = field(default=None, compare=False)
    updated_by: str | None = field(default=None, compare=False)
    portal_read_at: datetime | None = field(default=None, compare=False)    # its portal's last read (FX18)

    @property
    def on(self) -> bool:
        return self.mode != m.CountryMode.off.value

    def as_record(self) -> dict:
        """The values, for the audit row (old and new)."""
        return {"mode": self.mode, "countries": list(self.countries), "time_zone": self.time_zone,
                "second_source": self.second_source}


OFF = Setting()


def _of(row: m.SignInCountries) -> Setting:
    mode = row.mode.value if hasattr(row.mode, "value") else str(row.mode)
    return Setting(mode=mode, countries=tuple(row.countries or ()), time_zone=row.time_zone,
                   second_source=bool(row.second_source), updated_at=row.updated_at,
                   updated_by=row.updated_by, portal_read_at=row.portal_read_at)


def stored(db: Session, tenant_id: str) -> Setting:
    """The organisation's saved setting - OFF when it has none (N185)."""
    row = db.get(m.SignInCountries, tenant_id)
    return OFF if row is None else _of(row)


def note_portal_read(db: Session, tenant_id: str, setting: Setting, now: datetime) -> None:
    """The organisation's portal was given `setting` (its proved read - FX18,
    N501): noted on the row when none is noted, when the noted one is over
    PORTAL_READ_EVERY old, or when the setting was saved after it - so the
    first read after a change is always noted. Only the setting as it was
    read: a save committed meanwhile (its `updated_at` changed) leaves the
    note to the next read. Noted at the read's time, never earlier than the
    save it read (another process's clock), and never back (a later note of
    another process stays). No row (OFF): nothing - a read never makes one.
    A side write on the request's own connection (base.side_write), waiting
    at most sessions.TOUCH_WAIT_MS for the database: a busy or failing one is
    logged and skipped - the read never fails or waits longer for it; the
    next read notes it. So is a request whose session has changes of its own
    pending: side_write will not commit them with the note (its
    RuntimeError) - they stay for the caller's own commit (FX102, N625)."""
    saved, read = setting.updated_at, setting.portal_read_at
    if saved is None:
        return
    if read is not None and read >= saved and now - read <= PORTAL_READ_EVERY:
        return
    at = max(now, saved)
    c = m.SignInCountries
    from app.db import base
    try:
        base.side_write(db, lambda conn: conn.execute(
            update(c).where(c.tenant_id == tenant_id, c.updated_at == saved,
                            or_(c.portal_read_at.is_(None), c.portal_read_at < at))
            .values(portal_read_at=at)), sessions.TOUCH_WAIT_MS)
    except SQLAlchemyError as exc:
        log.warning("sign-in countries: the portal's read of organisation %s's setting could not be noted "
                    "(%s: %s) - the read went on; the next one notes it", tenant_id, type(exc).__name__,
                    getattr(exc, "orig", exc))
    except RuntimeError as exc:          # side_write's: the session has changes of its own pending (N625)
        log.warning("sign-in countries: the portal's read of organisation %s's setting could not be noted "
                    "(its request has changes pending: %s) - the read went on; the next one notes it",
                    tenant_id, exc)


def effective(db: Session, tenant_id: str | None) -> Setting:
    """The setting the sign-in checks follow: OFF for no organisation (the
    super administrator, N185), no row, mode off, or the install switched off
    (N196)."""
    if tenant_id is None or not refresh.enabled():
        return OFF
    setting = stored(db, tenant_id)
    return setting if setting.on else OFF


def inside(setting: Setting, network: str | None) -> str:
    """Where `network` (as sessions.ip_prefix gives it) stands against
    `setting`: INSIDE - no address at all (nothing to compare, N34), a
    private network, or a country of the list; OUTSIDE - a country not in
    the list, or one the files do not name (UNKNOWN, N182); SKIPPED - there
    is no country data (N184: the caller skips the check and says so).
    An Off setting has nothing outside it. The registries' files alone: the
    second source's part is app/countries/standing.stand (N205)."""
    return standing.stand(setting.on, setting.countries, network).where


def _now() -> datetime:
    return datetime.now(timezone.utc)


_no_address_lock = threading.Lock()
_no_address: list = [None, 0]          # [when last said, how many since] (S2)


def _unchecked(tenant_id: str | None) -> None:
    """S2: no client address while the setting is on - said at once, then
    about once a day, with how many were left out: this server may see no
    client addresses at all (a Unix socket, a proxy it does not trust)."""
    now = _now()
    with _no_address_lock:
        when, since = _no_address
        if when is not None and now - when < NO_ADDRESS_LOG_EVERY:
            _no_address[1] += 1
            return
        _no_address[:] = [now, 0]
    more = f" - {since} more since the last such line" if since else ""
    log.warning("sign-in countries: a sign-in or a request of organisation %s came with no client address "
                "while Alert or Block is on - it was not checked by country (does this server see client "
                "addresses? check FORWARDED_ALLOW_IPS)%s", tenant_id, more)


def where_now(db: Session, tenant_id: str | None, network: str | None) -> tuple[Setting, standing.Standing]:
    """(the setting that applies, where `network` stands against it NOW) - by
    the files, and, with the lookup ticked, by its REMEMBERED answer (N205):
    it never waits and sends no question. THE one place a request or a
    sign-in asks (step 5's running sessions, routes_auth._countries). Off:
    INSIDE with nothing to ask."""
    setting = effective(db, tenant_id)
    if not setting.on:
        return setting, standing.Standing(INSIDE)
    if not network:
        _unchecked(tenant_id)
    answer = lookup.remembered(network, db=db) if setting.second_source else None
    return setting, standing.stand(True, setting.countries, network, second_source=setting.second_source,
                                   available=lookup.available(), answer=answer)


def outside_now(db: Session, tenant_id: str | None, network: str | None) -> bool:
    """Is `network` outside the organisation's trusted countries NOW (where_now)?
    Off, no data, no address: False."""
    return where_now(db, tenant_id, network)[1].where == OUTSIDE


def covered(db: Session, user_id: str, outside, now: datetime) -> bool:
    """Does an active allowance of the person let a sign-in from outside
    through Block (N212)? Active = not removed, `until` still to come; it
    covers when its scope is "any", or its list holds EVERY one of `outside`
    (the countries that were outside - one or two, N205)."""
    a = m.SignInAllowance
    rows = db.execute(select(a.scope, a.countries).where(
        a.user_id == user_id, a.removed_at.is_(None), a.until > now)).all()
    wanted = set(outside)
    return any(m.AllowanceScope(scope) == m.AllowanceScope.any or wanted <= set(listed or ())
               for scope, listed in rows)


def allowances(db: Session, user_id: str, now: datetime) -> list[dict]:
    """The person's active allowances, newest first - scope, countries,
    until: the portal's admins have theirs in the portal-session answer
    (N191, N342)."""
    a = m.SignInAllowance
    rows = db.execute(select(a.scope, a.countries, a.until).where(
        a.user_id == user_id, a.removed_at.is_(None), a.until > now).order_by(a.created_at.desc(), a.id))
    return [{"scope": m.AllowanceScope(scope).value, "countries": listed, "until": until}
            for scope, listed, until in rows]


def names(codes) -> str:
    """"France (FR), Germany (DE) and Jordan (JO)" - as name_of says them."""
    said = [countries.name_of(code) for code in codes]
    if len(said) < 2:
        return "".join(said)
    return ", ".join(said[:-1]) + " and " + said[-1]


def describe(setting: Setting) -> str:
    """The setting in words, for the change email (N186)."""
    if not setting.on:
        return "Off - sign-ins are not checked by country."
    what = ("is let in, and is reported" if setting.mode == m.CountryMode.alert.value
            else "waits for an administrator's approval")
    said = f"{setting.mode.capitalize()} - a sign-in from outside {names(setting.countries)} {what}."
    said += f" Time zone: {setting.time_zone}."
    if setting.second_source:
        said += " Also checked with the lookup service."
    return said


@lru_cache(maxsize=1)
def time_zones() -> frozenset[str]:
    """The IANA names zoneinfo knows here (the tzdata package on Windows)."""
    return frozenset(zoneinfo.available_timezones())


def is_time_zone(name: str | None) -> bool:
    return isinstance(name, str) and name in time_zones()


def end_of_day(time_zone: str, now: datetime) -> datetime:
    """The first moment of the next day in `time_zone` after `now`, in UTC
    (N188, Q2 = A). A day whose midnight does not exist (a clock that jumps
    from 23:59 to 01:00) ends when the jump comes."""
    zone = zoneinfo.ZoneInfo(time_zone)
    local = now.astimezone(zone)
    midnight = datetime.combine(local.date() + timedelta(days=1), time(0), tzinfo=zone)
    return midnight.astimezone(timezone.utc)
