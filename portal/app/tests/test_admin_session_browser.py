"""An administrator's portal session used from another browser ends (Phase 7a, design
call N6 (i): PhishAwareness sees only the portal server, so the PORTAL checks its
administrators' browsers and tells PhishAwareness why).

* Every request with an admin session compares the browser the session signed in
  with to the request's (sessions.same_browser), right after the session is found -
  before the tab check, the CSRF check and before PhishAwareness is asked about the
  session (a copied cookie never makes the portal use the admin's token for it).
* Another browser: the session ends here (`different_browser`, 401) and - once, by
  the request that ended it, after the commit - PhishAwareness is told through its
  portal sign-out with the reason and the browser and network the portal saw:
  PhishAwareness ends its session too and tells the admin and their administrators.
  When it cannot be told, the portal's session is ended all the same (logged).
* The admin's own sign-out from another browser is told too.
"""
import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from starlette.requests import Request

import app.db as dbm
from app import models as m
from app import pa_client as pa
from app import security
from app.config import settings
from app.main import app
from app.tests import test_employee_sign_in_watch as w
from app.tests.accounts import admin_sign_in

mail_env, clock = w.mail_env, w.clock
CHROME, FIREFOX, SAFARI_IPHONE, SAFARI_MAC = w.CHROME, w.FIREFOX, w.SAFARI_IPHONE, w.SAFARI_MAC
HOME, CAFE, CAFE_NET = w.HOME, w.CAFE, w.CAFE_NET
_browser = w._browser

SESSION = "/api/portal/admin/auth/session"
OVERVIEW = "/api/portal/admin/overview"
LOGOUT = "/api/portal/admin/auth/logout"
KEEPALIVE = "/api/portal/admin/auth/session/keepalive"
FIREFOX_NEXT = FIREFOX.replace("131.0", "132.0")
ADMIN = "ops@acme.test"
# Gate 2, G2-F 1: an administrator's account is a PhishAwareness account - their Security is in the console
WHERE = ("In the console, open Account in the side menu (on a phone: Menu, then Account). "
         "Security is on that page.")                      # S14 / item 11, N1507: the side menu


def _token(browser) -> str:
    return browser.cookies.get(security.ADMIN_SESSION_COOKIE)


def _thief(token, ua=CHROME, ip=CAFE, csrf=None) -> TestClient:
    client = TestClient(app, client=(ip, 4567), headers={"user-agent": ua})
    client.cookies.set(security.ADMIN_SESSION_COOKIE, token)
    if csrf is not None:
        client.cookies.set(security.ADMIN_CSRF_COOKIE, csrf)
    return client


def _row() -> m.PortalSession:
    with dbm.SessionLocal() as db:
        return (db.query(m.PortalSession).filter_by(kind="admin").order_by(m.PortalSession.created_at.desc())
                .first())


def _signed_in(ua=FIREFOX):
    browser = _browser(ua=ua)
    admin_sign_in(browser, ADMIN)
    return browser


def test_the_same_browser_goes_on(fake_pa):
    browser = _signed_in()
    assert browser.get(OVERVIEW).status_code == 200
    assert _thief(_token(browser), ua=FIREFOX_NEXT, ip=HOME).get(OVERVIEW).status_code == 200
    assert _row().revoked_at is None and fake_pa.whys == []


def test_a_desktop_site_switch_is_the_same_browser(fake_pa):
    phone = _signed_in(SAFARI_IPHONE)
    assert _thief(_token(phone), ua=SAFARI_MAC, ip=HOME).get(OVERVIEW).status_code == 200
    assert _row().revoked_at is None


@pytest.mark.parametrize("path", [OVERVIEW, SESSION])
def test_another_browser_ends_it_and_phishawareness_is_told_why(fake_pa, path):
    browser = _signed_in()
    backend = fake_pa.last_token
    r = _thief(_token(browser)).get(path)
    assert r.status_code == 401
    assert r.json()["code"] == "different_browser"
    assert r.json()["detail"] == ("You were signed out because this sign-in was used from another browser. "
                                  "If that wasn't you, go to Security in the PhishAwareness console. "
                                  + WHERE)                                                  # G2-F 1
    assert _row().revoked_reason == "different_browser"
    assert fake_pa.whys == [(backend, "different_browser", "Chrome on Windows", CAFE_NET)]
    again = browser.get(OVERVIEW)                                      # the owner's browser too
    assert (again.status_code, again.json()["code"]) == (401, "different_browser")
    assert again.json()["detail"] == r.json()["detail"]                 # the admin's words (G2-F 1)
    assert len(fake_pa.whys) == 1


