"""Wrong passwords on employees' accounts (Phase 7a; N8, N55-N60 and the user's Gate 1
answer Q5 - the backend's wrong_passwords.py and its tests, for the portal).

* The employee sign-in that refuses a wrong password for an account that can sign in
  (confirmed, not departed - also one whose password "This wasn't me" set aside:
  someone may still try the old one) NOTES it - in memory only: the 401 makes no
  database write, and does exactly the work an unknown address's does.
* The upkeep job writes what waits, first in every run: ONE portal_sign_in_events
  row (wrong_password) per employee and minute - its count, the minute's first
  browser and network; a later run adds to its minute's row. A busy database keeps
  them for the next run. The employee's Security page lists them; nobody is mailed.
* At most MAX_KEYS entries wait: a flood drops the rest, logged at most once a minute.
* Heavy guessing (HEAVY within HEAVY_WINDOW on one account) puts ONE entry on the
  administrators' Activity review list - at most one a day per account; not high
  risk, never mailed.
"""
from datetime import timedelta

import pytest
from sqlalchemy import event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

import app.db as dbm
from app import models as m
from app import security, upkeep
from app.accounts import wrong_passwords
from app.tests import test_employee_sign_in_watch as w
from app.tests.accounts import PASSWORD, admin_sign_in, make_employee, password_step

# that module's fixtures: the mail outbox (autouse), the sessions' clock, Ann's account
mail_env, clock, ann = w.mail_env, w.clock, w.ann
ANN, CHROME, HOME, CAFE, HOME_NET, CAFE_NET = w.ANN, w.CHROME, w.HOME, w.CAFE, w.HOME_NET, w.CAFE_NET
_browser, _sign_in, _told, _events = w._browser, w._sign_in, w._told, w._events

WRONG = "Wrong-Kettle-Harbor-11"


def _wrong(browser=None, email=ANN, password=WRONG):
    r = password_step(browser or _browser(), email, password)
    assert r.status_code == 401, r.text
    return r


def _minute(t):
    return t.replace(second=0, microsecond=0)


def _rows(user_id, kind="wrong_password"):
    return [(e.count, e.ua_family, e.ip_prefix, e.created_at) for e in _events(user_id, kind)]


def _write(clock):
    return wrong_passwords.write(clock.t)


# --- noted in memory, written by the job ----------------------------------------------------------
def test_a_wrong_password_is_noted_in_memory_and_written_by_the_job(ann, clock):
    _wrong()
    _wrong()
    assert _events(ann) == []                                        # nothing written by the 401
    upkeep.Job(started=clock.t).run_once(clock.t + timedelta(minutes=5))
    assert _rows(ann) == [(2, "Firefox on Windows", HOME_NET, _minute(clock.t))]
    [row] = _events(ann, "wrong_password")
    assert (row.notified_at, row.listed_at, row.admins_after, row.notify_after) == (None, None, None, None)
    assert _told() == []                                             # never mailed


def test_the_refusal_writes_nothing_and_does_what_an_unknown_addresss_does(ann):
    seen = []

    def statement(conn, cursor, sql, *rest):
        seen.append(sql.split()[0].upper())
    event.listen(dbm.engine, "before_cursor_execute", statement)
    try:
        _wrong()
        known = list(seen)
        seen.clear()
        _wrong(email="nobody@acme.test")
        unknown = list(seen)
    finally:
        event.remove(dbm.engine, "before_cursor_execute", statement)
    assert known == unknown and not {"INSERT", "UPDATE", "DELETE"} & set(known)


def test_the_same_minute_adds_up_and_a_later_run_adds_to_its_row(ann, clock):
    _wrong()
    _wrong()
    assert _write(clock) == 2
    _wrong()                                                         # the same minute, after the run
    assert _write(clock) == 1
    assert _rows(ann) == [(3, "Firefox on Windows", HOME_NET, _minute(clock.t))]


def test_a_minute_with_two_rows_takes_a_later_count_once(ann, clock):
    """Review PY2 (FX6): two processes may each write a row for one minute (N91) - a later
    run added its count to BOTH, so each later wrong password counted twice (and heavy
    guessing came early). Now it goes to one of them."""
    with dbm.SessionLocal() as db:
        for n in (2, 3):                                             # as two processes wrote them
            db.add(m.PortalSignInEvent(user_id=ann, kind="wrong_password", ua_family="Chrome on Windows",
                                       ip_prefix=CAFE_NET, count=n, created_at=_minute(clock.t)))
        db.commit()
    _wrong()
    _wrong()                                                         # later, in the same minute
    assert _write(clock) == 2
    rows = _rows(ann)
    assert sum(r[0] for r in rows) == 2 + 3 + 2 and len(rows) == 2


def test_each_minute_is_a_row_of_its_own(ann, clock):
    start = clock.t
    _wrong()
    clock.advance(minutes=1)
    _wrong()
    _write(clock)
    assert [r[0::3] for r in _rows(ann)] == [(1, _minute(start)), (1, _minute(start + timedelta(minutes=1)))]


