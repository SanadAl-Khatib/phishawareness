"""Phase 9c, S4 (PLAN_PHASE9C_BUILD.md section 3; SR-02): security.require_roles_quiet - require_roles without
counting as activity, for the pages that poll (R9's live trace, C2's run explanation). Built on
_authenticate(..., touch=False), the rule of get_session_user (asking "am I still signed in?" never keeps a
session alive), with every other check kept: a poll leaves auth_sessions.last_seen_at as it was, so a session
that only polls ends after sessions.IDLE - while the same request through require_roles counts. The roles are
require_roles' own (the super admin always). Checked on routes of a test-only app; and the AI provider
router's check (routes_ai_provider._SUPER_ADMIN) admits the super admin alone."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.db.base as base
from app.accounts import sessions
from app.api import routes_ai_provider
from app.api.security import CurrentUser, require_roles, require_roles_quiet
from app.db import models as m
from app.main import app
from app.tests.accounts import login, make_user

# the console's own answers for an ended session (401 with its code), on routes of this test's own
probe = FastAPI(exception_handlers=app.exception_handlers)


@probe.get("/api/v1/tenants/{tenant_id}/quiet")
def quiet(tenant_id: str, user: CurrentUser = Depends(require_roles_quiet("org_admin", "operator"))):
    return {"role": user.role}


@probe.get("/api/v1/tenants/{tenant_id}/loud")
def loud(tenant_id: str, user: CurrentUser = Depends(require_roles("org_admin", "operator"))):
    return {"role": user.role}


@probe.get("/api/v1/ai-provider/probe")
def super_only(user: CurrentUser = Depends(routes_ai_provider._SUPER_ADMIN)):
    return {"role": user.role}


@pytest.fixture
def tid(fresh_db):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Acme")
        s.add(tenant)
        s.commit()
        return tenant.id


@pytest.fixture
def clock(monkeypatch):
    now = [datetime(2026, 12, 19, 9, 0, tzinfo=timezone.utc)]
    monkeypatch.setattr(sessions, "_now", lambda: now[0])
    return now


def _signed_in(tenant_id, role="operator"):
    account = make_user(tenant_id, role)
    return {"Authorization": f"Bearer {login(TestClient(app), account)}"}, account


def _last_seen(account):
    with base.engine.connect() as c:
        return c.execute(text("SELECT last_seen_at FROM auth_sessions "
                              "WHERE user_id = :u AND stage = 'active'"),
                         {"u": account["id"]}).scalar_one()


def test_a_poll_leaves_the_last_seen_time_as_it_was_and_the_ordinary_check_does_not(tid, clock):
    auth, account = _signed_in(tid)
    before = _last_seen(account)
    clock[0] += timedelta(minutes=5)                    # a touch is due (sessions.TOUCH_EVERY)
    poll = TestClient(probe)
    assert poll.get(f"/api/v1/tenants/{tid}/quiet", headers=auth).json() == {"role": "operator"}
    assert _last_seen(account) == before
    assert poll.get(f"/api/v1/tenants/{tid}/loud", headers=auth).status_code == 200
    assert _last_seen(account) != before                # ... the ordinary check counts: a touch is seen here


def test_a_session_that_only_polls_ends_after_its_idle_time(tid, clock):
    auth, _ = _signed_in(tid)
    start, poll = clock[0], TestClient(probe)
    for minutes in range(5, 30, 5):
        clock[0] = start + timedelta(minutes=minutes)
        assert poll.get(f"/api/v1/tenants/{tid}/quiet", headers=auth).status_code == 200, minutes
    clock[0] = start + sessions.IDLE
    ended = poll.get(f"/api/v1/tenants/{tid}/quiet", headers=auth)
    assert (ended.status_code, ended.json()["code"]) == (401, "idle")


def test_its_roles_are_require_roles_own(tid, clock):
    poll = TestClient(probe)
    viewer, _ = _signed_in(tid, "dept_viewer")
    assert poll.get(f"/api/v1/tenants/{tid}/quiet", headers=viewer).status_code == 403
    admin, _ = _signed_in(tid, "org_admin")
    assert poll.get(f"/api/v1/tenants/{tid}/quiet", headers=admin).json() == {"role": "org_admin"}
    root, _ = _signed_in(None, "super_admin")
    assert poll.get(f"/api/v1/tenants/{tid}/quiet", headers=root).json() == {"role": "super_admin"}
    signed_out = poll.get(f"/api/v1/tenants/{tid}/quiet")
    assert (signed_out.status_code, signed_out.json()["code"]) == (401, "signed_out")


def test_the_ai_providers_check_admits_the_super_admin_alone(tid, clock):
    poll = TestClient(probe)
    for role in ("org_admin", "operator", "dept_viewer"):
        refused = poll.get("/api/v1/ai-provider/probe", headers=_signed_in(tid, role)[0])
        assert refused.status_code == 403, role
    assert poll.get("/api/v1/ai-provider/probe", headers=_signed_in(None, "super_admin")[0]).json() == {
        "role": "super_admin"}
