"""IPinfo's credit in the employee's emails that say the lookup service's answer (Phase 7b, review FX35;
design call N537; the backend's twin is test_lookup_credit_in_emails.py): plain text - an email carries no
link - on its own line right after the "From" that names the service's answer; none where the "From"
names the registries' answer alone. The real sign-in runs; the lookup service is the fake of
test_employee_sign_in_lookup.py (the outermost I/O)."""
from __future__ import annotations

import pytest

from app.accounts import sign_in_watch
from app.countries.lookup import NO_COUNTRY
from app.tests import test_employee_sign_in_countries as c
from app.tests import test_employee_sign_in_lookup as lk

mail_env, table, clock = c.mail_env, c.table, c.clock                 # their fixtures
provider, people = lk.provider, lk.people


def test_a_stopped_sign_in_the_service_places_outside_credits_ipinfo(people, provider):
    lk._set("block")
    provider.country = "US"
    r = c._code_step(lk.FR_IP)[2]
    assert (r.status_code, r.json()["code"]) == (403, "needs_approval")
    assert ("From: registered in France (FR); the lookup service places it in United States (US)\n"
            "Credit: IP address data is powered by IPinfo\n") in c._body(c.BLOCKED)


@pytest.mark.parametrize("second", [None, NO_COUNTRY, "FR"])    # no answer, "no country", one that agrees
def test_a_from_that_names_no_answer_of_the_service_carries_no_credit(second):
    assert sign_in_watch.from_facts("FR", second) == [("From", "France (FR)")]


def test_the_registries_answer_alone_carries_no_credit(people, provider):
    lk._set("block", second=False)
    r = c._code_step(lk.US_IP)[2]
    assert (r.status_code, r.json()["code"]) == (403, "needs_approval")
    body = c._body(c.BLOCKED)
    assert "From: United States (US)\n" in body and "IPinfo" not in body
