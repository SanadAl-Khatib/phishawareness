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
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime

from sqlalchemy.orm import Session

from app import models as m
from app import remediation as rem
from app.countries import lookup, refresh

MODES = ("off", "alert", "block")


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
    it was never read, or PhishAwareness has none (N194)."""
    row = db.get(m.Setting, "singleton")
    return OFF if row is None else _of(row.sign_in_countries)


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


def keep(db: Session, answer: dict | None, now: datetime) -> None:
    """Keep PhishAwareness's answer (checked: pa_client.sign_in_countries) as
    the copy, and when it came - None: it has no such setting (Off)."""
    row = rem.ensure_setting(db)
    row.sign_in_countries = None if answer is None else dict(answer)
    row.sign_in_countries_at = now
    db.commit()
