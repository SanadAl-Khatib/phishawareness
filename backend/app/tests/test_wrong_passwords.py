"""Wrong passwords on existing accounts (Phase 7a; design calls N8, N55-N60 and the
user's Gate 1 answer Q5).

* A wrong password typed for an existing, active account is NOTED off the
  request path: the 401 is what it always was - no database write, the same
  answer as for an unknown address. The upkeep job writes what was noted: ONE
  row per person, app and minute, with a count (and the minute's first browser
  and network). Unknown addresses, accounts that cannot sign in and a blank or
  oversized password note nothing; an account waiting for a new password
  ("This wasn't me") does - its old password may still be tried.
* Never mailed: the person sees them on their Security page, in a list of
  their own - they never crowd the sign-in watch's events out.
* Heavy guessing - HEAVY wrong passwords on one account within HEAVY_WINDOW, in
  any app: ONE entry on the administrators' "To review" list (not high risk),
  at most one per account in HEAVY_EVERY; it is in their daily summary.
* What waits is bounded (MAX_KEYS person / app / minute entries): more is
  dropped and logged. A busy database keeps it waiting for the next run.
"""
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import delete, event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

import app.db.base as base
from app.accounts import sessions, upkeep, wrong_passwords
from app.accounts.passwords import MAX_LENGTH
from app.api import routes_security
from app.api.security import RESET_BY_OWNER
from app.db import models as m
from app.tests import test_sign_in_watch as watch
from app.tests.accounts import make_user, password_step
from app.tests.test_review_list import _admin_browser, _entries
from app.tests.test_review_summary import _summaries
from app.tests.test_sign_in_watch import (
    AWAY,
    CHROME,
    FAR,
    _browser,
    _portal,
    _sign_in,
    _subjects,
    _wrong_codes,
)

tid, clock = watch.tid, watch.clock      # their fixtures: an organisation with a portal token, a set clock
WRONG = "not-the-password-1"
FIREFOX_HOME = ("Firefox on Windows", "203.0.113.0/24")
CHROME_AWAY = ("Chrome on Windows", "198.51.100.0/24")
CONSOLE = m.SessionApp.console


def _wrong(email, browser=None, n=1, password=WRONG):
    """`n` wrong passwords at the console's sign-in; the last answer."""
    browser = browser or _browser()
    for _ in range(n):
        r = password_step(browser, email, password)
    return r


def _guesses(user, clock, n, *, every=timedelta(seconds=30), app=CONSOLE):
    """`n` wrong passwords noted for `user`, `every` apart."""
    for _ in range(n):
        wrong_passwords.note(user["id"], app, family=CHROME_AWAY[0], network=CHROME_AWAY[1])
        clock[0] += every


def _write(clock, minutes=0):
    clock[0] += timedelta(minutes=minutes)
    return wrong_passwords.write(clock[0])


def _rows(user, kind="wrong_password"):
    """(app, minute, count, browser, network) of the person's `kind` rows, oldest first."""
    with base.SessionLocal() as s:
        rows = (s.query(m.SignInEvent).filter_by(user_id=user["id"], kind=m.SignInEventKind(kind))
                .order_by(m.SignInEvent.created_at).all())
        return [(row.app.value, f"{row.created_at:%H:%M}", row.count, row.ua_family, row.ip_prefix)
                for row in rows]


def _counts(user):
    return [(minute, count) for _, minute, count, *_ in _rows(user)]


# --- noted off the request path, written by the job ----------------------------------------------
def test_a_wrong_password_is_noted_off_the_request_path_and_written_one_row_a_minute(tid, clock):
    user = make_user(tid, "operator")
    r = _wrong(user["email"], n=3)
    assert (r.status_code, r.json()) == (401, {"detail": "incorrect email or password"})
    assert _rows(user) == []                                  # the 401 wrote nothing
    assert _write(clock) == 3
    assert _rows(user) == [("console", "09:00", 3, *FIREFOX_HOME)]
    assert _write(clock) == 0                                 # written once
    assert _rows(user) == [("console", "09:00", 3, *FIREFOX_HOME)]


def test_an_unknown_address_gets_the_same_answer_and_notes_nothing(tid, clock):
    user = make_user(tid, "operator")
    known, unknown = _wrong(user["email"]), _wrong("nobody@accounts.test")
    assert (unknown.status_code, unknown.json()) == (known.status_code, known.json())
    assert _write(clock) == 1                                 # the existing account's only


@pytest.mark.parametrize("status", [m.UserStatus.disabled, m.UserStatus.invited])
def test_an_account_that_cannot_sign_in_notes_nothing(tid, clock, status):
    user = make_user(tid, "operator")
    with base.SessionLocal() as s:
        s.get(m.User, user["id"]).status = status
        s.commit()
    _wrong(user["email"])
    assert _wrong(user["email"], password=user["password"]).status_code == 401     # the right one too
    assert _write(clock) == 0 and _rows(user) == []


