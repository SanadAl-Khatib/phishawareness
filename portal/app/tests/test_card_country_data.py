"""FX64 (the manager's N506 - FX34's card line, N184): the Settings card's answer says this portal's OWN
country-data state - `has_data`, as the daily summary's line knows it (`refresh.has_data()`) - so the
card can say that a saved Alert or Block checks nothing on this portal until data arrives. The portal's
data is its own (`PORTAL_COUNTRY_DATA_DIR`): PhishAwareness having data says nothing of it.

The real route runs; PhishAwareness is the fake of conftest.py.
"""
from __future__ import annotations

from app import countries
from app.tests import test_admin_allow_until as a
from app.tests import test_employee_sign_in_countries as c

mail_env, table, clock, people = c.mail_env, c.table, c.clock, c.people          # their fixtures
CARD = "/api/portal/admin/sign-in-countries"


def test_the_card_says_whether_this_portal_has_country_data(fake_pa, people, monkeypatch):
    c._set("block")
    boss = a._admin(fake_pa)
    assert boss.get(CARD).json().get("has_data") is True                 # the sample table is in use
    monkeypatch.setattr(countries, "_table", None)                        # none loaded here
    assert boss.get(CARD).json().get("has_data") is False


def test_with_the_setting_off_it_is_said_all_the_same(fake_pa, people, monkeypatch):
    """The page decides when it matters (Alert or Block, this install's switch on) - the fact is given
    always."""
    monkeypatch.setattr(countries, "_table", None)
    assert a._admin(fake_pa).get(CARD).json().get("has_data") is False
