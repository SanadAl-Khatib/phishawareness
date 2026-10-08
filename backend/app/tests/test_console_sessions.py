"""The console's sign-in is a server-side session (Phase 6a-1 task 4; audit
H1; decision "Sessions"): the sign-in starts one, its cookie carries only the
session's token, a state change by cookie needs the CSRF value bound to THAT
session, signing out ends it on the server, an ended session says why
(401 {"detail", "code"}), and the old 12-hour JWTs open nothing any more.
The clock is the sessions module's own (`sessions._now`).
"""
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.db.base as base
from app.accounts import sessions
from app.config import settings
from app.db import models as m
from app.main import app
from app.tests.accounts import make_user

LOGIN, LOGOUT = "/api/v1/auth/login", "/api/v1/auth/logout"
SESSION, KEEPALIVE = "/api/v1/auth/session", "/api/v1/auth/session/keepalive"


@pytest.fixture
def tid(fresh_db):
    s = base.SessionLocal()
    try:
        tenant = m.Tenant(name="Acme")
        s.add(tenant)
        s.commit()
        return tenant.id
    finally:
        s.close()


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


@pytest.fixture
def clock(monkeypatch):
    now = [datetime(2026, 10, 8, 9, 0, tzinfo=timezone.utc)]
    monkeypatch.setattr(sessions, "_now", lambda: now[0])
    return now


def _sign_in(client, user):
    r = client.post(LOGIN, data={"username": user["email"], "password": user["password"]})
    assert r.status_code == 200, r.text
    return r


def _set_cookies(r) -> dict[str, str]:
    """name -> the whole Set-Cookie line, lower-cased."""
    return {line.split("=", 1)[0]: line.lower() for line in r.headers.get_list("set-cookie")}


def _summary(tid):
    return f"/api/v1/tenants/{tid}/dashboard/summary"


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


def _ended(r, code):
    assert r.status_code == 401, r.text
    body = r.json()
    assert set(body) == {"detail", "code"} and body["code"] == code
    assert body["detail"].endswith(".") and len(body["detail"]) > 20
    return body["detail"]


def _rows(sql, **params):
    with base.engine.connect() as c:
        return c.execute(text(sql), params).all()


def test_signing_in_starts_a_server_side_session_kept_only_in_cookies(client, tid, clock):
    user = make_user(tid, "org_admin")
    r = _sign_in(client, user)
    assert r.json() == {"role": "org_admin", "tenant_id": tid, "email": user["email"],
                        "department_scope": None,
                        "signed_in_until": (clock[0] + timedelta(hours=8)).isoformat()}
    token = r.cookies["pa_session"]
    assert token.startswith("pas_")
    cookies = _set_cookies(r)
    session_cookie, csrf_cookie = cookies["pa_session"], cookies["pa_csrf"]
    for part in ("httponly", "samesite=lax", "path=/", "max-age=28800"):
        assert part in session_cookie
    assert "httponly" not in csrf_cookie and "max-age=28800" in csrf_cookie
    rows = _rows("SELECT user_id, app, stage, ip, ua_family, token_hash FROM auth_sessions")
    assert [tuple(row[:5]) for row in rows] == [
        (user["id"], "console", "active", "testclient", "Unknown browser")]
    assert token[4:] not in rows[0].token_hash


def test_signing_in_clears_the_cookies_of_the_old_sign_in(client, tid):
    cookies = _set_cookies(_sign_in(client, make_user(tid, "operator")))
    assert "max-age=0" in cookies["access_token"] and "max-age=0" in cookies["csrf_token"]


def test_the_session_cookie_alone_opens_the_api(client, tid):
    _sign_in(client, make_user(tid, "operator"))
    assert client.get(_summary(tid)).status_code == 200


def test_a_change_by_cookie_needs_the_csrf_value_of_its_own_session(client, tid):
    r = _sign_in(client, make_user(tid, "org_admin"))
    token, csrf = r.cookies["pa_session"], r.cookies["pa_csrf"]
    url = f"/api/v1/tenants/{tid}/recompute"
    assert client.post(url).status_code == 403
    assert client.post(url, headers={"X-CSRF-Token": "0" * 64}).status_code == 403
    other = _sign_in(TestClient(app), make_user(tid, "org_admin")).cookies["pa_csrf"]
    refused = client.post(url, headers={"X-CSRF-Token": other})       # another session's value
    assert refused.status_code == 403 and "csrf" in refused.json()["detail"].lower()
    # the old double-submit (any cookie value echoed back) no longer passes
    forged = TestClient(app).post(url, headers={"Cookie": f"pa_session={token}; pa_csrf=same",
                                                "X-CSRF-Token": "same"})
    assert forged.status_code == 403
    assert client.post(url, headers={"X-CSRF-Token": csrf}).status_code == 200


def test_a_csrf_header_that_is_not_ascii_is_refused_not_a_crash(client, tid):
    _sign_in(client, make_user(tid, "org_admin"))
    r = client.post(f"/api/v1/tenants/{tid}/recompute",
                    headers={"X-CSRF-Token": "é".encode("latin-1") * 64})
    assert r.status_code == 403


def test_a_bearer_session_token_needs_no_csrf(client, tid):
    token = _sign_in(client, make_user(tid, "org_admin")).cookies["pa_session"]
    r = TestClient(app).post(f"/api/v1/tenants/{tid}/recompute", headers=_bearer(token))
    assert r.status_code == 200


