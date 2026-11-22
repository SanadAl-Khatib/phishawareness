"""Portal administrators' server-side sessions (Phase 6a-2; Gate 1 Q5 A).

An administrator signs in with their PhishAwareness account: the backend's
/auth/verify checks it and starts a PORTAL ADMIN session there, whose token
only the portal SERVER keeps (encrypted, in the admin's portal session); the
browser gets the portal's own httpOnly cookie. The portal asks PhishAwareness
again at most once a minute whether that session still stands - an ended one
ends the portal session with PhishAwareness's reason; who they are (role,
organisation) always comes from that answer. When PhishAwareness cannot be
reached, the portal goes on for at most 5 minutes after the last good answer,
then refuses (fail closed) until it can ask again.
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.db as dbm
from app import models as m
from app import security, sessions
from app.config import settings
from app.main import app
from app.tests.accounts import admin_sign_in, make_employee, old_portal_token, sign_in
from app.tests.conftest import auth, set_setting

pytestmark = pytest.mark.usefixtures("file_db")
LOGIN = "/api/portal/admin/auth/login"
LOGOUT = "/api/portal/admin/auth/logout"
SESSION = "/api/portal/admin/auth/session"
KEEPALIVE = "/api/portal/admin/auth/session/keepalive"
OVERVIEW = "/api/portal/admin/overview"
SETTINGS = "/api/portal/admin/settings"
FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:131.0) Gecko/20100101 Firefox/131.0"


class Clock:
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
        row = db.query(m.PortalSession).filter_by(
            token_hash=sessions.hash_token(session_token)).one()
        _ = row.backend_token              # loaded (deferred) before the session closes
        db.expunge(row)
        return row
    finally:
        db.close()


def _csrf(client) -> dict:
    return {security.CSRF_HEADER: client.cookies.get(security.ADMIN_CSRF_COOKIE)}


def _cookie_lines(response) -> dict:
    out = {}
    for line in response.headers.get_list("set-cookie"):
        name, _, rest = line.partition("=")
        out[name] = rest.lower()
    return out


# --- signing in -----------------------------------------------------------------
def test_signing_in_keeps_the_backend_session_on_the_server(client, fake_pa, file_db):
    r = client.post(LOGIN, json={"email": "ops@acme.test", "password": "x", "code": "123456"})
    assert r.status_code == 200, r.text
    backend_token = fake_pa.last_token
    cookies = _cookie_lines(r)
    session_cookie = cookies[security.ADMIN_SESSION_COOKIE]
    assert "httponly" in session_cookie and "samesite=strict" in session_cookie
    assert "httponly" not in cookies[security.ADMIN_CSRF_COOKIE]
    token = r.cookies[security.ADMIN_SESSION_COOKIE]
    assert backend_token not in r.text and backend_token not in str(r.headers)
    assert "access_token" not in r.json() and token not in r.text
    body = r.json()
    assert body["admin"] == {"id": "pa-ops@acme.test", "email": "ops@acme.test",
                             "role": "org_admin", "tenant_id": "T1"}
    row = _row(token)
    assert body["signed_in_until"] == row.expires_at.isoformat()
    assert (row.kind, row.subject, row.role, row.tenant_id, row.backend_token) == (
        "admin", "pa-ops@acme.test", "org_admin", "T1", backend_token)
    with file_db.connect() as c:
        stored = c.execute(text("SELECT backend_token FROM portal_sessions")).scalar()
    assert stored and backend_token not in stored          # encrypted at rest


def test_the_admins_own_address_and_browser_go_to_phishawareness(fake_pa):
    """Review S5: the backend's session and rate budget are the admin's, not
    the portal server's."""
    TestClient(app, headers={"user-agent": FIREFOX}).post(
        LOGIN, json={"email": "ops@acme.test", "password": "x", "code": "123456"})
    assert fake_pa.verified[-1] == ("ops@acme.test", "testclient", FIREFOX)


