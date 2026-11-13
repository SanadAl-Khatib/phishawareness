"""An employee's session used from another browser ends (Phase 7a; design calls N6 (i)
and N18 - the backend's rules, its test_session_browser.py, for the portal).

* Every request with an employee session compares the browser the session signed in
  with (sessions.ua_family) with the request's (sessions.same_browser: the browser
  exactly, the system too - but a "desktop site" switch is the same browser). A newer
  version of the same browser goes on.
* Another browser: the session ends at once - `different_browser`, a 401 that says
  why, for that request and every later one, the owner's included - before anything
  else is looked at (the tab's account, the CSRF value, the activity write). The
  employee is told once, after the commit; the event waits on the administrators'
  list and - high risk (Q2) - for PhishAwareness to tell the organisation's
  administrators (the outbox, N12).
* By Bearer too: a session token is the session, whoever presents it.
* Signing out from another browser is told too.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from starlette.requests import Request

import app.db as dbm
from app import models as m
from app import security, sessions
from app.accounts import sign_in_watch as watch
from app.main import app
from app.tests import test_employee_sign_in_watch as w

# that module's fixtures: the mail outbox (autouse), the sessions' clock, Ann's account
mail_env, clock, ann = w.mail_env, w.clock, w.ann
ANN, CHROME, FIREFOX, SAFARI_IPHONE, SAFARI_MAC = w.ANN, w.CHROME, w.FIREFOX, w.SAFARI_IPHONE, w.SAFARI_MAC
HOME, CAFE, CAFE_NET = w.HOME, w.CAFE, w.CAFE_NET
_browser, _sign_in, _events, _told, _mail, _defanged = (w._browser, w._sign_in, w._events, w._told, w._mail,
                                                         w._defanged)

SESSION = "/api/portal/auth/session"
KEEPALIVE = "/api/portal/auth/session/keepalive"
LOGOUT = "/api/portal/auth/logout"
FIREFOX_NEXT = FIREFOX.replace("131.0", "132.0")
DIFFERENT = "Your sign-in was used from another browser and was ended"


def _token(browser) -> str:
    return browser.cookies.get(security.EMPLOYEE_SESSION_COOKIE)


def _thief(token, ua=CHROME, ip=CAFE, bearer=False) -> TestClient:
    """Another browser holding the session's token (ua None: no User-Agent)."""
    client = TestClient(app, client=(ip, 4567))
    if ua is None:
        client.headers.pop("User-Agent", None)
    else:
        client.headers["User-Agent"] = ua
    if bearer:
        client.headers["Authorization"] = f"Bearer {token}"
    else:
        client.cookies.set(security.EMPLOYEE_SESSION_COOKIE, token)
    return client


def _row(user_id) -> m.PortalSession:
    with dbm.SessionLocal() as db:
        return (db.query(m.PortalSession).filter_by(kind="employee", subject=user_id, stage="active")
                .order_by(m.PortalSession.created_at.desc()).first())


def test_the_same_browser_goes_on(ann):
    browser = _browser()
    _sign_in(browser)
    assert browser.get(SESSION).status_code == 200
    newer = _thief(_token(browser), ua=FIREFOX_NEXT, ip=HOME)
    assert newer.get(SESSION).status_code == 200                      # the browser was updated
    assert _row(ann).revoked_at is None
    assert _events(ann) == []


def test_a_desktop_site_switch_is_the_same_browser(ann):
    phone = _browser(ua=SAFARI_IPHONE)
    _sign_in(phone)
    switched = _thief(_token(phone), ua=SAFARI_MAC, ip=HOME)
    assert switched.get(SESSION).status_code == 200
    assert _row(ann).revoked_at is None


@pytest.mark.parametrize("ua, bearer", [(CHROME, False), (CHROME, True), (None, False),
                                        (SAFARI_IPHONE, False)])
def test_another_browser_ends_the_session(ann, clock, ua, bearer):
    browser = _browser()
    _sign_in(browser)
    clock.advance(minutes=5)
    r = _thief(_token(browser), ua=ua, bearer=bearer).get(SESSION)
    assert r.status_code == 401
    assert r.json() == {"detail": security.ENDED_SENTENCES["different_browser"], "code": "different_browser"}
    assert r.json()["detail"] == ("You were signed out because this sign-in was used from another browser. "
                                  "If that wasn't you, sign in again and look at the portal's "
                                  "Security page.")                                        # G2-F 1
    row = _row(ann)
    assert (row.revoked_reason, row.revoked_at is not None) == ("different_browser", True)
    again = browser.get(SESSION)                                       # the owner's browser too
    assert (again.status_code, again.json()["code"]) == (401, "different_browser")
    [event] = _events(ann)
    assert (event.kind, event.session_id, event.ua_family, event.ip_prefix) == (
        "different_browser", row.id, sessions.ua_family(ua), CAFE_NET)
    assert event.detail == {"signed_in_with": "Firefox on Windows"}
    assert event.notified_at is not None and event.listed_at is not None          # told, on the list
    assert event.admins_after == event.created_at and event.admins_told_at is None  # the outbox (N12)
    assert _told() == [DIFFERENT]


def test_the_email_names_both_browsers_and_the_network(ann):
    browser = _browser()
    _sign_in(browser)
    _thief(_token(browser)).get(SESSION)
    body = _mail(DIFFERENT)
    assert "Signed in with: Firefox on Windows" in body and "Used from: Chrome on Windows" in body
    assert f"Network: {_defanged(CAFE_NET)}" in body
    assert "administrators" in body and "http" not in body              # no link, ever
    assert "check that computer and the portal's Security page\n" in body   # whole, not cut; G2-F 1


