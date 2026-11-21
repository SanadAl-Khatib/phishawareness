"""What the portal needs for trusted countries (Phase 7b, step 6 item 4: N194,
N191, N193, N213; N12; design calls N342 onward). The portal builds on these
in step 7; an older portal that never sends or reads them works as today.

* GET /api/v1/tenants/{tenant_id}/portal/sign-in-countries, with that
  organisation's own portal token: its setting as saved - mode, countries,
  time zone, the tick - Off with no setting. The portal applies its own
  install switch and its own country data (N196).
* N12's closed list of kinds takes `outside_country` and `blocked_country`,
  with where the network is (`country`, the files'; `second`, the lookup
  service's): the same roster check, throttles and lock as the other kinds;
  the administrators' words for them.
* The portal-session answer carries the admin's active allowances
  (`allowed`): the portal checks its admins' running sessions with them.
* The portal's step-up takes `at` "allow_any": the Activity review's "all
  countries" needs the admin's own code, checked here.
Only the clock and the mail transport are replaced."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.api import routes_portal
from app.config import settings
from app.db import models as m
from app.mail import mailer
from app.main import app
from app.tests import test_portal_security_alerts as alerts
from app.tests import test_portal_step_up as step_up
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import code_for, sent_mail
from app.tests.test_portal_security_alerts import RITA, _alert, _audited
from app.tests.test_sign_in_watch import ALERT, PORTAL_TOKEN, _org

tid, clock, roster = watch.tid, watch.clock, alerts.roster          # their fixtures
portal, acme = step_up.portal, step_up.tid
SETTING = "/api/v1/tenants/{}/portal/sign-in-countries"
OFF = {"mode": "off", "countries": [], "time_zone": None, "second_source": False}


def _setting(tenant_id, token=PORTAL_TOKEN):
    headers = {} if token is None else {"X-Portal-Token": token}
    return TestClient(app).get(SETTING.format(tenant_id), headers=headers)


def _trusts(tenant_id, mode="block", countries=("FR", "DE"), second_source=False):
    with base.SessionLocal() as s:
        s.add(m.SignInCountries(tenant_id=tenant_id, mode=m.CountryMode(mode), countries=list(countries),
                                time_zone="Europe/Paris", second_source=second_source))
        s.commit()


def _bodies(email):
    assert mailer.wait_until_sent()
    return [(x["subject"], x["body"]) for x in reversed(sent_mail(email)) if x["subject"].startswith(ALERT)]


# --- the setting, for the portal (N194) -----------------------------------------------------------------
def test_the_portal_reads_its_organisations_setting(tid):
    assert (_setting(tid).status_code, _setting(tid).json()) == (200, OFF)            # no setting: Off
    _trusts(tid, second_source=True)
    assert _setting(tid).json() == {"mode": "block", "countries": ["FR", "DE"], "time_zone": "Europe/Paris",
                                    "second_source": True}


def test_it_is_the_organisations_setting_whatever_this_servers_switch(tid, monkeypatch):
    """SIGN_IN_COUNTRIES is each app's own (N196): the portal applies its own."""
    _trusts(tid, mode="alert")
    monkeypatch.setattr(settings, "SIGN_IN_COUNTRIES", "off")
    assert _setting(tid).json()["mode"] == "alert"


@pytest.mark.parametrize("token", [None, "a-wrong-token-0123456789abcdef",
                                   "portal-service-token-0123456789abcdeF"])
def test_only_the_organisations_own_token_reads_it(tid, token):
    _trusts(tid)
    r = _setting(tid, token)
    assert r.status_code == 401 and "countries" not in r.text


def test_no_such_organisation(tid):
    assert _setting("no-such-organisation").status_code == 404


