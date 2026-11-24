"""The lookup service's late answer is "late" on the portal too (Phase 7b, W1's server half; N508; the
backend's twin is test_outside_how_late.py): an employee's sign-in the registries' files let in, and the
service's answer that comes after it puts the network outside - its entry's `how` is "late" in both of the
portal's lists, and its event's detail says `"late": true`. The real sign-in runs; the lookup service is the
fake provider of test_employee_sign_in_lookup.py (the outermost I/O)."""
from __future__ import annotations

import threading
import time

import pytest

from app.tests import test_employee_sign_in_countries as c
from app.tests import test_employee_sign_in_lookup as lk
from app.tests.test_employee_outside_how import _lists

mail_env, table, clock = c.mail_env, c.table, c.clock                 # their fixtures
provider, people, late = lk.provider, lk.people, lk.late


@pytest.mark.parametrize(("mode", "kind"), [("block", "blocked_country"), ("alert", "outside_country")])
def test_the_late_answers_entry_is_late(fake_pa, people, provider, late, mode, kind):
    lk._set(mode)
    provider.gate = threading.Event()
    browser, _, r = c._code_step(c.FR_IP)
    assert r.status_code == 200, r.text                              # in by the files
    provider.country = "US"
    provider.gate.set()
    deadline = time.monotonic() + 10
    while not late and time.monotonic() < deadline:
        time.sleep(0.01)
    lk._settle()
    [(_, detail, _, _)] = c._events()
    assert detail.get("late") is True
    # under Block a session on that network is refused from its next request: both lists are read from
    # sign-ins at the office (a private network: nothing to judge)
    office, _, r = c._code_step(c.OFFICE_IP)
    assert r.status_code == 200, r.text
    assert _lists(fake_pa, office, admin_ip=c.OFFICE_IP) == ([(kind, "late")], [(kind, "late")])