def test_the_portal_proves_it_is_the_organisations_own_when_it_forwards(fake_pa):
    """Review PY-M3, end to end: the backend believes the admin's address and
    browser only with this portal's service token and organisation - without
    them S5 is off (dropping the connection from the sign-in did that with
    every test green)."""
    set_setting(pa_service_token="svc-token-of-this-portal", pa_tenant_id="T1")
    TestClient(app, client=("198.51.100.7", 1), headers={"user-agent": FIREFOX}).post(
        LOGIN, json={"email": "ops@acme.test", "password": "x", "code": "123456"})
    assert fake_pa.forwarded[-1] == {
        "X-Portal-Token": b"svc-token-of-this-portal", "X-Portal-Tenant": b"T1",
        "X-Portal-Client-IP": "198.51.100.7", "X-Portal-Client-UA": FIREFOX.encode("latin-1"),
        "X-Portal-Client-Device": ""}                 # no device cookie yet (Phase 7a, N5)


def test_the_admin_cookie_opens_the_admin_pages_and_nothing_else(client, fake_pa):
    admin_sign_in(client)
    assert client.get(OVERVIEW).status_code == 200
    r = client.get("/api/portal/me")                       # an employee page
    assert r.status_code == 401 and r.json()["code"] == "signed_out"


def test_one_browser_may_hold_an_employee_and_an_admin_session(client, fake_pa):
    make_employee(fake_pa, "ann@acme.test")
    sign_in(client, "ann@acme.test")
    admin_sign_in(client)
    assert client.get("/api/portal/me").status_code == 200
    assert client.get(OVERVIEW).status_code == 200
    assert client.post(LOGOUT, headers=_csrf(client)).status_code == 200
    assert client.get("/api/portal/me").status_code == 200    # her session stays
    assert client.get(OVERVIEW).status_code == 401


def test_an_admin_change_by_cookie_needs_the_csrf_value(client, fake_pa):
    admin_sign_in(client)
    body = {"inperson_after_days": 12}
    assert client.put(SETTINGS, json=body).status_code == 403
    assert client.put(SETTINGS, json=body, headers=_csrf(client)).status_code == 200


def test_an_old_admin_token_opens_nothing(client, fake_pa):
    old = old_portal_token({"sub": "ops@acme.test", "kind": "admin", "role": "super_admin",
                            "tenant_id": None, "exp": 4102444800})
    r = client.get(OVERVIEW, headers=auth(old))
    assert r.status_code == 401 and r.json()["code"] == "signed_out"


def test_a_newer_admin_sign_in_ends_the_older_one(fake_pa):
    first = TestClient(app)
    admin_sign_in(first)
    admin_sign_in(TestClient(app, headers={"user-agent": FIREFOX}))
    r = first.get(OVERVIEW)
    assert r.status_code == 401 and r.json()["code"] == "signed_in_elsewhere"
    assert r.json()["where"]["browser"] == "Firefox on Windows"


@pytest.mark.parametrize("why", ["role", "tenant"])
def test_a_sign_in_the_portal_refuses_ends_the_backend_session_it_made(client, fake_pa, why):
    """/verify started a PhishAwareness session: the portal says it is not
    wanted rather than leaving it open for half an hour."""
    set_setting(pa_tenant_id="T1")
    if why == "role":
        fake_pa.roles["viewer@acme.test"] = "dept_viewer"
    else:
        fake_pa.tenants["viewer@acme.test"] = "T2"
    r = client.post(LOGIN, json={"email": "viewer@acme.test", "password": "x", "code": "123456"})
    assert r.status_code == 403 and not r.cookies
    assert fake_pa.logouts == [fake_pa.last_token]


@pytest.mark.parametrize("answer", [
    {"role": "org_admin", "tenant_id": "T1", "user_id": "U1"},             # before 6a-1
    {"role": "org_admin", "tenant_id": "T1", "session_token": "pas_x"},    # no account id
    {"role": "org_admin", "tenant_id": "T1", "user_id": "U1", "session_token": ""}])
def test_without_a_backend_session_there_is_no_portal_session(client, monkeypatch, answer):
    """A PhishAwareness from before Phase 6a-1 answers without a session
    token: nothing could be re-checked - no portal session at all."""
    import httpx

    class Answer:
        status_code = 200

        def json(self):
            return answer
    monkeypatch.setattr(httpx, "post", lambda *a, **k: Answer())
    r = client.post(LOGIN, json={"email": "ops@acme.test", "password": "x", "code": "123456"})
    assert r.status_code == 503 and not r.cookies


