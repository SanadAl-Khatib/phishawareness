"""The organisation's trusted countries at the portal (Phase 7b, N194, N209;
the backend's app/accounts/trusted_countries.py, for the portal): the one
module the portal's country checks ask.

The setting is PhishAwareness's - saved in the console, for the organisation
this portal serves (N83). The upkeep job reads it at every run
(upkeep.read_sign_in_countries) and keeps the answer in the settings row
(`keep`), so it survives a restart and an outage of PhishAwareness: a change
made in the console reaches the portal within one run. Never read, or a
PhishAwareness without it (404): Off.

- `stored(db)`: the copy as it was last read - OFF without one.
- `effective(db)`: the setting the portal's checks follow - OFF when there is
  no copy, its mode is off, or this install's switch PORTAL_SIGN_IN_COUNTRIES
  is off (N196); the tick (`second_source`, N209) only when this portal has a
  lookup service of its own too - else the registries' files alone.
- `where_now(db, network)`: (that setting, where the network stands against it
  NOW) - by the files and, ticked, the lookup's REMEMBERED answer; it never
  waits and sends no question. THE one place an employee's sign-in asks.
- `covered(db, user_id, outside, now)`: does an active allowance of the
  employee let a sign-in from outside through Block (N212)?
- `end_of_day(time_zone, now)`: the next midnight in the organisation's time
  zone, as a UTC time (N188) - UTC when it names none, or one this portal
  does not know.
- `today`, `end_of`, `last_day`: the organisation's days, for "Allow until"
  (routes_admin, N330).
A sign-in that reaches the check with no client address while the setting
is on goes on unchecked (N34) - and is said in the log at once, then about
once a day while it lasts (the early review's S2).
"""
from __future__ import annotations

import logging
import threading
import zoneinfo
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import countries
from app import models as m
from app import remediation as rem
from app.countries import lookup, refresh, standing
from app.timeutil import as_utc

log = logging.getLogger(__name__)
MODES = ("off", "alert", "block")
NO_ADDRESS_LOG_EVERY = timedelta(days=1)
INSIDE, OUTSIDE, SKIPPED = standing.INSIDE, standing.OUTSIDE, standing.SKIPPED


@dataclass(frozen=True)
class Setting:
    """`mode`: "off" | "alert" | "block"; `countries`: codes, as saved."""
    mode: str = "off"
    countries: tuple[str, ...] = ()
    time_zone: str | None = None
    second_source: bool = False

    @property
    def on(self) -> bool:
        return self.mode != "off"


OFF = Setting()


def _of(copy) -> Setting:
    """The copy as a Setting - OFF for none, or for one that is not a setting
    (every answer is checked before it is kept: pa_client.sign_in_countries)."""
    if not isinstance(copy, dict) or copy.get("mode") not in MODES:
        return OFF
    return Setting(mode=copy["mode"], countries=tuple(copy.get("countries") or ()),
                   time_zone=copy.get("time_zone"), second_source=copy.get("second_source") is True)


def stored(db: Session) -> Setting:
    """The organisation's setting as PhishAwareness last answered - OFF when
    it was never read, or PhishAwareness has none (N194). Only the copy's
    column is read - never the service token, which the checks do not use:
    every request reads this, and a token this server cannot decrypt (a new
    PORTAL_ENCRYPTION_KEY) must fail none of them (the database review's D2,
    N443)."""
    copy = db.execute(select(m.Setting.sign_in_countries).where(m.Setting.id == "singleton")).scalar()
    return _of(copy)


def effective(db: Session) -> Setting:
    """The setting the portal's checks follow now: OFF without a copy, with
    mode off, or with this install switched off (N196); the tick only where
    this portal has a lookup service too (N209)."""
    if not refresh.enabled():
        return OFF
    setting = stored(db)
    if not setting.on:
        return OFF
    if setting.second_source and not lookup.available():
        return replace(setting, second_source=False)
    return setting


_no_address_lock = threading.Lock()
_no_address: list = [None, 0]          # [when last said, how many since] (S2)


def _unchecked() -> None:
    """S2: no client address while the setting is on - said at once, then
    about once a day, with how many were left out."""
    now = datetime.now(timezone.utc)
    with _no_address_lock:
        when, since = _no_address
        if when is not None and now - when < NO_ADDRESS_LOG_EVERY:
            _no_address[1] += 1
            return
        _no_address[:] = [now, 0]
    more = f" - {since} more since the last such line" if since else ""
    log.warning("sign-in countries: an employee's sign-in or request came with no client address while Alert "
                "or Block is on - it was not checked by country (does this portal see client addresses? "
                "check FORWARDED_ALLOW_IPS)%s", more)


