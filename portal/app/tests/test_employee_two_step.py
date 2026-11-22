"""Phase 6c step 3: an employee's sign-in in two steps (decision "2FA": an
authenticator app is required for every account; the 6b design calls the
portal reuses - handoff block "CHAT 21 - PHASE 6c GATE 1 PLAN").

The password (POST /auth/login) signs nobody in: it starts an UNFINISHED
sign-in in a cookie pair of its own, which opens nothing. The second step
completes it - the authenticator's code or a recovery code (/auth/login/code),
or, for an employee without an authenticator (a new account after its
activation, an older one at its next sign-in), setting one up
(/auth/totp/start, /auth/totp/confirm) - into a session with a NEW token.
"""
import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

import app.db as dbm
from app import middleware, sessions
from app import models as m
from app.accounts import links, totp
from app.config import settings
from app.mail import mailer, outbox
from app.main import app
from app.tests.accounts import (
    PASSWORD,
    code_for,
    make_employee,
    on_roster,
    password_step,
    recovery_codes_for,
    secret_of,
    sign_in,
    step_headers,
)
from app.tests.conftest import auth

STATE = "/api/portal/auth/login/state"
CODE = "/api/portal/auth/login/code"
CANCEL = "/api/portal/auth/login/cancel"
START = "/api/portal/auth/totp/start"
CONFIRM = "/api/portal/auth/totp/confirm"
ME = "/api/portal/me"
# the cookie names outside production (no __Host- prefix)
SESSION, PENDING, PENDING_CSRF = "portal_session", "portal_pending", "portal_pending_csrf"
ANN = "ann@acme.test"


@pytest.fixture(autouse=True)
def mail_env(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "ENV", "development")
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "MAIL_OUTBOX_DIR", str(tmp_path / "outbox"))
    monkeypatch.setattr(settings, "PORTAL_URL", "https://portal.example.test")


def _mail():
    assert mailer.wait_until_sent(10)
    return [outbox.read(x["id"]) for x in outbox.list_messages()]


def _wrong(secret):
    """Six digits that are no code of `secret` around the authenticator's now."""
    now = totp.step_at()
    near = {totp.code_at(secret, now + d) for d in (-1, 0, 1, 2)}
    return next(c for c in ("000000", "111111", "222222", "333333") if c not in near)


def _removed(response, name):
    """Did the answer remove the cookie `name`?"""
    return any(h.startswith(f"{name}=") and "max-age=0" in h.lower()
               for h in response.headers.get_list("set-cookie"))


def _audit(action):
    with dbm.SessionLocal() as db:
        return db.query(m.PortalAuditLog).filter_by(action=action).all()


def _user(email):
    with dbm.SessionLocal() as db:
        return db.query(m.PortalUser).filter_by(email=email).one()


# --- the password signs nobody in ----------------------------------------------
def test_the_password_alone_signs_nobody_in(client, fake_pa):
    make_employee(fake_pa, ANN)
    r = password_step(client, ANN)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["next"] == "code" and body["email"] == ANN
    assert set(r.cookies) == {PENDING, PENDING_CSRF}            # no session cookie
    left = datetime.fromisoformat(body["expires_at"]) - datetime.now(timezone.utc)
    assert timedelta(minutes=4) < left <= sessions.PENDING_FOR == timedelta(minutes=5)
    assert client.get(ME).status_code == 401
    assert client.get(ME, headers=auth(r.cookies[PENDING])).status_code == 401


def test_the_code_signs_in_with_a_new_token(client, fake_pa):
    make_employee(fake_pa, ANN)
    r = password_step(client, ANN)
    assert r.json()["next"] == "code"
    done = client.post(CODE, json={"code": code_for(secret_of(ANN))}, headers=step_headers(r))
    assert done.status_code == 200, done.text
    body = done.json()
    assert body["user"]["email"] == ANN and body["signed_in_until"]
    assert body["recovery_codes_left"] is None
    token = done.cookies[SESSION]
    assert token != r.cookies[PENDING]
    assert _removed(done, PENDING) and _removed(done, PENDING_CSRF)
    assert client.get(ME, headers=auth(token)).status_code == 200
    assert client.get(ME, headers=auth(r.cookies[PENDING])).status_code == 401


