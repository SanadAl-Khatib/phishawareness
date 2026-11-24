"""FX97 (the front re-review's RF2-9; the manager's N623) - the portal's server: "Allow until"'s refusal when
PhishAwareness refuses to be told of an allowance wider than its entry (its 403, 404 or 422 - FX34,
`_tell_wider`) was a bare 403 - no `code` -, though with All countries the administrator's own code was
checked, and used, at PhishAwareness first (its sentence says so). The page could not tell it from the
refusals that come before the code's check, and kept the code: Allow again was a replay, a wrong code on
the administrator's own lock. Now it carries `code` "not_told" - status 403, the same sentences - and the
page empties the field for it, as for `day_full`.

The real route runs; PhishAwareness is the fake of conftest.py.
"""
from __future__ import annotations

import pytest

from app import pa_client as pa
from app import routes_admin
from app.tests import test_admin_allow_until as a
from app.tests import test_employee_sign_in_countries as c

mail_env, table, clock, people = c.mail_env, c.table, c.clock, c.people          # their fixtures


@pytest.mark.parametrize("refusal", [
    pa.PAError("HTTP 403", status=403,
               detail="This session was not signed in through the organisation's portal."),
    pa.PAError("HTTP 404", status=404, detail="No such organisation."),
    pa.PAError("HTTP 422", status=422, detail="until: a day from today to 30 days on"),
], ids=["its 403", "its 404", "its 422"])
@pytest.mark.parametrize("scope", ["any", "chosen"])
def test_phishawareness_refusing_to_be_told_is_refused_with_its_own_code(fake_pa, people, scope, refusal):
    entry = a._blocked()
    boss = a._admin(fake_pa)
    fake_pa.allowed_refusal = refusal
    body = {"countries": ["US", "JP"]} if scope == "chosen" else {"code": "123456"}
    r = a._allow(boss, entry, scope=scope, **body)
    said = routes_admin.ALLOW_REFUSED_CODE if scope == "any" else routes_admin.ALLOW_REFUSED
    assert r.status_code == 403
    assert r.json() == {"detail": said, "code": "not_told"}           # was: {"detail": said} - no code
    assert a._allowances() == [] and a._entry(entry) == (None, None)           # nothing kept, as before


def test_with_all_countries_the_code_was_used_before_the_refusal(fake_pa, people):
    entry = a._blocked()
    boss = a._admin(fake_pa)
    fake_pa.allowed_refusal = pa.PAError("HTTP 404", status=404, detail="No such organisation.")
    r = a._allow(boss, entry, scope="any", code="123456")
    checked = ([s[1] for s in fake_pa.step_ups], fake_pa.step_up_ats)
    assert checked == (["123456"], ["allow_any"])                              # checked - and used - first
    assert (r.status_code, r.json().get("code")) == (403, "not_told")
    assert "the code you typed has been used" in r.json()["detail"]