def test_two_first_sign_ins_of_different_organisations_cannot_both_claim_the_portal(
        client, fake_pa, file_db, monkeypatch):
    """Review SEC-L4: an unbound portal is claimed by its first admin's
    organisation. Two first sign-ins of different organisations both read
    "unbound" and the second overwrote the claim - the first admin then
    worked on a portal bound to the other one until the next check. The
    claim is decided under the write lock: here the other organisation's
    sign-in lands just before this one takes it."""
    set_setting(pa_tenant_id=None)
    monkeypatch.setattr(settings, "PA_TENANT_ID", "")
    lock = sessions.lock_subject

    def meanwhile(db, kind, subject):
        monkeypatch.setattr(sessions, "lock_subject", lock)            # once
        with file_db.begin() as c:
            c.execute(text("UPDATE settings SET pa_tenant_id = 'T2' WHERE id = 'singleton'"))
        return lock(db, kind, subject)
    monkeypatch.setattr(sessions, "lock_subject", meanwhile)
    r = client.post(LOGIN, json={"email": "ops@acme.test", "password": "x", "code": "123456"})     # of T1
    assert r.status_code == 403 and "different organisation" in r.json()["detail"]
    assert fake_pa.logouts == [fake_pa.last_token]
    with file_db.connect() as c:
        assert c.execute(text("SELECT pa_tenant_id FROM settings")).scalar() == "T2"
        assert c.execute(text("SELECT count(*) FROM portal_sessions")).scalar() == 0


def test_a_sign_in_lets_go_of_its_database_connection_while_phishawareness_checks_it(
        client, fake_pa, file_db, monkeypatch):
    """Re-review RR-4 (the SEC-M1 pattern): the sign-in held its pooled
    connection during /auth/verify (up to 10 s) - ~15 sign-ins against a slow
    PhishAwareness, anyone's, used the whole pool."""
    from app import pa_client as pa
    held, verify = [], pa.login_verify

    def slow(*args, **kwargs):
        held.append(file_db.pool.checkedout())
        return verify(*args, **kwargs)
    monkeypatch.setattr(pa, "login_verify", slow)
    admin_sign_in(client)
    assert held == [0]
    assert client.get(OVERVIEW).status_code == 200


def test_a_sign_in_the_busy_database_refuses_ends_the_backend_session_it_made(
        client, fake_pa, file_db, monkeypatch):
    """Review CR-L3 / PY-L1: /auth/verify had already started a portal admin
    session at PhishAwareness. A busy database here means no sign-in at all -
    that session must not live on with nobody to end it."""
    monkeypatch.setattr(security, "SIGN_IN_WAIT_MS", 200)
    holder = file_db.connect()
    holder.exec_driver_sql("BEGIN IMMEDIATE")
    try:
        r = client.post(LOGIN, json={"email": "ops@acme.test", "password": "x", "code": "123456"})
    finally:
        holder.rollback()
        holder.close()
    assert r.status_code == 503 and r.headers["retry-after"]
    # the code was used at PhishAwareness: the next try takes a new one (review FX21)
    assert r.json() == {"detail": "The server is busy - try again in a moment, with a new code: the one "
                                  "you typed has been used."}
    assert fake_pa.logouts == [fake_pa.last_token]
    with file_db.connect() as c:
        assert c.execute(text("SELECT count(*) FROM portal_sessions")).scalar() == 0


def test_a_sign_in_that_could_not_be_saved_ends_the_backend_session_it_made(
        fake_pa, file_db, monkeypatch):
    """... telling PhishAwareness with nothing held here: the half-written
    sign-in is rolled back first (no write lock kept while it answers)."""
    from sqlalchemy.exc import IntegrityError

    from app import pa_client as pa
    issue = sessions.issue

    def broken(db, *args, **kwargs):
        issue(db, *args, **kwargs)
        db.flush()
        raise IntegrityError("INSERT INTO portal_sessions", {}, Exception("constraint"))
    held, tell = [], pa.portal_logout

    def told(*args, **kwargs):
        held.append(file_db.pool.checkedout())
        return tell(*args, **kwargs)
    monkeypatch.setattr(sessions, "issue", broken)
    monkeypatch.setattr(pa, "portal_logout", told)
    r = TestClient(app, raise_server_exceptions=False).post(
        LOGIN, json={"email": "ops@acme.test", "password": "x", "code": "123456"})
    assert r.status_code == 500
    assert fake_pa.logouts == [fake_pa.last_token] and held == [0]