def test_it_is_told_once(ann):
    browser = _browser()
    _sign_in(browser)
    thief = _thief(_token(browser))
    for _ in range(3):
        assert thief.get(SESSION).json()["code"] == "different_browser"
    assert browser.get(SESSION).json()["code"] == "different_browser"
    assert len(_events(ann)) == 1 and _told() == [DIFFERENT]


def test_the_browser_is_checked_before_anything_else(ann, clock):
    browser = _browser()
    _sign_in(browser)
    last_seen = _row(ann).last_seen_at
    clock.advance(minutes=2)                            # a keepalive would write last_seen_at
    r = _thief(_token(browser)).post(KEEPALIVE, headers={security.AS_HEADER: "someone-else"})
    assert (r.status_code, r.json()["code"]) == (401, "different_browser")    # not a 403, nor a 409
    row = _row(ann)
    assert (row.revoked_reason, row.last_seen_at) == ("different_browser", last_seen)    # nothing done


def test_a_lesson_heartbeat_from_another_browser_ends_it_too(ann):
    browser = _browser()
    _sign_in(browser)
    r = _thief(_token(browser)).post("/api/portal/assignments/none/heartbeat", json={"seconds": 0})
    assert (r.status_code, r.json()["code"]) == (401, "different_browser")
    assert _row(ann).revoked_reason == "different_browser"


def test_signing_out_from_another_browser_is_told_too(ann):
    browser = _browser()
    _sign_in(browser)
    csrf = browser.cookies.get(security.EMPLOYEE_CSRF_COOKIE)
    thief = _thief(_token(browser))
    thief.cookies.set(security.EMPLOYEE_CSRF_COOKIE, csrf)
    r = thief.post(LOGOUT, headers={security.CSRF_HEADER: csrf})
    assert (r.status_code, r.json()["code"]) == (401, "different_browser")
    assert _row(ann).revoked_reason == "different_browser"
    assert _told() == [DIFFERENT]
    mine = _browser()                                    # the owner's own sign-out: as before
    _sign_in(mine)
    csrf = mine.cookies.get(security.EMPLOYEE_CSRF_COOKIE)
    assert mine.post(LOGOUT, headers={security.CSRF_HEADER: csrf}).json() == {"status": "signed_out"}
    assert _row(ann).revoked_reason == "signed_out"


def test_a_failed_save_ends_nothing_and_mails_nothing(ann, monkeypatch):
    browser = _browser()
    _sign_in(browser)

    def broken(*args, **kwargs):
        raise RuntimeError("database down")
    monkeypatch.setattr(watch, "different_browser", broken)
    with pytest.raises(RuntimeError):
        _thief(_token(browser)).get(SESSION)
    assert _row(ann).revoked_at is None
    assert _told() == []


def test_nothing_is_mailed_when_the_end_is_not_committed(ann, monkeypatch):
    browser = _browser()
    _sign_in(browser)
    commit = Session.commit

    def full_disk(self):
        """The commit that would write the different_browser event fails."""
        if any(isinstance(row, m.PortalSignInEvent) and row.kind == "different_browser" for row in self.new):
            raise OperationalError("COMMIT", {}, Exception("database or disk is full"))
        return commit(self)
    monkeypatch.setattr(Session, "commit", full_disk)
    with pytest.raises(OperationalError):
        _thief(_token(browser)).get(SESSION)
    assert _row(ann).revoked_at is None
    assert _told() == []


def _request(ua=CHROME, ip=CAFE) -> Request:
    return Request({"type": "http", "method": "GET", "path": "/", "query_string": b"",
                    "headers": [(b"user-agent", ua.encode())], "client": (ip, 4567)})


def test_two_requests_at_once_tell_once(ann):
    """Both found the session before either ended it: only the one whose end
    was written tells."""
    browser = _browser()
    _sign_in(browser)
    session_id = _row(ann).id
    with dbm.SessionLocal() as first, dbm.SessionLocal() as second:
        rows = [(db, db.get(m.PortalSession, session_id)) for db in (first, second)]
        for db, row in rows:
            with pytest.raises(security.SessionEnded):
                security.require_same_browser(_request(), db, row)
    assert len(_events(ann)) == 1 and _told() == [DIFFERENT]


def test_a_busy_database_ends_nothing_and_says_so(file_db, ann, monkeypatch):
    monkeypatch.setattr(security, "SIGN_IN_WAIT_MS", 200)
    browser = _browser()
    _sign_in(browser)
    thief = _thief(_token(browser))
    holder = file_db.connect()
    holder.exec_driver_sql("BEGIN IMMEDIATE")
    try:
        r = thief.get(SESSION)
    finally:
        holder.rollback()
        holder.close()
    assert r.status_code == 503 and r.headers["retry-after"] == "5"
    assert _row(ann).revoked_at is None and _events(ann) == []
    assert thief.get(SESSION).json()["code"] == "different_browser"         # the next one ends it
    assert _told() == [DIFFERENT]


def test_another_employees_session_is_not_touched(fake_pa, ann):
    w.make_employee(fake_pa, "bob@acme.test")
    bob = _browser(ua=CHROME)
    _sign_in(bob, "bob@acme.test")
    browser = _browser()
    _sign_in(browser)
    _thief(_token(browser)).get(SESSION)
    assert bob.get(SESSION).status_code == 200
    assert len(_events(ann)) == 1 and _told("bob@acme.test") == []


def test_the_new_end_reason_has_its_sentence():
    ended = security.SessionEnded(sessions.DIFFERENT_BROWSER)
    assert ended.code == "different_browser"
    assert ended.detail == security.ENDED_SENTENCES["different_browser"] and ended.detail.endswith(".")