def test_a_wrong_code_is_counted_and_the_fifth_ends_the_sign_in(client, fake_pa):
    make_employee(fake_pa, ANN)
    secret = secret_of(ANN)
    r = password_step(client, ANN)
    assert r.json()["next"] == "code"
    h = step_headers(r)
    for left in (4, 3, 2, 1):
        a = client.post(CODE, json={"code": _wrong(secret)}, headers=h)
        assert (a.status_code, a.json()["code"], a.json()["tries_left"]) == (401, "wrong_code", left)
    last = client.post(CODE, json={"code": _wrong(secret)}, headers=h)
    assert (last.status_code, last.json()["code"]) == (401, "start_again")
    assert _removed(last, PENDING) and _removed(last, PENDING_CSRF)
    again = client.post(CODE, json={"code": code_for(secret)}, headers=h)
    assert (again.status_code, again.json()["code"]) == (401, "start_again")
    [row] = _audit("sign_in_tries_used_up")
    assert (row.subject_email, row.detail["step"]) == (ANN, "code")


def test_an_empty_code_is_no_try(client, fake_pa):
    """Review PY5 (6c): `{"code": ""}` was checked - counted on the sign-in and
    on the account (the backend answers 422 for it, as here now)."""
    make_employee(fake_pa, ANN)
    secret = secret_of(ANN)
    h = step_headers(password_step(client, ANN))
    assert client.post(CODE, json={"code": ""}, headers=h).status_code == 422
    a = client.post(CODE, json={"code": _wrong(secret)}, headers=h)
    assert a.json()["tries_left"] == 4
    with dbm.SessionLocal() as db:
        assert db.query(m.PortalUserTotp).one().failed_count == 1


def test_ten_wrong_codes_lock_code_checking_for_a_while(client, fake_pa):
    make_employee(fake_pa, ANN)
    secret = secret_of(ANN)
    for _ in range(2):
        r = password_step(client, ANN)
        h = step_headers(r)
        for _ in range(4):
            assert client.post(CODE, json={"code": _wrong(secret)}, headers=h).status_code == 401
        fifth = client.post(CODE, json={"code": _wrong(secret)}, headers=h)
    assert (fifth.status_code, fifth.json()["code"]) == (429, "locked")
    assert int(fifth.headers["Retry-After"]) > 14 * 60
    until = datetime.fromisoformat(fifth.json()["until"])
    assert timedelta(minutes=14) < until - datetime.now(timezone.utc) <= timedelta(minutes=15)
    r = password_step(client, ANN)
    right = client.post(CODE, json={"code": code_for(secret)}, headers=step_headers(r))
    assert (right.status_code, right.json()["code"]) == (429, "locked")   # not even checked
    [row] = _audit("two_step_locked")                                     # written once
    assert row.subject_email == ANN and row.detail["at"] == "sign_in"


def test_a_recovery_code_signs_in_once_and_tells_the_employee(client, fake_pa):
    uid = make_employee(fake_pa, ANN)
    codes = recovery_codes_for(uid)
    r = password_step(client, ANN)
    done = client.post(CODE, json={"code": codes[0]}, headers=step_headers(r))
    assert done.status_code == 200, done.text
    assert done.json()["recovery_codes_left"] == 9
    [row] = _audit("recovery_code_used")
    assert row.subject_email == ANN and row.detail == {"left": 9}
    [mail] = [x for x in _mail() if x["to"] == ANN]
    assert "recovery code" in mail["subject"].lower() and "http" not in mail["body"]
    assert mail["subject"].endswith(": A recovery code was used to sign in to your account")   # not FX17's
    assert "If this was you, there is nothing to do." in mail["body"]
    r = password_step(client, ANN)
    again = client.post(CODE, json={"code": codes[0]}, headers=step_headers(r))
    assert (again.status_code, again.json()["code"]) == (401, "wrong_code")


