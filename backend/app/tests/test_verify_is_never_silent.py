"""The portal's one-call sign-in tells the owner of a right password too (the final security review, be-auth-1;
design call N3763).

/auth/verify refuses three kinds of account right after their password, before the code is looked at: one
the portal could never admit, one without two-step sign-in, and - since N3760 - one whose authenticator key
cannot be read. Each answer says that the password was right. The console's password step says as much, but
writes it down and mails the owner when nothing follows; here nothing was written and nobody was told, so
somebody with a list of leaked passwords could sort it through this address in silence. Now each is an
unfinished sign-in: told 15 minutes later, and on the administrators' "To review" list - unless the person
completes a sign-in anywhere meanwhile. A blank code stays no guess (N49), and nothing is counted.
"""
from datetime import timedelta

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.db.base as base
from app.accounts import sign_in_watch, upkeep
from app.db import models as m
from app.main import app
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user, sign_in
from app.tests.test_sign_in_watch import (
    AWAY,
    NOTICE,
    _bodies,
    _browser,
    _events,
    _portal,
    _sign_in,
    _subjects,
)

tid, clock = watch.tid, watch.clock      # its fixtures: an organisation with a portal token, a set clock
VERIFY = "/api/v1/auth/verify"
STOPPED = NOTICE + sign_in_watch.STOPPED


def _viewer(tid):
    return make_user(tid, "dept_viewer")


def _stranger(tid):
    with base.SessionLocal() as s:
        other = m.Tenant(name="Globex")
        s.add(other)
        s.commit()
        return make_user(other.id, "org_admin")


def _not_set_up(tid):
    return make_user(tid, "operator", two_step=False)


def _unreadable(tid):
    user = make_user(tid, "org_admin")
    held = Fernet(Fernet.generate_key()).encrypt(b"JBSWY3DPEHPK3PXP").decode()
    with base.SessionLocal() as s:
        s.execute(text("UPDATE user_totp SET secret = :v WHERE user_id = :u"), {"v": held, "u": user["id"]})
        s.commit()
    return user


# who, what /verify answers, what the email says
CASES = [(_viewer, "not_for_the_portal", "this account cannot sign in there"),
         (_stranger, "not_for_the_portal", "this account cannot sign in there"),
         (_not_set_up, "set_up_first", "two-step sign-in is not set up yet"),
         (_unreadable, "two_step_unreadable", "its two-step sign-in cannot be read on the server")]
IDS = ["a viewer", "another organisation's", "not set up", "unreadable"]


@pytest.mark.parametrize("make,code,words", CASES, ids=IDS)
def test_the_owner_hears_of_it_15_minutes_later_and_it_is_listed(tid, clock, make, code, words):
    user = make(tid)
    r = _portal(user, clock, tid=tid, code="123456")
    assert (r.status_code, r.json()["code"]) == (403, code)
    assert _events(user) == [("unfinished", "portal_admin", False, False)]
    assert _subjects(user["email"]) == []
    clock[0] += timedelta(minutes=14)
    upkeep.deliver(clock[0])
    assert _subjects(user["email"]) == []
    clock[0] += timedelta(minutes=1, seconds=30)
    upkeep.deliver(clock[0])
    assert _subjects(user["email"]) == [STOPPED]
    assert _events(user) == [("unfinished", "portal_admin", True, True)]
    body = " ".join(_bodies(user["email"])[0].split())
    assert "The portal's admin pages" in body and "the password was typed" in body and words in body
    assert "Firefox on Windows" in body and "198" in body      # the browser and network the portal forwarded


@pytest.mark.parametrize("make,code,words", CASES, ids=IDS)
def test_nothing_is_counted_or_signed_in(tid, clock, make, code, words):
    user = make(tid)
    for _ in range(3):
        assert _portal(user, clock, tid=tid, code="123456").status_code == 403
    with base.SessionLocal() as s:
        assert s.execute(text("SELECT COALESCE(MAX(failed_count), 0) FROM user_totp WHERE user_id = :u"),
                         {"u": user["id"]}).scalar_one() == 0
        assert s.query(m.AuthSession).filter_by(user_id=user["id"]).count() == 0
        assert s.query(m.AuditLog).filter_by(actor=user["email"]).count() == 0
    clock[0] += timedelta(minutes=16)
    upkeep.deliver(clock[0])
    assert _subjects(user["email"]) == [STOPPED]                    # three tries, one email


