"""The employees' delayed sign-in emails (Phase 7a; N7, N19, N49-N52 - the backend's
upkeep.deliver and its test_delayed_emails.py, for the portal).

* The password right, then the sign-in stopped there - no code, or the set-up of
  two-step sign-in left unfinished: the employee hears of it DELAY (15 min) after
  that unfinished sign-in ran out (its own end: 5 minutes for the code, 30 for the
  set-up). Not when it was completed (its event is deleted then), when its tries
  were used up (told at once - deleted too), when the employee ended it from the
  Security page or said "This wasn't me", nor when a completed sign-in of theirs
  followed: it was them.
* A session paused on a new network (N19) that nobody answered: the owner hears of
  it 15 minutes later - unless the code was typed there after all, or the session
  ended for wrong codes there (told already).
* At most ONE such email an hour per employee: what comes due within the hour
  waits and goes with the next one. Each event is CLAIMED by an UPDATE first, so of
  two processes exactly one sends it. A told `unfinished` one goes on the
  administrators' Activity list (N20); a pause does not (N52). Nothing for an
  account that left the organisation.
* No `bad_code` for employees: their password step always starts an unfinished
  sign-in, whose event covers a wrong code too.
"""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event
from sqlalchemy.exc import OperationalError

import app.db as dbm
from app import models as m
from app import security, upkeep
from app.accounts import mfa, networks, sign_in_watch
from app.tests import test_employee_session_networks as nets
from app.tests import test_employee_sign_in_watch as w
from app.tests.accounts import code_for, make_employee, password_step, secret_of, sign_in

# that module's fixtures: the mail outbox (autouse), the sessions' clock, Ann's account
mail_env, clock, ann = w.mail_env, w.clock, w.ann
ANN, CHROME, HOME, CAFE, HOME_NET, CAFE_NET = w.ANN, w.CHROME, w.HOME, w.CAFE, w.HOME_NET, w.CAFE_NET
_browser, _sign_in, _wrong_codes, _told, _mail, _events, _defanged = (
    w._browser, w._sign_in, w._wrong_codes, w._told, w._mail, w._events, w._defanged)

STOPPED = "A sign-in to your account stopped part-way"
SECURITY = "/api/portal/security"
SESSION = "/api/portal/auth/session"
BOB = "bob@acme.test"


def _stopped(browser=None, email=ANN):
    """The password step only - then nothing: an unfinished sign-in."""
    browser = browser or _browser()
    r = password_step(browser, email)
    assert r.status_code == 200, r.text
    return browser


def _unfinished_sign_in(user_id) -> m.PortalSession:
    with dbm.SessionLocal() as db:
        return (db.query(m.PortalSession).filter_by(kind="employee", subject=user_id)
                .filter(m.PortalSession.stage.in_(("pending", "enrol")))
                .order_by(m.PortalSession.created_at.desc()).first())


def _csrf(browser) -> dict:
    return {security.CSRF_HEADER: browser.cookies.get(security.EMPLOYEE_CSRF_COOKIE)}


# --- a sign-in that stopped after the password ----------------------------------------------------
def test_a_sign_in_that_stopped_after_the_password_is_told_15_minutes_after_it_ended(ann, clock):
    start = clock.t
    _stopped()
    [event] = _events(ann, "unfinished")
    sign_in = _unfinished_sign_in(ann)
    assert (event.session_id, event.detail, event.ua_family, event.ip_prefix) == (
        sign_in.id, {"step": "code"}, "Firefox on Windows", HOME_NET)
    assert event.created_at == start
    assert event.notify_after == sign_in.expires_at + timedelta(minutes=15) == start + timedelta(minutes=20)
    assert (event.notified_at, event.listed_at, event.admins_after) == (None, None, None)
    assert upkeep.deliver(start + timedelta(minutes=19, seconds=59)) == 0
    assert upkeep.deliver(start + timedelta(minutes=20)) == 1
    assert _told() == [STOPPED]
    body = _mail(STOPPED)
    assert f"{start:%Y-%m-%d %H:%M} UTC: the password was typed - then no code (Firefox on Windows, " \
           f"{_defanged(HOME_NET)})" in body
    assert "This wasn't me" in body
    [event] = _events(ann, "unfinished")
    assert event.notified_at == start + timedelta(minutes=20) == event.listed_at       # on their list (N20)
    assert event.notify_after is None and event.admins_after is None                    # not high risk
    assert upkeep.deliver(start + timedelta(hours=3)) == 0                              # once