# --- N12's two country kinds -----------------------------------------------------------------------------
@pytest.mark.parametrize("kind", ["outside_country", "blocked_country"])
def test_a_country_kind_is_taken_and_told_in_its_own_words(roster, clock, kind):
    people = _org(roster)
    _trusts(roster)
    r = _alert(roster, kind=kind, country="US")
    assert (r.status_code, r.json()) == (200, {"status": "sent", "admins": 2})
    [(subject, body)] = _bodies(people["admin"]["email"])
    assert subject == ALERT + routes_portal.EMPLOYEE_ALERTS[kind]
    assert "From: United States (US)\n" in body
    assert "Trusted countries: France (FR) and Germany (DE)\n" in body
    told = "What to do: if the employee really is there, you can allow it" in body
    assert told == (kind == "blocked_country")
    assert _audited(roster) == [("portal-service", RITA, kind, 2)]
    with base.SessionLocal() as s:
        [row] = s.query(m.AuditLog).filter_by(tenant_id=roster, action=routes_portal.ALERT_ACTION).all()
        assert (row.detail["country"], row.detail["second"]) == ("US", None)


def test_both_answers_are_said_when_they_differ(roster, clock):
    people = _org(roster)
    _trusts(roster)
    assert _alert(roster, kind="blocked_country", country="FR", second="DE").status_code == 200
    [(_, body)] = _bodies(people["admin"]["email"])
    assert "From: registered in France (FR); the lookup service places it in Germany (DE)\n" in body


def test_an_unknown_country_and_no_setting_left_are_said_plainly(roster, clock):
    people = _org(roster)
    assert _alert(roster, kind="outside_country", country="unknown").status_code == 200
    [(_, body)] = _bodies(people["admin"]["email"])
    assert "From: an unknown country\n" in body and "Trusted countries" not in body


@pytest.mark.parametrize("extra", [
    {"kind": "outside_country"}, {"kind": "blocked_country", "country": "X1"},
    {"kind": "outside_country", "country": "fr"}, {"kind": "outside_country", "country": "private"},
    {"kind": "blocked_country", "country": "US", "second": "unknown"},
    {"kind": "blocked_country", "country": "US", "second": "X1"},
    {"kind": "copied_device", "country": "US"}, {"kind": "copied_device", "second": "US"},
], ids=["no-country", "not-a-code", "lower-case", "private", "second-unknown", "second-not-a-code",
        "another-kind-with-a-country", "another-kind-with-a-second"])
def test_a_country_that_breaks_a_rule_is_refused_and_nothing_is_sent(roster, clock, extra):
    people = _org(roster)
    r = _alert(roster, **extra)
    assert r.status_code == 422 and "code" not in r.json()          # not the roster's: not given up for
    assert _bodies(people["admin"]["email"]) == [] and _audited(roster) == []


def test_the_country_kinds_keep_the_roster_check_and_the_throttle(roster, clock):
    people = _org(roster)
    r = _alert(roster, kind="blocked_country", country="US", email="stranger@northwind.test")
    assert (r.status_code, r.json()["code"]) == (422, routes_portal.ROSTER_CODE)
    assert _alert(roster, kind="blocked_country", country="US").json()["status"] == "sent"
    again = _alert(roster, kind="blocked_country", country="US").json()
    assert again == {"status": "throttled", "admins": 0, "why": "hour"}              # within the hour
    assert _alert(roster, kind="outside_country", country="US").json()["status"] == "sent"     # its own kind
    assert len(_bodies(people["admin"]["email"])) == 2


def test_a_country_kind_from_another_place_within_the_hour_is_told(roster, clock):
    """FX2 (the late python review's P1, N423 (a)): the portal throttles its administrators' alert per
    employee AND country - so N12 keys the country kinds on where the network is, by both sources: a
    second country within the hour reaches the administrators."""
    people = _org(roster)
    _trusts(roster)
    for where in ({"country": "US"}, {"country": "JP"}, {"country": "FR", "second": "US"},
                  {"country": "FR", "second": "JP"}):
        assert _alert(roster, kind="blocked_country", **where).json()["status"] == "sent", where
    assert _alert(roster, kind="blocked_country", country="FR", second="JP").json()["why"] == "hour"
    assert len(_bodies(people["admin"]["email"])) == 4