# --- asking PhishAwareness again ---------------------------------------------------
def test_phishawareness_is_asked_again_at_most_once_a_minute(client, fake_pa, clock):
    token = admin_sign_in(client)["session"]
    clock.advance(seconds=59)
    assert client.get(OVERVIEW).status_code == 200
    assert fake_pa.checks == []                    # checked at the sign-in
    clock.advance(seconds=1)
    assert client.get(OVERVIEW).status_code == 200
    assert fake_pa.checks == [fake_pa.last_token]
    assert _row(token).backend_checked_at == clock.t
    clock.advance(seconds=30)
    client.get(OVERVIEW)
    assert len(fake_pa.checks) == 1


@pytest.mark.parametrize("code", ["password_changed", "removed", "idle", "signed_out"])
def test_a_session_phishawareness_ended_ends_the_portal_session(client, fake_pa, clock, code):
    token = admin_sign_in(client)["session"]
    fake_pa.end(fake_pa.last_token, code)
    clock.advance(minutes=2)
    r = client.get(OVERVIEW)
    assert r.status_code == 401 and r.json()["code"] == code
    row = _row(token)
    assert row.revoked_reason == code and row.backend_token is None
    clock.advance(minutes=2)
    again = client.get(OVERVIEW)
    assert again.json()["code"] == code and len(fake_pa.checks) == 1   # not asked again


def test_a_confirm_again_from_phishawareness_is_kept_as_signed_out_not_a_pause(client, fake_pa, clock):
    """Phase 7a, FX13 (review SECURITY Q-C): `confirm_again` is no end - it is
    the portal's own pause. Were PhishAwareness ever to send it for a session
    it has ended, the portal ends its session as signed_out and says so - not
    a 401 the page reads as "type your code", for a session already gone."""
    token = admin_sign_in(client)["session"]
    fake_pa.end(fake_pa.last_token, "confirm_again")
    clock.advance(minutes=2)
    r = client.get(OVERVIEW)
    assert (r.status_code, r.json()["code"]) == (401, "signed_out")
    assert r.json()["detail"] == security.ENDED_SENTENCES["signed_out"]
    assert _row(token).revoked_reason == "signed_out"


def test_where_the_newer_backend_sign_in_came_from_is_passed_on(client, fake_pa, clock):
    admin_sign_in(client)
    where = {"at": "2026-10-09T09:05:00+00:00", "browser": "Edge on Windows",
             "network": "203.0.113.0/24"}
    fake_pa.end(fake_pa.last_token, "signed_in_elsewhere", where)
    clock.advance(minutes=2)
    r = client.get(OVERVIEW)
    assert r.json() == {"detail": security.ENDED_SENTENCES["signed_in_elsewhere"],
                        "code": "signed_in_elsewhere", "where": where}


def test_who_the_admin_is_comes_from_phishawareness_each_time(client, fake_pa, clock):
    """A demotion from organisation admin to operator applies at the next
    check: the settings close; a role with no portal access ends it."""
    token = admin_sign_in(client)["session"]
    assert client.get(SETTINGS).status_code == 200
    fake_pa.sessions[fake_pa.last_token]["role"] = "operator"
    clock.advance(minutes=1)
    assert client.get(SETTINGS).status_code == 403
    assert client.get(OVERVIEW).status_code == 200
    assert _row(token).role == "operator"
    fake_pa.sessions[fake_pa.last_token]["role"] = "dept_viewer"
    clock.advance(minutes=1)
    r = client.get(OVERVIEW)
    assert r.status_code == 401 and r.json()["code"] == "access_changed"