def test_a_sign_in_completed_after_all_is_not_told(ann, clock):
    _sign_in(_browser())
    assert _events(ann, "unfinished") == []                          # deleted when it was completed
    assert upkeep.deliver(clock.t + timedelta(hours=1)) == 0 and _told() == []


def test_a_set_up_completed_after_all_is_not_told(fake_pa, client, clock):
    bob = make_employee(fake_pa, BOB, two_step=False)
    sign_in(client, BOB)                                             # the password, then the set-up
    assert _events(bob, "unfinished") == []
    assert upkeep.deliver(clock.t + timedelta(hours=1)) == 0


def test_a_completed_sign_in_afterwards_means_it_was_the_employee(ann, clock):
    start = clock.t
    _stopped()
    clock.advance(minutes=10)
    _sign_in(_browser(CAFE, CHROME))                                 # another browser, completed: them
    assert upkeep.deliver(start + timedelta(minutes=30)) == 0 and STOPPED not in _told()
    [event] = _events(ann, "unfinished")                             # the stopped one: dropped for good
    assert (event.notify_after, event.notified_at, event.listed_at) == (None, None, None)


def test_an_earlier_sign_in_and_its_email_do_not_explain_or_hold_back_a_later_stop(ann, clock):
    _sign_in(_browser())                                             # the first sign-in: quiet
    clock.advance(minutes=1)
    _sign_in(_browser(CAFE, CHROME))                                 # a new device: told at once
    assert _told() == [w.NEW_DEVICE]
    clock.advance(minutes=1)
    start = clock.t
    _stopped(_browser("192.0.2.10"))                                 # then a sign-in that stops
    assert upkeep.deliver(start + timedelta(minutes=20)) == 1         # its own time - not an hour later
    assert _told() == sorted([w.NEW_DEVICE, STOPPED])


def test_another_employees_sign_in_afterwards_says_nothing(ann, fake_pa, clock):
    make_employee(fake_pa, BOB)
    start = clock.t
    _stopped()
    clock.advance(minutes=10)
    _sign_in(_browser(CAFE, CHROME), email=BOB)
    assert upkeep.deliver(start + timedelta(minutes=20)) == 1 and _told(ANN) == [STOPPED]


def test_a_sign_in_that_is_gone_is_no_news(ann, clock):
    _stopped()
    with dbm.SessionLocal() as db:
        db.query(m.PortalSession).filter_by(id=_unfinished_sign_in(ann).id).delete()
        db.commit()
    assert upkeep.deliver(clock.t + timedelta(minutes=30)) == 0 and _told() == []


def test_used_up_tries_are_told_at_once_not_again(ann, clock):
    _wrong_codes(_browser(), mfa.TRIES_PER_SIGN_IN)
    assert _told() == [w.TRIES]
    assert _events(ann, "unfinished") == []                          # told now, not later
    assert upkeep.deliver(clock.t + timedelta(hours=1)) == 0 and _told() == [w.TRIES]


def test_a_few_wrong_codes_and_then_nothing_is_an_unfinished_sign_in(ann, clock):
    _wrong_codes(_browser(), mfa.TRIES_PER_SIGN_IN - 1)
    assert _told() == []
    assert upkeep.deliver(clock.t + timedelta(minutes=20)) == 1 and _told() == [STOPPED]


def test_a_sign_in_the_employee_ended_is_not_told(ann, clock):
    mine = _browser(CAFE, CHROME)
    _sign_in(mine)                                                   # signed in first, elsewhere
    clock.advance(minutes=1)
    _stopped()                                                       # then a password step here
    r = mine.post(f"{SECURITY}/sessions/{_unfinished_sign_in(ann).id}/end", headers=_csrf(mine))
    assert r.status_code == 200, r.text
    assert upkeep.deliver(clock.t + timedelta(minutes=30)) == 0 and STOPPED not in _told()


