"""IPinfo's credit in the emails that say the lookup service's answer (Phase 7b, review FX35 - the browser
check's Gate 2 question; design call N537). IPinfo Lite's data is under CC BY-SA 4.0 and must be credited
where its answers are shown: the screens link the credit (the console's IpinfoCredit.jsx, the portal's
list); an email carries no link, so there it is plain text - its own line, right after the "From" that
names the service's answer. A "From" of the registries' answer alone (no service, or one that agrees)
names no answer of IPinfo's and carries none. The portal's own emails: its
test_employee_lookup_credit.py. Only the clock and the mail transport are replaced."""
from __future__ import annotations

import pytest

from app.accounts import sign_in_watch
from app.countries.lookup import NO_COUNTRY
from app.countries.standing import OUTSIDE, Standing
from app.tests import test_outside_country as oc
from app.tests import test_portal_countries as pc
from app.tests import test_portal_security_alerts as alerts
from app.tests import test_sign_in_watch as watch

org, clock = oc.org, oc.clock                                         # the console's Northwind and its clock
tid, n12_clock, roster = watch.tid, watch.clock, alerts.roster         # N12's organisation, clock and roster
CREDIT = "Credit: IP address data is powered by IPinfo\n"
BOTH = "From: registered in France (FR); the lookup service places it in United States (US)\n"


def test_the_owners_notice_and_the_administrators_alert_credit_ipinfo(org):
    oc._write(org["amy"], oc._session(org["amy"]), oc.IN_FR_BY_FILES_US_BY_SERVICE)
    for to in ("amy@northwind.test", "boss@northwind.test"):
        assert BOTH + CREDIT in oc._body(to)


def test_a_stopped_sign_in_credits_ipinfo_too(org):
    oc._write(org["amy"], oc._session(org["amy"]), oc.IN_FR_BY_FILES_US_BY_SERVICE, mode="block")
    for to in ("amy@northwind.test", "boss@northwind.test"):
        assert BOTH + CREDIT in oc._body(to)


@pytest.mark.parametrize("second", [None, NO_COUNTRY, "FR"])    # no answer, "no country", one that agrees
def test_a_from_that_names_no_answer_of_the_service_carries_no_credit(second):
    assert sign_in_watch.from_facts("FR", second) == [("From", "France (FR)")]


def test_the_registries_answer_alone_carries_no_credit(org):
    oc._write(org["amy"], oc._session(org["amy"]), Standing(OUTSIDE, "US", "US", ("US",)))   # it agrees
    for to in ("amy@northwind.test", "boss@northwind.test"):
        body = oc._body(to)
        assert "From: United States (US)\n" in body and "IPinfo" not in body


def test_an_employees_alert_through_phishawareness_credits_ipinfo(roster, n12_clock):
    people = pc._org(roster)
    pc._trusts(roster)
    assert pc._alert(roster, kind="blocked_country", country="FR", second="DE").status_code == 200
    [(_, body)] = pc._bodies(people["admin"]["email"])
    assert "From: registered in France (FR); the lookup service places it in Germany (DE)\n" + CREDIT in body


def test_an_employees_alert_of_the_registries_answer_alone_carries_no_credit(roster, n12_clock):
    people = pc._org(roster)
    pc._trusts(roster)
    assert pc._alert(roster, kind="outside_country", country="US").status_code == 200
    [(_, body)] = pc._bodies(people["admin"]["email"])
    assert "From: United States (US)\n" in body and "IPinfo" not in body
