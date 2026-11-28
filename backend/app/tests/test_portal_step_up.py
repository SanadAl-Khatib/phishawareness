"""Phase 6c step 5 (P2): the portal asks here before an administrator changes
an employee's two-step sign-in (a reset - Phase 6 Gate 1 Q6: the acting admin
re-enters their own code). The portal has no copy of an administrator's key,
so the code is checked HERE, on the admin's own account: each code once, a
miss counted on that account (the escalating lock), refused on the record -
with whom the portal says it was about. Bearer = the portal admin session's
token, which only the portal server holds; outside the per-address budget
(all of an organisation's admins reach it from the portal's one address - G55).
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.accounts import mfa
from app.api import ratelimit
from app.config import settings
from app.db import models as m
from app.main import app
from app.tests.accounts import code_for, make_user, recovery_codes_for, sign_in

VERIFY = "/api/v1/auth/verify"
STEP_UP = "/api/v1/auth/portal-session/step-up"
ANN = "ann@acme.test"


@pytest.fixture
def tid(fresh_db):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Acme")
        s.add(tenant)
        s.commit()
        return tenant.id


@pytest.fixture
def portal(fresh_db):
    """The portal SERVER calling the backend (no browser cookies involved)."""
    return TestClient(app)


def _admin_session(portal, tid):
    """An org admin signed in to the portal: (the admin, the Bearer header)."""
    admin = make_user(tid, "org_admin")
    r = portal.post(VERIFY, data={"username": admin["email"], "password": admin["password"],
                                  "code": code_for(admin["totp_secret"])})
    assert r.status_code == 200, r.text
    return admin, {"Authorization": f"Bearer {r.json()['session_token']}"}


def _ask(portal, h, code, at="reset_two_step", employee=ANN):
    return portal.post(STEP_UP, json={"code": code, "at": at, "employee": employee}, headers=h)


def _failed_count(user):
    with base.SessionLocal() as s:
        return s.query(m.UserTotp).filter_by(user_id=user["id"]).one().failed_count


def _refused(user):
    with base.SessionLocal() as s:
        return [r.detail for r in s.query(m.AuditLog).filter_by(actor=user["email"],
                                                                action="step_up_refused")]


def test_the_admins_own_code_passes_once(portal, tid):
    admin, h = _admin_session(portal, tid)
    code = code_for(admin["totp_secret"])
    r = _ask(portal, h, code)
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    again = _ask(portal, h, code)                        # each code works once
    assert (again.status_code, again.json()["code"]) == (403, "wrong_code")


def test_a_wrong_code_is_counted_on_the_admin_and_on_the_record(portal, tid):
    admin, h = _admin_session(portal, tid)
    r = _ask(portal, h, "000000")
    assert (r.status_code, r.json()["code"]) == (403, "wrong_code")
    assert _failed_count(admin) == 1
    assert _refused(admin) == [{"at": "portal_reset_two_step", "employee": ANN}]


def test_a_recovery_code_is_no_step_up(portal, tid):
    admin, h = _admin_session(portal, tid)
    codes = recovery_codes_for(admin)
    r = _ask(portal, h, codes[0])
    assert (r.status_code, r.json()["code"]) == (403, "wrong_code")
    with base.SessionLocal() as s:
        assert mfa.recovery_codes_left(s, admin["id"]) == 10          # it stays unused


def test_a_locked_admin_is_told_until_when(portal, tid):
    admin, h = _admin_session(portal, tid)
    with base.SessionLocal() as s:
        row = s.query(m.UserTotp).filter_by(user_id=admin["id"]).one()
        row.locked_until = datetime.now(timezone.utc) + timedelta(minutes=10)
        s.commit()
    r = _ask(portal, h, code_for(admin["totp_secret"]))
    assert (r.status_code, r.json()["code"]) == (429, "locked")
    assert 500 < int(r.headers["Retry-After"]) <= 600


@pytest.mark.usefixtures("dev_mail")                 # its sign-ins' notices: the test's own outbox (FX115)
def test_only_a_live_portal_admin_session_may_ask(portal, tid):
    admin, h = _admin_session(portal, tid)
    assert portal.post(STEP_UP, json={"code": "123456", "at": "reset_two_step"}).status_code == 401
    console = sign_in(TestClient(app), admin["email"], admin["password"]).cookies
    token = console.get("pa_session") or console.get("__Host-pa_session")
    r = portal.post(STEP_UP, json={"code": "123456", "at": "reset_two_step"},
                    headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401                          # a console session is not one
    portal.post("/api/v1/auth/portal-session/logout", headers=h)
    assert _ask(portal, h, code_for(admin["totp_secret"])).status_code == 401


def test_a_change_of_the_portals_connection_is_asked_for_too(portal, tid):
    """P10 (6c review S1): before the portal's PhishAwareness connection
    changes - admin sign-in goes where it points - the admin's own code, on
    the record as what it was for (no employee)."""
    admin, h = _admin_session(portal, tid)
    r = _ask(portal, h, "000000", at="connection", employee=None)
    assert (r.status_code, r.json()["code"]) == (403, "wrong_code")
    assert _refused(admin) == [{"at": "portal_connection", "employee": None}]
    ok = _ask(portal, h, code_for(admin["totp_secret"]), at="connection", employee=None)
    assert ok.status_code == 200 and ok.json() == {"status": "ok"}


def test_the_portal_names_what_the_code_is_for(portal, tid):
    _, h = _admin_session(portal, tid)
    assert _ask(portal, h, "123456", at="anything").status_code == 422
    assert _ask(portal, h, "1" * 65).status_code == 422
    assert _ask(portal, h, "123456", employee="x" * 201).status_code == 422   # it goes on the record


@pytest.mark.usefixtures("dev_mail")                 # the lock's emails: the test's own outbox (FX115)
def test_the_code_that_locks_the_admin_is_on_the_record_with_the_admins_own_address(portal, tid):
    """Review S3 / PY2 (6c): the lock's record lost the address, the browser and
    the employee the step-up was about - it showed the portal SERVER's request
    (the refused codes before it had them). The admin's portal session holds
    where the admin is (forwarded at /verify, S5): here an address other than
    the portal's own."""
    admin, h = _admin_session(portal, tid)
    with base.SessionLocal() as s:
        session = s.query(m.AuthSession).filter_by(user_id=admin["id"]).one()
        session.ip, session.ua = "203.0.113.9", "Firefox on Windows"
        row = s.query(m.UserTotp).filter_by(user_id=admin["id"]).one()
        row.failed_count, row.failed_since = 9, datetime.now(timezone.utc)
        s.commit()
    assert (_ask(portal, h, "000000").json()["code"]) == "locked"
    with base.SessionLocal() as s:
        lock = s.query(m.AuditLog).filter_by(actor=admin["email"], action="two_step_locked").one()
        assert (lock.ip, lock.user_agent) == ("203.0.113.9", "Firefox on Windows")
        assert lock.detail["employee"] == ANN