def test_a_viewer_who_took_the_wrong_page_and_then_signs_in_at_the_console_is_not_mailed(tid, clock):
    """They can never complete a sign-in at the portal's admin pages, so a completed one of ANY app settles
    it - before, only one of the same app did."""
    viewer = _viewer(tid)
    _portal(viewer, clock, tid=tid, code="123456")
    clock[0] += timedelta(minutes=2)
    _sign_in(viewer, clock, _browser())
    clock[0] += timedelta(minutes=30)
    upkeep.deliver(clock[0])
    assert STOPPED not in _subjects(viewer["email"])


def test_who_sets_two_step_up_at_the_console_as_told_is_not_mailed(tid, clock):
    user = _not_set_up(tid)
    assert "sign in to the PhishAwareness console once" in _portal(user, clock, tid=tid,
                                                                   code="123456").json()["detail"]
    clock[0] += timedelta(minutes=2)
    sign_in(_browser(), user["email"], user["password"])
    clock[0] += timedelta(minutes=30)
    upkeep.deliver(clock[0])
    assert STOPPED not in _subjects(user["email"])


def test_a_sign_in_before_it_settles_nothing(tid, clock):
    viewer = _viewer(tid)
    _sign_in(viewer, clock, _browser())
    clock[0] += timedelta(minutes=2)
    _portal(viewer, clock, tid=tid, code="123456", ip=AWAY)
    clock[0] += timedelta(minutes=16)
    upkeep.deliver(clock[0])
    assert STOPPED in _subjects(viewer["email"])


def test_without_the_portals_proof_no_network_is_claimed(tid, clock):
    """Anybody can call /verify: the caller's own address is the portal server's as far as anyone knows."""
    viewer = _viewer(tid)
    TestClient(app, client=("203.0.113.9", 50000)).post(VERIFY, data={
        "username": viewer["email"], "password": viewer["password"], "code": "123456"})
    with base.SessionLocal() as s:
        [row] = s.query(m.SignInEvent).filter_by(user_id=viewer["id"])
        assert (row.ip_prefix, row.session_id) == (None, None)


def test_a_wrong_password_and_a_blank_code_are_answered_and_written_as_before(tid, clock):
    viewer, admin = _viewer(tid), make_user(tid, "org_admin")
    wrong = _portal({**viewer, "password": "Not-The-Password-42"}, clock, tid=tid, code="123456")
    assert wrong.status_code == 401
    headers = {"X-Portal-Token": watch.PORTAL_TOKEN, "X-Portal-Tenant": tid}
    blank = TestClient(app).post(VERIFY, headers=headers, data={"username": admin["email"],
                                                                "password": admin["password"], "code": ""})
    assert blank.status_code == 401
    assert _events(viewer) == _events(admin) == []


def test_the_security_page_and_the_review_list_show_it_as_a_sign_in_that_stopped(tid, clock):
    viewer, boss = _viewer(tid), make_user(tid, "org_admin")
    _portal(viewer, clock, tid=tid, code="123456")
    clock[0] += timedelta(minutes=16)
    upkeep.deliver(clock[0])
    browser = _browser()
    _sign_in(viewer, clock, browser)
    [event] = [row for row in browser.get("/api/v1/security").json()["events"] if row["kind"] == "unfinished"]
    assert (event["app"], event["waiting"]) == ("portal_admin", False)
    admin = _browser()
    _sign_in(boss, clock, admin)
    listed = admin.get("/api/v1/review").json()
    rows = listed["entries"] if isinstance(listed, dict) else listed
    assert [row["kind"] for row in rows] == ["unfinished"]