@pytest.mark.parametrize("password", ["", "x" * (4 * MAX_LENGTH + 1)])
def test_a_blank_or_oversized_password_is_no_guess(tid, clock, password):
    user = make_user(tid, "operator")
    assert _wrong(user["email"], password=password).status_code in (401, 422)
    assert _write(clock) == 0


def test_the_right_password_and_wrong_codes_note_nothing(tid, clock):
    user = make_user(tid, "operator")
    _wrong_codes(user, _browser(), 2)
    _sign_in(user, clock, _browser())
    assert _write(clock) == 0 and _rows(user) == []


def test_an_account_waiting_for_a_new_password_notes_its_old_one(tid, clock):
    """After "This wasn't me" the old password no longer works - whoever still
    tries it is noted."""
    user = make_user(tid, "operator")
    with base.SessionLocal() as s:
        s.get(m.User, user["id"]).password_hash = RESET_BY_OWNER
        s.commit()
    assert _wrong(user["email"], password=user["password"]).status_code == 401
    assert _write(clock) == 1


def test_each_minute_has_its_own_row_and_a_later_run_adds_to_its_minute(tid, clock):
    user = make_user(tid, "operator")
    browser = _browser()
    _wrong(user["email"], browser, 2)
    assert _write(clock) == 2
    _wrong(user["email"], browser)                            # still 09:00
    clock[0] += timedelta(minutes=1)
    _wrong(user["email"], browser, 2)                         # 09:01
    assert _write(clock) == 3
    assert _counts(user) == [("09:00", 3), ("09:01", 2)]


def test_a_minute_with_two_rows_takes_a_later_count_once(tid, clock):
    """Review PY2 (FX6): two processes may each write a row for one minute (N58) - a later
    run added its count to BOTH, so each later wrong password counted twice (and heavy
    guessing came early). Now it goes to one of them."""
    user = make_user(tid, "operator")
    with base.SessionLocal() as s:
        for n in (2, 3):                                      # as two processes wrote them
            s.add(m.SignInEvent(user_id=user["id"], app=CONSOLE, kind=m.SignInEventKind.wrong_password,
                                ua_family=CHROME_AWAY[0], ip_prefix=CHROME_AWAY[1], count=n,
                                created_at=clock[0].replace(second=0)))
        s.commit()
    _guesses(user, clock, 4, every=timedelta(seconds=1))    # later, in the same minute
    assert _write(clock) == 4
    counts = _counts(user)
    assert sum(n for _, n in counts) == 2 + 3 + 4 and len(counts) == 2


def test_a_row_keeps_its_minutes_first_browser_and_network_and_counts_them_all(tid, clock):
    user = make_user(tid, "operator")
    _wrong(user["email"])
    _wrong(user["email"], _browser(ua=CHROME, ip=AWAY), 2)
    _write(clock)
    assert _rows(user) == [("console", "09:00", 3, *FIREFOX_HOME)]


def test_a_wrong_password_at_the_portals_sign_in_is_noted_with_the_admins_own_browser_and_network(
        tid, clock):
    admin = make_user(tid, "org_admin")
    assert _portal({**admin, "password": WRONG}, clock, ip=AWAY, ua=CHROME, tid=tid).status_code == 401
    assert _write(clock) == 1
    assert _rows(admin) == [("portal_admin", "09:00", 1, *CHROME_AWAY)]


def test_a_forwarding_without_that_organisations_token_is_not_believed(tid, clock):
    """Anyone can call /verify naming a browser and a network: only what the
    organisation's own portal forwards - proved by its token, later, by the
    job - is recorded; else the caller's own browser and no network (the caller
    is the portal server - RS4; test_unproved_forwarding_network)."""
    admin = make_user(tid, "org_admin")
    r = _portal({**admin, "password": WRONG}, clock, ip=AWAY, ua=CHROME, tid=tid,
                token="not-the-portal-token")
    assert r.status_code == 401
    assert _write(clock) == 1
    caller = (sessions.ua_family("testclient"), None)
    assert _rows(admin) == [("portal_admin", "09:00", 1, *caller)] and caller != CHROME_AWAY


def test_the_upkeep_job_writes_them_and_never_mails_them(tid, clock):
    user = make_user(tid, "operator")
    _wrong(user["email"], n=3)
    upkeep.Job(started=clock[0]).run_once(clock[0])
    assert _rows(user) == [("console", "09:00", 3, *FIREFOX_HOME)]
    upkeep.Job(started=clock[0]).run_once(clock[0] + timedelta(hours=2))      # cleanup, summary too
    assert _subjects(user["email"]) == []


