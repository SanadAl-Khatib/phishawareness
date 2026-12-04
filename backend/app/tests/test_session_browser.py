"""A console session used from another browser ends (Phase 7a; design calls N6 (i)
and N18, the user's Gate 1 answers Q1 and Q2).

* Every console request with a session compares the browser the session signed in
  with (sessions.ua_family) with the request's (sessions.same_browser: the browser
  exactly, the system too - but a "desktop site" switch is the same browser). A
  newer version of the same browser goes on.
* Another browser: the session ends at once - `different_browser`, a 401 that says
  why, for that request and every later one, the owner's included. The person AND
  their administrators are told (high risk - Q2); the event waits on the
  administrators' "To review" list. Told once: the session can end only once.
* By Bearer too: a session token is the session, whoever presents it.
* The portal's admin sessions are not checked here: the backend sees only the
  portal server, so the portal checks its admins' browsers itself.
* N18: the new end reasons - different_browser, reported, ended_by_owner - each
  have their sentence.
"""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

import app.db.base as base
from app.accounts import sessions, sign_in_watch
from app.api import security
from app.db import models as m
from app.main import app
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user
from app.tests.test_sign_in_watch import (
    ALERT,
    AWAY,
    CHROME,
    FIREFOX,
    IOS_DESKTOP_SITE,
    IPHONE,
    NOTICE,
    _bodies,
    _browser,
    _commit_fails_with,
    _events,
    _org,
    _portal,
    _sign_in,
    _subjects,
)

tid, clock = watch.tid, watch.clock      # its fixtures: an organisation with a portal token, a set clock
A = "/api/v1/auth"
FIREFOX_NEXT = FIREFOX.replace("131.0", "132.0")
# Gate 2, G2-F 1: whatever sends someone to Security says where it is - the console's Account view
WHERE = ("In the console, open Account in the side menu (on a phone: Menu, then Account). "
         "Security is on that page.")                      # S14 / item 11, N1507: the side menu


def _thief(token, ua=CHROME, ip=AWAY, bearer=False):
    """Another browser holding the session's token (ua None: no User-Agent)."""
    client = TestClient(app, client=(ip, 4567))
    if ua is None:
        client.headers.pop("User-Agent", None)
    else:
        client.headers["User-Agent"] = ua
    if bearer:
        client.headers["Authorization"] = f"Bearer {token}"
    else:
        client.cookies.set("pa_session", token)
    return client


def _session_row(user):
    with base.SessionLocal() as s:
        return s.query(m.AuthSession).filter_by(user_id=user["id"], app=m.SessionApp.console,
                                                stage=m.SessionStage.active).one()


