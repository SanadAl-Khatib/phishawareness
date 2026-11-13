"""A sign-in waiting for its code is not "stopped" (Phase 7a, Gate 2 G2-F 2) - the employee's
Security page.

"What was noticed" said "Your password was typed - then the sign-in stopped" at once - while
the same sign-in stood in "Waiting for a code" with its End button. The SERVER says which, on
each event's row: `waiting` - read from that sign-in's own state at the time of the request,
never the page's clock. True while the sign-in can still be completed; false once it cannot
(ended by the owner, reported, its time over) and for a sign-in that is gone (cleaned up). A
completed sign-in's event is gone itself. Every other kind: false.
"""
import app.db as dbm
from app import models as m
from app import sessions
from app.tests import test_employee_sign_in_watch as w
from app.tests.accounts import code_for, password_step, secret_of, step_headers
from app.tests.test_employee_security_page import _page, _post

mail_env, clock, ann = w.mail_env, w.clock, w.ann
ANN, CHROME, CAFE, CODE = w.ANN, w.CHROME, w.CAFE, w.CODE
_browser, _sign_in = w._browser, w._sign_in
PAGE = "/api/portal/security"


def _waiting(page) -> list:
    return [e.get("waiting") for e in page["events"] if e["kind"] == "unfinished"]


def _started():
    """Ann signed in here; someone typed her password elsewhere - no code yet."""
    mine = _browser()
    _sign_in(mine)
    elsewhere = _browser(ip=CAFE, ua=CHROME)
    step = password_step(elsewhere, ANN)
    assert step.status_code == 200, step.text
    return mine, elsewhere, step


def test_a_sign_in_that_waits_for_its_code_is_waiting(ann, clock):
    mine, *_ = _started()
    clock.advance(minutes=1)
    page = _page(mine)
    assert len(page["unfinished"]) == 1
    assert _waiting(page) == [True]
    assert all(e["waiting"] is False for e in page["events"] if e["kind"] != "unfinished")


def test_only_an_unfinished_event_can_be_waiting(ann, clock):
    mine, *_ = _started()
    [unfinished] = _page(mine)["unfinished"]
    with dbm.SessionLocal() as db:                                # another kind, about that same sign-in
        db.add(m.PortalSignInEvent(user_id=ann, kind="new_network", session_id=unfinished["id"],
                                   created_at=sessions._now()))
        db.commit()
    page = _page(mine)
    assert [e["waiting"] for e in page["events"] if e["kind"] == "new_network"] == [False]
    assert _waiting(page) == [True]


def test_an_unfinished_sign_in_ended_by_the_owner_has_stopped(ann, clock):
    mine, *_ = _started()
    [unfinished] = _page(mine)["unfinished"]
    assert _post(mine, f"{PAGE}/sessions/{unfinished['id']}/end").json() == {"status": "ended"}
    assert _waiting(_page(mine)) == [False]


def test_an_unfinished_sign_in_whose_time_ran_out_has_stopped(ann, clock):
    mine, *_ = _started()
    clock.advance(seconds=sessions.PENDING_FOR.total_seconds() - 1)
    assert _waiting(_page(mine)) == [True]                        # the last second: still waiting
    clock.advance(seconds=1)
    page = _page(mine)
    assert page["unfinished"] == [] and _waiting(page) == [False]


def test_an_unfinished_sign_in_that_is_gone_has_stopped(ann, clock):
    mine, *_ = _started()
    with dbm.SessionLocal() as db:                                # the 90-day cleanup's work, early
        db.query(m.PortalSession).filter(m.PortalSession.subject == ann,
                                         m.PortalSession.stage == sessions.PENDING).delete()
        db.commit()
    assert _waiting(_page(mine)) == [False]


def test_a_completed_sign_in_leaves_no_unfinished_event(ann, clock):
    mine, elsewhere, step = _started()
    assert _waiting(_page(mine)) == [True]
    clock.advance(minutes=1)                                      # a new code
    r = elsewhere.post(CODE, headers=step_headers(step), json={"code": code_for(secret_of(ANN))})
    assert r.status_code == 200, r.text
    assert _waiting(_page(elsewhere)) == []                       # the newest sign-in wins: read there