def test_an_answer_that_cannot_be_noted_still_applies_to_this_request(
        client, fake_pa, file_db, clock):
    """The database is busy, so the check is not saved (the next request asks
    again) - but this request already goes by PhishAwareness's new answer."""
    admin_sign_in(client)
    fake_pa.sessions[fake_pa.last_token]["role"] = "operator"
    clock.advance(minutes=1)
    holder = file_db.connect()
    holder.exec_driver_sql("BEGIN IMMEDIATE")
    try:
        r = client.get(SETTINGS)
    finally:
        holder.rollback()
        holder.close()
    assert r.status_code == 403
    assert len(fake_pa.checks) == 1


def test_an_admin_moved_to_another_organisation_is_signed_out(client, fake_pa, clock):
    set_setting(pa_tenant_id="T1")
    admin_sign_in(client)
    fake_pa.sessions[fake_pa.last_token]["tenant_id"] = "T2"
    clock.advance(minutes=1)
    r = client.get(OVERVIEW)
    assert r.status_code == 401 and r.json()["code"] == "access_changed"


def test_the_sign_in_says_who_the_admin_is_as_the_session_does(client, fake_pa):
    """Review CR-L6: a super admin (no organisation) on a portal bound to T1 -
    the sign-in answered tenant T1 (the portal's), the session None (theirs)."""
    set_setting(pa_tenant_id="T1")
    fake_pa.roles["root@acme.test"] = "super_admin"
    fake_pa.tenants["root@acme.test"] = None
    signed = admin_sign_in(client, "root@acme.test")
    session = client.get(SESSION).json()
    assert signed["admin"] == {k: session[k] for k in ("id", "email", "role", "tenant_id")}
    assert signed["admin"]["tenant_id"] is None


def test_a_super_admin_may_belong_to_no_organisation(client, fake_pa, clock):
    set_setting(pa_tenant_id="T1")
    fake_pa.roles["root@acme.test"] = "super_admin"
    fake_pa.tenants["root@acme.test"] = None
    admin_sign_in(client, "root@acme.test")
    clock.advance(minutes=1)
    assert client.get(SETTINGS).status_code == 200


def test_unreachable_phishawareness_is_trusted_for_five_minutes_then_refused(
        client, fake_pa, clock):
    token = admin_sign_in(client)["session"]
    fake_pa.reachable = False
    clock.advance(minutes=4, seconds=59)
    assert client.get(OVERVIEW).status_code == 200
    clock.advance(seconds=1)
    r = client.get(OVERVIEW)
    assert r.status_code == 503 and r.headers["retry-after"]
    assert "PhishAwareness" in r.json()["detail"]
    assert _row(token).revoked_at is None            # on hold, not ended
    fake_pa.reachable = True
    clock.advance(seconds=security.CHECK_PAUSE.total_seconds())    # asked again after the pause
    assert client.get(OVERVIEW).status_code == 200
    assert _row(token).backend_checked_at == clock.t


def test_an_outage_is_asked_about_once_in_a_while_not_on_every_request(
        client, fake_pa, clock):
    """Review CR-M3 / PY-M2 / SEC-M1: after a check got no answer, that
    session's requests do not ask again for CHECK_PAUSE - each would wait for
    PhishAwareness's timeout on a worker the employees' requests share."""
    admin_sign_in(client)
    fake_pa.reachable = False
    clock.advance(minutes=1)
    for _ in range(5):
        assert client.get(OVERVIEW).status_code == 200
        clock.advance(seconds=2)
    assert len(fake_pa.checks) == 1
    clock.advance(seconds=4)                         # 14 s after the failed check
    assert client.get(OVERVIEW).status_code == 200
    assert len(fake_pa.checks) == 1
    clock.advance(seconds=1)                         # 15 s: asked again
    assert client.get(OVERVIEW).status_code == 200
    assert len(fake_pa.checks) == 2


def test_within_the_pause_the_five_minutes_still_run_out(client, fake_pa, clock):
    token = admin_sign_in(client)["session"]
    fake_pa.reachable = False
    clock.advance(minutes=4, seconds=55)
    assert client.get(OVERVIEW).status_code == 200   # asked: no answer
    clock.advance(seconds=5)
    r = client.get(OVERVIEW)
    assert r.status_code == 503 and r.headers["retry-after"]
    assert len(fake_pa.checks) == 1                  # refused without asking again
    assert _row(token).revoked_at is None