def test_the_security_page_lists_them_on_their_own_newest_first(tid, clock):
    user = make_user(tid, "operator")
    _guesses(user, clock, routes_security.LIST_MAX + 1, every=timedelta(minutes=4))   # 15 an hour
    _write(clock)
    _sign_in(user, clock, _browser())                         # the first sign-in: quiet
    browser = _browser(ip=FAR)
    _sign_in(user, clock, browser)                            # a new device: the sign-in watch's event
    r = browser.get("/api/v1/security")
    assert r.status_code == 200, r.text
    page = r.json()
    kinds = [event["kind"] for event in page["events"]]
    assert kinds and "wrong_password" not in kinds
    listed = page["wrong_passwords"]
    assert len(listed) == routes_security.LIST_MAX and listed[0]["at"] > listed[-1]["at"]
    assert {key: listed[0][key] for key in ("app", "browser", "network", "count")} == {
        "app": "console", "browser": CHROME_AWAY[0], "network": CHROME_AWAY[1], "count": 1}


# --- heavy guessing --------------------------------------------------------------------------------
def test_heavy_guessing_puts_one_entry_on_the_to_review_list_not_high_risk(tid, clock):
    user, admin = make_user(tid, "operator"), make_user(tid, "org_admin")
    _guesses(user, clock, wrong_passwords.HEAVY - 1)
    _write(clock)
    assert _rows(user, "heavy_guessing") == []
    _guesses(user, clock, 1)
    _write(clock)
    assert [(app, count) for app, _, count, *_ in _rows(user, "heavy_guessing")] == [
        ("console", wrong_passwords.HEAVY)]
    entries = _entries(_admin_browser(admin, clock))
    assert [(e["account"], e["kind"], e["high"], e["count"]) for e in entries] == [
        (user["email"], "heavy_guessing", False, wrong_passwords.HEAVY)]
    assert _subjects(user["email"]) == []                     # never mailed to the person