def test_a_sign_in_ended_by_this_wasnt_me_is_not_told_later(ann, clock):
    mine = _browser(CAFE, CHROME)
    _sign_in(mine)
    clock.advance(minutes=1)
    _stopped()
    assert mine.post(f"{SECURITY}/wasnt-me", headers=_csrf(mine)).status_code == 200
    assert upkeep.deliver(clock.t + timedelta(minutes=30)) == 0 and STOPPED not in _told()


def test_a_set_up_left_unfinished_is_told_after_its_own_end(fake_pa, clock):
    bob = make_employee(fake_pa, BOB, two_step=False)
    start = clock.t
    _stopped(email=BOB)
    [event] = _events(bob, "unfinished")
    assert event.detail == {"step": "set_up"} and event.notify_after == start + timedelta(minutes=45)
    assert upkeep.deliver(start + timedelta(minutes=44)) == 0
    assert upkeep.deliver(start + timedelta(minutes=45)) == 1
    words = "the password was typed - then the set-up of two-step sign-in was not finished"
    assert words in _mail(STOPPED, BOB)


# --- one email an hour -------------------------------------------------------------------------------
def test_what_comes_due_within_the_hour_waits_and_is_told_together(ann, clock):
    start = clock.t
    _stopped()
    clock.advance(minutes=1)
    _stopped(_browser(CAFE))
    assert upkeep.deliver(start + timedelta(minutes=21)) == 1        # both, in one email
    assert _told() == [STOPPED] and _mail(STOPPED).count("then no code") == 2
    clock.advance(minutes=5)
    _stopped(_browser("192.0.2.10"))                                 # due at start + 26
    assert upkeep.deliver(start + timedelta(minutes=26)) == 0        # an email went 5 minutes ago: it waits
    [waiting] = [e for e in _events(ann, "unfinished") if e.notified_at is None]
    assert waiting.notify_after == start + timedelta(minutes=21, hours=1)
    assert upkeep.deliver(start + timedelta(minutes=80)) == 0        # still within the hour
    assert upkeep.deliver(start + timedelta(minutes=81)) == 1        # an hour after the first
    assert _told() == [STOPPED, STOPPED]


def test_one_email_lists_ten_sign_ins_and_says_how_many_more(ann, clock):
    # review S3, N123: a line per sign-in made one stolen cookie's email thousands of lines long
    for i in range(12):
        clock.advance(seconds=1)
        _stopped(_browser(f"198.18.{i}.7"))
    assert upkeep.deliver(clock.t + timedelta(minutes=21)) == 1      # one email
    body = _mail(STOPPED)
    assert body.count("then no code") == 10                          # the first ten
    assert _defanged("198.18.9.0/24") in body and _defanged("198.18.10.0/24") not in body
    assert "\nAnd: 2 more - listed on the portal's Security page\n" in body
    assert all(e.notified_at is not None and e.listed_at is not None
               for e in _events(ann, "unfinished"))                  # all told, all listed
    assert len(_events(ann, "unfinished")) == 12


def _stopped_rows(n) -> list[m.PortalSignInEvent]:
    """n sign-ins that stopped after the password, as the job reads them."""
    at = datetime(2026, 10, 23, 9, 0, tzinfo=timezone.utc)
    return [m.PortalSignInEvent(kind="unfinished", detail={"step": "code"}, ua_family="Chrome on Windows",
                                ip_prefix=f"198.18.{i}.0/24", created_at=at + timedelta(seconds=i))
            for i in range(n)]


@pytest.mark.parametrize(("n", "more"), [(10, []),
                                         (11, ["And: 1 more - listed on the portal's Security page"])])
def test_ten_sign_ins_are_listed_and_the_rest_counted(n, more):
    body = sign_in_watch.stopped_notice(ANN, _stopped_rows(n)).body
    assert body.count("then no code") == 10
    assert [line for line in body.splitlines() if line.startswith("And")] == more
    # G2-F 1: the fact names the portal's own Security page
    assert "or say \"This wasn't me\" on the portal's Security page\n" in body