def test_staying_signed_in_asks_even_within_the_pause(client, fake_pa, clock):
    admin_sign_in(client)
    fake_pa.reachable = False
    clock.advance(minutes=1)
    assert client.get(OVERVIEW).status_code == 200
    fake_pa.reachable = True
    assert client.post(KEEPALIVE, headers=_csrf(client)).status_code == 200
    assert len(fake_pa.checks) == 2


def test_the_notes_of_unanswered_checks_do_not_pile_up(client, fake_pa, clock, monkeypatch):
    """A failed check drops the other sessions' notes whose pause is over."""
    token = admin_sign_in(client)["session"]
    fake_pa.reachable = False
    clock.advance(minutes=1)
    recent = clock.t - security.CHECK_PAUSE + timedelta(seconds=1)
    notes = {"old": clock.t - security.CHECK_PAUSE, "recent": recent}
    monkeypatch.setattr(security, "_check_failed", notes)
    client.get(OVERVIEW)
    assert notes == {"recent": recent, _row(token).id: clock.t}


def test_the_request_lets_go_of_its_database_connection_while_phishawareness_answers(
        client, fake_pa, file_db, clock, monkeypatch):
    """Review SEC-M1: each admin request waiting on PhishAwareness held its
    pooled connection - with a slow PhishAwareness ~15 of them used the whole
    pool and the employees' requests waited, then failed."""
    from app import pa_client as pa
    admin_sign_in(client)
    held, answer = [], pa.portal_session

    def slow(*args, **kwargs):
        held.append(file_db.pool.checkedout())
        return answer(*args, **kwargs)
    monkeypatch.setattr(pa, "portal_session", slow)
    clock.advance(minutes=1)
    assert client.get(SETTINGS).status_code == 200       # the answer still applies
    assert held == [0]
    fake_pa.sessions[fake_pa.last_token]["role"] = "operator"
    clock.advance(minutes=1)
    assert client.get(SETTINGS).status_code == 403       # ... and the new role does
    fake_pa.end(fake_pa.last_token, "password_changed")
    clock.advance(minutes=1)
    r = client.get(OVERVIEW)
    assert r.status_code == 401 and r.json()["code"] == "password_changed"
    assert held == [0, 0, 0]


def test_a_backend_token_that_cannot_be_read_signs_the_admin_out(client, fake_pa, clock,
                                                                monkeypatch):
    """A new PORTAL_ENCRYPTION_KEY (until Phase 6c re-encrypts every row):
    the stored PhishAwareness session cannot be read - signed out, not a 500."""
    from cryptography.fernet import Fernet
    token = admin_sign_in(client)["session"]
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", "")
    clock.advance(minutes=1)
    r = client.get(OVERVIEW)
    assert r.status_code == 401 and r.json()["code"] == "signed_out"
    assert fake_pa.checks == []
    # ended here, its unreadable token dropped (review PY-L5: only the 401
    # was checked - it passed with the ending removed)
    with dbm.engine.connect() as c:
        reason, stored = c.execute(text(
            "SELECT revoked_reason, backend_token FROM portal_sessions WHERE token_hash = :h"),
            {"h": sessions.hash_token(token)}).one()
    assert (reason, stored) == ("signed_out", None)


# --- the PhishAwareness the session came from (review SEC-L2) -----------------------
def test_a_changed_phishawareness_address_ends_the_session_without_sending_its_token(
        client, fake_pa, clock):
    """An organisation admin points the portal at another server (Settings):
    every signed-in admin's stored token would have gone there at the next
    check, and that server's answer decided their role."""
    token = admin_sign_in(client)["session"]
    set_setting(pa_base_url="https://pa.elsewhere.example")
    clock.advance(minutes=1)
    r = client.get(OVERVIEW)
    assert r.status_code == 401 and r.json()["code"] == "access_changed"
    assert fake_pa.checks == []
    row = _row(token)
    assert row.revoked_reason == "access_changed" and row.backend_token is None


def test_the_same_address_with_a_trailing_slash_is_the_same(client, fake_pa, clock, monkeypatch):
    """PA_BASE_URL from the environment, written with a slash at the end."""
    set_setting(pa_base_url=None)
    monkeypatch.setattr(settings, "PA_BASE_URL", "https://pa.acme.test/")
    admin_sign_in(client)
    clock.advance(minutes=1)
    assert client.get(OVERVIEW).status_code == 200 and len(fake_pa.checks) == 1


