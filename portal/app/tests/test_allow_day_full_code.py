"""FX46 with the re-review's RF2 (Phase 7b): "Allow until"'s refusal for a full day of wider allowances
(FX1's 429) comes AFTER the administrator's own code was checked - and used - at PhishAwareness when they
chose All countries; it said nothing of the code, and carried no `code` the page could tell from the rate
limiter's 429 (also bare). Now it carries `code` "day_full", and with All countries its own sentence says
the code was used and asks for a new one, as the 503s of that scope do (`ALLOW_UNAVAILABLE_CODE`,
`ALLOW_BUSY_CODE`). The page then empties the field.

The real route runs; PhishAwareness is the fake of conftest.py.
"""
from __future__ import annotations

import pytest

from app import pa_client as pa
from app import routes_admin
from app.tests import test_admin_allow_until as a
from app.tests import test_employee_sign_in_countries as c

mail_env, table, clock, people = c.mail_env, c.table, c.clock, c.people          # their fixtures


@pytest.mark.parametrize("scope", ["any", "chosen"])
def test_a_full_day_of_wider_allowances_is_refused_with_its_own_code(fake_pa, people, scope):
    entry = a._blocked()
    boss = a._admin(fake_pa)
    fake_pa.allowed_refusal = pa.PAError("full", status=429, code=pa.DAY_FULL)
    body = {"countries": ["US", "JP"]} if scope == "chosen" else {"code": "123456"}
    r = a._allow(boss, entry, scope=scope, **body)
    # was: no code - the rate limiter's shape
    assert (r.status_code, r.json().get("code")) == (429, "day_full")
    said = routes_admin.ALLOW_DAY_FULL_CODE if scope == "any" else routes_admin.ALLOW_DAY_FULL
    assert r.json() == {"detail": said, "code": "day_full"}
    assert a._allowances() == []


def test_with_all_countries_the_code_was_used_first_and_the_sentence_says_so(fake_pa, people):
    entry = a._blocked()
    boss = a._admin(fake_pa)
    fake_pa.allowed_refusal = pa.PAError("full", status=429, code=pa.DAY_FULL)
    r = a._allow(boss, entry, scope="any", code="123456")
    checked = ([s[1] for s in fake_pa.step_ups], fake_pa.step_up_ats)
    assert checked == (["123456"], ["allow_any"])                              # checked first
    said = r.json()["detail"]
    assert "a new code - the one you typed has been used" in said               # was: no word of the code
    assert said == routes_admin.ALLOW_DAY_FULL_CODE and "code" not in routes_admin.ALLOW_DAY_FULL
