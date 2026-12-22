"""Manage -> Settings: the organisation's trusted countries (Phase 7b,
N185-N187, N196, N209's stored tick).

Who: the organisation's administrators for their own organisation, the super
administrator for any (operators and department viewers neither read nor
change it). A save is the whole setting AND the saver's own authenticator
code (a step-up, as an administrator's reset of two-step sign-in: a session
alone, left open or stolen, cannot turn Block off; a wrong code counts on the
saver's account). Refused with nothing saved and the code not used (409):
Alert or Block without country data (`no_country_data`); the lookup tick
without a lookup service on this server (`no_lookup_service`); Alert or
Block when the saver's own request came with no client address
(`no_address` - the early review's S2: this server would then check nobody,
for any saver); an organisation administrator whose own network is outside
the new list
(`own_network_outside` - N187; not for the super administrator, who is not
covered) - or, with the lookup ticked, whose own network the lookup service
places outside it (`own_network_outside_lookup`, with its answer - FX33,
N502). Every change is on the record with its old and new values, and the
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
from app.api.manage.common import _ADMIN, _audit, _secrets_set
from app.api.security import CurrentUser, StepRefused, client_ip, enforce_tenant
from app.countries import lookup, refresh, standing
from app.db import models as m
from app.db.base import get_db, give_back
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
OWN_NETWORK_OUTSIDE_LOOKUP = ("The lookup service ({service}) places your own address now in {country}, "
                              "outside the countries you chose: this setting would stop you too. Add "
                              "{country}, or save it from inside one of them. Nothing was saved.")   # FX33
NO_ADDRESS = ("This server cannot see the address your request came from, so Alert and Block would check "
              "nobody. It may be behind a proxy it does not trust: check FORWARDED_ALLOW_IPS. "
              "Nothing was saved.")
NO_ANSWER = ("The lookup service did not answer in time, so your own address was checked with the "
             "registry files only.")                 # the page says "Saved." itself (FX133)
NO_COUNTRY_NAME = "no country"            # the lookup service names none for the network
LOOKUP_WAIT_S = 2                         # a save waits this long at most for the lookup (N209)

_REFUSALS = {
    **s.refusals(401, 404, 503),
    403: {"model": s.ErrorOrStepRefused,
          "description": "Not allowed - or the code is not right (`wrong_code`): nothing was saved."},
    409: {"model": s.SignInCountriesRefusedOut,
          "description": "Nothing was saved, and the code was not used: no country data "
                         "(`no_country_data`), no lookup service on this server (`no_lookup_service`), "
                         "no client address seen on your request (`no_address`: this server would check "
                         "nobody), or your own network is outside the new list (`own_network_outside`) - or, "
                         "with the lookup ticked, the lookup service places it outside "
                         "(`own_network_outside_lookup`, with its answer: `second`, a code, and "
                         "`second_name`)."},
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


def _second_name(answer: str | None) -> str | None:
    if answer is None:
        return None
    return NO_COUNTRY_NAME if answer == lookup.NO_COUNTRY else countries.name_of(answer)


def _out(db: Session, tenant: m.Tenant, setting: tc.Setting, network: str | None,
         warning: str | None = None, changed: bool = False) -> s.SignInCountriesOut:
    """The page's answer. With the tick on, "your address now" gives the
    lookup's answer too - the remembered one only: it never waits (N209).
    The lookup's state is read from the tables every process writes (N208).
    Whether the organisation has a portal token, and when its portal last
    read the setting (FX18, N501). `changed`: true only for a save that
    wrote the setting - and told the other administrators (FX49, N503)."""
    tenant_id = tenant.id
    where = countries.country_of(network)
    second = lookup.remembered(network, db=db) if setting.second_source else None
    has_data, day, is_old = refresh.data_state(_now())      # one read of the table (FX62)
    state = lookup.state(now=_now(), db=db)
    service = state.provider is not None
    [portal_token] = _secrets_set(db, tenant_id, m.Tenant.portal_service_token)     # never decrypted (N3752)
    return s.SignInCountriesOut(
        tenant_id=tenant_id, mode=setting.mode,
        countries=[s.CountryOut(code=c, name=countries.name_of(c)) for c in setting.countries],
        time_zone=setting.time_zone, second_source=setting.second_source,
        updated_at=setting.updated_at, updated_by=setting.updated_by,
        your_address=s.YourAddressOut(country=where, name=countries.name_of(where) if where else None,
                                      second=second, second_name=_second_name(second)),
        data=s.CountryDataOut(has_data=has_data, date=day.isoformat() if day else None, is_old=is_old),
        install_off=not refresh.enabled(),
        install_switch_unknown=refresh.switch_unknown() is not None,
        lookup_service=service, warning=warning, changed=changed,
        lookup=s.LookupStateOut(provider=lookup.NAME, credit=state.credit, credit_url=state.credit_url,
                                service=service, last_answer=state.last_answer,
                                not_asked_yesterday=state.not_asked_yesterday),
        portal_token=portal_token, portal_read_at=setting.portal_read_at)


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
    install's switch has turned the check off, whether this server has a
    lookup service, and the lookup's state (`lookup`: its credit line, its
    last answer, yesterday's questions it could not be asked). The page asks
    the lookup nothing. Administrators only."""
    enforce_tenant(user, tenant_id)
    tenant = _tenant(db, tenant_id)
    return _out(db, tenant, tc.stored(db, tenant_id), sessions.ip_prefix(client_ip(request)))


