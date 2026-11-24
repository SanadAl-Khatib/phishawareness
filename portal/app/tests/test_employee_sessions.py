"""Employees' server-side sessions over HTTP (Phase 6a-2; the portal half of
audit H1, M15's cookie half): sign-in sets an httpOnly session cookie and a
JS-readable CSRF cookie bound to the session - no token in the answer, none in
localStorage; the server ends sessions; a 401 says why. The backend's design
(its test_console_sessions.py), on the portal's own module.
"""
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.db as dbm
import app.routes_employee as routes_employee
from app import models as m
from app import security, sessions
from app.config import settings
from app.main import app
from app.tests.accounts import (
    PASSWORD,
    code_for,
    make_employee,
    old_portal_token,
    password_step,
    secret_of,
    sign_in,
    step_headers,
)
from app.tests.conftest import auth

pytestmark = pytest.mark.usefixtures("file_db")
LOGIN = "/api/portal/auth/login"
CODE = "/api/portal/auth/login/code"
LOGOUT = "/api/portal/auth/logout"
SESSION = "/api/portal/auth/session"
KEEPALIVE = "/api/portal/auth/session/keepalive"
FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0"


class Clock:
    """The session clock (sessions._now) - moved forward by the test."""

    def __init__(self):
        self.t = datetime.now(timezone.utc)

    def __call__(self):
        return self.t

    def advance(self, **kw):
        self.t += timedelta(**kw)


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(sessions, "_now", c)
    return c


def _row(session_token):
    db = dbm.SessionLocal()
    try:
        return db.query(m.PortalSession).filter_by(
            token_hash=sessions.hash_token(session_token)).one()
    finally:
        db.close()


def _cookies(response) -> dict:
    """Set-Cookie headers by cookie name: the value and the attributes."""
    out = {}
    for line in response.headers.get_list("set-cookie"):
        name, _, rest = line.partition("=")
        value, *attrs = [p.strip() for p in rest.split(";")]
        out[name] = {"value": value, **{a.split("=")[0].lower(): (a.split("=", 1) + [True])[1]
                                        for a in attrs}}
    return out


def _csrf(client) -> dict:
    return {security.CSRF_HEADER: client.cookies.get(security.EMPLOYEE_CSRF_COOKIE)}


def test_signing_in_sets_the_session_cookies_and_answers_without_a_token(client, fake_pa):
    make_employee(fake_pa, "ann@acme.test")
    step = password_step(client, "ann@acme.test")                       # opens nothing (6c)
    r = client.post(CODE, json={"code": code_for(secret_of("ann@acme.test"))},
                    headers=step_headers(step))
    assert r.status_code == 200
    jar = _cookies(r)
    session_cookie = jar[security.EMPLOYEE_SESSION_COOKIE]
    csrf_cookie = jar[security.EMPLOYEE_CSRF_COOKIE]
    token = session_cookie["value"]
    assert token.startswith("pps_") and token not in r.text
    assert "access_token" not in r.json()
    assert session_cookie.get("httponly") is True and "httponly" not in csrf_cookie
    for cookie in (session_cookie, csrf_cookie):
        assert cookie["samesite"].lower() == "strict" and cookie["path"] == "/"
        assert cookie["max-age"] == str(int((sessions.ABSOLUTE + sessions.IDLE).total_seconds()))
        assert "secure" not in cookie                    # development: plain http
    assert csrf_cookie["value"] == security.csrf_value(_row(token).id)
    body = r.json()
    assert body["user"]["email"] == "ann@acme.test"
    assert body["signed_in_until"] == _row(token).expires_at.isoformat()


def test_in_production_the_cookies_are_host_only_and_secure(client, fake_pa, monkeypatch):
    make_employee(fake_pa, "ann@acme.test")
    monkeypatch.setattr(settings, "ENV", "production")
    step = client.post(LOGIN, json={"email": "ann@acme.test", "password": PASSWORD})
    pending = _cookies(step)
    for name in (security.PENDING_COOKIE, security.PENDING_CSRF_COOKIE):   # 6c's pair too
        assert pending[f"__Host-{name}"].get("secure") is True
        assert name not in pending
    # a test client keeps no Secure cookie for http://testserver: sent by hand
    jar = _cookies(client.post(CODE, json={"code": code_for(secret_of("ann@acme.test"))}, headers={
        "Cookie": f"__Host-{security.PENDING_COOKIE}={pending[f'__Host-{security.PENDING_COOKIE}']['value']}",
        "X-CSRF-Token": pending[f"__Host-{security.PENDING_CSRF_COOKIE}"]["value"]}))
    for name in (security.EMPLOYEE_SESSION_COOKIE, security.EMPLOYEE_CSRF_COOKIE):
        assert jar[f"__Host-{name}"].get("secure") is True
        assert name not in jar


