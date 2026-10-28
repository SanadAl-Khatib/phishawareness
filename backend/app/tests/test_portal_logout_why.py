"""The portal tells why it ended its administrator's session (Phase 7a, design call
N6 (i) - the portal checks its admins' browsers; the backend sees only the portal
server).

POST /auth/portal-session/logout with the portal admin session's own token (only the
portal server holds it) and a body {why, browser, network}: `why` is a closed list -
"different_browser" (the portal saw the session used from another browser). The
session here ends with that reason, and - once, by the request that ended it - the
admin and their administrators are told, with the browser and network the portal
saw (high risk: on the "To review" list). Without a body: an ordinary sign-out, as
before (an older portal).
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

import app.db.base as base
from app.accounts import sessions, sign_in_watch
from app.db import models as m
from app.main import app
from app.tests import test_sign_in_watch as watch
from app.tests.test_sign_in_watch import (
    ALERT,
    NOTICE,
    _bodies,
    _commit_fails_with,
    _events,
    _org,
    _portal,
    _subjects,
)

tid, clock = watch.tid, watch.clock      # its fixtures: an organisation with a portal token, a set clock
LOGOUT = "/api/v1/auth/portal-session/logout"


def _logout(token, body=None):
    return TestClient(app).post(LOGOUT, headers={"Authorization": f"Bearer {token}"}, json=body)


def _row(token_owner):
    with base.SessionLocal() as s:
        return s.query(m.AuthSession).filter_by(user_id=token_owner["id"], app=m.SessionApp.portal_admin,
                                                stage=m.SessionStage.active).one()


def test_without_a_reason_it_is_a_sign_out_as_before(tid, clock):
    people = _org(tid)
    token = _portal(people["admin"], clock, tid=tid).json()["session_token"]
    r = _logout(token)
    assert (r.status_code, r.json()) == (200, {"status": "logged_out"})
    assert _row(people["admin"]).revoked_reason == "signed_out"
    assert _events(people["admin"]) == []
    assert _subjects(people["admin2"]["email"]) == []


def test_another_browser_ends_it_with_that_reason_and_tells(tid, clock):
    people = _org(tid)
    admin = people["admin"]
    token = _portal(admin, clock, tid=tid).json()["session_token"]
    r = _logout(token, {"why": "different_browser", "browser": "Chrome on Windows",
                        "network": "198.51.100.0/24"})
    assert (r.status_code, r.json()) == (200, {"status": "logged_out"})
    row = _row(admin)
    assert row.revoked_reason == "different_browser"
    assert _events(admin) == [("different_browser", "portal_admin", True, True)]      # mailed, listed
    with base.SessionLocal() as s:
        event = s.query(m.SignInEvent).filter_by(user_id=admin["id"]).one()
        assert (event.ua_family, event.ip_prefix, event.session_id) == (
            "Chrome on Windows", "198.51.100.0/24", row.id)
        assert event.detail == {"signed_in_with": "Firefox on Windows"}
    assert _subjects(admin["email"])[-1] == NOTICE + sign_in_watch.DIFFERENT_BROWSER
    body = _bodies(admin["email"])[-1]
    assert "the portal's admin pages" in body and "Chrome on Windows" in body
    assert _subjects(people["admin2"]["email"]) == [ALERT + sign_in_watch.DIFFERENT_BROWSER_ADMIN]
    assert _subjects(people["boss"]["email"]) == [ALERT + sign_in_watch.DIFFERENT_BROWSER_ADMIN]
    for nobody in ("gone", "invited", "foreign", "old_boss", "operator"):
        assert _subjects(people[nobody]["email"]) == []


def test_it_is_told_once(tid, clock):
    people = _org(tid)
    admin = people["admin"]
    token = _portal(admin, clock, tid=tid).json()["session_token"]
    why = {"why": "different_browser", "browser": "Chrome on Windows", "network": "198.51.100.0/24"}
    assert _logout(token, why).status_code == 200
    assert _logout(token, why).json() == {"status": "logged_out"}         # ended already: nothing more
    assert len(_events(admin)) == 1
    assert _subjects(people["admin2"]["email"]) == [ALERT + sign_in_watch.DIFFERENT_BROWSER_ADMIN]


def test_two_reports_at_once_tell_once(tid, clock, monkeypatch):
    """Both found the session before either ended it: only the one whose end
    was written tells."""
    people = _org(tid)
    token = _portal(people["admin"], clock, tid=tid).json()["session_token"]
    with base.SessionLocal() as s:
        row = sessions.find(s, token, m.SessionApp.portal_admin)
        s.expunge(row)
    monkeypatch.setattr(sessions, "find", lambda db, presented, app: row)
    why = {"why": "different_browser", "browser": "Chrome on Windows", "network": "198.51.100.0/24"}
    assert _logout(token, why).status_code == 200 and _logout(token, why).status_code == 200
    assert len(_events(people["admin"])) == 1
    assert _subjects(people["admin2"]["email"]) == [ALERT + sign_in_watch.DIFFERENT_BROWSER_ADMIN]


def test_nobody_is_told_when_the_end_is_not_committed(tid, clock, monkeypatch):
    people = _org(tid)
    token = _portal(people["admin"], clock, tid=tid).json()["session_token"]
    _commit_fails_with(m.SignInEventKind.different_browser, monkeypatch)
    with pytest.raises(OperationalError):
        _logout(token, {"why": "different_browser", "browser": "Chrome on Windows"})
    assert _row(people["admin"]).revoked_at is None
    assert _subjects(people["admin"]["email"]) == [] and _subjects(people["admin2"]["email"]) == []


def test_the_browser_and_network_may_be_unknown(tid, clock):
    people = _org(tid)
    token = _portal(people["admin"], clock, tid=tid).json()["session_token"]
    assert _logout(token, {"why": "different_browser"}).status_code == 200
    assert "Used from: unknown" in _bodies(people["admin"]["email"])[-1]


def test_the_reasons_are_a_closed_list(tid, clock):
    people = _org(tid)
    token = _portal(people["admin"], clock, tid=tid).json()["session_token"]
    for body in ({"why": "signed_out_by_a_thief"}, {"why": "different_browser", "browser": "x" * 61},
                 {"why": "different_browser", "network": "x" * 51}, {"browser": "Chrome on Windows"}):
        assert _logout(token, body).status_code == 422, body
    assert _row(people["admin"]).revoked_at is None
    assert _events(people["admin"]) == []


def test_a_console_session_is_not_ended_here(tid, clock):
    people = _org(tid)
    browser = watch._browser()
    watch._sign_in(people["admin"], clock, browser)
    token = browser.cookies.get("pa_session")
    assert _logout(token, {"why": "different_browser"}).json() == {"status": "logged_out"}
    with base.SessionLocal() as s:
        console = s.query(m.AuthSession).filter_by(user_id=people["admin"]["id"], app=m.SessionApp.console,
                                                   stage=m.SessionStage.active).one()
        assert console.revoked_at is None
    assert _events(people["admin"]) == []


# --- N19 for the portal's administrators (Phase 7a, chat 34) ------------------------------------------
NEW_NETWORK = {"why": "network_code_failed", "browser": "Firefox on Windows", "network": "192.0.2.0/24"}


def test_wrong_codes_on_a_new_network_end_it_with_that_reason_and_tell(tid, clock):
    """The portal paused its admin's session on a network it had not used, and the
    admin's code typed there was wrong too often: it ends with that reason here too,
    and the admin and their administrators are told (high risk)."""
    people = _org(tid)
    admin = people["admin"]
    token = _portal(admin, clock, tid=tid).json()["session_token"]
    r = _logout(token, NEW_NETWORK)
    assert (r.status_code, r.json()) == (200, {"status": "logged_out"})
    row = _row(admin)
    assert row.revoked_reason == "network_code_failed"
    assert _events(admin) == [("network_code_failed", "portal_admin", True, True)]      # mailed, listed
    with base.SessionLocal() as s:
        event = s.query(m.SignInEvent).filter_by(user_id=admin["id"]).one()
        assert (event.ua_family, event.ip_prefix, event.session_id) == (
            "Firefox on Windows", "192.0.2.0/24", row.id)
        assert event.detail == {"signed_in_from": row.ip_prefix}
    assert _subjects(admin["email"])[-1] == NOTICE + sign_in_watch.NETWORK_CODES
    assert "the portal's admin pages" in _bodies(admin["email"])[-1]
    assert _subjects(people["admin2"]["email"]) == [ALERT + sign_in_watch.NETWORK_CODES_ADMIN]
    assert _subjects(people["boss"]["email"]) == [ALERT + sign_in_watch.NETWORK_CODES_ADMIN]
    for nobody in ("gone", "invited", "foreign", "old_boss", "operator"):
        assert _subjects(people[nobody]["email"]) == []


def test_wrong_codes_on_a_new_network_are_told_once(tid, clock):
    people = _org(tid)
    token = _portal(people["admin"], clock, tid=tid).json()["session_token"]
    assert _logout(token, NEW_NETWORK).status_code == 200
    assert _logout(token, NEW_NETWORK).json() == {"status": "logged_out"}
    assert _logout(token, {"why": "different_browser"}).json() == {"status": "logged_out"}
    assert _events(people["admin"]) == [("network_code_failed", "portal_admin", True, True)]
    assert _subjects(people["admin2"]["email"]) == [ALERT + sign_in_watch.NETWORK_CODES_ADMIN]


def test_the_second_reason_keeps_the_limits(tid, clock):
    people = _org(tid)
    token = _portal(people["admin"], clock, tid=tid).json()["session_token"]
    for body in ({**NEW_NETWORK, "browser": "x" * 61}, {**NEW_NETWORK, "network": "x" * 51}):
        assert _logout(token, body).status_code == 422, body
    assert _row(people["admin"]).revoked_at is None
