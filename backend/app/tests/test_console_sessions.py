"""The console's sign-in is a server-side session (Phase 6a-1 task 4; audit
H1; decision "Sessions"): the sign-in starts one, its cookie carries only the
session's token, a state change by cookie needs the CSRF value bound to THAT
session, signing out ends it on the server, an ended session says why
(401 {"detail", "code"}), and the old 12-hour JWTs open nothing any more.
The clock is the sessions module's own (`sessions._now`).
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.db.base as base
from app.accounts import sessions
from app.config import settings
from app.db import models as m
from app.main import app
from app.tests.accounts import code_for, make_user, old_jwt, sign_in, sign_in_at_once

LOGIN, LOGOUT = "/api/v1/auth/login", "/api/v1/auth/logout"
SESSION, KEEPALIVE = "/api/v1/auth/session", "/api/v1/auth/session/keepalive"
FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0"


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
    """Both steps (app.tests.accounts.sign_in): the last response - the
    profile and the session cookies."""
    return sign_in(client, user["email"], user["password"])


def _set_cookies(r) -> dict[str, str]:
    """name -> the whole Set-Cookie line, lower-cased."""
    return {line.split("=", 1)[0]: line.lower() for line in r.headers.get_list("set-cookie")}


def _z(at):
    """A time as the API sends it (Pydantic: ISO 8601, UTC as "Z" - review FX21)."""
    return at.isoformat().replace("+00:00", "Z")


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
                        "department_scope": None, "recovery_codes_left": None,
                        "signed_in_until": _z(clock[0] + timedelta(hours=8))}
    token = r.cookies["pa_session"]
    assert token.startswith("pas_")
    cookies = _set_cookies(r)
    session_cookie, csrf_cookie = cookies["pa_session"], cookies["pa_csrf"]
    for part in ("httponly", "samesite=lax", "path=/", "max-age=30600"):
        assert part in session_cookie
    assert "httponly" not in csrf_cookie and "max-age=30600" in csrf_cookie
    rows = _rows("SELECT user_id, app, stage, ip, ua_family, token_hash FROM auth_sessions "
                 "WHERE stage = :finished", finished="active")
    assert [tuple(row[:5]) for row in rows] == [
        (user["id"], "console", "active", "testclient", "Unknown browser")]
    assert token[4:] not in rows[0].token_hash


def test_the_cookies_outlive_the_session_so_the_server_can_say_it_ended(client, tid):
    """Review FX4: with Max-Age = 8 h the browser dropped the cookie the moment
    the session ended - the console's next question carried none and heard
    "signed out", never "your sign-in has ended". The cookies live one idle
    period longer (8 h 30 min); the server's own expiry decides."""
    cookies = _set_cookies(_sign_in(client, make_user(tid, "operator")))
    life = int((sessions.ABSOLUTE + sessions.IDLE).total_seconds())
    for name in ("pa_session", "pa_csrf"):
        assert f"max-age={life}" in cookies[name]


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
    assert [tuple(row) for row in _rows("SELECT revoked_reason FROM auth_sessions "
                                        "WHERE stage = :finished", finished="active")] == [
        ("signed_out",)]


def test_a_sign_out_forged_by_another_site_is_refused(client, tid):
    token = _sign_in(client, make_user(tid, "operator")).cookies["pa_session"]
    assert client.post(LOGOUT).status_code == 403              # cookie, no CSRF value
    assert TestClient(app).get(_summary(tid), headers=_bearer(token)).status_code == 200


def test_a_bearer_sign_out_ends_that_session(client, tid):
    token = _sign_in(client, make_user(tid, "operator")).cookies["pa_session"]
    assert TestClient(app).post(LOGOUT, headers=_bearer(token)).status_code == 200
    _ended(TestClient(app).get(_summary(tid), headers=_bearer(token)), "signed_out")