def test_the_session_cookie_opens_the_employee_pages(client, fake_pa):
    make_employee(fake_pa, "ann@acme.test")
    sign_in(client, "ann@acme.test")
    assert client.get("/api/portal/me").json()["email"] == "ann@acme.test"


def test_a_change_made_with_the_cookie_needs_this_sessions_csrf_value(client, fake_pa):
    make_employee(fake_pa, "ann@acme.test")
    sign_in(client, "ann@acme.test")
    pid = client.get("/api/portal/policies").json()[0]["id"]
    ack = f"/api/portal/policies/{pid}/ack"
    assert client.post(ack).status_code == 403
    assert client.post(ack, headers={security.CSRF_HEADER: "0" * 64}).status_code == 403
    assert client.post(ack, headers={security.CSRF_HEADER: "é".encode()}).status_code == 403
    other = TestClient(app)
    make_employee(fake_pa, "bob@acme.test")
    sign_in(other, "bob@acme.test")
    assert client.post(ack, headers=_csrf(other)).status_code == 403   # another session's value
    assert client.post(ack, headers=_csrf(client)).status_code == 200


def test_a_bearer_session_token_needs_no_csrf_value(fake_pa):
    """A page on another site cannot set an Authorization header; and the
    browser never holds the token in script (the tests do)."""
    make_employee(fake_pa, "ann@acme.test")
    token = sign_in(TestClient(app), "ann@acme.test")["session"]
    fresh = TestClient(app)                              # no cookies at all
    pid = fresh.get("/api/portal/policies", headers=auth(token)).json()[0]["id"]
    assert fresh.post(f"/api/portal/policies/{pid}/ack", headers=auth(token)).status_code == 200


def test_a_token_from_before_server_side_sessions_is_refused(client, fake_pa):
    """A correctly signed JWT of the old kind - valid for 12 hours, never
    revocable - opens nothing any more."""
    uid = make_employee(fake_pa, "ann@acme.test")
    now = int(time.time())
    old = old_portal_token({"sub": uid, "kind": "employee", "email": "ann@acme.test",
                "iat": now, "exp": now + 3600})
    r = client.get("/api/portal/me", headers=auth(old))
    assert r.status_code == 401 and r.json()["code"] == "signed_out"


def test_signing_out_ends_the_session_on_the_server(client, fake_pa):
    make_employee(fake_pa, "ann@acme.test")
    token = sign_in(client, "ann@acme.test")["session"]
    r = client.post(LOGOUT, headers=_csrf(client))
    assert r.status_code == 200
    jar = _cookies(r)
    for name in (security.EMPLOYEE_SESSION_COOKIE, security.EMPLOYEE_CSRF_COOKIE):
        assert jar[name]["max-age"] == "0"
    copied = TestClient(app)                             # the token, copied elsewhere
    gone = copied.get("/api/portal/me", headers=auth(token))
    assert gone.status_code == 401 and gone.json()["code"] == "signed_out"


def test_signing_out_by_cookie_needs_the_csrf_value(client, fake_pa):
    """Another site cannot sign anyone out."""
    make_employee(fake_pa, "ann@acme.test")
    sign_in(client, "ann@acme.test")
    assert client.post(LOGOUT).status_code == 403
    assert client.get("/api/portal/me").status_code == 200


def test_signing_out_without_a_session_only_clears_the_cookies(client):
    """From the portal's own page (it sends X-CSRF-Token; the browser says
    same-origin): an ended sign-in's cookies go."""
    for headers in ({security.CSRF_HEADER: ""}, {"Sec-Fetch-Site": "same-origin"}):
        r = client.post(LOGOUT, headers=headers)
        assert r.status_code == 200
        assert _cookies(r)[security.EMPLOYEE_SESSION_COOKIE]["max-age"] == "0"


def test_another_site_cannot_sign_anyone_out(client, fake_pa):
    """Review SEC-L1: SameSite=Strict keeps the cookie off another site's form
    post - but the answer's Max-Age=0 cookies were still applied, so such a
    form signed the visitor's browser out. Without a usable session and
    without this page's header: 204, no cookie touched."""
    make_employee(fake_pa, "ann@acme.test")
    sign_in(client, "ann@acme.test")
    cross_site = TestClient(app)                 # what that post carries: no cookie
    for headers in ({}, {"Sec-Fetch-Site": "cross-site", "Origin": "https://evil.example"}):
        r = cross_site.post(LOGOUT, headers=headers)
        assert r.status_code == 204 and r.headers.get_list("set-cookie") == []
    assert client.get("/api/portal/me").status_code == 200