def test_outside_the_per_address_budget(portal, tid, monkeypatch):
    """Every admin of the organisation reaches this from the portal's one
    address (G55): the admin's own lock limits the guessing."""
    admin, h = _admin_session(portal, tid)
    ratelimit._reset()
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 2)
    try:
        assert [_ask(portal, h, "000000").status_code for _ in range(5)] == [403] * 5
    finally:
        ratelimit._reset()


def test_going_on_from_a_new_network_is_asked_for_too(portal, tid):
    """N19 for the portal's administrators (Phase 7a): before the portal lets its
    admin's session go on from a network it had not used, the admin's own code -
    on the record as what it was for (no employee)."""
    admin, h = _admin_session(portal, tid)
    r = _ask(portal, h, "000000", at="network", employee=None)
    assert (r.status_code, r.json()["code"]) == (403, "wrong_code")
    assert _refused(admin) == [{"at": "portal_network", "employee": None}]
    ok = _ask(portal, h, code_for(admin["totp_secret"]), at="network", employee=None)
    assert ok.status_code == 200 and ok.json() == {"status": "ok"}


def test_a_lock_while_going_on_from_a_new_network_says_so():
    from app.accounts import sign_in_watch
    words = "going on with a sign-in to the portal's admin pages from a new network"
    assert sign_in_watch._at_words("portal_network") == words