def test_the_same_browser_goes_on(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    assert browser.get(f"{A}/session").status_code == 200
    newer = _thief(browser.cookies.get("pa_session"), ua=FIREFOX_NEXT, ip="203.0.113.9")
    assert newer.get(f"{A}/session").status_code == 200              # the browser was updated
    assert _session_row(user).revoked_at is None
    assert _events(user) == []


def test_a_desktop_site_switch_is_the_same_browser(tid, clock):
    user = make_user(tid, "operator")
    phone = _browser(ua=IPHONE)
    _sign_in(user, clock, phone)
    switched = _thief(phone.cookies.get("pa_session"), ua=IOS_DESKTOP_SITE, ip="203.0.113.9")
    assert switched.get(f"{A}/session").status_code == 200
    assert _session_row(user).revoked_at is None


@pytest.mark.parametrize("ua, bearer", [(CHROME, False), (CHROME, True), (None, False),
                                        (IPHONE, False)])
def test_another_browser_ends_the_session(tid, clock, ua, bearer):
    people = _org(tid)
    victim = people["operator"]
    browser = _browser()
    _sign_in(victim, clock, browser)
    clock[0] += timedelta(minutes=5)
    r = _thief(browser.cookies.get("pa_session"), ua=ua, bearer=bearer).get(f"{A}/session")
    assert r.status_code == 401
    assert r.json()["code"] == "different_browser"
    assert r.json()["detail"] == security.ENDED_SENTENCES[sessions.DIFFERENT_BROWSER]
    assert r.json()["detail"] == ("You were signed out because this sign-in was used from another browser. "
                                  "If that wasn't you, sign in again and go to Security. " + WHERE)  # G2-F 1
    row = _session_row(victim)
    assert (row.revoked_reason, row.revoked_at is not None) == ("different_browser", True)
    again = browser.get(f"{A}/session")                               # the owner's browser too
    assert (again.status_code, again.json()["code"]) == (401, "different_browser")
    assert _events(victim) == [("different_browser", "console", True, True)]     # mailed, listed
    assert _subjects(victim["email"])[-1] == NOTICE + sign_in_watch.DIFFERENT_BROWSER
    for admin in ("admin", "admin2"):
        assert _subjects(people[admin]["email"]) == [ALERT + sign_in_watch.DIFFERENT_BROWSER_ADMIN]
    for nobody in ("gone", "invited", "foreign", "boss", "old_boss"):
        assert _subjects(people[nobody]["email"]) == []


def test_the_email_names_both_browsers_and_the_network(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    _thief(browser.cookies.get("pa_session")).get(f"{A}/session")
    body = _bodies(user["email"])[-1]
    assert "Firefox on Windows" in body and "Chrome on Windows" in body
    assert "198[.]51[.]100[.]0/24" in body or "198.51.100.0/24" in body
    # G2-F 1: the fact sends the person to Security, and the notice says where that is
    assert "check that computer and look under Security\n" in body
    assert f"go to Security, and tell your administrator. {WHERE}\n" in body
    assert "Security page" not in body


def test_it_is_told_once(tid, clock):
    people = _org(tid)
    victim = people["operator"]
    browser = _browser()
    _sign_in(victim, clock, browser)
    thief = _thief(browser.cookies.get("pa_session"))
    for _ in range(3):
        assert thief.get(f"{A}/session").json()["code"] == "different_browser"
    assert browser.get(f"{A}/session").json()["code"] == "different_browser"
    assert _events(victim) == [("different_browser", "console", True, True)]
    assert _subjects(people["admin"]["email"]) == [ALERT + sign_in_watch.DIFFERENT_BROWSER_ADMIN]


def test_a_state_change_from_another_browser_ends_it_before_anything_is_done(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    last_seen = _session_row(user).last_seen_at
    clock[0] += timedelta(minutes=2)                    # a keepalive would write last_seen_at
    r = _thief(browser.cookies.get("pa_session")).post(f"{A}/session/keepalive")    # no CSRF value
    assert (r.status_code, r.json()["code"]) == (401, "different_browser")       # not a 403
    row = _session_row(user)
    assert (row.revoked_reason, row.last_seen_at) == ("different_browser", last_seen)    # nothing done


def test_signing_out_from_another_browser_is_told_too(tid, clock):
    people = _org(tid)
    victim = people["operator"]
    browser = _browser()
    _sign_in(victim, clock, browser)
    csrf = browser.cookies.get("pa_csrf")
    thief = _thief(browser.cookies.get("pa_session"))
    thief.cookies.set("pa_csrf", csrf)
    r = thief.post(f"{A}/logout", headers={"X-CSRF-Token": csrf})
    assert (r.status_code, r.json()["code"]) == (401, "different_browser")
    assert _session_row(victim).revoked_reason == "different_browser"
    assert _subjects(people["admin"]["email"]) == [ALERT + sign_in_watch.DIFFERENT_BROWSER_ADMIN]
    mine = _browser()                                    # the owner's own sign-out: as before
    _sign_in(victim, clock, mine)
    csrf = mine.cookies.get("pa_csrf")
    assert mine.post(f"{A}/logout", headers={"X-CSRF-Token": csrf}).json() == {"status": "logged_out"}


def test_a_failed_save_ends_nothing_and_mails_nothing(tid, clock, monkeypatch):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    before = len(_subjects(user["email"]))

    def broken(*args, **kwargs):
        raise RuntimeError("database down")
    monkeypatch.setattr(sign_in_watch, "different_browser", broken)
    with pytest.raises(RuntimeError):
        _thief(browser.cookies.get("pa_session")).get(f"{A}/session")
    assert _session_row(user).revoked_at is None
    assert len(_subjects(user["email"])) == before


def test_nothing_is_mailed_when_the_end_is_not_committed(tid, clock, monkeypatch):
    people = _org(tid)
    victim = people["operator"]
    browser = _browser()
    _sign_in(victim, clock, browser)
    before = len(_subjects(victim["email"]))
    _commit_fails_with(m.SignInEventKind.different_browser, monkeypatch)
    thief = _thief(browser.cookies.get("pa_session"))
    with pytest.raises(OperationalError):
        thief.get(f"{A}/session")
    assert _session_row(victim).revoked_at is None
    assert len(_subjects(victim["email"])) == before
    assert _subjects(people["admin"]["email"]) == []


def test_the_portals_admin_sessions_are_left_to_the_portal(tid, clock):
    admin = make_user(tid, "org_admin")
    token = _portal(admin, clock, tid=tid).json()["session_token"]
    for ua in (CHROME, IPHONE, "python-httpx/0.27"):
        r = TestClient(app, headers={"User-Agent": ua}).get(
            f"{A}/portal-session", headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 200, r.text
    assert _events(admin) == []


@pytest.mark.parametrize("reason", ["different_browser", "reported", "ended_by_owner"])
def test_the_new_end_reasons_have_their_sentences(reason):
    assert reason in (sessions.DIFFERENT_BROWSER, sessions.REPORTED, sessions.ENDED_BY_OWNER)
    ended = security.SessionEnded(reason)
    assert ended.code == reason
    assert ended.detail == security.ENDED_SENTENCES[reason] and ended.detail.endswith(".")