def test_the_country_kinds_spend_a_day_budget_of_their_own(roster, clock, monkeypatch):
    """FX2 (the late security review's S2, N423 (b), (c)): routine country alerts never spend Q2's five
    rare kinds' budget, and a throttled answer says why - "day" when the budget is spent (nobody was
    told), "hour" when the administrators heard of it within the hour (asked first)."""
    people = _org(roster)
    monkeypatch.setattr(routes_portal, "ALERTS_A_DAY", 3)
    monkeypatch.setattr(routes_portal, "COUNTRY_ALERTS_A_DAY", 2)
    for code in ("US", "JP"):
        assert _alert(roster, kind="outside_country", country=code).json()["status"] == "sent"
    full = {"status": "throttled", "admins": 0, "why": "day"}
    assert _alert(roster, kind="outside_country", country="CA").json() == full
    assert _alert(roster, kind="outside_country", country="JP").json()["why"] == "hour"     # heard of it
    for kind in alerts.KINDS[:3]:                                        # the rare kinds' budget is whole
        assert _alert(roster, kind=kind).json()["status"] == "sent", kind
    assert _alert(roster, kind=alerts.KINDS[3]).json() == full
    assert _alert(roster, kind="outside_country", country="CA").json() == full    # still the countries' day
    clock[0] += timedelta(days=1)
    assert _alert(roster, kind="outside_country", country="CA").json()["status"] == "sent"
    assert len(_bodies(people["admin"]["email"])) == 6


# --- the portal admin's allowances, in the portal-session answer -----------------------------------------
def _allowance(user_id, *, scope=m.AllowanceScope.listed, countries=("US",), until, created, removed=None):
    with base.SessionLocal() as s:
        s.add(m.SignInAllowance(user_id=user_id, scope=scope, countries=None if countries is None else
                                list(countries), until=until, granted_by="boss@acme.test", created_at=created,
                                removed_at=removed))
        s.commit()


def test_the_portal_session_answer_carries_the_admins_active_allowances(portal, acme):
    admin, h = step_up._admin_session(portal, acme)
    answer = portal.get("/api/v1/auth/portal-session", headers=h).json()
    assert answer["allowed"] == []
    now = datetime.fromisoformat(answer["now"].replace("Z", "+00:00"))
    _allowance(admin["id"], until=now + timedelta(days=3), created=now - timedelta(minutes=2))
    _allowance(admin["id"], scope=m.AllowanceScope.any, countries=None, until=now + timedelta(days=5),
               created=now - timedelta(minutes=1))
    _allowance(admin["id"], until=now + timedelta(days=3), created=now, removed=now)          # removed
    _allowance(admin["id"], until=now - timedelta(seconds=1), created=now - timedelta(days=3))  # run out
    allowed = portal.get("/api/v1/auth/portal-session", headers=h).json()["allowed"]
    assert [(a["scope"], a["countries"]) for a in allowed] == [("any", None), ("listed", ["US"])]
    assert set(allowed[0]) == {"scope", "countries", "until"}


# --- the portal's step-up for "all countries" -----------------------------------------------------------
def test_the_portal_asks_for_all_countries_on_the_admins_own_code(portal, acme):
    admin, h = step_up._admin_session(portal, acme)
    r = step_up._ask(portal, h, "000000", at="allow_any")
    assert (r.status_code, r.json()["code"]) == (403, "wrong_code")
    assert step_up._refused(admin) == [{"at": "portal_allow_any", "employee": step_up.ANN}]
    ok = step_up._ask(portal, h, code_for(admin["totp_secret"]), at="allow_any")
    assert (ok.status_code, ok.json()) == (200, {"status": "ok"})