@pytest.mark.usefixtures("own_outbox")               # its sign-ins' notices: the test's own outbox (FX115)
def test_forgetting_an_ended_sign_in_leaves_a_live_one_alone(client, fake_pa):
    """Review CR-L5: after showing why a session ended, the SPA clears its
    cookies (?ended=1) - a sign-in made meanwhile in another tab (its cookie
    replaced the ended one) must not end with them."""
    make_employee(fake_pa, "ann@acme.test")
    token = sign_in(client, "ann@acme.test")["session"]
    r = client.post(LOGOUT + "?ended=1", headers=_csrf(client))
    assert r.status_code == 204 and r.headers.get_list("set-cookie") == []
    assert _row(token).revoked_at is None
    sign_in(TestClient(app), "ann@acme.test")                     # newest wins: this one ended
    r = client.post(LOGOUT + "?ended=1", headers=_csrf(client))
    assert r.status_code == 200
    assert _cookies(r)[security.EMPLOYEE_SESSION_COOKIE]["max-age"] == "0"


def test_a_busy_sign_out_keeps_the_session(client, fake_pa, file_db, monkeypatch):
    """The database is held by a long writer: 503 with Retry-After, the
    session and its cookies stay - the person tries again."""
    monkeypatch.setattr(security, "SIGN_IN_WAIT_MS", 200)
    make_employee(fake_pa, "ann@acme.test")
    sign_in(client, "ann@acme.test")
    holder = file_db.connect()
    holder.exec_driver_sql("BEGIN IMMEDIATE")
    try:
        r = client.post(LOGOUT, headers=_csrf(client))
    finally:
        holder.rollback()
        holder.close()
    assert r.status_code == 503 and r.headers["retry-after"] == "5"
    assert "busy" in r.json()["detail"]
    assert security.EMPLOYEE_SESSION_COOKIE not in _cookies(r)
    assert client.get("/api/portal/me").status_code == 200


def test_a_busy_sign_in_says_so_and_starts_nothing(client, fake_pa, file_db, monkeypatch):
    monkeypatch.setattr(security, "SIGN_IN_WAIT_MS", 200)
    make_employee(fake_pa, "ann@acme.test")
    holder = file_db.connect()
    holder.exec_driver_sql("BEGIN IMMEDIATE")
    try:
        started = time.monotonic()
        r = client.post(LOGIN, json={"email": "ann@acme.test", "password": PASSWORD})
        waited = time.monotonic() - started
    finally:
        holder.rollback()
        holder.close()
    assert r.status_code == 503 and r.headers["retry-after"] == "5" and waited < 5
    assert not _cookies(r)
    with file_db.connect() as c:
        assert c.execute(text("SELECT count(*) FROM portal_sessions")).scalar() == 0


@pytest.mark.parametrize("change, status", [
    ("password", 401), ("departed", 403), ("unconfirmed", 401)])
def test_a_change_to_the_account_during_the_password_check_refuses_the_sign_in(
        client, fake_pa, file_db, monkeypatch, change, status):
    """The account is read again under the person's lock: a reset written
    while the old password was being checked must not leave a session that
    outlives it (the backend's review FX1)."""
    uid = make_employee(fake_pa, "ann@acme.test")
    real = routes_employee.verify_password

    def meanwhile(given, stored):
        ok = real(given, stored)
        values = {"password": "password_hash = 'pbkdf2$1$eA==$eQ=='",
                  "departed": "status = 'departed'", "unconfirmed": "confirmed_at = NULL"}
        with file_db.begin() as c:
            c.execute(text(f"UPDATE portal_users SET {values[change]} WHERE id = :i"), {"i": uid})
        return ok
    monkeypatch.setattr(routes_employee, "verify_password", meanwhile)
    r = client.post(LOGIN, json={"email": "ann@acme.test", "password": PASSWORD})
    assert r.status_code == status
    assert not _cookies(r)
    with file_db.connect() as c:
        assert c.execute(text("SELECT count(*) FROM portal_sessions")).scalar() == 0