# --- setting two-step sign-in up ------------------------------------------------
def test_an_employee_without_an_authenticator_sets_one_up(client, fake_pa):
    make_employee(fake_pa, ANN, two_step=False)
    r = password_step(client, ANN)
    assert r.status_code == 200 and r.json()["next"] == "set_up"
    left = datetime.fromisoformat(r.json()["expires_at"]) - datetime.now(timezone.utc)
    assert timedelta(minutes=29) < left <= timedelta(minutes=30)
    h = step_headers(r)
    begun = client.post(START, headers=h)
    assert begun.status_code == 200, begun.text
    key = begun.json()
    assert re.fullmatch(r"[A-Z2-7]{4}( [A-Z2-7]{4}){7}", key["secret"])
    assert key["uri"].startswith("otpauth://totp/") and "issuer=" in key["uri"]
    assert len({len(row) for row in key["qr"]}) == 1 and set("".join(key["qr"])) <= {"0", "1"}
    assert client.post(START, headers=h).json()["secret"] == key["secret"]      # a reload
    done = client.post(CONFIRM, json={"code": code_for(key["secret"].replace(" ", ""))}, headers=h)
    assert done.status_code == 200, done.text
    body = done.json()
    assert body["user"]["email"] == ANN and len(body["recovery_codes"]) == 10
    assert client.get(ME, headers=auth(done.cookies[SESSION])).status_code == 200
    assert [row.subject_email for row in _audit("two_step_set_up")] == [ANN]
    assert password_step(client, ANN).json()["next"] == "code"


def test_after_an_activation_the_first_sign_in_sets_two_step_up(client, fake_pa):
    on_roster(fake_pa, "new@acme.test", full_name="Nia New")
    with dbm.SessionLocal() as db:
        token, _ = links.issue(db, "new@acme.test", m.LINK_ACTIVATION)
        db.commit()
    made = client.post("/api/portal/account/link/complete", json={"token": token, "password": PASSWORD})
    assert made.status_code == 200, made.text
    r = password_step(client, "new@acme.test")
    assert r.status_code == 200 and r.json()["next"] == "set_up"


def test_a_waiting_key_belongs_to_the_one_sign_in_that_asked(client, fake_pa):
    """Two browsers at the set-up at once: the key that waits is the later
    one's; the earlier sign-in has nothing to confirm (G10)."""
    make_employee(fake_pa, ANN, two_step=False)
    other = TestClient(app)
    r1, r2 = password_step(client, ANN), password_step(other, ANN)
    k1 = client.post(START, headers=step_headers(r1)).json()["secret"].replace(" ", "")
    k2 = other.post(START, headers=step_headers(r2)).json()["secret"].replace(" ", "")
    assert k1 != k2
    late = client.post(CONFIRM, json={"code": code_for(k1)}, headers=step_headers(r1))
    assert (late.status_code, late.json()["code"]) == (409, "no_secret")
    assert other.post(CONFIRM, json={"code": code_for(k2)}, headers=step_headers(r2)).status_code == 200


# --- what an unfinished sign-in is and is not -------------------------------------
def test_an_unfinished_sign_in_runs_out(client, fake_pa, monkeypatch):
    make_employee(fake_pa, ANN)
    make_employee(fake_pa, "bo@acme.test", two_step=False)
    code_step = password_step(client, ANN)
    other = TestClient(app)
    set_up = password_step(other, "bo@acme.test")
    real = sessions._now
    monkeypatch.setattr(sessions, "_now", lambda: real() + sessions.PENDING_FOR + timedelta(seconds=1))
    late = client.post(CODE, json={"code": code_for(secret_of(ANN))}, headers=step_headers(code_step))
    assert (late.status_code, late.json()["code"]) == (401, "start_again")
    assert other.post(START, headers=step_headers(set_up)).status_code == 200    # 30 minutes
    monkeypatch.setattr(sessions, "_now", lambda: real() + sessions.ENROL_FOR + timedelta(seconds=1))
    gone = other.post(START, headers=step_headers(set_up))
    assert (gone.status_code, gone.json()["code"]) == (401, "start_again")


def test_a_step_without_this_sign_ins_csrf_value_changes_nothing(client, fake_pa):
    make_employee(fake_pa, ANN)
    secret = secret_of(ANN)
    r = password_step(client, ANN)
    for headers in ({}, {"X-CSRF-Token": "another-value"}):
        a = client.post(CODE, json={"code": _wrong(secret)}, headers=headers)
        assert (a.status_code, a.json()["code"]) == (403, "not_this_sign_in")
    first = client.post(CODE, json={"code": _wrong(secret)}, headers=step_headers(r))
    assert first.json()["tries_left"] == 4                      # nothing was counted before
    with dbm.SessionLocal() as db:
        assert db.query(m.PortalUserTotp).one().failed_count == 1


