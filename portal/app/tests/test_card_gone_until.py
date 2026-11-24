"""FX77 (the re-review's Q2 - FX5, S5, N426; the manager's yes): after PhishAwareness's own 404 for the
setting, the portal goes on with the copy it read last for a day (the upkeep's SETTING_GONE_AFTER), then
it is Off. The card's answer says until when (`gone_until`), so the card can say it - None while no such
404 was heard.

The real route runs; PhishAwareness is the fake of conftest.py.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import app.db as dbm
from app import models as m
from app.tests import test_admin_sign_in_countries_view as v
from app.tests import test_employee_sign_in_countries as c

mail_env, table, clock, people = c.mail_env, c.table, c.clock, c.people          # their fixtures
GONE = datetime(2026, 11, 12, 9, 58, tzinfo=timezone.utc)


def test_the_card_says_until_when_the_copy_stays_after_phishawarenesss_own_404(fake_pa, people):
    v._keep({"mode": "block", "countries": ["FR"], "time_zone": "Europe/Paris", "second_source": False})
    boss = v._admin(fake_pa)
    assert boss.get(v.VIEW).json().get("gone_until", "missing") is None          # no such 404 heard
    with dbm.SessionLocal() as db:
        db.get(m.Setting, "singleton").sign_in_countries_gone_at = GONE
        db.commit()
    seen = boss.get(v.VIEW).json()
    assert seen.get("gone_until") == (GONE + timedelta(days=1)).isoformat()      # the upkeep's day
    assert seen["gone_since"] == GONE.isoformat()