def test_a_reset_racing_a_sign_in_waits_for_it_and_then_ends_its_session(
        client, fake_pa, file_db, monkeypatch):
    """The person is locked BEFORE the account is read again: a reset that
    arrives between that read and the new session waits for the sign-in,
    then ends the session it made. Without the lock first, the reset finds
    no session to end and the sign-in's session outlives it."""
    import threading
    uid = make_employee(fake_pa, "ann@acme.test")
    real_issue = sessions.issue
    racing = []

    def reset():
        db = dbm.SessionLocal()
        try:
            sessions.revoke_all(db, sessions.EMPLOYEE, uid, sessions.PASSWORD_CHANGED)
            db.get(m.PortalUser, uid).password_hash = "pbkdf2$1$eA==$eQ=="
            db.commit()
        finally:
            db.close()

    def issue_while_a_reset_arrives(*args, **kw):
        racer = threading.Thread(target=reset)
        racer.start()
        racer.join(0.5)                  # with the lock held it cannot finish yet
        racing.append(racer)
        return real_issue(*args, **kw)
    monkeypatch.setattr(sessions, "issue", issue_while_a_reset_arrives)
    client.post(LOGIN, json={"email": "ann@acme.test", "password": PASSWORD})
    racing[0].join(20)
    with file_db.connect() as c:
        live = c.execute(text("SELECT count(*) FROM portal_sessions "
                              "WHERE revoked_at IS NULL")).scalar()
    assert live == 0


@pytest.mark.usefixtures("own_outbox")               # its sign-ins' notices: the test's own outbox (FX115)
def test_a_newer_sign_in_ends_the_older_one_and_says_where(fake_pa):
    make_employee(fake_pa, "ann@acme.test")
    first = TestClient(app)
    sign_in(first, "ann@acme.test")
    sign_in(TestClient(app, headers={"user-agent": FIREFOX}), "ann@acme.test")
    r = first.get("/api/portal/me")
    assert r.status_code == 401
    body = r.json()
    assert body["code"] == "signed_in_elsewhere"
    assert "somewhere else" in body["detail"] and "reset your password" in body["detail"]
    assert body["where"]["browser"] == "Firefox on Windows"
    assert datetime.fromisoformat(body["where"]["at"]).tzinfo is not None