def test_two_processes_never_both_send(ann, clock, monkeypatch):
    _stopped()
    real = upkeep._claim_emails

    def raced(db, ids):
        first = real(db, ids)                                        # this process claims ...
        assert real(db, ids) == []                                   # ... and another finds nothing left
        return first
    monkeypatch.setattr(upkeep, "_claim_emails", raced)
    assert upkeep.deliver(clock.t + timedelta(minutes=21)) == 1
    assert upkeep.deliver(clock.t + timedelta(minutes=21)) == 0
    assert _told() == [STOPPED]


def test_nothing_is_mailed_to_an_account_that_left(ann, clock):
    _stopped()
    with dbm.SessionLocal() as db:
        db.get(m.PortalUser, ann).status = m.STATUS_DEPARTED
        db.commit()
    assert upkeep.deliver(clock.t + timedelta(minutes=30)) == 0 and _told() == []
    [event] = _events(ann, "unfinished")
    assert event.notified_at is None and event.listed_at is None


def test_other_employees_are_told_their_own(ann, fake_pa, clock):
    make_employee(fake_pa, BOB)
    _stopped()
    _stopped(_browser(CAFE), email=BOB)
    assert upkeep.deliver(clock.t + timedelta(minutes=21)) == 2
    assert _told(ANN) == [STOPPED] and _told(BOB) == [STOPPED]
    assert _defanged(CAFE_NET) in _mail(STOPPED, BOB) and _defanged(CAFE_NET) not in _mail(STOPPED, ANN)


def test_a_busy_database_keeps_them_for_the_next_run(ann, clock, monkeypatch, caplog):
    _stopped()
    real = upkeep._deliver_to

    def busy(*args):
        raise OperationalError("UPDATE", {}, Exception("database is locked"))
    monkeypatch.setattr(upkeep, "_deliver_to", busy)
    assert upkeep.deliver(clock.t + timedelta(minutes=21)) == 0
    assert "waits for the next run" in caplog.text
    monkeypatch.setattr(upkeep, "_deliver_to", real)
    assert upkeep.deliver(clock.t + timedelta(minutes=26)) == 1


def test_the_job_delivers_at_every_run_and_goes_on_when_the_database_is_busy(monkeypatch, caplog, clock):
    runs = []

    def deliver(now):
        runs.append(now)
        if len(runs) == 2:
            raise OperationalError("SELECT", {}, Exception("database is locked"))
        return 0
    monkeypatch.setattr(upkeep, "deliver", deliver)
    told = []
    monkeypatch.setattr(upkeep, "tell_administrators", lambda now=None: told.append(now) or 0)
    job = upkeep.Job(started=clock.t)
    for minutes in (0, 5, 10):
        job.run_once(clock.t + timedelta(minutes=minutes))
    assert runs == told == [clock.t + timedelta(minutes=n) for n in (0, 5, 10)]
    assert "the delayed sign-in emails wait for the next run" in caplog.text


# --- a session paused on a new network (N19) ----------------------------------------------------------
def test_a_pause_nobody_answered_is_told_to_the_owner(ann, clock):
    browser = _browser()
    _sign_in(browser)
    assert nets._paused(nets._from(browser, CAFE).get(SESSION))
    assert upkeep.deliver(clock.t + timedelta(minutes=14)) == 0
    assert upkeep.deliver(clock.t + timedelta(minutes=15)) == 1
    assert "your sign-in was used from a new network - and no code was typed there (Firefox on Windows, " \
           f"{_defanged(CAFE_NET)})" in _mail(STOPPED)
    [event] = _events(ann, "network_paused")
    assert event.notified_at == clock.t + timedelta(minutes=15)
    assert event.listed_at is None                                   # the owner's only (N52)