def where_now(db: Session, network: str | None) -> tuple[Setting, standing.Standing]:
    """(the setting that applies, where `network` stands against it NOW) -
    by the files, and, with the lookup ticked, by its REMEMBERED answer
    (N205): it never waits and sends no question. Off: INSIDE."""
    setting = effective(db)
    if not setting.on:
        return setting, standing.Standing(INSIDE)
    if not network:
        _unchecked()
    answer = lookup.remembered(network, db=db) if setting.second_source else None
    return setting, standing.stand(True, setting.countries, network, second_source=setting.second_source,
                                   available=lookup.available(), answer=answer)


def covered(db: Session, user_id: str, outside, now: datetime) -> bool:
    """Does an active allowance of the employee let a sign-in from outside
    through Block (N212)? Active = not removed, `until` still to come; it
    covers when its scope is "any", or its list holds EVERY one of `outside`
    (the countries that were outside - one or two, N205)."""
    a = m.PortalSignInAllowance
    rows = db.execute(select(a.scope, a.countries).where(
        a.user_id == user_id, a.removed_at.is_(None), a.until > now)).all()
    wanted = set(outside)
    return any(scope == m.ALLOW_ANY or wanted <= set(listed or ()) for scope, listed in rows)


def names(codes) -> str:
    """"France (FR), Germany (DE) and Jordan (JO)" - as name_of says them."""
    said = [countries.name_of(code) for code in codes]
    if len(said) < 2:
        return "".join(said)
    return ", ".join(said[:-1]) + " and " + said[-1]


def _zone(name: str | None) -> zoneinfo.ZoneInfo | timezone:
    """The organisation's time zone - UTC when it names none, or one this
    portal's zone data does not know (PhishAwareness checked it against its
    own)."""
    try:
        return zoneinfo.ZoneInfo(name) if name else timezone.utc
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        return timezone.utc


def end_of_day(time_zone: str | None, now: datetime) -> datetime:
    """The first moment of the next day in `time_zone` after `now`, in UTC
    (N188, Q2 = A)."""
    zone = _zone(time_zone)
    local = now.astimezone(zone)
    midnight = datetime.combine(local.date() + timedelta(days=1), time(0), tzinfo=zone)
    return midnight.astimezone(timezone.utc)


def today(time_zone: str | None, now: datetime) -> date:
    """The organisation's date at `now` ("Allow until" counts its days, N330)."""
    return now.astimezone(_zone(time_zone)).date()


def end_of(time_zone: str | None, day: date) -> datetime:
    """The end of the organisation's `day` - the next midnight there, in UTC:
    an allowance "until 19 November" lasts to the end of it (N330, N188)."""
    return end_of_day(time_zone, datetime.combine(day, time(12), tzinfo=_zone(time_zone)))


def last_day(time_zone: str | None, until: datetime) -> date:
    """The organisation's day an allowance lasts to the end of: its `until`
    is the next midnight there (N330)."""
    return (as_utc(until) - timedelta(microseconds=1)).astimezone(_zone(time_zone)).date()


def keep(db: Session, answer: dict | None, now: datetime) -> None:
    """Keep PhishAwareness's answer (checked: pa_client.sign_in_countries) as
    the copy, and when it came - None: it has no such setting (Off). A read
    that worked ends a 404 (gone)."""
    row = rem.ensure_setting(db)
    row.sign_in_countries = None if answer is None else dict(answer)
    row.sign_in_countries_at = now
    row.sign_in_countries_gone_at = None
    db.commit()


def gone(db: Session, now: datetime, after: timedelta) -> tuple[datetime, bool]:
    """PhishAwareness answered, in its own words, that it has no such setting
    (a 404 - one older than the setting, or no such organisation: S5, N426):
    (since when it has said so, is the copy gone now). The copy goes - Off -
    only once it has said so for `after`; until then the copy read last
    stays, as for any other failure (N350). When it was read stays the last
    good read's."""
    row = rem.ensure_setting(db)
    since = as_utc(row.sign_in_countries_gone_at) if row.sign_in_countries_gone_at is not None else None
    if since is None:
        since = row.sign_in_countries_gone_at = now
    dropped = now - since >= after
    if dropped:
        row.sign_in_countries = None
    db.commit()
    return since, dropped