def test_phishawareness_is_not_asked_about_the_session_for_the_thief(fake_pa, clock):
    browser = _signed_in()
    checks = len(fake_pa.checks)
    clock.advance(minutes=5)                            # a re-check would be due
    _thief(_token(browser)).get(OVERVIEW)
    assert len(fake_pa.checks) == checks


def test_it_is_told_once(fake_pa):
    browser = _signed_in()
    thief = _thief(_token(browser))
    for _ in range(3):
        assert thief.get(OVERVIEW).json()["code"] == "different_browser"
    assert len(fake_pa.whys) == 1 and len(fake_pa.logouts) == 1


def test_two_requests_at_once_tell_phishawareness_once(fake_pa):
    """Both found the session - and read its token - before either ended it:
    only the one whose end was written tells PhishAwareness."""
    _signed_in()
    session_id = _row().id
    request = Request({"type": "http", "method": "GET", "path": "/", "query_string": b"",
                       "headers": [(b"user-agent", CHROME.encode())], "client": (CAFE, 4567)})
    with dbm.SessionLocal() as first, dbm.SessionLocal() as second:
        rows = [(db, db.get(m.PortalSession, session_id)) for db in (first, second)]
        assert all(row.backend_token for _, row in rows)
        for db, row in rows:
            with pytest.raises(security.SessionEnded):
                security.require_same_browser(request, db, row)
    assert len(fake_pa.whys) == 1


def test_the_browser_is_checked_before_the_tab_and_the_csrf_value(fake_pa):
    browser = _signed_in()
    r = _thief(_token(browser)).post(KEEPALIVE, headers={security.AS_HEADER: "someone-else"})
    assert (r.status_code, r.json()["code"]) == (401, "different_browser")     # not a 403, nor a 409
    assert _row().revoked_reason == "different_browser"


def test_when_phishawareness_cannot_be_told_the_session_still_ends_here(fake_pa, caplog):
    browser = _signed_in()
    fake_pa.reachable = False
    with caplog.at_level("WARNING"):
        r = _thief(_token(browser)).get(OVERVIEW)
    assert (r.status_code, r.json()["code"]) == (401, "different_browser")
    assert _row().revoked_reason == "different_browser"
    assert "another browser" in caplog.text and fake_pa.last_token not in caplog.text


def test_signing_out_from_another_browser_is_told_too(fake_pa):
    browser = _signed_in()
    csrf = browser.cookies.get(security.ADMIN_CSRF_COOKIE)
    r = _thief(_token(browser), csrf=csrf).post(LOGOUT, headers={security.CSRF_HEADER: csrf})
    assert (r.status_code, r.json()["code"]) == (401, "different_browser")
    assert _row().revoked_reason == "different_browser"
    assert [why for _, why, _, _ in fake_pa.whys] == ["different_browser"]
    mine = _signed_in()                                    # the admin's own sign-out: as before
    csrf = mine.cookies.get(security.ADMIN_CSRF_COOKIE)
    assert mine.post(LOGOUT, headers={security.CSRF_HEADER: csrf}).json() == {"status": "signed_out"}
    assert fake_pa.whys[-1][1] is None


def test_a_busy_database_ends_nothing_and_tells_nothing(file_db, fake_pa, monkeypatch):
    monkeypatch.setattr(security, "SIGN_IN_WAIT_MS", 200)
    browser = _signed_in()
    holder = file_db.connect()
    holder.exec_driver_sql("BEGIN IMMEDIATE")
    try:
        r = _thief(_token(browser)).get(OVERVIEW)
    finally:
        holder.rollback()
        holder.close()
    assert r.status_code == 503
    assert _row().revoked_at is None and fake_pa.whys == []