def test_a_pause_answered_in_time_is_not_told(ann, clock):
    browser = _browser()
    _sign_in(browser)
    away = nets._from(browser, CAFE)
    assert nets._paused(away.get(SESSION))
    assert nets._confirm(away, code_for(secret_of(ANN))).status_code == 200
    assert upkeep.deliver(clock.t + timedelta(minutes=30)) == 0 and STOPPED not in _told()


def test_a_session_ended_for_wrong_codes_there_is_not_told_again(ann, clock):
    browser = _browser()
    _sign_in(browser)
    away = nets._from(browser, CAFE)
    away.get(SESSION)
    for _ in range(networks.TRIES):
        nets._confirm(away, "000000")
    assert nets.NETWORK_CODES in _told()                             # told at once
    assert upkeep.deliver(clock.t + timedelta(minutes=30)) == 0 and STOPPED not in _told()


def test_a_pause_on_a_session_reported_as_not_them_is_not_told_again(ann, clock):
    browser = _browser()
    _sign_in(browser)
    assert nets._paused(nets._from(browser, CAFE).get(SESSION))
    assert browser.post(f"{SECURITY}/wasnt-me", headers=_csrf(browser)).status_code == 200
    assert upkeep.deliver(clock.t + timedelta(minutes=30)) == 0 and STOPPED not in _told()


def test_the_words_of_the_delayed_email_fit_the_template():
    from app.accounts import sign_in_watch as watch
    longest = max(len(f"{words} ({'x' * 60}, {'f' * 50})") for words in watch._STOPPED_WORDS.values())
    assert longest <= 200


# --- the statement that forgets an unfinished sign-in's event (review DB1) ----------------------
EVENTS_BY_PERSON = ("SEARCH portal_sign_in_events USING INDEX ix_portal_sign_in_events_user_kind "
                    "(user_id=? AND kind=?)")
SESSIONS_BY_PERSON = ("SEARCH portal_sessions USING INDEX ix_portal_sessions_kind_subject "
                      "(kind=? AND subject=?)")


def _plans_of_forgetting(action) -> list[list[str]]:
    """SQLite's plan of each DELETE of sign-in events `action` runs - the
    statements exactly as the code sent them, explained afterwards."""
    sent = []

    def note(_conn, _cursor, statement, parameters, _context, _many):
        if statement.lstrip().upper().startswith("DELETE FROM PORTAL_SIGN_IN_EVENTS"):
            sent.append((statement, parameters))
    event.listen(dbm.engine, "before_cursor_execute", note)
    try:
        action()
    finally:
        event.remove(dbm.engine, "before_cursor_execute", note)
    with dbm.engine.connect() as conn:
        return [[row[3] for row in conn.exec_driver_sql(f"EXPLAIN QUERY PLAN {statement}", parameters)]
                for statement, parameters in sent]


def test_a_completed_sign_in_forgets_its_unfinished_event_by_the_persons_index(ann):
    """Review DB1: the DELETE reads the employee's own rows only - the events' (user_id,
    kind, created_at) index and their sessions - never a whole table (guessing fills the
    events with every employee's rows)."""
    [plan] = _plans_of_forgetting(lambda: _sign_in(_browser()))
    assert EVENTS_BY_PERSON in plan, plan
    assert SESSIONS_BY_PERSON in plan, plan
    assert not any(step.startswith("SCAN") for step in plan), plan


def test_used_up_tries_forget_the_unfinished_event_by_the_persons_index(ann):
    [plan] = _plans_of_forgetting(lambda: _wrong_codes(_browser(), mfa.TRIES_PER_SIGN_IN))
    assert EVENTS_BY_PERSON in plan, plan
    assert not any(step.startswith("SCAN") for step in plan), plan


def test_a_completed_sign_in_forgets_only_its_own_unfinished_event(fake_pa, ann):
    bob = make_employee(fake_pa, BOB)
    _stopped(email=BOB)                                      # Bob's unfinished sign-in
    _stopped(_browser(ip=CAFE, ua=CHROME))                   # ... and another of Ann's own
    _sign_in(_browser())
    assert [e.kind for e in _events(bob)] == ["unfinished"]
    assert [e.kind for e in _events(ann)] == ["unfinished"]
