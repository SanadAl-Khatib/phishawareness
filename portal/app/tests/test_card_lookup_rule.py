"""FX75 (the re-review's RF4 + RF5 - FX4, N495): the Settings card's answer gives the lookup service's
remembered answer for the viewer's address only while the check is on here - the copy Alert or Block and
this install's switch on - ticked and with a service here (`trusted_countries.effective`), N495's rule:
with the switch off, or Off, the portal asks nothing, and no answer of it is said.

The real route runs; PhishAwareness is the fake of conftest.py.
"""
from __future__ import annotations

import pytest

from app.config import settings
from app.tests import test_admin_sign_in_countries_view as v
from app.tests import test_employee_session_countries as s
from app.tests import test_employee_sign_in_countries as c

mail_env, table, clock, people = c.mail_env, c.table, c.clock, c.people          # their fixtures
service = s.service


@pytest.mark.parametrize("mode, switch, said", [("alert", "on", "FR"), ("block", "off", None),
                                                ("off", "on", None)])
def test_the_remembered_answer_only_while_the_check_is_on_here(fake_pa, people, table, service, monkeypatch,
                                                                mode, switch, said):
    v._keep({"mode": mode, "countries": [] if mode == "off" else ["FR"], "time_zone": "Europe/Paris",
             "second_source": True})
    monkeypatch.setattr(settings, "SIGN_IN_COUNTRIES", switch)
    s._remember(s.FR_NET, "FR")
    assert v._admin(fake_pa).get(v.VIEW).json()["your_address"]["second"] == said
