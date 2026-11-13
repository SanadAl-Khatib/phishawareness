"""The upkeep job's delayed emails (Phase 7a; design calls N7, N8, N19, N49-N52 and
the user's Gate 1 answer Q4 (a)).

* The password right, then the sign-in stopped (no code, or the set-up not
  finished): the person is told 15 minutes after that sign-in ended - unless it
  was completed after all, its tries were used up (told at once already), the
  owner ended it, or a completed sign-in of that app followed. It goes on the
  administrators' "To review" list.
* The portal's one-call sign-in with the right password and a wrong code: told
  15 minutes later, unless a completed sign-in of the portal followed; listed. A
  blank code (an older portal) is no guess - nothing.
* A sign-in used from a new network and the code never typed there (N19): the
  owner is told 15 minutes later - unless it was typed meanwhile; not listed.
* One email per person, at most one an hour: what comes due within that hour
  waits for the next one and is told together. Two processes never both send
  (each row is claimed by an UPDATE first). Nothing for an account that is no
  longer active.
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

import app.db.base as base
from app.accounts import sign_in_watch, upkeep
from app.db import models as m
from app.main import app
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user, password_step
from app.tests.test_session_browser import WHERE
from app.tests.test_session_networks import _confirm, _from
from app.tests.test_sign_in_watch import (
    AWAY,
    CHROME,
    NOTICE,
    _bodies,
    _browser,
    _code,
    _events,
    _portal,
    _second_step,
    _sign_in,
    _subjects,
)

tid, clock = watch.tid, watch.clock      # its fixtures: an organisation with a portal token, a set clock
A = "/api/v1/auth"
STOPPED = NOTICE + sign_in_watch.STOPPED


def _deliver(clock, minutes):
    clock[0] += timedelta(minutes=minutes)
    return upkeep.deliver(clock[0])


def _stopped_part_way(user, ip=AWAY, ua=CHROME):
    """The right password from another browser - and then nothing."""
    browser = _browser(ua=ua, ip=ip)
    return browser, password_step(browser, user["email"], user["password"])


def _net(prefix):
    return (prefix, prefix.replace(".", "[.]"))


# --- the password, then nothing -----------------------------------------------------------------
def test_a_sign_in_that_stopped_after_the_password_is_told_15_minutes_after_it_ended(tid, clock):
    user = make_user(tid, "operator")
    _stopped_part_way(user)
    assert _events(user) == [("unfinished", "console", False, False)]       # due later, not listed yet
    _deliver(clock, 19)                                       # the sign-in ends at 5: 19 < 5 + 15
    assert _subjects(user["email"]) == []
    _deliver(clock, 1.5)
    assert _subjects(user["email"]) == [STOPPED]
    assert _events(user) == [("unfinished", "console", True, True)]          # told, and listed
    body = _bodies(user["email"])[0]
    assert "Chrome on Windows" in body and any(n in body for n in _net("198.51.100.0/24"))
    assert "no code" in body
    _deliver(clock, 120)
    assert _subjects(user["email"]) == [STOPPED]                             # once


def test_a_sign_in_completed_after_all_is_not_told(tid, clock):
    user = make_user(tid, "operator")
    _sign_in(user, clock, _browser())
    assert _events(user) == []                               # completed: its unfinished event is gone
    _deliver(clock, 30)
    assert _subjects(user["email"]) == []


def test_a_completed_sign_in_afterwards_means_it_was_the_owner(tid, clock):
    user = make_user(tid, "operator")
    _stopped_part_way(user)
    clock[0] += timedelta(minutes=10)
    _sign_in(user, clock, _browser())                        # the owner tried again and got in
    _deliver(clock, 20)
    assert _subjects(user["email"]) == []


def test_used_up_tries_are_told_at_once_not_again(tid, clock):
    user = make_user(tid, "operator")
    browser, first = _stopped_part_way(user)
    for _ in range(5):
        browser.post(f"{A}/login/code", headers=_second_step(browser, first), json={"code": "000000"})
    assert _subjects(user["email"]) == [NOTICE + sign_in_watch.TRIES_USED_UP]
    assert [kind for kind, *_ in _events(user)] == ["tries_used_up"]            # the unfinished one: gone
    _deliver(clock, 30)
    assert _subjects(user["email"]) == [NOTICE + sign_in_watch.TRIES_USED_UP]


def test_a_sign_in_the_owner_ended_is_not_told(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    clock[0] += timedelta(minutes=1)
    _stopped_part_way(user)
    unfinished = browser.get("/api/v1/security").json()["unfinished"][0]
    r = browser.post(f"/api/v1/security/sessions/{unfinished['id']}/end",
                     headers={"X-CSRF-Token": browser.cookies.get("pa_csrf")})
    assert r.status_code == 200
    _deliver(clock, 30)
    assert _subjects(user["email"]) == []


def test_a_sign_in_ended_by_this_wasnt_me_is_not_told_later(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    clock[0] += timedelta(minutes=1)
    _stopped_part_way(user)
    browser.post("/api/v1/security/wasnt-me", headers={"X-CSRF-Token": browser.cookies.get("pa_csrf")})
    before = _subjects(user["email"])
    _deliver(clock, 30)
    assert _subjects(user["email"]) == before                # told at once - not again


def test_a_completed_sign_in_of_the_other_app_says_nothing(tid, clock):
    admin = make_user(tid, "org_admin")
    _stopped_part_way(admin)                                 # the console's
    clock[0] += timedelta(minutes=10)
    assert _portal(admin, clock, tid=tid).status_code == 200
    _deliver(clock, 20)
    assert STOPPED in _subjects(admin["email"])


def test_a_set_up_left_unfinished_is_told_after_its_own_end(tid, clock):
    user = make_user(tid, "operator", two_step=False)
    _stopped_part_way(user)
    _deliver(clock, 44)                                      # the set-up waits 30 minutes: 44 < 45
    assert _subjects(user["email"]) == []
    _deliver(clock, 1.5)
    assert _subjects(user["email"]) == [STOPPED]
    assert "set-up" in _bodies(user["email"])[0]


# --- one email an hour ---------------------------------------------------------------------------
def test_what_comes_due_within_the_hour_waits_and_is_told_together(tid, clock):
    user = make_user(tid, "operator")
    _stopped_part_way(user)
    clock[0] += timedelta(minutes=1)
    _stopped_part_way(user, ip="192.0.2.10")
    _deliver(clock, 21)
    assert _subjects(user["email"]) == [STOPPED]
    assert _bodies(user["email"])[0].count("no code") == 2                   # both, in one
    clock[0] += timedelta(minutes=5)
    _stopped_part_way(user, ip="100.64.7.7")
    _deliver(clock, 21)                                      # due now - but an email went 26 min ago
    assert _subjects(user["email"]) == [STOPPED]
    _deliver(clock, 15)                                      # 41 minutes after it: still waits
    assert _subjects(user["email"]) == [STOPPED]
    _deliver(clock, 20)                                      # an hour after the first
    assert _subjects(user["email"]) == [STOPPED, STOPPED]
    assert any(n in _bodies(user["email"])[0] for n in _net("100.64.7.0/24"))


def test_one_email_lists_ten_sign_ins_and_says_how_many_more(tid, clock):
    # review S3, N123: a line per sign-in made one stolen cookie's email thousands of lines long
    user = make_user(tid, "operator")
    for i in range(12):
        clock[0] += timedelta(seconds=1)
        _stopped_part_way(user, ip=f"198.18.{i}.7")
    _deliver(clock, 21)
    assert _subjects(user["email"]) == [STOPPED]                             # one email
    body = _bodies(user["email"])[0]
    assert body.count("no code") == 10                                       # the first ten
    assert any(n in body for n in _net("198.18.9.0/24"))
    assert not any(n in body for n in _net("198.18.10.0/24"))
    assert "\nAnd: 2 more - listed under Security\n" in body
    assert _events(user) == [("unfinished", "console", True, True)] * 12     # all told, all listed


def _stopped_rows(n):
    """n sign-ins that stopped after the password, as the job reads them."""
    at = datetime(2026, 10, 23, 9, 0, tzinfo=timezone.utc)
    return [m.SignInEvent(kind=m.SignInEventKind.unfinished, app=m.SessionApp.console,
                          detail={"step": "code"}, ua_family="Chrome on Windows",
                          ip_prefix=f"198.18.{i}.0/24", created_at=at + timedelta(seconds=i))
            for i in range(n)]


@pytest.mark.parametrize(("n", "more"), [(10, []), (11, ["And: 1 more - listed under Security"])])
def test_ten_sign_ins_are_listed_and_the_rest_counted(n, more):
    body = sign_in_watch.stopped_notice("ann@example.test", _stopped_rows(n)).body
    assert body.count("no code") == 10
    assert [line for line in body.splitlines() if line.startswith("And")] == more
    # G2-F 1: the fact sends the person to Security, and the notice says where that is
    assert 'or say "This wasn\'t me" under Security\n' in body and WHERE in body


def test_two_processes_never_both_send(tid, clock, monkeypatch):
    user = make_user(tid, "operator")
    _stopped_part_way(user)
    clock[0] += timedelta(minutes=21)
    real = upkeep._claim

    def raced(db, ids):
        first = real(db, ids)                              # this process claims ...
        assert real(db, ids) == []                         # ... and another finds nothing left
        return first
    monkeypatch.setattr(upkeep, "_claim", raced)
    upkeep.deliver(clock[0])
    upkeep.deliver(clock[0])
    assert _subjects(user["email"]) == [STOPPED]


def test_nothing_is_mailed_to_an_account_no_longer_active(tid, clock):
    user = make_user(tid, "operator")
    _stopped_part_way(user)
    with base.SessionLocal() as s:
        s.get(m.User, user["id"]).status = m.UserStatus.disabled
        s.commit()
    _deliver(clock, 30)
    assert _subjects(user["email"]) == []


def test_the_job_delivers_at_every_run(tid, clock, monkeypatch):
    runs = []
    monkeypatch.setattr(upkeep, "deliver", lambda now: runs.append(now) or 0)
    monkeypatch.setattr(upkeep, "cleanup", lambda now: {})
    job = upkeep.Job(started=clock[0])
    for minutes in (0, 5, 10):
        job.run_once(clock[0] + timedelta(minutes=minutes))
    assert len(runs) == 3


# --- the portal's one-call sign-in ----------------------------------------------------------------
def test_the_portals_right_password_and_wrong_code_is_told_15_minutes_later(tid, clock):
    admin = make_user(tid, "org_admin")
    assert _portal(admin, clock, tid=tid, code="000000").status_code == 401
    assert _events(admin) == [("bad_code", "portal_admin", False, False)]
    _deliver(clock, 14)
    assert _subjects(admin["email"]) == []
    _deliver(clock, 1.5)
    assert _subjects(admin["email"]) == [STOPPED]
    assert _events(admin) == [("bad_code", "portal_admin", True, True)]
    assert "wrong code" in _bodies(admin["email"])[0]


def test_a_completed_portal_sign_in_afterwards_means_it_was_the_owner(tid, clock):
    admin = make_user(tid, "org_admin")
    _portal(admin, clock, tid=tid, code="000000")
    clock[0] += timedelta(minutes=1)
    assert _portal(admin, clock, tid=tid).status_code == 200
    _deliver(clock, 20)
    assert _subjects(admin["email"]) == []


def test_checks_while_locked_are_no_guesses(tid, clock):
    admin = make_user(tid, "org_admin")
    with base.SessionLocal() as s:
        row = s.query(m.UserTotp).filter_by(user_id=admin["id"]).one()
        row.locked_until = clock[0] + timedelta(minutes=15)
        s.commit()
    assert _portal(admin, clock, tid=tid, code="000000").status_code == 401
    assert [kind for kind, *_ in _events(admin)] == []        # nothing was checked


def test_a_blank_code_from_an_older_portal_is_no_guess(tid, clock):
    admin = make_user(tid, "org_admin")
    r = TestClient(app).post(f"{A}/verify", headers={"X-Portal-Token": watch.PORTAL_TOKEN,
                                                     "X-Portal-Tenant": tid},
                             data={"username": admin["email"], "password": admin["password"], "code": ""})
    assert r.status_code == 401
    assert _events(admin) == []


# --- a new network, the code never typed (N19) ---------------------------------------------------
def test_a_pause_nobody_answered_is_told_to_the_owner(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    _from(browser, AWAY).get(f"{A}/session")                         # paused
    assert _events(user) == [("network_paused", "console", False, False)]
    _deliver(clock, 14)
    assert _subjects(user["email"]) == []
    _deliver(clock, 1.5)
    assert _subjects(user["email"]) == [STOPPED]
    assert _events(user) == [("network_paused", "console", True, False)]     # told - not listed
    assert "new network" in _bodies(user["email"])[0]


def test_a_pause_answered_in_time_is_not_told(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    away = _from(browser, AWAY)
    away.get(f"{A}/session")
    assert _confirm(away, _code(user["totp_secret"], clock)).status_code == 200
    _deliver(clock, 30)
    assert _subjects(user["email"]) == []


def test_a_session_ended_for_wrong_codes_there_is_not_told_again(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _sign_in(user, clock, browser)
    away = _from(browser, AWAY)
    away.get(f"{A}/session")
    for _ in range(5):
        _confirm(away, "000000")
    before = _subjects(user["email"])
    assert before == [NOTICE + sign_in_watch.NETWORK_CODES]
    _deliver(clock, 30)
    assert _subjects(user["email"]) == before


@pytest.mark.parametrize("kind", ["unfinished", "bad_code", "network_paused"])
def test_the_new_kinds_fit_the_column(kind):
    assert len(m.SignInEventKind(kind).value) <= 30


# --- the statement that forgets an unfinished sign-in's event (review DB1) ----------------------
EVENTS_BY_PERSON = "SEARCH sign_in_events USING INDEX ix_sign_in_events_user_kind (user_id=? AND kind=?)"


def _plans_of_forgetting(action) -> list[list[str]]:
    """SQLite's plan of each DELETE of sign-in events `action` runs - the
    statements exactly as the code sent them, explained afterwards."""
    sent = []

    def note(_conn, _cursor, statement, parameters, _context, _many):
        if statement.lstrip().upper().startswith("DELETE FROM SIGN_IN_EVENTS"):
            sent.append((statement, parameters))
    event.listen(base.engine, "before_cursor_execute", note)
    try:
        action()
    finally:
        event.remove(base.engine, "before_cursor_execute", note)
    with base.engine.connect() as conn:
        return [[row[3] for row in conn.exec_driver_sql(f"EXPLAIN QUERY PLAN {statement}", parameters)]
                for statement, parameters in sent]


def test_a_completed_sign_in_forgets_its_unfinished_event_by_the_persons_index(tid, clock):
    """Review DB1: the DELETE reads the person's own rows only - the events' (user_id,
    kind, created_at) index and the person's sessions - never a whole table (guessing
    fills the events with every account's rows)."""
    user = make_user(tid, "operator")
    [plan] = _plans_of_forgetting(lambda: _sign_in(user, clock, _browser()))
    assert EVENTS_BY_PERSON in plan, plan
    assert any(step.startswith("SEARCH auth_sessions USING") and "(user_id=?" in step for step in plan), plan
    assert not any(step.startswith("SCAN") for step in plan), plan


def test_used_up_tries_forget_the_unfinished_event_by_the_persons_index(tid, clock):
    user = make_user(tid, "operator")
    browser, first = _stopped_part_way(user)

    def five_wrong_codes():
        for _ in range(5):
            browser.post(f"{A}/login/code", headers=_second_step(browser, first), json={"code": "000000"})
    [plan] = _plans_of_forgetting(five_wrong_codes)
    assert EVENTS_BY_PERSON in plan, plan
    assert not any(step.startswith("SCAN") for step in plan), plan


def test_a_completed_sign_in_forgets_only_its_own_unfinished_event(tid, clock):
    user, other = make_user(tid, "operator"), make_user(tid, "operator")
    _stopped_part_way(other)                                 # someone else's unfinished sign-in
    _stopped_part_way(user)                                  # ... and another of the person's own
    _sign_in(user, clock, _browser())
    assert _events(other) == [("unfinished", "console", False, False)]
    assert _events(user) == [("unfinished", "console", False, False)]