def test_signing_out_without_a_session_only_clears_the_cookies_it_was_sent(client):
    """A stale session cookie goes. A request that brought none gets none removed: a form on
    another site (its request comes without the SameSite cookies) signs nobody out - review S3."""
    stale = client.post(LOGOUT, headers={"Cookie": "pa_session=pas_gone"})
    assert stale.status_code == 200 and "max-age=0" in _set_cookies(stale)["pa_session"]
    bare = TestClient(app).post(LOGOUT)
    assert bare.status_code == 200 and "set-cookie" not in bare.headers


def test_the_old_12_hour_tokens_open_nothing(client, tid):
    user = make_user(tid, "org_admin")
    old = old_jwt({"sub": user["id"], "email": user["email"], "role": "org_admin",
                   "tenant_id": tid, "dept": None,
                   "exp": int((datetime.now(timezone.utc) + timedelta(hours=12)).timestamp())})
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


def test_a_session_left_alone_ends_exactly_at_30_minutes(client, tid, clock):
    """Review FX24: a second before the idle end it is on, AT it it has ended
    (sessions._ran_out). Asking /auth/session is not activity."""
    _sign_in(client, make_user(tid, "operator"))
    start = clock[0]
    clock[0] = start + timedelta(minutes=30, seconds=-1)
    assert client.get(SESSION).status_code == 200
    clock[0] = start + timedelta(minutes=30)
    _ended(client.get(SESSION), "idle")


def test_a_busy_session_ends_exactly_8_hours_after_sign_in(client, tid, clock):
    """Review FX24: the same AT the 8-hour end."""
    _sign_in(client, make_user(tid, "operator"))
    start = clock[0]
    for minutes in range(20, 8 * 60, 20):
        clock[0] = start + timedelta(minutes=minutes)
        assert client.get(_summary(tid)).status_code == 200
    clock[0] = start + timedelta(hours=8, seconds=-1)
    assert client.get(SESSION).status_code == 200
    clock[0] = start + timedelta(hours=8)
    _ended(client.get(SESSION), "expired")


def test_checking_the_session_does_not_keep_it_alive(client, tid, clock):
    user = make_user(tid, "operator")
    _sign_in(client, user)
    start = clock[0]
    clock[0] += timedelta(minutes=5)
    r = client.get(SESSION)
    assert r.status_code == 200
    assert r.json() == {"role": "operator", "tenant_id": tid, "email": user["email"],
                        "department_scope": None,
                        "signed_in_until": _z(start + timedelta(hours=8)),
                        "idle_until": _z(start + timedelta(minutes=30)),
                        "now": _z(start + timedelta(minutes=5))}
    clock[0] = start + timedelta(minutes=30, seconds=1)
    _ended(client.get(SESSION), "idle")


def test_keepalive_keeps_the_session(client, tid, clock):
    r = _sign_in(client, make_user(tid, "operator"))
    start = clock[0]
    clock[0] += timedelta(minutes=28)
    kept = client.post(KEEPALIVE, headers={"X-CSRF-Token": r.cookies["pa_csrf"]})
    assert kept.status_code == 200
    assert kept.json()["idle_until"] == _z(start + timedelta(minutes=58))
    # the server's own clock: the console times "Still there?" on it, not on the browser's
    assert kept.json()["now"] == _z(start + timedelta(minutes=28))
    clock[0] = start + timedelta(minutes=57)
    assert client.get(_summary(tid)).status_code == 200


def test_keepalive_by_cookie_needs_the_csrf_value(client, tid):
    _sign_in(client, make_user(tid, "operator"))
    assert client.post(KEEPALIVE).status_code == 403


def test_a_request_notes_its_activity_without_a_second_connection(one_connection_pool, tid, clock):
    """Review FX2: the touch took a SECOND pooled connection while the request
    held one - a burst of 15 requests could hold the whole pool, each waiting
    30 s for one more. On a one-connection pool the request's own has to do."""
    import time
    user = make_user(tid, "operator")
    client = TestClient(app)
    _sign_in(client, user)
    clock[0] += timedelta(minutes=2)
    started = time.monotonic()
    assert client.get(_summary(tid)).status_code == 200
    assert time.monotonic() - started < 1.5
    seen = _rows("SELECT last_seen_at FROM auth_sessions WHERE user_id = :u "
                 "AND stage = :finished", u=user["id"], finished="active")
    assert [str(at)[:16] for (at,) in seen] == ["2026-10-08 09:02"]


