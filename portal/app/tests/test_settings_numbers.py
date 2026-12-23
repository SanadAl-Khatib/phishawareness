"""The final security review's po-app-11: Settings took any number for the onboarding floor and for the days
before the in-person step. 350 typed for 35 was saved, and PhishAwareness (0 to 100) then refused every floor:
no new hire got one, and only the server log said so. With -1 days everybody who was High or Critical was
flagged at the next sync, a ticket each.

A number outside the range is refused where it is typed. One saved before the check, or set in the
environment, is not used: the portal goes by the next one down (the environment's, then its
own 35 and 30) and says so."""
import logging

import pytest

import app.db as dbm
from app import models as m
from app import remediation as rem
from app.config import settings
from app.tests.accounts import admin_sign_in, make_employee
from app.tests.conftest import auth, set_setting

SETTINGS = "/api/portal/admin/settings"
OUT = {"onboarding_floor": ["350", "-5", "100.1", "1e30", "NaN", "Infinity"],
       "inperson_after_days": ["-1", "3651", "1" + "0" * 30]}


@pytest.fixture(autouse=True)
def _not_said_yet(monkeypatch):
    monkeypatch.setattr(rem, "_out_of_range_said", set(), raising=False)
    monkeypatch.setattr(logging.getLogger("app"), "propagate", True)


def _put(client, field, number: str):
    h = {**auth(admin_sign_in(client)["session"]), "Content-Type": "application/json"}
    return client.put(SETTINGS, headers=h, content='{"%s": %s}' % (field, number))


def _stored():
    with dbm.SessionLocal() as db:
        s = db.query(m.Setting).one()
        return s.onboarding_floor, s.inperson_after_days


@pytest.mark.parametrize("field,number", [(f, n) for f, ns in OUT.items() for n in ns])
def test_a_number_out_of_range_is_refused_and_nothing_changes(client, fake_pa, field, number):
    set_setting(onboarding_floor=40.0, inperson_after_days=20)
    r = _put(client, field, number)
    assert r.status_code == 422, r.text
    assert _stored() == (40.0, 20)


@pytest.mark.parametrize("field,number", [("onboarding_floor", 0), ("onboarding_floor", 35.5),
                                          ("onboarding_floor", 100), ("inperson_after_days", 0),
                                          ("inperson_after_days", 3650)])
def test_the_ends_of_the_range_are_saved(client, fake_pa, field, number):
    r = _put(client, field, str(number))
    assert r.status_code == 200, r.text
    assert r.json()[field] == number


def _in_use():
    with dbm.SessionLocal() as db:
        return rem.onboarding_floor(db), rem.inperson_days(db)


def _lines(caplog):
    return sorted({r.getMessage() for r in caplog.records if "is not used" in r.getMessage()})


def test_a_number_saved_before_the_check_is_not_used(client, fake_pa, monkeypatch, caplog):
    monkeypatch.setattr(settings, "ONBOARDING_FLOOR", 45.0)
    monkeypatch.setattr(settings, "INPERSON_AFTER_DAYS", 12)
    set_setting(onboarding_floor=350.0, inperson_after_days=-1)
    assert _in_use() == (45.0, 12)
    before = len(caplog.records)
    assert _in_use() == (45.0, 12)
    assert len(caplog.records) == before                                    # said once, not at every look
    days, floor = _lines(caplog)
    assert "350" in floor and "45" in floor and "0 to 100" in floor
    assert "-1" in days and "12" in days and "0 to 3650" in days
    # Settings shows the number in use, so the next save puts the stored one right
    shown = client.get(SETTINGS, headers=auth(admin_sign_in(client)["session"])).json()
    assert (shown["onboarding_floor"], shown["inperson_after_days"]) == (45.0, 12)


@pytest.mark.parametrize("floor,days", [(-3.0, -7), (float("nan"), 4000), (float("inf"), 10**30)])
def test_nor_is_one_of_the_environment(client, monkeypatch, caplog, floor, days):
    monkeypatch.setattr(settings, "ONBOARDING_FLOOR", floor)
    monkeypatch.setattr(settings, "INPERSON_AFTER_DAYS", days)
    assert _in_use() == (35.0, 30)
    assert len(_lines(caplog)) == 2


def test_a_new_hire_gets_a_floor_all_the_same(client, fake_pa):
    """The harm of it: every floor refused, no new hire with a baseline."""
    from datetime import datetime, timezone
    set_setting(onboarding_floor=350.0)
    uid = make_employee(fake_pa, "ann@acme.test")
    with dbm.SessionLocal() as db:
        db.get(m.PortalUser, uid).onboarded_at = datetime.now(timezone.utc)
        db.commit()
        rem.sync_all(db)
    assert fake_pa.emps["ann@acme.test"]["risk_floor"] == 35.0


def test_nobody_is_flagged_at_once(client, fake_pa):
    set_setting(inperson_after_days=-1)
    make_employee(fake_pa, "ann@acme.test")
    fake_pa.set_state("ann@acme.test", hrs=92, campaigns=1, engaged=1)
    with dbm.SessionLocal() as db:
        assert "inperson_escalated" not in rem.sync_all(db)["results"][0]["actions"]


def test_the_numbers_of_the_default_install_are_in_range():
    assert rem.FLOOR_RANGE == (0, 100) and rem.DAYS_RANGE == (0, 3650)
