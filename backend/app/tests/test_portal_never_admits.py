"""What the portal can never admit is refused before the code is looked at
(Phase 6b review FX21 / P1 + C7).

The portal admits PhishAwareness's administrators and operators - a super
admin at any portal, the others at their own organisation's. /auth/verify
used to check - and spend - the code of any account first: a department
viewer (or another organisation's admin) at a portal's admin form had a
recovery code used up, a "used to sign in" notice mailed and a session
started, and only then did the portal refuse. Now such an account is refused
right after its password, with the reason the portal says in its own words
(403 `not_for_the_portal` + `why`): no code is checked, counted or spent, no
session is started, nothing is mailed at once (the owner hears of the right
password later: test_verify_is_never_silent.py). The reason tells a password holder no
more than the portal told after the code - and the console's password step
already confirms a right password.
"""
import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.accounts import mfa
from app.db import models as m
from app.mail import mailer
from app.main import app
from app.tests.accounts import code_for, make_user, recovery_codes_for, sent_mail

VERIFY = "/api/v1/auth/verify"
TOKEN = "portal-service-token-0123456789abcdef"
NOT_HERE = "This account cannot sign in to this portal's admin pages."


@pytest.fixture
def orgs(fresh_db, dev_mail):
    """Two organisations; the first has a portal (its service token)."""
    with base.SessionLocal() as s:
        ours, theirs = m.Tenant(name="Acme", portal_service_token=TOKEN), m.Tenant(name="Globex")
        s.add_all([ours, theirs])
        s.commit()
        return ours.id, theirs.id


def _from_the_portal(tid):
    """A call the organisation's own portal makes (its token proves it)."""
    return {"X-Portal-Token": TOKEN, "X-Portal-Tenant": tid,
            "X-Portal-Client-IP": "198.51.100.23", "X-Portal-Client-UA": "Firefox"}


def _verify(user, code, headers=None, password=None):
    return TestClient(app).post(VERIFY, data={"username": user["email"],
                                              "password": password or user["password"], "code": code},
                                headers=headers or {})


def _untouched(user, codes_left=10):
    """No code was used or counted, no session started, nothing mailed."""
    with base.SessionLocal() as s:
        row = s.query(m.UserTotp).filter_by(user_id=user["id"]).one_or_none()
        assert row is None or (row.last_used_step, row.failed_count) == (None, 0)
        assert mfa.recovery_codes_left(s, user["id"]) == codes_left
        assert s.query(m.AuthSession).filter_by(user_id=user["id"]).count() == 0
        assert s.query(m.AuditLog).filter_by(actor=user["email"]).count() == 0
    assert mailer.wait_until_sent()
    assert sent_mail(user["email"]) == []


@pytest.mark.parametrize("kind", ["recovery code", "app code"])
def test_a_department_viewer_is_refused_before_the_code(orgs, kind):
    viewer = make_user(orgs[0], "dept_viewer")
    codes = recovery_codes_for(viewer)
    code = codes[0] if kind == "recovery code" else code_for(viewer["totp_secret"])
    r = _verify(viewer, code, _from_the_portal(orgs[0]))
    assert (r.status_code, r.json()) == (403, {"detail": NOT_HERE, "code": "not_for_the_portal",
                                               "why": "role"})
    _untouched(viewer)


def test_without_the_portals_proof_a_department_viewer_is_refused_too(orgs):
    viewer = make_user(orgs[0], "dept_viewer")
    recovery_codes_for(viewer)
    r = _verify(viewer, code_for(viewer["totp_secret"]))
    assert (r.status_code, r.json()["why"]) == (403, "role")
    _untouched(viewer)


def test_a_department_viewer_without_an_authenticator_hears_the_same(orgs):
    viewer = make_user(orgs[0], "dept_viewer", two_step=False)   # not "set it up first": it would not help
    r = _verify(viewer, "", _from_the_portal(orgs[0]))
    assert (r.status_code, r.json()["code"], r.json()["why"]) == (403, "not_for_the_portal", "role")


def test_a_wrong_password_is_still_the_one_answer(orgs):
    viewer = make_user(orgs[0], "dept_viewer")
    r = _verify(viewer, code_for(viewer["totp_secret"]), password="Not-The-Password-42")
    assert (r.status_code, r.json()) == (401, {"detail": "incorrect email, password or code"})


@pytest.mark.parametrize("role", ["org_admin", "operator"])
def test_another_organisations_account_is_refused_at_this_portal(orgs, role):
    stranger = make_user(orgs[1], role)
    recovery_codes_for(stranger)
    r = _verify(stranger, code_for(stranger["totp_secret"]), _from_the_portal(orgs[0]))
    assert (r.status_code, r.json()) == (403, {"detail": NOT_HERE, "code": "not_for_the_portal",
                                               "why": "other_organisation"})
    _untouched(stranger)


@pytest.mark.parametrize("who", ["our operator", "our admin", "a super admin"])
def test_who_the_portal_admits_still_signs_in(orgs, who):
    user = {"our operator": lambda: make_user(orgs[0], "operator"),
            "our admin": lambda: make_user(orgs[0], "org_admin"),
            "a super admin": lambda: make_user(None, "super_admin")}[who]()
    r = _verify(user, code_for(user["totp_secret"]), _from_the_portal(orgs[0]))
    assert r.status_code == 200 and r.json()["session_token"]


def test_without_the_portals_proof_the_organisation_is_the_portals_to_judge(orgs):
    """A call that does not prove which portal makes it (an older portal):
    the portal compares the organisation itself, as before."""
    stranger = make_user(orgs[1], "org_admin")
    r = _verify(stranger, code_for(stranger["totp_secret"]))
    assert r.status_code == 200


def test_the_api_description_says_so():
    spec = app.openapi()
    refused = spec["paths"][VERIFY]["post"]["responses"]["403"]
    assert "not_for_the_portal" in refused["description"]
    schema = spec["components"]["schemas"]["StepRefusedOut"]
    assert "not_for_the_portal" in schema["properties"]["code"]["enum"]
    assert "why" in schema["properties"]
