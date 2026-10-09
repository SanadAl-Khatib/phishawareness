"""The portal admin's sign-in, checked here (Phase 6a-1 task 8; Gate 1 Q5 A).

The portal never signs anyone in to the CONSOLE: POST /api/v1/auth/verify
checks the password exactly as the console's sign-in does (same answer,
same cost) and starts a PORTAL ADMIN session - so every revocation here (a
reset, a role change, a removal) reaches the portal too, and the console
session (newest wins per app) is never touched. The portal re-checks that
session with its own token (GET /api/v1/auth/portal-session) and ends it
with POST /api/v1/auth/portal-session/logout.
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.db.base as base
from app.accounts import sessions
from app.api import ratelimit, security
from app.config import settings
from app.db import models as m
from app.main import app
from app.tests.accounts import make_user

VERIFY = "/api/v1/auth/verify"
CHECK, END = "/api/v1/auth/portal-session", "/api/v1/auth/portal-session/logout"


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


@pytest.fixture
def clock(monkeypatch):
    now = [datetime(2026, 10, 8, 9, 0, tzinfo=timezone.utc)]
    monkeypatch.setattr(sessions, "_now", lambda: now[0])
    return now


def _z(at):
    """A time as the API sends it (Pydantic: ISO 8601, UTC as "Z" - review FX21)."""
    return at.isoformat().replace("+00:00", "Z")


def _verify(portal, user, password=None):
    return portal.post(VERIFY, data={"username": user["email"],
                                     "password": password or user["password"]})


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


def _apps(user):
    with base.engine.connect() as c:
        return sorted((r.app, r.revoked_reason or "live") for r in c.execute(text(
            "SELECT app, revoked_reason FROM auth_sessions WHERE user_id = :u"),
            {"u": user["id"]}))


def test_verify_starts_a_portal_admin_session_and_no_console_session(portal, tid, clock):
    admin = make_user(tid, "org_admin")
    console = TestClient(app)
    console.post("/api/v1/auth/login", data={"username": admin["email"],
                                             "password": admin["password"]})
    r = _verify(portal, admin)
    assert r.status_code == 200
    body = r.json()
    token = body.pop("session_token")
    assert token.startswith("pas_")
    assert body == {"user_id": admin["id"], "email": admin["email"], "role": "org_admin",
                    "tenant_id": tid, "department_scope": None,
                    "signed_in_until": _z(clock[0] + timedelta(hours=8))}
    assert not r.cookies                                  # nothing for a browser
    assert _apps(admin) == [("console", "live"), ("portal_admin", "live")]
    assert console.get(f"/api/v1/tenants/{tid}/dashboard/summary").status_code == 200


def test_a_portal_admin_token_opens_nothing_in_the_console(portal, tid):
    admin = make_user(tid, "org_admin")
    token = _verify(portal, admin).json()["session_token"]
    r = TestClient(app).get(f"/api/v1/tenants/{tid}/dashboard/summary", headers=_bearer(token))
    assert (r.status_code, r.json()["code"]) == (401, "signed_out")


def test_a_console_token_is_not_a_portal_admin_session(portal, tid):
    admin = make_user(tid, "org_admin")
    console = TestClient(app).post("/api/v1/auth/login", data={
        "username": admin["email"], "password": admin["password"]}).cookies["pa_session"]
    r = portal.get(CHECK, headers=_bearer(console))
    assert (r.status_code, r.json()["code"]) == (401, "signed_out")


@pytest.mark.parametrize("who", ["wrong password", "unknown", "invited", "disabled", "locked hash"])
def test_every_refusal_is_the_same_answer_at_the_same_cost(portal, tid, monkeypatch, who):
    """As the console's sign-in (audit M14): one password hash and one answer
    whatever is wrong - the portal's anonymous caller learns nothing."""
    user = make_user(tid, "operator")
    with base.SessionLocal() as s:
        if who == "invited":
            s.get(m.User, user["id"]).status = m.UserStatus.invited
        if who == "disabled":
            s.get(m.User, user["id"]).status = m.UserStatus.disabled
        if who == "locked hash":     # active, but its password replaced by a lock (review FX19)
            s.get(m.User, user["id"]).password_hash = "!locked-by-downgrade"
        s.commit()
    if who == "unknown":
        user = {**user, "email": "nobody@acme.test"}
    calls = []
    real = security.hashlib.pbkdf2_hmac

    def counted(*a, **kw):
        calls.append(1)
        return real(*a, **kw)
    monkeypatch.setattr(security.hashlib, "pbkdf2_hmac", counted)
    r = _verify(portal, user, "wrong-" + user["password"] if who == "wrong password" else None)
    assert (r.status_code, r.json(), len(calls)) == (
        401, {"detail": "incorrect email or password"}, 1)
    assert _apps(user) == []