def test_signing_out_tells_only_the_phishawareness_the_session_came_from(client, fake_pa):
    admin_sign_in(client)
    backend, came_from = fake_pa.last_token, fake_pa.login_bases[-1]
    set_setting(pa_base_url="https://pa.elsewhere.example")
    assert client.post(LOGOUT, headers=_csrf(client)).status_code == 200
    assert fake_pa.told == [(came_from, backend)]


def test_an_answer_about_another_account_ends_the_session(client, fake_pa, clock):
    token = admin_sign_in(client)["session"]
    fake_pa.sessions[fake_pa.last_token]["user_id"] = "pa-someone-else"
    clock.advance(minutes=1)
    r = client.get(OVERVIEW)
    assert r.status_code == 401 and r.json()["code"] == "access_changed"
    assert _row(token).revoked_reason == "access_changed"


def test_a_session_from_before_the_address_was_kept_ends_at_its_next_check(
        client, fake_pa, clock):
    token = admin_sign_in(client)["session"]
    with dbm.engine.begin() as c:
        c.execute(text("UPDATE portal_sessions SET pa_base_url = NULL"))
    clock.advance(minutes=1)
    r = client.get(OVERVIEW)
    assert r.status_code == 401 and r.json()["code"] == "access_changed"
    assert fake_pa.checks == [] and _row(token).backend_token is None


def test_signing_out_a_session_that_does_not_say_where_it_came_from_tells_no_one(client, fake_pa):
    token = admin_sign_in(client)["session"]
    with dbm.engine.begin() as c:
        c.execute(text("UPDATE portal_sessions SET pa_base_url = NULL"))
    assert client.post(LOGOUT, headers=_csrf(client)).status_code == 200
    assert fake_pa.told == [] and _row(token).revoked_reason == "signed_out"


# --- the session itself -------------------------------------------------------------
def test_asking_whether_still_signed_in_asks_no_one_and_is_not_activity(client, fake_pa, clock):
    token = admin_sign_in(client)["session"]
    clock.advance(minutes=5)
    r = client.get(SESSION)
    assert r.status_code == 200
    body = r.json()
    assert (body["id"], body["email"], body["role"]) == (
        "pa-ops@acme.test", "ops@acme.test", "org_admin")
    assert fake_pa.checks == [] and _row(token).last_seen_at < clock.t
    assert datetime.fromisoformat(body["idle_until"]) == _row(token).last_seen_at + sessions.IDLE
    assert datetime.fromisoformat(body["now"]) == clock.t


def test_staying_signed_in_asks_phishawareness_and_starts_the_half_hour_again(
        client, fake_pa, clock):
    """"Stay signed in" keeps the backend's session alive too: it asks at
    once, whenever the last check was."""
    token = admin_sign_in(client)["session"]
    clock.advance(seconds=30)                      # the sign-in's check was just now
    r = client.post(KEEPALIVE, headers=_csrf(client))
    assert r.status_code == 200
    assert fake_pa.checks == [fake_pa.last_token]
    clock.advance(minutes=2)
    r = client.post(KEEPALIVE, headers=_csrf(client))
    assert datetime.fromisoformat(r.json()["idle_until"]) == clock.t + sessions.IDLE
    assert _row(token).last_seen_at == clock.t and len(fake_pa.checks) == 2


def test_staying_signed_in_answers_with_the_check_it_just_made(client, fake_pa, clock, monkeypatch):
    """Review PY-L4: the forced check's answer could not be noted (the
    database busy for a moment), the activity write then went through - and
    the answer was built from the row read again after it: the OLD role and
    email, which the SPA then showed."""
    from sqlalchemy.exc import OperationalError
    admin_sign_in(client)
    fake_pa.sessions[fake_pa.last_token].update(role="operator", email="ops.new@acme.test")

    def busy(*args, **kwargs):
        raise OperationalError("UPDATE portal_sessions", {}, Exception("database is locked"))
    monkeypatch.setattr(security, "side_write", busy)          # the check's note only
    clock.advance(minutes=2)
    r = client.post(KEEPALIVE, headers=_csrf(client))
    assert r.status_code == 200
    assert (r.json()["role"], r.json()["email"]) == ("operator", "ops.new@acme.test")
    assert datetime.fromisoformat(r.json()["idle_until"]) == clock.t + sessions.IDLE


