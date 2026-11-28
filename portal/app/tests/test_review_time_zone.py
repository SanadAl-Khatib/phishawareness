"""FX34's W4 and W6 (Phase 7b's browser check, N469; the React review's Q2): the Activity review says
the organisation's time zone as this portal holds it, so the page counts "Allow until"'s days by the
organisation's own days - as the route checks them (`trusted_countries.today` / `end_of`): the date
field's first and last day, and the day an allowance lasts to the end of. None when the portal's copy
names none - the page then counts in UTC, the server's own rule (`trusted_countries._zone`).

The real route runs; PhishAwareness is the fake of conftest.py.
"""
from __future__ import annotations

import pytest

from app.config import settings
from app.tests import test_admin_allow_until as a
from app.tests import test_employee_sign_in_countries as c

mail_env, table, clock, people = c.mail_env, c.table, c.clock, c.people          # their fixtures


@pytest.mark.parametrize("state", ["open", "reviewed", "allowed"])
def test_the_review_says_the_organisations_time_zone(fake_pa, people, state):
    c._set("block", time_zone="America/New_York")
    answer = a._admin(fake_pa).get(f"{a.REVIEW}?state={state}").json()
    assert answer.get("time_zone") == "America/New_York"
    assert answer["entries"] == []


def test_a_copy_that_names_no_time_zone_says_none(fake_pa, people):
    boss = a._admin(fake_pa)
    never_read = boss.get(a.REVIEW).json()
    assert "time_zone" in never_read and never_read["time_zone"] is None
    c._set("alert", time_zone=None)
    assert boss.get(a.REVIEW).json()["time_zone"] is None


def test_this_installs_switch_off_still_says_the_zone_allow_until_counts_by(fake_pa, people, monkeypatch):
    """`activity_allow` counts the days by the portal's copy (`stored`) whatever this install's switch says -
    so the list says that zone, not the checks' (`effective` - Off, no zone)."""
    c._set("block", time_zone="Asia/Tokyo")
    monkeypatch.setattr(settings, "SIGN_IN_COUNTRIES", "off")
    assert a._admin(fake_pa).get(a.REVIEW).json()["time_zone"] == "Asia/Tokyo"