def _refused(detail: str, code: str, **more) -> StepRefused:
    return StepRefused(409, detail, code, **more)


@router.put("/sign-in-countries", response_model=s.SignInCountriesOut, responses=_REFUSALS)
def set_sign_in_countries(tenant_id: str, body: s.SignInCountriesIn, request: Request,
                          db: Session = Depends(get_db), user: CurrentUser = Depends(_ADMIN)):
    """Save the whole setting. `code`: the code YOUR authenticator shows now
    (a wrong one counts on your account). Nothing is saved when it is
    refused (see the module's text); a save that changes nothing writes
    nothing and tells nobody - its answer says `changed: false` (FX49)."""
    enforce_tenant(user, tenant_id)
    tenant = _tenant(db, tenant_id)
    network = sessions.ip_prefix(client_ip(request))
    new = tc.Setting(mode=body.mode, countries=tuple(body.countries), time_zone=body.time_zone,
                     second_source=body.second_source)
    if new.on and not refresh.has_data():
        raise _refused(NO_COUNTRY_DATA, "no_country_data")
    if new.second_source and not lookup.available():
        raise _refused(NO_LOOKUP_SERVICE, "no_lookup_service")
    if new.on and network is None:                         # S2: every sign-in would go on unchecked (N34)
        raise _refused(NO_ADDRESS, "no_address")
    if new.on and not user.is_super_admin:
        where = tc.inside(new, network)
        if where == tc.SKIPPED:                            # the data went away meanwhile
            raise _refused(NO_COUNTRY_DATA, "no_country_data")
        if where == tc.OUTSIDE:
            raise _refused(OWN_NETWORK_OUTSIDE, "own_network_outside")
    warning = None
    if new.on and new.second_source and not user.is_super_admin:
        warning = _own_network_by_the_lookup(db, new, network, user.id)
    mails, changed = [], False
    with two_step.short_wait(db):                          # a busy database: 503, nothing done
        sessions.lock_person(db, user.id)                  # the saver's row first (sessions' order),
        # then the org's - FOR NO KEY UPDATE, as lock_roster (review DB2): an insert that checks a foreign key
        # to it (an audit row, a new person) does not wait for the save (the database review's D6, N447)
        db.execute(select(m.Tenant.id).where(m.Tenant.id == tenant_id).with_for_update(key_share=True))
        refusal, _ = two_step.step_up(db, user, body.code, AT, organisation=tenant_id)
        if refusal is None:
            old = tc.stored(db, tenant_id)
            if old != new:
                changed = True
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
    return _out(db, tenant, tc.stored(db, tenant_id), network, warning, changed)


def _own_network_by_the_lookup(db: Session, new: tc.Setting, network: str | None, saver: str) -> str | None:
    """N209, N187 with both sources: the files put the saver's own network
    inside; when the lookup is to be asked about it, wait for its answer - at
    most LOOKUP_WAIT_S, BEFORE the save's transaction (no write lock held,
    N207) and with no database connection held (give_back - the database
    review's D3, N444; the save reads again under its locks). Outside by the
    service: refused (409 own_network_outside_lookup - FX33, N502: its own
    code, the service's answer and a sentence that names both, as the page
    shows the files' answer), nothing saved, the code not used. No answer in
    time: saved by the files' answer, with NO_ANSWER for the page. Its "no
    country": no opinion - saved."""
    if not standing.stand(True, new.countries, network, second_source=True, available=lookup.available()).ask:
        return None
    give_back(db)
    answer = lookup.wait(network, LOOKUP_WAIT_S, account=saver, counted=True)   # a save is no sign-in: FX125
    if answer is None:
        return NO_ANSWER
    if standing.stand(True, new.countries, network, second_source=True, available=True,
                      answer=answer).where == standing.OUTSIDE:
        name = _second_name(answer)
        raise _refused(OWN_NETWORK_OUTSIDE_LOOKUP.format(service=lookup.NAME, country=name),
                       "own_network_outside_lookup", second=answer, second_name=name)
    return None
