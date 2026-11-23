"""FX22 (Phase 7b review: the silent-failure review's F9; N439; design call
N517): an organisation that ticked "Also check with IPinfo Lite" while the
server has no lookup service left (its key unset, an unknown provider) hears
it in the daily summary - before, nothing was counted and nothing was said,
and the tick still looked on. The backend says it for its own sign-ins (while
its switch leaves its checks on); the portal sends a closed flag,
`no_lookup_service`, for its own, and PhishAwareness words that line. Only
the clock and the mail transport are replaced."""
from __future__ import annotations

import pytest

from app.accounts import upkeep
from app.api import routes_portal
from app.config import settings
from app.mail import templates
from app.main import app
from app.tests import test_portal_review_summary as portal_summary
from app.tests import test_summary_countries as summary
from app.tests.test_portal_review_summary import ONE, _mails, _records, _say

tid, clock, org = summary.tid, summary.clock, summary.org            # Northwind on Block, its administrators
admins = portal_summary.admins
BACKEND_LINE = ("The lookup service is ticked in the sign-in countries setting, but this PhishAwareness "
                "server has none set up: sign-ins are checked with the registry files only. Ask the "
                "server's operator to set it up again (COUNTRY_LOOKUP and its key), or untick it.")
PORTAL_LINE = ("The lookup service is ticked in the sign-in countries setting, but the portal has none set "
               "up: the portal's sign-ins are checked with the registry files only. Ask the operator of "
               "the portal's server to set it up (PORTAL_COUNTRY_LOOKUP and its key).")


@pytest.fixture
def service(monkeypatch):
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP", "ipinfo")
    monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", "test-lookup-token")


# --- the backend's own sign-ins -------------------------------------------------------------------------
def test_a_tick_with_no_lookup_service_is_said(org, clock):
    summary._with_data()
    summary._setting(org["tid"], second_source=True)
    assert upkeep.summarise(clock[0]) == 2
    for who in ("admin", "admin2"):
        [(subject, body)] = summary._mails(org[who])
        assert subject == templates.COUNTRIES_SUBJECT and BACKEND_LINE in body


@pytest.mark.parametrize("how", ["a service", "no tick", "this server's switch off"])
def test_no_line_with_a_service_without_the_tick_or_with_the_switch_off(org, clock, monkeypatch, how):
    summary._with_data()
    summary._setting(org["tid"], second_source=how != "no tick")
    if how == "a service":
        monkeypatch.setattr(settings, "COUNTRY_LOOKUP", "ipinfo")
        monkeypatch.setattr(settings, "COUNTRY_LOOKUP_KEY", "test-lookup-token")
    elif how == "this server's switch off":
        monkeypatch.setattr(settings, "SIGN_IN_COUNTRIES", "off")
    assert upkeep.summarise(clock[0]) == 0


def test_yesterdays_misses_are_said_too(org, clock):
    """The service went today: yesterday's misses still happened."""
    summary._with_data()
    summary._setting(org["tid"], second_source=True)
    summary._not_asked_yesterday(clock[0], 3)
    assert upkeep.summarise(clock[0]) == 2
    [(_, body)] = summary._mails(org["admin"])
    assert body.index(BACKEND_LINE) < body.index(summary.NOT_ASKED_3)


# --- the portal's flag, worded here ---------------------------------------------------------------------
def test_the_portals_flag_is_said_in_its_own_words(admins, clock):
    r = _say(admins, no_lookup_service=True)
    assert (r.status_code, r.json()) == (200, {"status": "sent", "admins": 2})
    [(subject, body)] = _mails(ONE)
    assert subject == templates.PORTAL_COUNTRIES_SUBJECT and PORTAL_LINE in body
    assert _records(admins)[0]["no_lookup_service"] is True


def test_the_flag_goes_with_the_entries(admins, clock):
    assert _say(admins, entries=1, employees=1, no_lookup_service=True).status_code == 200
    [(subject, body)] = _mails(ONE)
    assert subject == templates.PORTAL_REVIEW_SUBJECT and PORTAL_LINE in body


@pytest.mark.parametrize("value", ["yes", 1, None])
def test_the_flag_is_a_flag(admins, clock, value):
    assert _say(admins, no_lookup_service=value).status_code == 422
    assert _records(admins) == []


def test_the_flag_is_in_the_description():
    props = app.openapi()["components"]["schemas"]["PortalSummaryIn"]["properties"]
    assert props["no_lookup_service"]["type"] == "boolean"
    assert routes_portal.PORTAL_NO_LOOKUP_SERVICE == PORTAL_LINE