def test_a_step_of_the_other_kind_is_refused(client, fake_pa):
    make_employee(fake_pa, ANN)
    make_employee(fake_pa, "bo@acme.test", two_step=False)
    r = password_step(client, ANN)
    a = client.post(START, headers=step_headers(r))
    assert (a.status_code, a.json()["code"]) == (409, "wrong_step")
    other = TestClient(app)
    r = password_step(other, "bo@acme.test")
    b = other.post(CODE, json={"code": "123456"}, headers=step_headers(r))
    assert (b.status_code, b.json()["code"]) == (409, "wrong_step")


def test_a_reload_asks_where_the_sign_in_is(client, fake_pa):
    make_employee(fake_pa, ANN)
    r = password_step(client, ANN)
    s = client.get(STATE)
    assert s.status_code == 200 and (s.json()["next"], s.json()["email"]) == ("code", ANN)
    client.post(CODE, json={"code": code_for(secret_of(ANN))}, headers=step_headers(r))
    after = client.get(STATE)
    assert (after.status_code, after.json()["code"]) == (401, "start_again")


def test_giving_the_sign_in_up(client, fake_pa):
    make_employee(fake_pa, ANN)
    r = password_step(client, ANN)
    h = step_headers(r)
    c = client.post(CANCEL, headers=h)
    assert c.status_code == 200 and c.json() == {"status": "cancelled"}
    assert _removed(c, PENDING) and _removed(c, PENDING_CSRF)
    a = TestClient(app).post(CODE, json={"code": code_for(secret_of(ANN))},
                             headers={**h, "Cookie": f"{PENDING}={r.cookies[PENDING]}"})
    assert (a.status_code, a.json()["code"]) == (401, "start_again")


def test_an_answer_removes_only_the_cookies_it_was_presented(fake_pa):
    """Another site's link arrives without the SameSite cookies: its answer
    must not end the sign-in this browser is in the middle of (G48)."""
    fresh = TestClient(app)
    c = fresh.post(CANCEL)
    assert c.status_code == 200
    assert not [h for h in c.headers.get_list("set-cookie") if h.startswith(PENDING)]


def test_an_employee_who_left_meanwhile_cannot_finish(client, fake_pa):
    uid = make_employee(fake_pa, ANN)
    r = password_step(client, ANN)
    with dbm.SessionLocal() as db:
        db.get(m.PortalUser, uid).status = m.STATUS_DEPARTED
        db.commit()
    a = client.post(CODE, json={"code": code_for(secret_of(ANN))}, headers=step_headers(r))
    assert (a.status_code, a.json()["code"]) == (401, "start_again")


def test_a_running_session_stays_until_the_new_sign_in_completes(client, fake_pa):
    make_employee(fake_pa, ANN)
    first = sign_in(client, ANN)["session"]
    r = password_step(client, ANN)
    assert client.get(ME, headers=auth(first)).status_code == 200      # a password alone ends nothing
    done = client.post(CODE, json={"code": code_for(secret_of(ANN))}, headers=step_headers(r))
    assert done.status_code == 200
    ended = client.get(ME, headers=auth(first))
    assert (ended.status_code, ended.json()["code"]) == (401, "signed_in_elsewhere")


