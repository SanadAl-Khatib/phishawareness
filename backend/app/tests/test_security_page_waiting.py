"""A sign-in waiting for its code is not "stopped" (Phase 7a, Gate 2 G2-F 2).

The Security page's "What was noticed" said "Your password was typed - then the sign-in
stopped" at once - while the same sign-in stood in "Waiting for a code" with its End
button. The SERVER says which, on each event's row: `waiting` - read from that sign-in's own
state at the time of the request, never the page's clock. True while the sign-in can still be
completed; false once it cannot (ended by the owner, reported, its time over, its tries used
up) and for a sign-in that is gone (cleaned up). A completed sign-in's event is gone itself.
Every other kind: false.
"""
from datetime import timedelta

import app.db.base as base
from app.accounts import sessions
from app.db import models as m
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user, password_step
from app.tests.test_security_page import _page, _post
from app.tests.test_sign_in_watch import AWAY, CHROME, _browser, _code, _second_step, _sign_in

tid, clock = watch.tid, watch.clock      # its fixtures: an organisation with a portal token, a set clock
A = "/api/v1/auth"
S = "/api/v1/security"


def _waiting(page) -> list:
    return [e.get("waiting") for e in page["events"] if e["kind"] == "unfinished"]


def _started(tid, clock):
    """The owner signed in here; someone typed the password elsewhere - no code yet."""
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    elsewhere = _browser(ua=CHROME, ip=AWAY)
    first = password_step(elsewhere, user["email"], user["password"])
    return user, browser, elsewhere, first


def test_a_sign_in_that_waits_for_its_code_is_waiting(tid, clock):
    user, browser, *_ = _started(tid, clock)
    clock[0] += timedelta(minutes=1)
    page = _page(browser)
    assert len(page["unfinished"]) == 1
    assert _waiting(page) == [True]
    assert all(e["waiting"] is False for e in page["events"] if e["kind"] != "unfinished")


def test_only_an_unfinished_event_can_be_waiting(tid, clock):
    user, browser, *_ = _started(tid, clock)
    [unfinished] = _page(browser)["unfinished"]
    with base.SessionLocal() as s:                                # another kind, about that same sign-in
        s.add(m.SignInEvent(user_id=user["id"], app=m.SessionApp.console, kind=m.SignInEventKind.new_network,
                            session_id=unfinished["id"], created_at=clock[0]))
        s.commit()
    page = _page(browser)
    assert [e["waiting"] for e in page["events"] if e["kind"] == "new_network"] == [False]
    assert _waiting(page) == [True]


def test_an_unfinished_sign_in_ended_by_the_owner_has_stopped(tid, clock):
    user, browser, *_ = _started(tid, clock)
    unfinished = _page(browser)["unfinished"][0]
    assert _post(browser, f"{S}/sessions/{unfinished['id']}/end").json() == {"status": "ended"}
    assert _waiting(_page(browser)) == [False]


def test_an_unfinished_sign_in_whose_time_ran_out_has_stopped(tid, clock):
    user, browser, *_ = _started(tid, clock)
    clock[0] += sessions.PENDING_FOR - timedelta(seconds=1)
    assert _waiting(_page(browser)) == [True]                     # the last second: still waiting
    clock[0] += timedelta(seconds=1)
    page = _page(browser)
    assert page["unfinished"] == [] and _waiting(page) == [False]


def test_an_unfinished_sign_in_that_is_gone_has_stopped(tid, clock):
    user, browser, *_ = _started(tid, clock)
    with base.SessionLocal() as s:                                # the 90-day cleanup's work, early
        s.query(m.AuthSession).filter(m.AuthSession.user_id == user["id"],
                                      m.AuthSession.stage == m.SessionStage.pending).delete()
        s.commit()
    assert _waiting(_page(browser)) == [False]


def test_a_completed_sign_in_leaves_no_unfinished_event(tid, clock):
    user, browser, elsewhere, first = _started(tid, clock)
    assert _waiting(_page(browser)) == [True]
    clock[0] += timedelta(minutes=1)                              # a new code
    r = elsewhere.post(f"{A}/login/code", headers=_second_step(elsewhere, first),
                       json={"code": _code(user["totp_secret"], clock)})
    assert r.status_code == 200, r.text
    assert _waiting(_page(elsewhere)) == []                       # the newest sign-in wins: read there