def test_the_super_admins_visit_note_needs_no_second_connection(one_connection_pool, tid):
    import time
    root = make_user(None, "super_admin")
    client = TestClient(app, raise_server_exceptions=False)
    _sign_in(client, root)
    started = time.monotonic()
    assert client.get(f"/api/v1/tenants/{tid}/manage/users").status_code == 200
    assert time.monotonic() - started < 1.5
    assert _rows("SELECT action FROM audit_log WHERE tenant_id = :t", t=tid)[0][0] == \
        "super_admin_opened_organisation"


def test_a_new_secret_key_signs_everyone_out(client, tid, monkeypatch):
    _sign_in(client, make_user(tid, "operator"))
    monkeypatch.setattr(settings, "SECRET_KEY", "a-brand-new-signing-key-0123456789abcdef")
    _ended(client.get(_summary(tid)), "signed_out")


def test_production_cookies_are_host_only_secure_and_lax(client, tid, monkeypatch):
    """Review FX18: SameSite=Lax in production too - the console is served on
    the API's own host, and a cross-site <img> GET then carries no cookie (it
    cannot count as activity or write a super admin's visit note)."""
    monkeypatch.setattr(settings, "ENV", "production")
    r = _sign_in(client, make_user(tid, "operator"))
    cookies = _set_cookies(r)
    for name in ("__Host-pa_session", "__Host-pa_csrf"):
        for part in ("secure", "samesite=lax", "path=/", "max-age=30600"):
            assert part in cookies[name], (name, part)
        assert "domain=" not in cookies[name]
    assert "httponly" in cookies["__Host-pa_session"]
    assert "httponly" not in cookies["__Host-pa_csrf"]

    def value(name):
        return next(line.split(";", 1)[0].split("=", 1)[1]
                    for line in r.headers.get_list("set-cookie") if line.startswith(f"{name}="))
    token, csrf = value("__Host-pa_session"), value("__Host-pa_csrf")
    fresh = TestClient(app)
    assert fresh.get(_summary(tid), headers={"Cookie": f"__Host-pa_session={token}"}
                     ).status_code == 200
    _ended(fresh.get(_summary(tid), headers={"Cookie": f"pa_session={token}"}), "signed_out")
    out = fresh.post(LOGOUT, headers={"Cookie": f"__Host-pa_session={token}; __Host-pa_csrf={csrf}",
                                      "X-CSRF-Token": csrf})
    assert out.status_code == 200
    cleared = _set_cookies(out)
    for name in ("__Host-pa_session", "__Host-pa_csrf"):         # the same attributes, or no match
        for part in ("max-age=0", "secure", "samesite=lax", "path=/"):
            assert part in cleared[name], (name, part)


# --- the newest sign-in wins (task 5) -------------------------------------------
# (dev_mail: their sign-ins' notices go to the test's own outbox - FX115)
@pytest.mark.usefixtures("dev_mail")
def test_a_newer_sign_in_tells_the_old_browser_where_it_came_from(tid, clock):
    user = make_user(tid, "operator")
    old = TestClient(app)
    _sign_in(old, user)
    clock[0] += timedelta(minutes=10)
    new = TestClient(app, client=("203.0.113.9", 50123), headers={"User-Agent": FIREFOX})
    _sign_in(new, user)
    r = old.get(_summary(tid))
    assert r.status_code == 401
    body = r.json()
    assert body["code"] == "signed_in_elsewhere"
    assert body["where"] == {"at": clock[0].isoformat(), "browser": "Firefox on Windows",
                             "network": "203.0.113.0/24"}
    assert "reset your password" in body["detail"]
    assert new.get(_summary(tid)).status_code == 200