def test_heavy_guessing_counts_every_app(tid, clock):
    admin = make_user(tid, "org_admin")
    _guesses(admin, clock, wrong_passwords.HEAVY // 2)
    _guesses(admin, clock, wrong_passwords.HEAVY // 2, app=m.SessionApp.portal_admin)
    _write(clock)
    assert len(_rows(admin, "heavy_guessing")) == 1


def test_heavy_guessing_is_listed_at_most_once_a_day_per_account(tid, clock):
    user = make_user(tid, "operator")
    _guesses(user, clock, wrong_passwords.HEAVY)
    _write(clock)
    _guesses(user, clock, 30)
    _write(clock, 120)
    assert len(_rows(user, "heavy_guessing")) == 1
    clock[0] += wrong_passwords.HEAVY_EVERY
    _guesses(user, clock, wrong_passwords.HEAVY)
    _write(clock)
    assert len(_rows(user, "heavy_guessing")) == 2


def test_as_many_spread_over_more_than_an_hour_are_no_heavy_guessing(tid, clock):
    user = make_user(tid, "operator")
    _guesses(user, clock, wrong_passwords.HEAVY, every=timedelta(minutes=4))
    _write(clock)
    assert _rows(user, "heavy_guessing") == []


def test_heavy_guessing_is_in_the_administrators_daily_summary(tid, clock):
    user, admin = make_user(tid, "operator"), make_user(tid, "org_admin")
    _guesses(user, clock, wrong_passwords.HEAVY)
    _write(clock)
    assert upkeep.summarise(clock[0]) == 1
    body = _summaries(admin["email"])[0]["body"]
    assert "1 entry about 1 account" in body and "0 of them high risk" in body


# --- bounded; a busy database ------------------------------------------------------------------------
def test_what_waits_is_bounded_more_is_dropped_and_logged(tid, clock, monkeypatch, caplog):
    user = make_user(tid, "operator")
    monkeypatch.setattr(wrong_passwords, "MAX_KEYS", 2)
    _guesses(user, clock, 1, every=timedelta(minutes=1))     # 09:00
    _guesses(user, clock, 2, every=timedelta(seconds=10))    # 09:01, twice: one entry
    assert "not recorded" not in caplog.text
    clock[0] += timedelta(minutes=1)
    _guesses(user, clock, 3, every=timedelta(seconds=10))    # 09:02: a third entry - dropped, 3 times
    assert caplog.text.count("not recorded") == 1 and "1 not recorded" in caplog.text   # once a minute
    clock[0] += wrong_passwords.DROPPED_LOG_EVERY
    _guesses(user, clock, 1)
    assert "3 not recorded" in caplog.text                    # the two since, and this one
    assert _write(clock) == 3
    assert _counts(user) == [("09:00", 1), ("09:01", 2)]


def test_a_busy_database_keeps_them_waiting_for_the_next_run(tid, clock, monkeypatch, caplog):
    user = make_user(tid, "operator")
    _guesses(user, clock, 2, every=timedelta(seconds=10))
    commit = Session.commit

    def busy(self):
        raise OperationalError("COMMIT", {}, Exception("database is locked"))
    monkeypatch.setattr(Session, "commit", busy)
    with pytest.raises(OperationalError):
        _write(clock)
    upkeep.Job(started=clock[0]).run_once(clock[0])          # the job logs it and goes on
    assert "the database was busy (OperationalError)" in caplog.text     # named, never its text (FX34)
    monkeypatch.setattr(Session, "commit", commit)
    assert _rows(user) == []
    _guesses(user, clock, 1)                                  # one more meanwhile, the same minute
    assert _write(clock) == 3
    assert _counts(user) == [("09:00", 3)]


def test_what_is_noted_during_a_busy_write_waits_behind_what_it_took(tid, clock, monkeypatch):
    user = make_user(tid, "operator")
    _guesses(user, clock, 2, every=timedelta(seconds=10))
    write = wrong_passwords._write

    def busy(db, taken, now):
        wrong_passwords.note(user["id"], CONSOLE, family="Safari on macOS", network="192.0.2.0/24")
        raise OperationalError("UPDATE", {}, Exception("database is locked"))
    monkeypatch.setattr(wrong_passwords, "_write", busy)
    with pytest.raises(OperationalError):
        _write(clock)
    monkeypatch.setattr(wrong_passwords, "_write", write)
    assert _write(clock) == 3
    assert _rows(user) == [("console", "09:00", 3, *CHROME_AWAY)]     # the minute's first one


def test_a_busy_write_never_lets_more_wait_than_the_bound(tid, clock, monkeypatch, caplog):
    user = make_user(tid, "operator")
    _guesses(user, clock, 1, every=timedelta(minutes=1))     # 09:00 - taken by the busy write
    write = wrong_passwords._write

    def busy(db, taken, now):
        monkeypatch.setattr(wrong_passwords, "MAX_KEYS", 1)
        _guesses(user, clock, 1)                              # 09:01 meanwhile: the one place left
        raise OperationalError("UPDATE", {}, Exception("database is locked"))
    monkeypatch.setattr(wrong_passwords, "_write", busy)
    with pytest.raises(OperationalError):
        _write(clock)
    assert "1 not recorded" in caplog.text                    # 09:00 had no place left
    monkeypatch.setattr(wrong_passwords, "_write", write)
    assert _write(clock) == 1 and _counts(user) == [("09:01", 1)]


def test_a_note_for_an_account_removed_meanwhile_is_dropped(tid, clock):
    user = make_user(tid, "operator")
    wrong_passwords.note(str(uuid.uuid4()), CONSOLE, family=None, network=None)
    _guesses(user, clock, 1)
    assert _write(clock) == 1
    assert _counts(user) == [("09:00", 1)]


def test_an_account_removed_while_they_are_written_loses_only_its_own(tid, clock):
    """Review DB4 (FX4): the write reads whether an account exists when it first meets it,
    but inserts its row only at the flush. An administrator removing the account in between
    (another connection) made the flush fail (IntegrityError - the foreign key), and every
    account's wrong passwords were lost. Now the write goes again, once, without it."""
    gone, kept = make_user(tid, "operator"), make_user(tid, "operator")
    _guesses(gone, clock, 2, every=timedelta(seconds=1))             # the write meets it first
    _guesses(kept, clock, 3, every=timedelta(seconds=1))
    removed = []

    def remove(conn, cursor, statement, parameters, context, executemany):
        if not removed and "FROM users WHERE users.id = " in " ".join(statement.split()) \
                and gone["id"] in parameters:
            removed.append(gone["id"])                               # just read as there - now removed
            with base.engine.begin() as other:
                other.execute(delete(m.User).where(m.User.id == gone["id"]))
    event.listen(base.engine, "after_cursor_execute", remove)
    try:
        assert _write(clock) == 3
    finally:
        event.remove(base.engine, "after_cursor_execute", remove)
    assert removed == [gone["id"]]
    assert _counts(kept) == [("09:00", 3)] and _rows(gone) == []
    assert _write(clock) == 0                                        # nothing of it comes back


def test_a_write_that_fails_for_any_reason_keeps_them_for_the_next_run(tid, clock, monkeypatch):
    """Review PY3 / DB4 (FX4): only a busy database put them back - any other failure lost them."""
    user = make_user(tid, "operator")
    _guesses(user, clock, 2, every=timedelta(seconds=10))
    commit = Session.commit

    def refused(self):
        raise RuntimeError("the database said no")
    monkeypatch.setattr(Session, "commit", refused)
    with pytest.raises(RuntimeError):
        _write(clock)
    monkeypatch.setattr(Session, "commit", commit)
    assert _write(clock) == 2
    assert _counts(user) == [("09:00", 2)]