@pytest.mark.parametrize("minutes, code", [(30, "idle"), (8 * 60, "expired")])
def test_an_ended_session_says_why(client, fake_pa, clock, minutes, code):
    make_employee(fake_pa, "ann@acme.test")
    sign_in(client, "ann@acme.test")
    if code == "expired":                          # busy all day: a request every 20 minutes
        for _ in range(minutes // 20 - 1):
            clock.advance(minutes=20)
            assert client.get("/api/portal/me").status_code == 200
        clock.advance(minutes=20)
    else:
        clock.advance(minutes=minutes)
    r = client.get("/api/portal/me")
    assert r.status_code == 401 and r.json()["code"] == code
    assert r.json()["detail"] == security.ENDED_SENTENCES[code]
    assert "where" not in r.json()


def test_without_a_session_the_answer_is_signed_out(client):
    r = client.get("/api/portal/me")
    assert r.status_code == 401 and r.json() == {
        "detail": security.ENDED_SENTENCES["signed_out"], "code": "signed_out"}


def test_asking_whether_still_signed_in_is_not_activity(client, fake_pa, clock):
    make_employee(fake_pa, "ann@acme.test")
    token = sign_in(client, "ann@acme.test")["session"]
    signed_in = _row(token).last_seen_at
    clock.advance(minutes=5)
    r = client.get(SESSION)
    assert r.status_code == 200
    body = r.json()
    assert _row(token).last_seen_at == signed_in
    assert body["email"] == "ann@acme.test" and body["id"] == _row(token).subject
    assert datetime.fromisoformat(body["idle_until"]) == signed_in + sessions.IDLE
    assert datetime.fromisoformat(body["signed_in_until"]) == _row(token).expires_at
    assert datetime.fromisoformat(body["now"]) == clock.t        # the server's clock
    clock.advance(minutes=26)
    assert client.get(SESSION).json()["code"] == "idle"


def test_staying_signed_in_starts_the_idle_half_hour_again(client, fake_pa, clock):
    make_employee(fake_pa, "ann@acme.test")
    token = sign_in(client, "ann@acme.test")["session"]
    clock.advance(minutes=28)
    r = client.post(KEEPALIVE, headers=_csrf(client))
    assert r.status_code == 200
    assert datetime.fromisoformat(r.json()["idle_until"]) == clock.t + sessions.IDLE
    assert _row(token).last_seen_at == clock.t
    clock.advance(minutes=29)
    assert client.get("/api/portal/me").status_code == 200


def test_staying_signed_in_says_when_it_could_not_be_written(client, fake_pa, file_db, clock):
    """Never a 200 with the old idle end, which would make "Stay signed in"
    seem to work (the backend's review FX9)."""
    make_employee(fake_pa, "ann@acme.test")
    token = sign_in(client, "ann@acme.test")["session"]
    clock.advance(minutes=28)
    holder = file_db.connect()
    holder.exec_driver_sql("BEGIN IMMEDIATE")
    try:
        r = client.post(KEEPALIVE, headers=_csrf(client))
    finally:
        holder.rollback()
        holder.close()
    assert r.status_code == 503 and r.headers["retry-after"] == "5"
    assert _row(token).last_seen_at < clock.t


def test_staying_signed_in_tries_even_right_after_a_failed_write(
        client, fake_pa, file_db, clock):
    """Ordinary requests skip the write for a while after one failed; "Stay
    signed in" was asked for, so it tries at once (the backend's L1)."""
    make_employee(fake_pa, "ann@acme.test")
    token = sign_in(client, "ann@acme.test")["session"]
    clock.advance(minutes=28)
    holder = file_db.connect()
    holder.exec_driver_sql("BEGIN IMMEDIATE")
    try:
        assert client.get("/api/portal/me").status_code == 200     # its write failed
    finally:
        holder.rollback()
        holder.close()
    clock.advance(seconds=2)
    r = client.post(KEEPALIVE, headers=_csrf(client))
    assert r.status_code == 200 and _row(token).last_seen_at == clock.t


def test_an_end_reason_this_version_does_not_know_reads_as_signed_out(client, fake_pa, file_db):
    make_employee(fake_pa, "ann@acme.test")
    token = sign_in(client, "ann@acme.test")["session"]
    with file_db.begin() as c:
        c.execute(text("UPDATE portal_sessions SET revoked_at = :t, revoked_reason = "
                       "'a_future_reason'"), {"t": datetime.now(timezone.utc)})
    r = client.get("/api/portal/me", headers=auth(token))
    assert r.status_code == 401 and r.json() == {
        "detail": security.ENDED_SENTENCES["signed_out"], "code": "signed_out"}


def test_a_lesson_heartbeat_does_not_keep_the_session_alive(client, fake_pa, clock):
    """Gate 1 (chat 9): a lesson left open in a tab beats every 3 s - that is
    not the person at the computer. It still needs a live session."""
    make_employee(fake_pa, "ann@acme.test")
    token = sign_in(client, "ann@acme.test")["session"]
    aid = client.get("/api/portal/assignments").json()[0]["id"]
    seen = _row(token).last_seen_at
    clock.advance(minutes=5)
    beat = client.post(f"/api/portal/assignments/{aid}/heartbeat", json={"seconds": 3},
                       headers=_csrf(client))
    assert beat.status_code == 200 and _row(token).last_seen_at == seen
    clock.advance(minutes=26)
    late = client.post(f"/api/portal/assignments/{aid}/heartbeat", json={"seconds": 3},
                       headers=_csrf(client))
    assert late.status_code == 401 and late.json()["code"] == "idle"


def test_any_other_request_counts_as_activity(client, fake_pa, clock):
    make_employee(fake_pa, "ann@acme.test")
    token = sign_in(client, "ann@acme.test")["session"]
    clock.advance(minutes=5)
    assert client.get("/api/portal/me").status_code == 200
    assert _row(token).last_seen_at == clock.t


def test_a_tab_never_acts_for_another_account(client, fake_pa, clock):
    """The SPA names the account its tab shows (X-Portal-As); when the
    browser's session is now someone else's - signed in again in another
    tab - the request is refused before anything happens (no change, no
    activity): 409 other_account."""
    make_employee(fake_pa, "ann@acme.test")
    bob = make_employee(fake_pa, "bob@acme.test")
    ann = sign_in(client, "ann@acme.test")["user"]["id"]
    client.post(LOGOUT, headers=_csrf(client))
    token = sign_in(client, "bob@acme.test")["session"]          # the other tab
    pid = client.get("/api/portal/policies").json()[0]["id"]
    seen = _row(token).last_seen_at
    clock.advance(minutes=5)
    as_ann = {**_csrf(client), security.AS_HEADER: ann}
    for r in (client.get("/api/portal/me", headers=as_ann),
              client.post(f"/api/portal/policies/{pid}/ack", headers=as_ann)):
        assert r.status_code == 409 and r.json()["code"] == "other_account"
        assert "another account" in r.json()["detail"]
    assert _row(token).last_seen_at == seen
    db = dbm.SessionLocal()
    try:
        assert db.query(m.PolicyAck).filter_by(user_id=bob).count() == 0
    finally:
        db.close()
    as_bob = {**_csrf(client), security.AS_HEADER: bob}
    assert client.post(f"/api/portal/policies/{pid}/ack", headers=as_bob).status_code == 200


def test_a_tab_never_signs_out_another_account(client, fake_pa):
    """Review CR-L2 / PY-L3: tab A shows Ann, Bob signed in in tab B - "Sign
    out" in A must not sign Bob out (409, like every other request). Without
    the header (the link page: whoever is there) it signs out."""
    make_employee(fake_pa, "ann@acme.test")
    make_employee(fake_pa, "bob@acme.test")
    ann = sign_in(client, "ann@acme.test")["user"]["id"]
    client.post(LOGOUT, headers=_csrf(client))
    bob = sign_in(client, "bob@acme.test")["session"]
    r = client.post(LOGOUT, headers={**_csrf(client), security.AS_HEADER: ann})
    assert r.status_code == 409 and r.json()["code"] == "other_account"
    assert r.headers.get_list("set-cookie") == []            # Bob's cookies stay
    assert _row(bob).revoked_at is None
    assert client.get("/api/portal/me").status_code == 200
    assert client.post(LOGOUT, headers=_csrf(client)).status_code == 200
    assert _row(bob).revoked_reason == "signed_out"


def test_a_signed_out_tab_is_told_signed_out_not_other_account(client, fake_pa):
    make_employee(fake_pa, "ann@acme.test")
    ann = sign_in(client, "ann@acme.test")["user"]["id"]
    client.post(LOGOUT, headers=_csrf(client))
    r = client.get("/api/portal/me", headers={security.AS_HEADER: ann})
    assert r.status_code == 401 and r.json()["code"] == "signed_out"


@pytest.mark.parametrize("change, status, code", [
    ("removed", 401, "removed"), ("unconfirmed", 401, "signed_out"), ("departed", 403, None)])
def test_the_account_is_checked_on_every_request(client, fake_pa, change, status, code):
    uid = make_employee(fake_pa, "ann@acme.test")
    sign_in(client, "ann@acme.test")
    db = dbm.SessionLocal()
    try:
        user = db.get(m.PortalUser, uid)
        if change == "removed":
            db.delete(user)
        elif change == "unconfirmed":
            user.confirmed_at = None
        else:
            user.status = m.STATUS_DEPARTED
        db.commit()
    finally:
        db.close()
    r = client.get("/api/portal/me")
    assert r.status_code == status
    if code:
        assert r.json()["code"] == code
    else:
        assert "closed" in r.json()["detail"]


def test_an_administrator_session_is_no_employee_session(client, fake_pa):
    """The kinds never mix: a portal admin's token on an employee page is
    simply signed out."""
    db = dbm.SessionLocal()
    try:
        token, _ = sessions.issue(db, sessions.ADMIN, "pa-user-1")
        db.commit()
    finally:
        db.close()
    r = client.get("/api/portal/me", headers=auth(token))
    assert r.status_code == 401 and r.json()["code"] == "signed_out"


def test_the_portal_cookies_never_share_a_name_with_the_consoles():
    """Browsers keep cookies per host, not per port: on the one-click install
    the console (localhost:8000) and the portal (localhost:8100) share one
    cookie jar - a shared name would let one app's sign-in replace the
    other's. Read from the backend's source (both packages are `app`)."""
    src = (Path(__file__).resolve().parents[3] / "backend" / "app" / "api" /
           "security.py").read_text(encoding="utf-8")
    console = set(re.findall(r'^(?:SESSION|CSRF)_COOKIE = "([^"]+)"', src, re.M))
    console |= set(re.findall(r'"([^"]+)"', re.search(r"^LEGACY_COOKIES = \(([^)]*)\)",
                                                      src, re.M).group(1)))
    assert len(console) == 4
    portal = {security.EMPLOYEE_SESSION_COOKIE, security.EMPLOYEE_CSRF_COOKIE,
              security.ADMIN_SESSION_COOKIE, security.ADMIN_CSRF_COOKIE}
    assert len(portal) == 4
    assert not ({*console, *(f"__Host-{c}" for c in console)}
                & {*portal, *(f"__Host-{p}" for p in portal)})