def test_the_reason_goes_in_the_body_of_the_sign_out(monkeypatch):
    asked = {}

    def fake_post(url, headers=None, timeout=None, verify=None, json=None):
        asked.update(url=url, json=json)
        return httpx.Response(200, json={"status": "logged_out"})
    monkeypatch.setattr(httpx, "post", fake_post)
    pa.portal_logout("https://pa.test", "pas_x", why="different_browser", browser="Chrome on Windows",
                     network=CAFE_NET)
    assert asked == {"url": "https://pa.test/api/v1/auth/portal-session/logout",
                     "json": {"why": "different_browser", "browser": "Chrome on Windows",
                              "network": CAFE_NET}}
    pa.portal_logout("https://pa.test", "pas_x")
    assert asked["json"] is None                                       # a plain sign-out sends none


# --- nobody told: the log says so whatever the reason (review SF5, FX30; N77) -----------------------
def _nobody_told(caplog) -> list[str]:
    return [rec.getMessage() for rec in caplog.records
            if rec.levelname == "WARNING" and "nobody was told" in rec.getMessage()]


def test_a_token_this_key_cannot_read_ends_the_session_and_says_nobody_was_told(fake_pa, caplog, monkeypatch):
    """The admin's PhishAwareness token cannot be decrypted (a new
    PORTAL_ENCRYPTION_KEY set without the rotation script): the session ends
    here, PhishAwareness is not told - and the log says so, as when it is
    unreachable (it said nothing)."""
    browser = _signed_in()
    session_id = _row().id
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(settings, "ENCRYPTION_OLD_KEYS", "")
    with caplog.at_level("WARNING"):
        r = _thief(_token(browser)).get(OVERVIEW)
    assert (r.status_code, r.json()["code"]) == (401, "different_browser")
    assert _row().revoked_reason == "different_browser" and fake_pa.whys == []
    [line] = _nobody_told(caplog)
    assert session_id in line and "cannot be read" in line


def test_a_session_with_no_phishawareness_address_says_nobody_was_told(fake_pa, caplog):
    browser = _signed_in()
    session_id = _row().id
    with dbm.SessionLocal() as db:
        db.get(m.PortalSession, session_id).pa_base_url = None
        db.commit()
    with caplog.at_level("WARNING"):
        r = _thief(_token(browser)).get(OVERVIEW)
    assert (r.status_code, r.json()["code"]) == (401, "different_browser")
    assert fake_pa.whys == []
    [line] = _nobody_told(caplog)
    assert session_id in line and "no PhishAwareness address" in line


def test_when_phishawareness_is_told_nothing_says_nobody_was(fake_pa, caplog):
    browser = _signed_in()
    with caplog.at_level("WARNING"):
        _thief(_token(browser)).get(OVERVIEW)
    assert len(fake_pa.whys) == 1 and _nobody_told(caplog) == []


def test_two_requests_at_once_say_nobody_was_told_once(fake_pa, caplog):
    """Both found the session before either ended it: only the one whose end
    was written says so (as only it would tell PhishAwareness)."""
    _signed_in()
    session_id = _row().id
    with dbm.SessionLocal() as db:
        db.get(m.PortalSession, session_id).pa_base_url = None
        db.commit()
    request = Request({"type": "http", "method": "GET", "path": "/", "query_string": b"",
                       "headers": [(b"user-agent", CHROME.encode())], "client": (CAFE, 4567)})
    with caplog.at_level("WARNING"), dbm.SessionLocal() as first, dbm.SessionLocal() as second:
        rows = [(db, db.get(m.PortalSession, session_id)) for db in (first, second)]
        for db, row in rows:
            with pytest.raises(security.SessionEnded):
                security.require_same_browser(request, db, row)
    assert len(_nobody_told(caplog)) == 1


def test_a_session_with_no_phishawareness_token_says_nobody_was_told(fake_pa, caplog):
    browser = _signed_in()
    session_id = _row().id
    with dbm.SessionLocal() as db:
        db.get(m.PortalSession, session_id).backend_token = None
        db.commit()
    with caplog.at_level("WARNING"):
        _thief(_token(browser)).get(OVERVIEW)
    assert fake_pa.whys == []
    [line] = _nobody_told(caplog)
    assert session_id in line and "holds no PhishAwareness token" in line