def test_staying_signed_in_says_when_it_could_not_be_written(client, fake_pa, file_db, clock):
    token = admin_sign_in(client)["session"]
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


def test_an_administrators_request_counts_as_activity(client, fake_pa, clock):
    token = admin_sign_in(client)["session"]
    clock.advance(minutes=5)
    assert client.get(OVERVIEW).status_code == 200
    assert _row(token).last_seen_at == clock.t


def test_a_tab_never_acts_for_another_administrator(client, fake_pa):
    first = admin_sign_in(client)["admin"]["id"]
    client.post(LOGOUT, headers=_csrf(client))
    admin_sign_in(client, "other@acme.test")
    r = client.get(OVERVIEW, headers={security.AS_HEADER: first})
    assert r.status_code == 409 and r.json()["code"] == "other_account"


def test_a_tab_never_signs_out_another_administrator(client, fake_pa):
    """Review CR-L2 / PY-L3: the sign-out too is refused for a tab that shows
    another administrator - nothing ends here or at PhishAwareness."""
    first = admin_sign_in(client)["admin"]["id"]
    client.post(LOGOUT, headers=_csrf(client))
    token = admin_sign_in(client, "other@acme.test")["session"]
    r = client.post(LOGOUT, headers={**_csrf(client), security.AS_HEADER: first})
    assert r.status_code == 409 and r.json()["code"] == "other_account"
    assert r.headers.get_list("set-cookie") == []
    assert _row(token).revoked_at is None and len(fake_pa.logouts) == 1


# --- signing out ----------------------------------------------------------------------
def test_signing_out_ends_both_sessions(client, fake_pa):
    token = admin_sign_in(client)["session"]
    backend = fake_pa.last_token
    r = client.post(LOGOUT, headers=_csrf(client))
    assert r.status_code == 200
    assert fake_pa.logouts == [backend]
    assert "max-age=0" in _cookie_lines(r)[security.ADMIN_SESSION_COOKIE]
    gone = TestClient(app).get(OVERVIEW, headers=auth(token))
    assert gone.status_code == 401 and gone.json()["code"] == "signed_out"


def test_another_site_cannot_sign_an_administrator_out(client, fake_pa):
    """Review SEC-L1: no usable session and not this portal's page - 204,
    no cookie touched; from the page (X-CSRF-Token) the cookies go."""
    admin_sign_in(client)
    r = TestClient(app).post(LOGOUT, headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 204 and r.headers.get_list("set-cookie") == []
    assert client.get(OVERVIEW).status_code == 200
    r = TestClient(app).post(LOGOUT, headers={security.CSRF_HEADER: ""})
    assert r.status_code == 200 and "max-age=0" in _cookie_lines(r)[security.ADMIN_SESSION_COOKIE]


def test_forgetting_an_ended_admin_sign_in_leaves_a_live_one_alone(client, fake_pa):
    token = admin_sign_in(client)["session"]
    r = client.post(LOGOUT + "?ended=1", headers=_csrf(client))
    assert r.status_code == 204 and r.headers.get_list("set-cookie") == []
    assert _row(token).revoked_at is None and fake_pa.logouts == []
    admin_sign_in(TestClient(app))                                # newest wins: this one ended
    r = client.post(LOGOUT + "?ended=1", headers=_csrf(client))
    assert r.status_code == 200 and "max-age=0" in _cookie_lines(r)[security.ADMIN_SESSION_COOKIE]


def test_signing_out_while_phishawareness_is_away_still_signs_out_here(client, fake_pa):
    token = admin_sign_in(client)["session"]
    fake_pa.reachable = False
    assert client.post(LOGOUT, headers=_csrf(client)).status_code == 200
    assert _row(token).revoked_reason == "signed_out"


def test_signing_out_by_cookie_needs_the_csrf_value(client, fake_pa):
    admin_sign_in(client)
    assert client.post(LOGOUT).status_code == 403
    assert fake_pa.logouts == []
    assert client.get(OVERVIEW).status_code == 200
