"""The tables of trusted countries (Phase 7b, step 3: N185, N188, N191, N198,
N204, N209, N212) on the migrated database: what each holds, what goes with
what, and what the 90-day cleanup deletes - allowances 90 days after they
ended, the lookup's remembered answers after 7 days."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, inspect, select, text

import app.db.base as base
from app.accounts import upkeep
from app.db import models as m
from app.tests.accounts import make_user

NOW = datetime(2026, 11, 14, 9, 0, tzinfo=timezone.utc)
OLD, RECENT = NOW - timedelta(days=91), NOW - timedelta(days=89)


@pytest.fixture
def person(fresh_db):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind")
        s.add(tenant)
        s.commit()
        tid = tenant.id
    return {**make_user(tid, "operator"), "tenant_id": tid}


def _allowance(s, user_id, tag, *, until, removed=None, event_id=None, scope=m.AllowanceScope.listed):
    s.add(m.SignInAllowance(user_id=user_id, scope=scope, countries=["FR"] if scope == "listed" else None,
                            until=until, granted_by=f"admin-{tag}", created_at=until - timedelta(days=7),
                            removed_at=removed, removed_by="admin" if removed else None, event_id=event_id))


def test_the_migration_makes_the_tables_and_the_column(person):
    insp = inspect(base.engine)
    assert {"sign_in_countries", "sign_in_allowances", "network_countries"} <= set(insp.get_table_names())
    assert "trusted_until" in {c["name"] for c in insp.get_columns("devices")}
    assert {c["name"] for c in insp.get_columns("sign_in_countries")} == {
        "tenant_id", "mode", "countries", "time_zone", "second_source", "updated_at", "updated_by",
        "portal_read_at"}                                   # the portal's last read (FX18, b6c7d8e9f0a1)
    assert {c["name"] for c in insp.get_columns("sign_in_allowances")} == {
        "id", "user_id", "scope", "countries", "until", "granted_by", "created_at", "removed_at",
        "removed_by", "event_id"}
    assert {c["name"] for c in insp.get_columns("network_countries")} == {
        "network", "country", "flag", "answered_at"}


def test_a_setting_is_stored_with_the_tick_box_off_by_default(person):
    with base.SessionLocal() as s:
        s.add(m.SignInCountries(tenant_id=person["tenant_id"], mode=m.CountryMode.block,
                                countries=["JO", "FR"], time_zone="Asia/Amman", updated_by="admin@x"))
        s.commit()
    with base.SessionLocal() as s:
        row = s.get(m.SignInCountries, person["tenant_id"])
        assert (row.mode, row.countries, row.time_zone, row.second_source) == (
            m.CountryMode.block, ["JO", "FR"], "Asia/Amman", False)
        assert row.updated_at is not None


def test_an_organisations_setting_goes_with_it(person):
    with base.SessionLocal() as s:
        s.add(m.SignInCountries(tenant_id=person["tenant_id"], mode=m.CountryMode.alert, countries=["JO"],
                                time_zone="UTC"))
        s.commit()
    with base.SessionLocal() as s:
        s.execute(delete(m.User).where(m.User.tenant_id == person["tenant_id"]))
        s.execute(delete(m.AuditLog))
        s.execute(delete(m.Tenant).where(m.Tenant.id == person["tenant_id"]))
        s.commit()
        assert s.scalars(select(m.SignInCountries)).all() == []


def test_an_allowance_outlives_the_review_entry_it_was_given_on(person):
    """Step 6 (N214, N336): the entry stays while its allowance is active -
    Remove is on it; once the allowance has ended the entry goes, and the
    allowance keeps its own 90 days without it."""
    with base.SessionLocal() as s:
        event = m.SignInEvent(user_id=person["id"], app=m.SessionApp.console, kind="blocked_country",
                              created_at=OLD, detail={"country": "FR"})
        s.add(event)
        s.flush()
        _allowance(s, person["id"], "a", until=NOW + timedelta(days=3), event_id=event.id)
        s.commit()
    assert upkeep.cleanup(NOW)["events"] == 0
    assert upkeep.cleanup(NOW + timedelta(days=4))["events"] == 1
    with base.SessionLocal() as s:
        [kept] = s.scalars(select(m.SignInAllowance)).all()
        assert kept.event_id is None and kept.granted_by == "admin-a"


def test_an_account_takes_its_allowances_with_it(person):
    with base.SessionLocal() as s:
        _allowance(s, person["id"], "a", until=NOW + timedelta(days=3))
        s.commit()
        s.execute(delete(m.User).where(m.User.id == person["id"]))
        s.commit()
        assert s.scalars(select(m.SignInAllowance)).all() == []


def test_allowances_go_90_days_after_they_ended(person):
    with base.SessionLocal() as s:
        _allowance(s, person["id"], "run-out-long-ago", until=OLD)
        _allowance(s, person["id"], "removed-long-ago", until=NOW + timedelta(days=3), removed=OLD)
        _allowance(s, person["id"], "run-out-lately", until=RECENT)
        _allowance(s, person["id"], "removed-lately", until=OLD - timedelta(days=1) + timedelta(days=30),
                   removed=RECENT)
        _allowance(s, person["id"], "active", until=NOW + timedelta(days=3), scope=m.AllowanceScope.any)
        s.commit()
    assert upkeep.cleanup(NOW)["allowances"] == 2
    with base.SessionLocal() as s:
        assert sorted(a.granted_by for a in s.scalars(select(m.SignInAllowance))) == [
            "admin-active", "admin-removed-lately", "admin-run-out-lately"]


def test_remembered_lookups_go_after_7_days(person):
    with base.SessionLocal() as s:
        s.add(m.NetworkCountry(network="198.51.100.0/24", country="FR", answered_at=NOW - timedelta(days=8)))
        s.add(m.NetworkCountry(network="203.0.113.0/24", country=None, answered_at=NOW - timedelta(days=6)))
        s.add(m.NetworkCountry(network="2001:db8::/48", country="JO", answered_at=NOW - timedelta(hours=1)))
        s.commit()
    assert upkeep.cleanup(NOW)["networks"] == 1
    with base.SessionLocal() as s:
        assert sorted(n.network for n in s.scalars(select(m.NetworkCountry))) == ["2001:db8::/48",
                                                                                "203.0.113.0/24"]


def test_the_cleanup_of_lookups_works_in_batches(person, monkeypatch):
    monkeypatch.setattr(upkeep, "BATCH", 2)
    with base.SessionLocal() as s:
        for i in range(5):
            s.add(m.NetworkCountry(network=f"198.51.{i}.0/24", country="FR",
                                   answered_at=NOW - timedelta(days=8)))
        s.commit()
    assert upkeep.cleanup(NOW)["networks"] == 5


def test_the_lookups_days_are_a_table_of_their_own(person):
    insp = inspect(base.engine)
    assert {c["name"]: c["nullable"] for c in insp.get_columns("country_lookup_days")} == {
        "day": False, "asked": False, "not_asked": False}
    assert insp.get_pk_constraint("country_lookup_days")["constrained_columns"] == ["day"]
    with base.SessionLocal() as s:                       # the counts start at 0 by the database's own default
        s.execute(text("INSERT INTO country_lookup_days (day) VALUES (:day)"), {"day": NOW.date()})
        s.commit()
        day = m.CountryLookupDay
        assert tuple(s.execute(select(day.asked, day.not_asked)).one()) == (0, 0)


def test_the_lookups_days_go_after_90_days(person, monkeypatch):
    monkeypatch.setattr(upkeep, "BATCH", 2)
    with base.SessionLocal() as s:
        for back in (91, 92, 93, 90, 89, 0):
            s.add(m.CountryLookupDay(day=(NOW - timedelta(days=back)).date(), asked=back, not_asked=1))
        s.commit()
    assert upkeep.cleanup(NOW)["lookup_days"] == 3
    with base.SessionLocal() as s:
        assert sorted(s.scalars(select(m.CountryLookupDay.asked))) == [0, 89, 90]


def test_a_device_keeps_its_day_trust(person):
    until = NOW + timedelta(hours=5)
    with base.SessionLocal() as s:
        s.add(m.Device(user_id=person["id"], app=m.SessionApp.console, cookie_hash="a" * 64,
                       trusted_until=until))
        s.commit()
    with base.SessionLocal() as s:
        assert s.scalars(select(m.Device.trusted_until)).one() == until