def test_the_minutes_first_browser_and_network_are_kept(ann, clock):
    _wrong()
    _wrong(_browser(CAFE, CHROME))
    _write(clock)
    assert _rows(ann) == [(2, "Firefox on Windows", HOME_NET, _minute(clock.t))]


def test_each_employee_has_their_own(ann, fake_pa, clock):
    bob = make_employee(fake_pa, "bob@acme.test")
    _wrong()
    _wrong(_browser(CAFE, CHROME), email="bob@acme.test")
    _write(clock)
    assert [r[:3] for r in _rows(ann)] == [(1, "Firefox on Windows", HOME_NET)]
    assert [r[:3] for r in _rows(bob)] == [(1, "Chrome on Windows", CAFE_NET)]


# --- whose are noted ---------------------------------------------------------------------------------
def test_unknown_addresses_blank_and_oversized_passwords_and_right_ones_are_not_noted(ann, clock):
    _wrong(email="nobody@acme.test")
    _wrong(password="")
    _wrong(password="x" * 513 * 4)
    assert password_step(_browser(), ANN, PASSWORD).status_code == 200
    assert _write(clock) == 0 and _rows(ann) == []


def test_accounts_that_left_or_never_confirmed_are_not_noted(fake_pa, clock):
    gone = make_employee(fake_pa, "gone@acme.test")
    old = make_employee(fake_pa, "old@acme.test")
    with dbm.SessionLocal() as db:
        db.get(m.PortalUser, gone).status = m.STATUS_DEPARTED
        db.get(m.PortalUser, old).confirmed_at = None
        db.commit()
    _wrong(email="gone@acme.test")
    _wrong(email="old@acme.test")
    assert _write(clock) == 0


def test_an_account_whose_password_was_set_aside_is_noted(ann, clock):
    with dbm.SessionLocal() as db:
        db.get(m.PortalUser, ann).password_hash = security.RESET_BY_OWNER
        db.commit()
    _wrong(password=PASSWORD)                                        # the old one: someone may still try it
    assert _write(clock) == 1 and [r[0] for r in _rows(ann)] == [1]


def test_an_account_removed_meanwhile_is_skipped(ann, clock):
    _wrong()
    with dbm.SessionLocal() as db:
        db.delete(db.get(m.PortalUser, ann))
        db.commit()
    assert _write(clock) == 0
    with dbm.SessionLocal() as db:
        assert db.query(m.PortalSignInEvent).count() == 0


# --- where they show ---------------------------------------------------------------------------------
def test_the_employees_security_page_lists_them(ann, clock):
    browser = _browser()
    _sign_in(browser)
    _wrong(_browser(CAFE, CHROME))
    _write(clock)
    page = browser.get("/api/portal/security").json()
    [entry] = page["wrong_passwords"]
    assert (entry["count"], entry["browser"], entry["network"]) == (1, "Chrome on Windows", CAFE_NET)
    assert all(e["kind"] != "wrong_password" for e in page["events"])


# --- when the database is busy; a flood ----------------------------------------------------------------
def test_a_busy_database_keeps_them_for_the_next_run(ann, clock, monkeypatch, caplog):
    _wrong()
    real = wrong_passwords._write

    def busy(db, taken, now):
        raise OperationalError("UPDATE", {}, Exception("database is locked"))
    monkeypatch.setattr(wrong_passwords, "_write", busy)
    job = upkeep.Job(started=clock.t)
    job.run_once(clock.t)                                            # the run goes on ...
    assert "the wrong passwords noted wait for the next run" in caplog.text and _rows(ann) == []
    monkeypatch.setattr(wrong_passwords, "_write", real)
    job.run_once(clock.t + timedelta(minutes=5))                     # ... and the next one writes them
    assert [r[0] for r in _rows(ann)] == [1]


def test_a_write_that_fails_for_any_reason_keeps_them_for_the_next_run(ann, clock, monkeypatch):
    """Review PY3 (FX4): only a busy database put them back - any other failure lost them."""
    _wrong()
    _wrong()
    commit = Session.commit

    def refused(self):
        raise RuntimeError("the database said no")
    monkeypatch.setattr(Session, "commit", refused)
    with pytest.raises(RuntimeError):
        _write(clock)
    monkeypatch.setattr(Session, "commit", commit)
    assert _write(clock) == 2
    assert [r[0] for r in _rows(ann)] == [2]


def test_what_waited_comes_before_what_was_noted_meanwhile(ann, clock, monkeypatch):
    _wrong()                                                         # Firefox, at home
    real = wrong_passwords._write

    def busy(db, taken, now):
        _wrong(_browser(CAFE, CHROME))                               # noted while the run was busy
        raise OperationalError("UPDATE", {}, Exception("database is locked"))
    monkeypatch.setattr(wrong_passwords, "_write", busy)
    with pytest.raises(OperationalError):
        _write(clock)
    monkeypatch.setattr(wrong_passwords, "_write", real)
    assert _write(clock) == 2
    assert _rows(ann) == [(2, "Firefox on Windows", HOME_NET, _minute(clock.t))]


