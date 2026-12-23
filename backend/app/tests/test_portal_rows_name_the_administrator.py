"""An audit row of a portal's administrator names that person's address and browser (the final security
review, be-auth-5; design call N3764).

The portal's server calls for its administrators, so what a request brings - the address, the User-Agent -
is that server's own. The rows of a wrong code and of a lock said the administrator's; two did not: a
recovery code used at the portal's sign-in, and an employee opened to more countries. An investigation by the
audit log looked at the wrong machine.
"""
import pytest

import app.db.base as base
from app.db import models as m
from app.tests import test_country_verify as country
from app.tests import test_portal_allowed as allowed
from app.tests import test_portal_verify as verify
from app.tests.accounts import LOGIN_CODE, make_user, password_step, recovery_codes_for, step_headers

portal, acme, admin = allowed.portal, allowed.acme, allowed.admin         # their fixtures
org, table, clock = country.org, country.table, country.clock
ADMINISTRATOR = ("198.51.100.23", verify.FIREFOX)      # as verify._forwarded says; the caller: "testclient"


def _row(action):
    with base.SessionLocal() as s:
        [row] = s.query(m.AuditLog).filter_by(action=action)
        return (row.ip, row.user_agent), row.session_id, row.detail


def test_a_recovery_code_used_at_the_portals_sign_in(portal, acme, dev_mail):
    user = make_user(acme, "org_admin")
    codes = recovery_codes_for(user)
    verify._portal_token(acme)
    r = portal.post(verify.VERIFY, headers=verify._forwarded(acme),
                    data={"username": user["email"], "password": user["password"], "code": codes[0]})
    assert r.status_code == 200, r.text
    with base.SessionLocal() as s:
        [session] = s.query(m.AuthSession).filter_by(user_id=user["id"])
        assert _row("recovery_code_used") == (ADMINISTRATOR, session.id, {"app": "portal_admin", "left": 9})


def test_one_spent_on_a_sign_in_block_stopped(org):
    """No session is made there: this row alone could say where the code was typed."""
    country._set(org["tid"], "block")
    amy = country._who(org, "amy")
    codes = recovery_codes_for(amy)
    assert country._verify(amy, forwarded=country.US, code=codes[0]).status_code == 403
    assert _row("recovery_code_used") == ((country.US, country.FIREFOX), None,
                                          {"app": "portal_admin", "left": 9, "stopped": True})


def test_an_employee_opened_to_more_countries(portal, acme, admin):
    boss, h = admin
    make_user(acme, "org_admin", email="boss2@acme.test")
    assert allowed._tell(portal, h, acme).status_code == 200
    where, session_id, detail = _row("portal_sign_in_allowed")
    assert (where, detail["employee"]) == (ADMINISTRATOR, allowed.ANN) and session_id


@pytest.mark.parametrize("ua", ["Mozilla/5.0 Gecko/20100101 Firefox/131.0", None])
def test_a_console_sign_in_says_its_own_as_before(acme, dev_mail, ua):
    from fastapi.testclient import TestClient

    from app.main import app
    user = make_user(acme, "org_admin")
    codes = recovery_codes_for(user)
    browser = TestClient(app, client=("203.0.113.9", 50000), headers={"user-agent": ua} if ua else {})
    r = password_step(browser, user["email"], user["password"])
    assert browser.post(LOGIN_CODE, json={"code": codes[0]}, headers=step_headers(r)).status_code == 200
    assert _row("recovery_code_used")[0] == ("203.0.113.9", ua or "testclient")