# --- the description ----------------------------------------------------------------------------------
def test_every_new_field_and_value_is_in_the_openapi_description():
    spec = app.openapi()
    schemas = spec["components"]["schemas"]
    assert "/api/v1/tenants/{tenant_id}/portal/sign-in-countries" in spec["paths"]
    assert set(schemas["PortalSignInCountriesOut"]["properties"]) == {"mode", "countries", "time_zone",
                                                                       "second_source"}
    assert "allow_any" in schemas["PortalStepUpIn"]["properties"]["at"]["enum"]
    assert "allow_any" in schemas["PortalStepUpIn"]["description"]
    allowed = schemas["PortalSessionOut"]["properties"]["allowed"]
    assert "allowance" in allowed["description"]
    alert = schemas["SecurityAlertIn"]
    assert {"outside_country", "blocked_country"} <= set(alert["properties"]["kind"]["enum"])
    for field in ("country", "second"):
        assert alert["properties"][field].get("description")


# --- FX3 (the late reviews' S3 and P2, N424): a country's code that the names table does not hold --------
def test_a_code_outside_the_names_table_is_taken_and_said_as_itself(roster, clock):
    people = _org(roster)
    _trusts(roster)
    r = _alert(roster, kind="blocked_country", country="RS", second="QZ")
    assert (r.status_code, r.json()) == (200, {"status": "sent", "admins": 2})
    [(_, body)] = _bodies(people["admin"]["email"])
    assert "From: registered in Serbia (RS); the lookup service places it in QZ\n" in body


def test_kosovo_is_said_by_its_name(roster, clock):
    people = _org(roster)
    assert _alert(roster, kind="outside_country", country="RS", second="XK").status_code == 200
    [(_, body)] = _bodies(people["admin"]["email"])
    assert "From: registered in Serbia (RS); the lookup service places it in Kosovo (XK)\n" in body


def test_every_code_the_files_or_the_lookup_can_give_is_taken_from_the_portal():
    """N424's contract: each code delegated.parse can put in a table, and each lookup._parse can answer,
    is taken by the three models that carry it from the portal - stopped from it, and allowed from it as
    the entry's own."""
    import json
    import string
    from datetime import date

    from pydantic import ValidationError

    from app.api.schemas import PortalAllowedIn, PortalOutsideIn
    from app.countries import lookup, parse
    from app.tests.test_country_verify import SAMPLE
    letters = [a + b for a in string.ascii_uppercase for b in string.ascii_uppercase]
    sample = SAMPLE.read_text(encoding="ascii")
    files = [c for c in letters
             if c in parse(sample.replace("|FR|ipv4|2.0.0.0|", f"|{c}|ipv4|2.0.0.0|").splitlines()).codes]
    asked = [c for c in letters
             if lookup._parse(json.dumps({"ip": "2.1.2.9", "country_code": c}).encode(), "2.1.2.9") == c]
    assert (len(files), len(asked)) == (676 - 3, 676)                     # all but EU, AP and ZZ; all

    def refused(make, codes):
        out = []
        for code in codes:
            try:
                make(code)
            except ValidationError:
                out.append(code)
        return out
    alert = routes_portal.SecurityAlertIn
    assert refused(lambda c: alert(kind="blocked_country", email=RITA, country=c), files) == []
    assert refused(lambda c: alert(kind="blocked_country", email=RITA, country="FR", second=c), asked) == []
    assert refused(lambda c: PortalOutsideIn(network="2.1.2.0/24", country=c), files) == []
    assert refused(lambda c: PortalOutsideIn(network="2.1.2.0/24", country="FR", second=c), asked) == []
    assert refused(lambda c: PortalAllowedIn(
        organisation="acme", employee=RITA, scope="listed", countries=[c, "DE" if c == "FR" else "FR"],
        until=date(2026, 11, 19), stopped_from=[c]), sorted(set(files) | set(asked))) == []
