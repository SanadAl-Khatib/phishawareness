"""The portal tells of an "Allow until" WIDER than its entry (Phase 7b, step 7 item 5;
design calls N213, N374): POST /api/v1/auth/portal-session/allowed. An administrator
on the portal's Activity review allowed an employee to sign in to the portal from more
countries than the stopped sign-in came from ("any", or a listed country the entry did
not have). The portal does not know the organisation's administrators' addresses
(N83), so it says it here with the giving admin's own portal session token: the giver
is this session's account, never the portal's word. This server words it and tells
the organisation's other active administrators and the active super administrator(s)
- never the giver, never an administrator whose address is the employee's - on the
record first, the emails after the commit. The body is closed: the organisation (an
organisation administrator's own), the employee's address, the scope and its codes,
the last day, the countries the sign-in was stopped from. Only the mail transport is
replaced."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

import app.db.base as base
from app.api import routes_auth
from app.db import models as m
from app.mail import mailer
from app.main import app
from app.tests import test_portal_step_up as step_up
from app.tests.accounts import make_user, sent_mail

portal, acme = step_up.portal, step_up.tid               # their fixtures
ALLOWED = "/api/v1/auth/portal-session/allowed"
ALERT = "PhishAwareness security alert: "
ANN = "ann@acme.test"
UNTIL = datetime.now(timezone.utc).date() + timedelta(days=7)
DAY = f"{UNTIL.day} {UNTIL.strftime('%B %Y')}"
WHAT_TO_DO = ("What to do: if it should not be, remove it: on the portal's admin pages, open Activity - it "
              "is on the employee's stopped sign-in\n")


@pytest.fixture
def admin(portal, acme, dev_mail):
    """An org admin of Acme signed in to the portal: (the admin, the Bearer header)."""
    return step_up._admin_session(portal, acme)


def _body(acme, **change) -> dict:
    return {"organisation": acme, "employee": ANN, "scope": "listed", "countries": ["US", "JP"],
            "until": UNTIL.isoformat(), "stopped_from": ["US"], **change}


def _tell(portal, h, acme, **change):
    return portal.post(ALLOWED, json=_body(acme, **change), headers=h)


def _alerts(email) -> list[tuple[str, str]]:
    assert mailer.wait_until_sent()
    return [(x["subject"], x["body"]) for x in sent_mail(email) if x["subject"].startswith(ALERT)]


def _records() -> list[tuple]:
    with base.SessionLocal() as s:
        return [(r.tenant_id, r.actor, r.detail)
                for r in s.query(m.AuditLog).filter_by(action="portal_sign_in_allowed")]


def _signed_in(portal, user) -> dict:
    r = portal.post(step_up.VERIFY, data={"username": user["email"], "password": user["password"],
                                          "code": step_up.code_for(user["totp_secret"])})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['session_token']}"}


def _defanged(email: str) -> str:
    return email.replace(".", "[.]")


def test_the_other_administrators_hear_who_allowed_whom_from_where(portal, acme, admin):
    boss, h = admin
    make_user(acme, "org_admin", email="boss2@acme.test")
    make_user(None, "super_admin", email="root@example.test")
    r = _tell(portal, h, acme)
    assert (r.status_code, r.json()) == (200, {"status": "ok"})
    for to in ("boss2@acme.test", "root@example.test"):
        [(subject, body)] = _alerts(to)
        assert subject == ALERT + routes_auth.PORTAL_WIDER
        for line in ("Employee: ann@acme[.]test\n", "Organisation: Acme\n",
                     f"Allowed by: {_defanged(boss['email'])}\n",
                     "Allowed from: United States (US) and Japan (JP)\n", f"Until: the end of {DAY}\n",
                     "Stopped from: United States (US)\n", WHAT_TO_DO):
            assert line in body, (line, body)
    assert _alerts(boss["email"]) == []                                       # never the giver
    assert _records() == [(acme, boss["email"], {
        "employee": ANN, "scope": "listed", "countries": ["US", "JP"], "until": UNTIL.isoformat(),
        "stopped_from": ["US"], "admins": 2})]


def test_any_country_is_said_so(portal, acme, admin):
    _, h = admin
    make_user(acme, "org_admin", email="boss2@acme.test")
    assert _tell(portal, h, acme, scope="any", countries=None, stopped_from=["unknown"]).status_code == 200
    [(_, body)] = _alerts("boss2@acme.test")
    assert "Allowed from: any country\n" in body and "Stopped from: an unknown country\n" in body


def test_an_administrator_whose_address_is_the_employees_is_not_told(portal, acme, admin):
    """N333's rule for the portal: that person had the employee's own notice from the portal."""
    _, h = admin
    make_user(acme, "org_admin", email=ANN)
    make_user(acme, "org_admin", email="boss2@acme.test")
    assert _tell(portal, h, acme, employee="  Ann@Acme.test ").status_code == 200
    assert _alerts(ANN) == [] and len(_alerts("boss2@acme.test")) == 1
    assert _records()[0][2]["employee"] == ANN and _records()[0][2]["admins"] == 1


def test_a_super_administrator_names_the_organisation_the_portal_serves(portal, acme, dev_mail):
    boss = make_user(acme, "org_admin", email="boss@acme.test")
    root = make_user(None, "super_admin", email="root@example.test")
    make_user(None, "super_admin", email="root2@example.test")
    assert _tell(portal, _signed_in(portal, root), acme).status_code == 200
    assert len(_alerts(boss["email"])) == 1 and len(_alerts("root2@example.test")) == 1
    assert _alerts(root["email"]) == []
    assert _records()[0][:2] == (acme, root["email"])


def _other_organisation() -> str:
    with base.SessionLocal() as s:
        other = m.Tenant(name="Other")
        s.add(other)
        s.commit()
        return other.id


def test_who_may_say_it(portal, acme, admin):
    _, h = admin
    make_user(acme, "org_admin", email="boss2@acme.test")
    other = _other_organisation()
    assert _tell(portal, h, other).status_code == 403                          # not their organisation
    operator = make_user(acme, "operator")
    assert _tell(portal, _signed_in(portal, operator), acme).status_code == 403
    root = make_user(None, "super_admin", email="root@example.test")
    assert _tell(portal, _signed_in(portal, root), "no-such-organisation").status_code == 404
    assert _records() == [] and _alerts("boss2@acme.test") == []


@pytest.mark.parametrize("token", [None, "pas_not-a-session-token"])
def test_only_a_live_portal_admin_session_may_say_it(portal, acme, admin, token):
    h = {} if token is None else {"Authorization": f"Bearer {token}"}
    assert _tell(portal, h, acme).status_code == 401 and _records() == []


THIRTY_ONE = ["AD", "AE", "AF", "AG", "AI", "AL", "AM", "AO", "AQ", "AR", "AS", "AT", "AU", "AW", "AX", "AZ",
              "BA", "BB", "BD", "BE", "BF", "BG", "BH", "BI", "BJ", "BL", "BM", "BN", "BO", "BQ", "BR"]


@pytest.mark.parametrize("change", [
    {"countries": ["US"]},                                   # not wider than the stopped sign-in
    {"countries": ["US"], "stopped_from": ["US", "FR"]},
    {"scope": "any"},                                        # any with a list
    {"countries": None}, {"countries": []},
    {"countries": ["XX"]}, {"countries": ["us"]}, {"countries": ["unknown"]}, {"countries": ["JP", "JP"]},
    {"countries": THIRTY_ONE},
    {"stopped_from": []}, {"stopped_from": ["XX"]}, {"stopped_from": ["US", "US"]},
    {"stopped_from": ["US", "FR", "DE"]},
    {"employee": "ann"}, {"employee": "ann@acme.test, bob@acme.test"},
    {"employee": "ann@acme.test\nBcc: x@y.z"},
    {"scope": "everywhere", "countries": None},
    {"until": (UNTIL + timedelta(days=25)).isoformat()},     # past today + 31
    {"until": (UNTIL - timedelta(days=9)).isoformat()},      # before yesterday
    {"organisation": ""},
], ids=["within", "within-two", "any-with-a-list", "no-list", "empty", "not-a-code", "lower-case", "unknown",
        "twice", "thirty-one", "stopped-from-none", "stopped-from-not-a-code", "stopped-from-twice",
        "stopped-from-three", "not-an-address", "two-addresses", "a-header", "no-such-scope", "too-late",
        "too-early", "no-organisation"])
def test_what_is_not_the_portals_word_is_refused(portal, acme, admin, change):
    _, h = admin
    make_user(acme, "org_admin", email="boss2@acme.test")
    assert _tell(portal, h, acme, **change).status_code == 422
    assert _records() == [] and _alerts("boss2@acme.test") == []


def test_it_is_in_the_openapi_description():
    spec = app.openapi()
    assert "/api/v1/auth/portal-session/allowed" in spec["paths"]
    assert set(spec["components"]["schemas"]["PortalAllowedIn"]["properties"]) == {
        "organisation", "employee", "scope", "countries", "until", "stopped_from"}