def test_another_sites_page_cannot_start_a_sign_in(client, fake_pa):
    make_employee(fake_pa, ANN)
    r = password_step(client, ANN, **{"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403 and "portal" in r.json()["detail"]
    assert not r.cookies


# --- the second step's rate budget: the person's, not the address's (review S5) -------
@pytest.fixture
def budget(monkeypatch):
    """A small rate budget per minute, counted from nothing."""
    middleware._reset()

    def per_minute(n):
        monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", n)
    yield per_minute
    middleware._reset()


def _limited(r):
    """Refused by the rate limit - not a locked account's 429."""
    return r.status_code == 429 and r.json()["detail"].startswith("rate limit")


def test_an_offices_second_steps_do_not_spend_its_address_budget(fake_pa, budget):
    """Review S5: the code step and the set-up were in the address's sign-in
    budget - 2-4 more hits per sign-in - and the 6c upgrade signs every
    employee out at once: an office behind one NAT address met 429s at the
    code it had just been asked for. Each person's second step is their own;
    the password step is still the address's."""
    others = ("bo@acme.test", "cy@acme.test")
    for email in (ANN, *others):
        make_employee(fake_pa, email)
    budget(3)
    for email in (ANN, others[0]):                      # every TestClient is "testclient"
        browser = TestClient(app)
        r = password_step(browser, email)
        assert r.status_code == 200, r.text
        tried = [browser.post(CODE, json={"code": _wrong(secret_of(email))}, headers=step_headers(r))
                 for _ in range(2)]
        assert [t.status_code for t in tried] == [401, 401]
    assert password_step(TestClient(app), others[1]).status_code == 200    # the third of three
    assert _limited(password_step(TestClient(app), others[1]))


def test_signing_in_again_buys_no_fresh_second_step_budget(client, fake_pa, budget):
    """The person's budget, not the sign-in's: a guesser who starts another
    sign-in with the password counts on where the last one stopped (the tries
    per sign-in and the account's lock bound the guessing itself)."""
    make_employee(fake_pa, ANN)
    budget(3)
    r = password_step(client, ANN)
    tried = [client.post(CODE, json={"code": _wrong(secret_of(ANN))}, headers=step_headers(r))
             for _ in range(4)]
    assert [t.status_code for t in tried[:3]] == [401, 401, 401] and _limited(tried[3])
    again = password_step(client, ANN)                  # the address's budget: 2 of 3
    assert again.status_code == 200
    assert _limited(client.post(CODE, json={"code": _wrong(secret_of(ANN))},
                                headers=step_headers(again)))


def test_the_set_up_is_counted_per_person_too(fake_pa, budget):
    make_employee(fake_pa, "bo@acme.test", two_step=False)
    make_employee(fake_pa, "cy@acme.test")
    budget(2)
    browser = TestClient(app)
    r = password_step(browser, "bo@acme.test")
    assert r.json()["next"] == "set_up"
    h = step_headers(r)
    assert [browser.post(START, headers=h).status_code for _ in range(2)] == [200, 200]
    assert _limited(browser.post(CONFIRM, json={"code": "000000"}, headers=h))     # Bo's third
    assert password_step(TestClient(app), "cy@acme.test").status_code == 200    # the address's 2nd


def test_a_cookie_that_opens_no_sign_in_is_the_addresses(fake_pa, budget):
    """None, made up or ended: no person's budget - the caller's address pays,
    in the sign-in budget (and the request is refused anyway)."""
    make_employee(fake_pa, ANN)
    budget(2)
    made_up = {"Cookie": f"{PENDING}=pps_{'x' * 43}", "X-CSRF-Token": "x"}
    junk = [TestClient(app).post(CODE, json={"code": "123456"}, headers=made_up),
            TestClient(app).post(START)]
    assert [(j.status_code, j.json()["code"]) for j in junk] == [(401, "start_again")] * 2
    assert _limited(password_step(TestClient(app), ANN))        # it was the address's budget


def test_the_password_step_is_the_addresses_whatever_cookie_it_carries(client, fake_pa, budget):
    """Unchanged by S5: a browser in the middle of a sign-in that sends the
    password again pays from the address's budget, not the person's."""
    make_employee(fake_pa, ANN)
    budget(2)
    assert [password_step(client, ANN).status_code for _ in range(2)] == [200, 200]
    assert client.cookies.get(PENDING)                  # the third carries the sign-in's cookie
    assert _limited(password_step(client, ANN))
    assert _limited(password_step(TestClient(app), ANN))


def test_when_the_database_cannot_say_whose_sign_in_it_is_the_address_pays(client, fake_pa,
                                                                          budget, monkeypatch):
    """The person is read before the request goes on. A database that cannot
    answer then must not turn the sign-in into the middleware's 500 (the
    route's own busy answer is a 503): the address pays, as before 6c's
    review, and the route answers for itself."""
    make_employee(fake_pa, ANN)
    budget(5)
    r = password_step(client, ANN)
    real, calls = sessions.find, []

    def first_one_fails(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise OperationalError("SELECT", {}, Exception("database is locked"))
        return real(*args, **kwargs)
    monkeypatch.setattr(sessions, "find", first_one_fails)
    tried = client.post(CODE, json={"code": _wrong(secret_of(ANN))}, headers=step_headers(r))
    assert (tried.status_code, tried.json()["code"]) == (401, "wrong_code")
    assert len(middleware._hits[("login", "testclient")]) == 2      # the password step and this


# --- what holds beneath (mutation checks of 6c step 3) ------------------------------
def _old_cookie(r):
    """A request carrying the unfinished sign-in's cookie by hand (a client
    that kept no jar) - with its CSRF value."""
    return {"Cookie": f"{PENDING}={r.cookies[PENDING]}", **step_headers(r)}


def test_the_pending_cookies_are_strict_and_only_the_token_is_hidden(client, fake_pa):
    make_employee(fake_pa, ANN)
    r = password_step(client, ANN)
    made = {h.split("=", 1)[0]: h.lower() for h in r.headers.get_list("set-cookie")}
    assert "samesite=strict" in made[PENDING] and "httponly" in made[PENDING]
    assert "samesite=strict" in made[PENDING_CSRF] and "httponly" not in made[PENDING_CSRF]


def test_a_completed_sign_ins_own_cookie_opens_nothing_any_more(client, fake_pa):
    make_employee(fake_pa, ANN)
    r = password_step(client, ANN)
    assert client.post(CODE, json={"code": code_for(secret_of(ANN))},
                       headers=step_headers(r)).status_code == 200
    fresh = TestClient(app)
    for answer in (fresh.get(STATE, headers=_old_cookie(r)),
                   fresh.post(CODE, json={"code": code_for(secret_of(ANN))}, headers=_old_cookie(r))):
        assert (answer.status_code, answer.json()["code"]) == (401, "start_again")


def test_an_unfinished_sign_in_is_not_subject_to_idle(client, fake_pa, monkeypatch):
    """Its own end is its only limit (G57) - the idle half hour is for
    sessions that are signed in."""
    make_employee(fake_pa, ANN, two_step=False)
    r = password_step(client, ANN)
    real = sessions._now
    monkeypatch.setattr(sessions, "IDLE", timedelta(minutes=1))
    monkeypatch.setattr(sessions, "_now", lambda: real() + timedelta(minutes=2))
    assert client.post(START, headers=step_headers(r)).status_code == 200


def test_only_a_live_unfinished_sign_in_becomes_a_session(client, fake_pa):
    uid = make_employee(fake_pa, ANN)
    with dbm.SessionLocal() as db:
        _, active = sessions.issue(db, sessions.EMPLOYEE, uid)
        _, pending = sessions.issue(db, sessions.EMPLOYEE, uid, stage=sessions.PENDING)
        db.commit()
        with pytest.raises(sessions.Ended) as signed_in:
            sessions.promote(db, active.id)
        late = pending.expires_at + timedelta(seconds=1)
        with pytest.raises(sessions.Ended) as ran_out:
            sessions.promote(db, pending.id, now=late)
    assert (signed_in.value.code, ran_out.value.code) == (sessions.SIGNED_OUT, sessions.EXPIRED)


def test_an_authenticator_removed_meanwhile_ends_the_sign_in(client, fake_pa):
    make_employee(fake_pa, ANN)
    r = password_step(client, ANN)
    with dbm.SessionLocal() as db:
        db.query(m.PortalUserTotp).delete()
        db.commit()
    a = client.post(CODE, json={"code": "123456"}, headers=step_headers(r))
    assert (a.status_code, a.json()["code"]) == (401, "start_again")
    after = TestClient(app).get(STATE, headers=_old_cookie(r))
    assert (after.status_code, after.json()["code"]) == (401, "start_again")


@pytest.mark.parametrize("change", ["departed", "unconfirmed"])
def test_an_account_changed_meanwhile_cannot_go_on(client, fake_pa, change):
    uid = make_employee(fake_pa, ANN)
    r = password_step(client, ANN)
    with dbm.SessionLocal() as db:
        user = db.get(m.PortalUser, uid)
        if change == "departed":
            user.status = m.STATUS_DEPARTED
        else:
            user.confirmed_at = None
        db.commit()
    for answer in (client.get(STATE),
                   client.post(CODE, json={"code": code_for(secret_of(ANN))}, headers=step_headers(r))):
        assert (answer.status_code, answer.json()["code"]) == (401, "start_again")


def test_a_notice_that_cannot_be_queued_never_fails_the_sign_in(client, fake_pa, monkeypatch):
    uid = make_employee(fake_pa, ANN)
    codes = recovery_codes_for(uid)

    def broken(mail):
        raise RuntimeError("the queue is gone")
    monkeypatch.setattr(mailer, "enqueue", broken)
    r = password_step(client, ANN)
    done = client.post(CODE, json={"code": codes[0]}, headers=step_headers(r))
    assert done.status_code == 200 and done.json()["recovery_codes_left"] == 9
    assert [row.subject_email for row in _audit("recovery_code_used")] == [ANN]