def test_signing_out_ends_the_session_on_the_server(client, tid):
    r = _sign_in(client, make_user(tid, "operator"))
    token, csrf = r.cookies["pa_session"], r.cookies["pa_csrf"]
    out = client.post(LOGOUT, headers={"X-CSRF-Token": csrf})
    assert out.status_code == 200
    cookies = _set_cookies(out)
    assert "max-age=0" in cookies["pa_session"] and "max-age=0" in cookies["pa_csrf"]
    # a copy of the token (anything that kept it) opens nothing any more
    _ended(TestClient(app).get(_summary(tid), headers=_bearer(token)), "signed_out")
    assert [tuple(row) for row in _rows("SELECT revoked_reason FROM auth_sessions")] == [
        ("signed_out",)]


def test_a_sign_out_forged_by_another_site_is_refused(client, tid):
    token = _sign_in(client, make_user(tid, "operator")).cookies["pa_session"]
    assert client.post(LOGOUT).status_code == 403              # cookie, no CSRF value
    assert TestClient(app).get(_summary(tid), headers=_bearer(token)).status_code == 200


def test_a_bearer_sign_out_ends_that_session(client, tid):
    token = _sign_in(client, make_user(tid, "operator")).cookies["pa_session"]
    assert TestClient(app).post(LOGOUT, headers=_bearer(token)).status_code == 200
    _ended(TestClient(app).get(_summary(tid), headers=_bearer(token)), "signed_out")


def test_signing_out_without_a_session_only_clears_cookies(client):
    r = client.post(LOGOUT)
    assert r.status_code == 200 and "max-age=0" in _set_cookies(r)["pa_session"]


def test_the_old_12_hour_tokens_open_nothing(client, tid):
    user = make_user(tid, "org_admin")
    old = jwt.encode({"sub": user["id"], "email": user["email"], "role": "org_admin",
                      "tenant_id": tid, "dept": None,
                      "exp": datetime.now(timezone.utc) + timedelta(hours=12)},
                     settings.SECRET_KEY, algorithm="HS256")
    _ended(client.get(_summary(tid), headers=_bearer(old)), "signed_out")
    _ended(TestClient(app).get(_summary(tid), headers={"Cookie": f"access_token={old}"}),
           "signed_out")


def test_no_session_at_all_is_signed_out(client, tid):
    _ended(client.get(_summary(tid)), "signed_out")


def test_a_session_left_alone_for_30_minutes_says_so(client, tid, clock):
    _sign_in(client, make_user(tid, "operator"))
    clock[0] += timedelta(minutes=29)
    assert client.get(_summary(tid)).status_code == 200
    clock[0] += timedelta(minutes=30, seconds=1)
    assert "30 minutes" in _ended(client.get(_summary(tid)), "idle")


def test_a_session_ends_8_hours_after_sign_in_however_busy(client, tid, clock):
    _sign_in(client, make_user(tid, "operator"))
    start = clock[0]
    for minutes in range(20, 8 * 60, 20):
        clock[0] = start + timedelta(minutes=minutes)
        assert client.get(_summary(tid)).status_code == 200
    clock[0] = start + timedelta(hours=8, seconds=1)
    assert "8 hours" in _ended(client.get(_summary(tid)), "expired")


def test_checking_the_session_does_not_keep_it_alive(client, tid, clock):
    user = make_user(tid, "operator")
    _sign_in(client, user)
    start = clock[0]
    clock[0] += timedelta(minutes=5)
    r = client.get(SESSION)
    assert r.status_code == 200
    assert r.json() == {"role": "operator", "tenant_id": tid, "email": user["email"],
                        "department_scope": None,
                        "signed_in_until": (start + timedelta(hours=8)).isoformat(),
                        "idle_until": (start + timedelta(minutes=30)).isoformat()}
    clock[0] = start + timedelta(minutes=30, seconds=1)
    _ended(client.get(SESSION), "idle")


def test_keepalive_keeps_the_session(client, tid, clock):
    r = _sign_in(client, make_user(tid, "operator"))
    start = clock[0]
    clock[0] += timedelta(minutes=28)
    kept = client.post(KEEPALIVE, headers={"X-CSRF-Token": r.cookies["pa_csrf"]})
    assert kept.status_code == 200
    assert kept.json()["idle_until"] == (start + timedelta(minutes=58)).isoformat()
    clock[0] = start + timedelta(minutes=57)
    assert client.get(_summary(tid)).status_code == 200


def test_keepalive_by_cookie_needs_the_csrf_value(client, tid):
    _sign_in(client, make_user(tid, "operator"))
    assert client.post(KEEPALIVE).status_code == 403


def test_a_new_secret_key_signs_everyone_out(client, tid, monkeypatch):
    _sign_in(client, make_user(tid, "operator"))
    monkeypatch.setattr(settings, "SECRET_KEY", "a-brand-new-signing-key-0123456789abcdef")
    _ended(client.get(_summary(tid)), "signed_out")


def test_production_cookies_are_host_only_and_secure(client, tid, monkeypatch):
    monkeypatch.setattr(settings, "ENV", "production")
    r = _sign_in(client, make_user(tid, "operator"))
    cookies = _set_cookies(r)
    session_cookie = cookies["__Host-pa_session"]
    for part in ("httponly", "secure", "samesite=none", "path=/"):
        assert part in session_cookie
    assert "domain=" not in session_cookie
    assert "secure" in cookies["__Host-pa_csrf"] and "httponly" not in cookies["__Host-pa_csrf"]
    token = next(line.split(";", 1)[0].split("=", 1)[1]
                 for line in r.headers.get_list("set-cookie")
                 if line.startswith("__Host-pa_session="))
    fresh = TestClient(app)
    assert fresh.get(_summary(tid), headers={"Cookie": f"__Host-pa_session={token}"}
                     ).status_code == 200
    _ended(fresh.get(_summary(tid), headers={"Cookie": f"pa_session={token}"}), "signed_out")

