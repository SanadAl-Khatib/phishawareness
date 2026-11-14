"""Manage -> Settings: the organisation's trusted countries (Phase 7b,
N185-N187, N196, N209's stored tick).

Who: the organisation's administrators for their own organisation, the super
administrator for any (operators and department viewers neither read nor
change it). A save is the whole setting AND the saver's own authenticator
code (a step-up, as an administrator's reset of two-step sign-in: a session
alone, left open or stolen, cannot turn Block off; a wrong code counts on the
saver's account). Refused with nothing saved and the code not used (409):
Alert or Block without country data (`no_country_data`); the lookup tick
without a lookup service on this server (`no_lookup_service`); an
organisation administrator whose own network is outside the new list
(`own_network_outside` - N187; not for the super administrator, who is not
covered). Every change is on the record with its old and new values, and the
organisation's other active administrators and the super administrator are
emailed who changed it, from what to what (N186) - after the commit.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import countries
from app.accounts import sessions
from app.accounts import trusted_countries as tc
from app.api import schemas as s
from app.api import two_step
from app.api.manage.common import _ADMIN, _audit
from app.api.security import CurrentUser, StepRefused, client_ip, enforce_tenant
from app.config import settings
from app.countries import refresh
from app.db import models as m
from app.db.base import get_db
from app.mail import templates

router = APIRouter()

AT = "sign_in_countries"                   # the step-up's `at` (closed: this route's own)
NO_COUNTRY_DATA = ("This server has no country data yet, so Alert and Block cannot check anything. "
                   "Nothing was saved.")
NO_LOOKUP_SERVICE = ("This server has no lookup service set up, so it cannot also check with one. "
                     "Nothing was saved.")
OWN_NETWORK_OUTSIDE = ("Your own address now is outside the countries you chose: this setting would "
                       "stop you too. Add your country, or save it from inside one of them. "
                       "Nothing was saved.")

_REFUSALS = {
    **s.refusals(401, 404, 503),
    403: {"model": s.ErrorOrStepRefused,
          "description": "Not allowed - or the code is not right (`wrong_code`): nothing was saved."},
    409: {"model": s.SignInCountriesRefusedOut,
          "description": "Nothing was saved, and the code was not used: no country data "
                         "(`no_country_data`), no lookup service on this server (`no_lookup_service`), "
                         "or your own network is outside the new list (`own_network_outside`)."},
    429: {"model": s.ErrorOrStepRefused,
          "description": "Too many attempts from this address (`detail` only) - or too many wrong "
                         "codes for YOUR account (`locked`, with `until`)."},
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _tenant(db: Session, tenant_id: str) -> m.Tenant:
    tenant = db.get(m.Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(404, "tenant not found")
    return tenant


def _out(tenant_id: str, setting: tc.Setting, network: str | None) -> s.SignInCountriesOut:
    where = countries.country_of(network)
    day = refresh.data_date()
    return s.SignInCountriesOut(
        tenant_id=tenant_id, mode=setting.mode,
        countries=[s.CountryOut(code=c, name=countries.name_of(c)) for c in setting.countries],
        time_zone=setting.time_zone, second_source=setting.second_source,
        updated_at=setting.updated_at, updated_by=setting.updated_by,
        your_address=s.YourAddressOut(country=where, name=countries.name_of(where) if where else None),
        data=s.CountryDataOut(has_data=refresh.has_data(), date=day.isoformat() if day else None,
                              is_old=refresh.is_old(_now())),
        install_off=not refresh.enabled(),
        lookup_service=bool(settings.COUNTRY_LOOKUP))


def _told(db: Session, tenant_id: str, saver_id: str) -> list[str]:
    """Who hears of a change (N186): the organisation's other active
    administrators, and the super administrator - never the saver."""
    u = m.User
    admins = db.execute(select(u.email).where(
        u.tenant_id == tenant_id, u.role == m.UserRole.org_admin, u.status == m.UserStatus.active,
        u.id != saver_id).order_by(u.email)).scalars().all()
    supers = db.execute(select(u.email).where(
        u.role == m.UserRole.super_admin, u.status == m.UserStatus.active,
        u.id != saver_id).order_by(u.email)).scalars().all()
    return [*admins, *supers]


@router.get("/sign-in-countries", response_model=s.SignInCountriesOut,
            responses=s.refusals(401, 403, 404))
def get_sign_in_countries(tenant_id: str, request: Request, db: Session = Depends(get_db),
                          user: CurrentUser = Depends(_ADMIN)):
    """The organisation's trusted countries as saved (no row: Off), your own
    network now by the registries' table, the data's state, whether the
    install's switch has turned the check off, and whether this server has
    a lookup service. Administrators only."""
    enforce_tenant(user, tenant_id)
    _tenant(db, tenant_id)
    return _out(tenant_id, tc.stored(db, tenant_id), sessions.ip_prefix(client_ip(request)))


def _refused(detail: str, code: str) -> StepRefused:
    return StepRefused(409, detail, code)


@router.put("/sign-in-countries", response_model=s.SignInCountriesOut, responses=_REFUSALS)
def set_sign_in_countries(tenant_id: str, body: s.SignInCountriesIn, request: Request,
                          db: Session = Depends(get_db), user: CurrentUser = Depends(_ADMIN)):
    """Save the whole setting. `code`: the code YOUR authenticator shows now
    (a wrong one counts on your account). Nothing is saved when it is
    refused (see the module's text); a save that changes nothing writes
    nothing and tells nobody."""
    enforce_tenant(user, tenant_id)
    tenant = _tenant(db, tenant_id)
    network = sessions.ip_prefix(client_ip(request))
    new = tc.Setting(mode=body.mode, countries=tuple(body.countries), time_zone=body.time_zone,
                     second_source=body.second_source)
    if new.on and not refresh.has_data():
        raise _refused(NO_COUNTRY_DATA, "no_country_data")
    if new.second_source and not settings.COUNTRY_LOOKUP:
        raise _refused(NO_LOOKUP_SERVICE, "no_lookup_service")
    if new.on and not user.is_super_admin:
        where = tc.inside(new, network)
        if where == tc.SKIPPED:                            # the data went away meanwhile
            raise _refused(NO_COUNTRY_DATA, "no_country_data")
        if where == tc.OUTSIDE:
            raise _refused(OWN_NETWORK_OUTSIDE, "own_network_outside")
    mails = []
    with two_step.short_wait(db):                          # a busy database: 503, nothing done
        sessions.lock_person(db, user.id)                  # the saver's row first (sessions' order),
        db.execute(select(m.Tenant.id).where(m.Tenant.id == tenant_id).with_for_update())   # then the org's
        refusal, _ = two_step.step_up(db, user, body.code, AT, organisation=tenant_id)
        if refusal is None:
            old = tc.stored(db, tenant_id)
            if old != new:
                row = db.get(m.SignInCountries, tenant_id)
                if row is None:
                    row = m.SignInCountries(tenant_id=tenant_id)
                    db.add(row)
                row.mode = m.CountryMode(new.mode)
                row.countries = list(new.countries)
                row.time_zone = new.time_zone
                row.second_source = new.second_source
                row.updated_at = _now()
                row.updated_by = user.email
                _audit(db, tenant_id, user.email, "update_sign_in_countries",
                       {"old": old.as_record(), "new": new.as_record()})
                mails = [templates.sign_in_countries_changed(
                    to, org_name=tenant.name, by=user.email, before=tc.describe(old), now=tc.describe(new))
                    for to in _told(db, tenant_id, user.id)]
    db.commit()                                            # a counted miss stays counted
    if refusal is not None:
        raise two_step.refuse(refusal)
    two_step.notify(*mails)
    return _out(tenant_id, tc.stored(db, tenant_id), network)