@pytest.mark.usefixtures("dev_mail")
def test_without_a_record_of_the_newer_sign_in_there_is_no_where(tid):
    user = make_user(tid, "operator")
    old = TestClient(app)
    _sign_in(old, user)
    _sign_in(TestClient(app), user)
    with base.engine.begin() as c:            # e.g. removed by the 90-day retention
        c.execute(text("DELETE FROM auth_sessions WHERE revoked_at IS NULL"))
    body = old.get(_summary(tid)).json()
    assert body["code"] == "signed_in_elsewhere" and "where" not in body


@pytest.mark.usefixtures("dev_mail")
def test_two_sign_ins_at_once_leave_exactly_one_session(tid, monkeypatch):
    """Newest wins even when two sign-ins race: each takes the person's lock
    before reading their sessions, so the later one ends the earlier - never
    two live sessions, never an error. The read of the earlier sessions is
    slowed so both sign-ins reach it before either has written."""
    user = make_user(tid, "operator")
    assert sign_in_at_once(user, monkeypatch) == [200, 200]
    reasons = _rows("SELECT revoked_reason FROM auth_sessions WHERE user_id = :u "
                    "AND stage = :finished", u=user["id"], finished="active")
    assert sorted(r[0] or "live" for r in reasons) == ["live", "signed_in_elsewhere"]


# --- FX3 (6a-1 reviews): sign-in and sign-out while a long writer holds SQLite's lock ---
@pytest.fixture
def long_writer(fresh_db, monkeypatch):
    """Another connection holds the database's write lock (a directory sync,
    a roster import) - and sign-in / sign-out wait only a short while for it."""
    from app.api import two_step
    monkeypatch.setattr(two_step, "SIGN_IN_WAIT_MS", 300)
    holder = fresh_db.connect()

    def hold():
        holder.exec_driver_sql("BEGIN IMMEDIATE")

    def release():
        holder.rollback()
    try:
        yield hold, release
    finally:
        holder.rollback()
        holder.close()


def test_signing_in_while_the_database_is_busy_says_so_soon(client, tid, long_writer):
    """Review FX3: sign-in now writes - it waited the engine's 30 s for the
    lock and then answered a 500. A short wait, then the busy 503."""
    import time
    hold, release = long_writer
    user = make_user(tid, "operator")
    hold()
    try:
        started = time.monotonic()
        r = TestClient(app, raise_server_exceptions=False).post(
            LOGIN, data={"username": user["email"], "password": user["password"]})
        waited = time.monotonic() - started
    finally:
        release()
    assert (r.status_code, r.json()) == (503, {"detail": "The server is busy - try again in a moment."})
    assert r.headers["Retry-After"] == "5"
    assert waited < 5
    assert _rows("SELECT id FROM auth_sessions WHERE user_id = :u", u=user["id"]) == []
    _sign_in(client, user)                                 # once the writer is done: as usual


def test_signing_out_while_the_database_is_busy_keeps_the_session_to_try_again(client, tid, long_writer):
    """A sign-out the server could not write must not look done: 503, the
    cookies and the session stay - the person tries again."""
    hold, release = long_writer
    r = _sign_in(client, make_user(tid, "operator"))
    csrf = {"X-CSRF-Token": r.cookies["pa_csrf"]}
    hold()
    try:
        same_browser = TestClient(app, raise_server_exceptions=False, cookies=client.cookies)
        out = same_browser.post(LOGOUT, headers=csrf)
    finally:
        release()
    assert out.status_code == 503 and out.headers["Retry-After"] == "5"
    assert "set-cookie" not in out.headers
    assert client.get(_summary(tid)).status_code == 200    # still signed in
    assert client.post(LOGOUT, headers=csrf).status_code == 200
    _ended(client.get(_summary(tid)), "signed_out")


