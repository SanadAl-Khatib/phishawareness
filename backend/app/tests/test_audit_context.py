"""Which sign-in did it (Phase 6a-1 task 7; decision "Sessions": session id
+ IP + browser on audit rows). Every audit row written while a request is
handled carries that request's session id, IP address and User-Agent -
filled in once for all the places that write audit rows.
"""
import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.api import audit_context
from app.db import models as m
from app.main import app
from app.tests.accounts import link_token, make_user, sent_mail

LOGIN = "/api/v1/auth/login"
UA = "Custom-UA/1.0 (audit context test)"


@pytest.fixture
def tid(fresh_db):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Acme")
        s.add(tenant)
        s.commit()
        return tenant.id


def _rows(action):
    with base.SessionLocal() as s:
        return [(a.session_id, a.ip, a.user_agent)
                for a in s.query(m.AuditLog).filter_by(action=action)]


def _browser(user, ip="203.0.113.7", ua=UA):
    browser = TestClient(app, client=(ip, 4567), headers={"User-Agent": ua})
    r = browser.post(LOGIN, data={"username": user["email"], "password": user["password"]})
    assert r.status_code == 200, r.text
    return browser, r.cookies["pa_csrf"]


def _live_session(user) -> str:
    with base.SessionLocal() as s:
        return s.query(m.AuthSession).filter_by(user_id=user["id"], revoked_at=None).one().id


def test_an_audit_row_says_which_session_ip_and_browser_wrote_it(tid):
    """The session id is learned by get_current_user and the row written by
    the endpoint - each in its own worker thread with a COPY of the
    request's context: only a shared holder carries it from one to the
    other."""
    admin = make_user(tid, "org_admin")
    op = make_user(tid, "operator")
    browser, csrf = _browser(admin)
    r = browser.patch(f"/api/v1/tenants/{tid}/manage/users/{op['id']}",
                      json={"role": "dept_viewer", "department_scope": "IT"},
                      headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200, r.text
    assert _rows("update_user") == [(_live_session(admin), "203.0.113.7", UA)]


def test_a_request_without_a_session_still_says_where_it_came_from(tid, dev_mail):
    admin, op = make_user(tid, "org_admin"), make_user(tid, "operator")
    browser, csrf = _browser(admin)
    assert browser.post(f"/api/v1/tenants/{tid}/manage/users/{op['id']}/reset-password",
                        headers={"X-CSRF-Token": csrf}).status_code == 200
    stranger = TestClient(app, client=("198.51.100.20", 999), headers={"User-Agent": "Other/2"})
    done = stranger.post("/api/v1/account/link/complete",
                         json={"token": link_token(sent_mail(op["email"])[0]),
                               "password": "violet-harbor-ceramic-47"})
    assert done.status_code == 200
    assert _rows("send_reset_link") == [(_live_session(admin), "203.0.113.7", UA)]
    assert _rows("password_reset") == [(None, "198.51.100.20", "Other/2")]


def test_a_browser_name_too_long_for_the_column_is_cut(tid):
    admin, op = make_user(tid, "org_admin"), make_user(tid, "operator")
    browser, csrf = _browser(admin, ua="X" * 1000)
    browser.patch(f"/api/v1/tenants/{tid}/manage/users/{op['id']}",
                  json={"role": "dept_viewer", "department_scope": "IT"},
                  headers={"X-CSRF-Token": csrf})
    (_, _, agent), = _rows("update_user")
    assert agent == "X" * 300


def test_a_row_written_outside_any_request_says_nothing(fresh_db):
    with base.SessionLocal() as s:
        s.add(m.AuditLog(action="by_a_script", actor="system:script"))
        s.commit()
    assert _rows("by_a_script") == [(None, None, None)]


def test_a_row_that_says_it_itself_is_left_as_it_is(fresh_db):
    token = audit_context._current.set(
        {"session_id": "s-request", "ip": "203.0.113.7", "user_agent": UA})
    try:
        with base.SessionLocal() as s:
            s.add(m.AuditLog(action="own", session_id="s-own", ip="198.51.100.1"))
            s.commit()
    finally:
        audit_context._current.reset(token)
    assert _rows("own") == [("s-own", "198.51.100.1", UA)]