def test_a_flood_is_bounded_and_logged_at_most_once_a_minute(ann, fake_pa, clock, monkeypatch, caplog):
    monkeypatch.setattr(wrong_passwords, "MAX_KEYS", 2)
    make_employee(fake_pa, "bob@acme.test")
    make_employee(fake_pa, "cat@acme.test")
    _wrong()
    _wrong(email="bob@acme.test")
    _wrong()                                                         # Ann's minute: counted, no new entry
    _wrong(email="cat@acme.test")                                    # a third entry: dropped, logged
    _wrong(email="cat@acme.test")                                    # dropped, not logged again
    lines = [r.getMessage() for r in caplog.records if "not recorded" in r.getMessage()]
    assert lines == ["wrong passwords: 1 not recorded - 2 entries already wait for the upkeep job"]
    clock.advance(minutes=1)
    _wrong(email="cat@acme.test")
    lines = [r.getMessage() for r in caplog.records if "not recorded" in r.getMessage()]
    assert lines[-1] == "wrong passwords: 2 not recorded - 2 entries already wait for the upkeep job"
    assert _write(clock) == 3                                        # Ann 2 + Bob 1


def test_the_bounds():
    assert wrong_passwords.MAX_KEYS == 10_000 and wrong_passwords.DROPPED_LOG_EVERY == timedelta(minutes=1)


def test_the_job_writes_them_first(monkeypatch, clock):
    order = []
    monkeypatch.setattr(wrong_passwords, "write", lambda now: order.append("write") or 0)
    monkeypatch.setattr(upkeep, "deliver", lambda now: order.append("deliver") or 0)
    monkeypatch.setattr(upkeep, "tell_administrators", lambda now=None: order.append("tell") or 0)
    upkeep.Job(started=clock.t).run_once(clock.t)
    assert order == ["write", "deliver", "tell"]


# --- heavy guessing --------------------------------------------------------------------------------------
def _guesses(n, browser=None):
    for _ in range(n):
        _wrong(browser)


def test_twenty_in_an_hour_put_one_entry_on_the_administrators_list(ann, clock):
    _guesses(10)
    clock.advance(minutes=50)
    _guesses(10, _browser(CAFE, CHROME))
    _write(clock)
    [heavy] = _events(ann, "heavy_guessing")
    assert (heavy.count, heavy.ua_family, heavy.ip_prefix) == (20, "Chrome on Windows", CAFE_NET)
    assert heavy.created_at == heavy.listed_at == clock.t
    assert (heavy.notified_at, heavy.admins_after) == (None, None)  # never mailed; not high risk
    assert _told() == []


def test_nineteen_or_twenty_spread_over_more_than_an_hour_are_not_heavy(ann, clock):
    _guesses(10)
    clock.advance(minutes=61)
    _guesses(10)
    _write(clock)
    assert _events(ann, "heavy_guessing") == []
    _guesses(9)                                                      # 19 within this hour
    _write(clock)
    assert _events(ann, "heavy_guessing") == []


def test_heavy_guessing_goes_on_the_list_at_most_once_a_day(ann, clock):
    _guesses(20)
    _write(clock)
    clock.advance(hours=23)
    _guesses(20)
    _write(clock)
    assert len(_events(ann, "heavy_guessing")) == 1
    clock.advance(hours=1, minutes=1)
    _guesses(20)
    _write(clock)
    assert len(_events(ann, "heavy_guessing")) == 2


def test_heavy_guessing_on_one_account_is_that_accounts_only(ann, fake_pa, clock):
    bob = make_employee(fake_pa, "bob@acme.test")
    _guesses(15)
    for _ in range(5):
        _wrong(email="bob@acme.test")
    _write(clock)
    assert _events(ann, "heavy_guessing") == [] and _events(bob, "heavy_guessing") == []


def test_one_accounts_entry_does_not_hold_back_anothers(ann, fake_pa, clock):
    bob = make_employee(fake_pa, "bob@acme.test")
    _guesses(20)
    _write(clock)
    clock.advance(minutes=5)
    for _ in range(20):
        _wrong(email="bob@acme.test")
    _write(clock)
    assert len(_events(ann, "heavy_guessing")) == len(_events(bob, "heavy_guessing")) == 1


def test_the_administrators_see_heavy_guessing_on_their_review_list(ann, client, fake_pa, clock):
    _guesses(20)
    _write(clock)
    admin_sign_in(client)
    entries = client.get("/api/portal/admin/activity/review").json()["entries"]
    [entry] = [e for e in entries if e["kind"] == "heavy_guessing"]
    assert (entry["account"], entry["count"], entry["high"]) == (ANN, 20, False)