def test_a_session_starts_when_it_is_written_not_before_the_wait(client, tid, long_writer, monkeypatch):
    """Its times are taken after the person lock, so a sign-in that waited
    for the lock does not start (and end) early."""
    from datetime import timedelta as td

    from app.api import two_step
    hold, release = long_writer
    monkeypatch.setattr(two_step, "SIGN_IN_WAIT_MS", 5000)
    clock = [datetime(2026, 10, 8, 9, 0, tzinfo=timezone.utc)]
    monkeypatch.setattr(sessions, "_now", lambda: clock[0])
    real = sessions.lock_person

    def later(db, user_id):
        clock[0] += td(seconds=4)           # the wait for the lock
        real(db, user_id)
    monkeypatch.setattr(sessions, "lock_person", later)
    user = make_user(tid, "operator")
    _sign_in(client, user)
    started = _rows("SELECT created_at FROM auth_sessions WHERE user_id = :u", u=user["id"])[0][0]
    assert str(started).startswith("2026-10-08 09:00:0")
    assert str(started) >= "2026-10-08 09:00:08"         # after both waits (sign-in + issue)


def test_the_portal_admins_sign_out_while_busy_says_so_and_keeps_the_session(client, tid, long_writer):
    hold, release = long_writer
    user = make_user(tid, "org_admin")
    made = client.post("/api/v1/auth/verify", data={
        "username": user["email"], "password": user["password"],
        "code": code_for(user["totp_secret"])})
    bearer = _bearer(made.json()["session_token"])
    hold()
    try:
        out = TestClient(app, raise_server_exceptions=False).post(
            "/api/v1/auth/portal-session/logout", headers=bearer)
    finally:
        release()
    assert out.status_code == 503 and out.headers["Retry-After"] == "5"
    assert client.get("/api/v1/auth/portal-session", headers=bearer).status_code == 200
    assert client.post("/api/v1/auth/portal-session/logout", headers=bearer).status_code == 200
    assert client.get("/api/v1/auth/portal-session", headers=bearer).status_code == 401


def test_staying_signed_in_that_could_not_be_written_says_busy_not_ok(client, tid, clock, long_writer):
    """Review FX9: keepalive answered 200 with the OLD idle_until when the
    last-seen time could not be written - "Stay signed in" seemed to work and
    the session still ended at the old time. Now: the busy 503 (the console
    asks once more after Retry-After, then says so)."""
    hold, release = long_writer
    r = _sign_in(client, make_user(tid, "operator"))
    csrf = {"X-CSRF-Token": r.cookies["pa_csrf"]}
    start = clock[0]
    clock[0] += timedelta(minutes=28)
    hold()
    try:
        same_browser = TestClient(app, raise_server_exceptions=False, cookies=client.cookies)
        busy = same_browser.post(KEEPALIVE, headers=csrf)
    finally:
        release()
    assert (busy.status_code, busy.json()["detail"]) == (503, "The server is busy - try again in a moment.")
    assert busy.headers["Retry-After"] == "5"
    clock[0] += sessions.TOUCH_RETRY                       # past the back-off
    kept = client.post(KEEPALIVE, headers=csrf)
    assert kept.status_code == 200
    assert kept.json()["idle_until"] == _z(clock[0] + timedelta(minutes=30))
    assert kept.json()["idle_until"] > _z(start + timedelta(minutes=30))


def test_staying_signed_in_tries_again_when_asked_again(client, tid, clock, long_writer):
    """Re-review L1: the busy keepalive says Retry-After 5 and the console asks
    once more then - but the 10 s back-off (FX2) skipped that write, so "Stay"
    failed again with the database long free. "Stay" is asked for: it always
    tries the write; only ordinary requests back off."""
    hold, release = long_writer
    r = _sign_in(client, make_user(tid, "operator"))
    csrf = {"X-CSRF-Token": r.cookies["pa_csrf"]}
    clock[0] += timedelta(minutes=28)
    hold()
    try:
        same_browser = TestClient(app, raise_server_exceptions=False, cookies=client.cookies)
        busy = same_browser.post(KEEPALIVE, headers=csrf)
    finally:
        release()
    assert busy.status_code == 503
    clock[0] += timedelta(seconds=int(busy.headers["Retry-After"]))     # what the console waits
    kept = client.post(KEEPALIVE, headers=csrf)
    assert kept.status_code == 200, kept.text
    assert kept.json()["idle_until"] == _z(clock[0] + timedelta(minutes=30))
