"""Each entry of the "To review" list says its organisation's time zone (Phase 7b, review FX66's server half;
the manager's call N507): `time_zone` - the organisation's sign-in countries setting's own, as saved (an IANA
name), null when there is none - no setting, a setting with no time zone, an account of no organisation:
then the organisation's days are UTC's, as trusted_countries counts them. Per entry - a super
administrator's list spans organisations - and in every state of the list. The console says an
allowance's last day by it. Only the clock is replaced."""
from __future__ import annotations

from datetime import timedelta

import pytest

import app.db.base as base
from app.accounts import sign_in_watch
from app.db import models as m
from app.tests import test_allow_until as allow
from app.tests.accounts import login, make_user

org = allow.org                         # Northwind: Block, Paris time; Southwind: no setting


def _entry(user, *, reviewed: bool = False) -> str:
    """A stopped sign-in of `user` on the list, an hour old."""
    with base.SessionLocal() as s:
        row = sign_in_watch._event(s, user["id"], m.SessionApp.console, m.SignInEventKind.blocked_country,
                                   session_id=None, family=None, network="3.200.1.0/24",
                                   now=allow.NOW - timedelta(hours=1),
                                   detail={"country": "US", "outside": ["US"]}, listed=True)
        if reviewed:
            row.reviewed_at, row.reviewed_by = allow.NOW, "someone@example.test"
        s.commit()
        return row.id


def _zones(user, state: str) -> dict[str, object]:
    client = allow._browser(allow.FR)
    auth = {"Authorization": f"Bearer {login(client, user)}"}
    r = client.get("/api/v1/review", params={"state": state}, headers=auth)
    assert r.status_code == 200, r.text
    return {e["id"]: e.get("time_zone", "absent") for e in r.json()["entries"]}


def _organisation(name: str, *, time_zone: str | None, setting: bool = True) -> str:
    with base.SessionLocal() as s:
        tenant = m.Tenant(name=name)
        s.add(tenant)
        s.flush()
        if setting:
            s.add(m.SignInCountries(tenant_id=tenant.id, mode=m.CountryMode.alert, countries=["FR"],
                                    time_zone=time_zone))
        s.commit()
        return tenant.id


@pytest.mark.parametrize("state", ["open", "reviewed"])
def test_an_organisation_administrators_entries_say_its_time_zone(org, state):
    entry = _entry(org["amy"], reviewed=state == "reviewed")
    assert _zones(org["boss"], state) == {entry: "Europe/Paris"}


def test_an_allowed_entry_says_it_too(org):
    entry = _entry(org["amy"])
    assert allow._allow(org["boss"], entry, scope="these").status_code == 200
    assert _zones(org["boss"], "allowed") == {entry: "Europe/Paris"}


def test_the_super_administrators_list_says_each_organisations_own(org):
    westwind = _organisation("Westwind", time_zone=None)
    west_admin = make_user(westwind, "org_admin")
    entries = {_entry(org["boss"]): "Europe/Paris",          # an organisation administrator's own entry
               _entry(org["elsewhere"]): None,                 # Southwind: no setting
               _entry(west_admin): None}                       # a setting that names no time zone
    assert _zones(org["root"], "open") == entries