def test_the_portal_rechecks_its_session_and_that_counts_as_activity(portal, tid, clock):
    admin = make_user(tid, "org_admin")
    token = _verify(portal, admin).json()["session_token"]
    start = clock[0]
    clock[0] += timedelta(minutes=29)
    r = portal.get(CHECK, headers=_bearer(token))
    assert r.status_code == 200
    assert r.json() == {"user_id": admin["id"], "email": admin["email"], "role": "org_admin",
                        "tenant_id": tid, "department_scope": None,
                        "signed_in_until": _z(start + timedelta(hours=8)),
                        "idle_until": _z(start + timedelta(minutes=59))}
    clock[0] = start + timedelta(minutes=58)
    assert portal.get(CHECK, headers=_bearer(token)).status_code == 200
    clock[0] = start + timedelta(minutes=58 + 31)
    r = portal.get(CHECK, headers=_bearer(token))
    assert (r.status_code, r.json()["code"]) == (401, "idle")


def test_a_change_here_reaches_the_portal_session(portal, tid):
    """A role change (or reset, or removal) ends the portal admin session too."""
    admin = make_user(tid, "org_admin")
    root = make_user(None, "super_admin")
    token = _verify(portal, admin).json()["session_token"]
    root_token = TestClient(app).post("/api/v1/auth/login", data={
        "username": root["email"], "password": root["password"]}).cookies["pa_session"]
    assert TestClient(app).patch(f"/api/v1/tenants/{tid}/manage/users/{admin['id']}",
                                 headers=_bearer(root_token),
                                 json={"role": "operator"}).status_code == 200
    r = portal.get(CHECK, headers=_bearer(token))
    assert (r.status_code, r.json()["code"]) == (401, "access_changed")


def test_a_disabled_account_is_shut_out_of_the_portal_at_once(portal, tid):
    admin = make_user(tid, "org_admin")
    token = _verify(portal, admin).json()["session_token"]
    with base.SessionLocal() as s:
        s.get(m.User, admin["id"]).status = m.UserStatus.disabled
        s.commit()
    r = portal.get(CHECK, headers=_bearer(token))
    assert (r.status_code, r.json()["code"]) == (401, "removed")


def test_signing_in_to_the_portal_again_ends_only_the_earlier_portal_session(portal, tid):
    admin = make_user(tid, "org_admin")
    first = _verify(portal, admin).json()["session_token"]
    TestClient(app).post("/api/v1/auth/login", data={"username": admin["email"],
                                                     "password": admin["password"]})
    _verify(portal, admin)
    assert portal.get(CHECK, headers=_bearer(first)).json()["code"] == "signed_in_elsewhere"
    assert _apps(admin) == [("console", "live"), ("portal_admin", "live"),
                            ("portal_admin", "signed_in_elsewhere")]


def test_the_portal_signs_its_admin_out_here(portal, tid):
    admin = make_user(tid, "org_admin")
    token = _verify(portal, admin).json()["session_token"]
    assert portal.post(END, headers=_bearer(token)).status_code == 200
    assert portal.get(CHECK, headers=_bearer(token)).json()["code"] == "signed_out"
    assert portal.post(END, headers=_bearer(token)).status_code == 200      # idempotent


def test_verify_shares_the_sign_in_budget(portal, tid, monkeypatch):
    ratelimit._reset()
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 3)
    try:
        codes = [portal.post(VERIFY, data={"username": "x@acme.test", "password": "n"}
                             ).status_code for _ in range(5)]
        assert codes[0] == 401 and 429 in codes
    finally:
        ratelimit._reset()


def test_rechecking_never_spends_the_sign_in_budget(portal, tid, monkeypatch):
    """Every admin's re-check comes from the one portal server: counted
    against the sign-in budget it would lock all of them out."""
    admin = make_user(tid, "org_admin")
    token = _verify(portal, admin).json()["session_token"]
    ratelimit._reset()
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 3)
    try:
        assert {portal.get(CHECK, headers=_bearer(token)).status_code for _ in range(6)} == {200}
    finally:
        ratelimit._reset()
