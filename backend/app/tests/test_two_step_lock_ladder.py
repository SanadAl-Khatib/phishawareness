"""The lock gets longer, and a slow guesser is locked too (Phase 6b review S1;
the user's decision of 2026-10-11).

Ten wrong codes in fifteen minutes lock an account's code checks for fifteen
minutes - and nine every quarter of an hour never did: 860 guesses a day for
whoever holds the password. So wrong codes are also counted over a day
(DAY_AFTER of them lock, and from then on every further one of that day), and
a lock that follows the END of the last one within LOCK_AGAIN lasts longer:
15 minutes, 1 hour, 4 hours, then 24 hours each time. Never for good: whoever
holds a password must not be able to lock the owner out until an
administrator steps in.

The store (app/accounts/mfa.py) with the clock passed in, then the routes.
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.accounts import mfa, sessions, totp
from app.db import models as m
from app.main import app
from app.tests.accounts import make_user, password_step, step_headers
from app.timeutil import as_utc

T = datetime(2026, 10, 10, 9, 0, 15, tzinfo=timezone.utc)      # the middle of a step
SEC, MIN, HOUR = timedelta(seconds=1), timedelta(minutes=1), timedelta(hours=1)
LADDER = (15 * MIN, HOUR, 4 * HOUR, 24 * HOUR)


@pytest.fixture
def db(fresh_db):
    s = base.SessionLocal()
    yield s
    s.close()


@pytest.fixture
def account(db):
    """An account with a confirmed authenticator: (user, secret)."""
    user = make_user(None, "super_admin", two_step=False)
    secret = mfa.begin(db, user["id"], "s-enrol")
    mfa.confirm(db, user["id"], "s-enrol", _code(secret, T), now=T)
    db.commit()
    return user, secret


def _code(secret, at):
    return totp.code_at(secret, totp.step_at(at.timestamp()))


def _wrong(secret, at):
    near = {totp.code_at(secret, totp.step_at(at.timestamp()) + n) for n in (-1, 0, 1)}
    return next(c for c in ("000000", "111111", "222222", "333333") if c not in near)


def _miss(db, user, secret, at):
    """A wrong code at `at`: the refusal - committed, as the routes do."""
    with pytest.raises(mfa.Refused) as caught:
        mfa.check(db, user["id"], _wrong(secret, at), now=at)
    db.commit()
    return caught.value


def _lock(db, user, secret, tenth):
    """Ten wrong codes, one a second, the last at `tenth`: the lock it made."""
    for n in range(9, 0, -1):
        assert type(_miss(db, user, secret, tenth - n * SEC)) is mfa.WrongCode
    locked = _miss(db, user, secret, tenth)
    assert type(locked) is mfa.Locked and locked.just_now
    return locked


def _row(db, user):
    db.expire_all()
    return db.query(m.UserTotp).filter_by(user_id=user["id"]).one()


def _slowly(start, n):
    """`n` moments, nine every sixteen minutes from `start`: never ten within
    a quarter of an hour."""
    return [start + burst * 16 * MIN + i * SEC for burst in range(n // 9 + 1) for i in range(9)][:n]


# --- the ladder -------------------------------------------------------------------
def test_the_numbers():
    assert (mfa.LOCK_AFTER, mfa.LOCK_WINDOW, mfa.LOCK_FOR, mfa.LOCK_AGAIN) == (
        10, 15 * MIN, LADDER, 24 * HOUR)
    assert (mfa.DAY_AFTER, mfa.DAY) == (30, 24 * HOUR)


def test_each_lock_that_follows_within_a_day_lasts_longer(db, account):
    user, secret = account
    tenth = T + 5 * MIN
    for level, lasts in enumerate(LADDER + (24 * HOUR, 24 * HOUR), 1):
        locked = _lock(db, user, secret, tenth)
        assert locked.until - tenth == lasts
        row = _row(db, user)
        assert (as_utc(row.locked_until), row.lock_level) == (locked.until, level)
        # the next one: a second less than a day after this one ENDED
        tenth = locked.until + 24 * HOUR - SEC


def test_a_quiet_day_after_a_lock_has_ended_starts_the_ladder_again(db, account):
    user, secret = account
    first = _lock(db, user, secret, T + 5 * MIN)
    second = _lock(db, user, secret, first.until + MIN)
    assert second.until - (first.until + MIN) == HOUR
    again = _lock(db, user, secret, second.until + 24 * HOUR)      # a whole day after its end
    assert again.until - (second.until + 24 * HOUR) == 15 * MIN
    assert _row(db, user).lock_level == 1


def test_a_lock_still_stops_every_check_and_counts_nothing(db, account):
    user, secret = account
    first = _lock(db, user, secret, T + 5 * MIN)
    second = _lock(db, user, secret, first.until + MIN)
    during = second.until - SEC                           # 59 minutes into the hour
    before = _row(db, user)
    with pytest.raises(mfa.Locked) as caught:
        mfa.check(db, user["id"], _code(secret, during), now=during)
    db.commit()
    assert caught.value.until == second.until and not caught.value.just_now
    row = _row(db, user)
    assert (row.failed_count, row.failed_day_count, row.lock_level, row.last_used_step) == (
        before.failed_count, before.failed_day_count, 2, before.last_used_step)
    assert mfa.check(db, user["id"], _code(secret, second.until), now=second.until) == mfa.BY_APP


# --- the day ----------------------------------------------------------------------
@pytest.mark.parametrize("ahead", [timedelta(days=30), timedelta(days=2), timedelta(hours=2)])
def test_a_lock_made_while_the_clock_was_ahead_ends_when_it_is_right_again(db, account, ahead):
    """Chat 76 (N3880; py-5 of the check of the fixes): while the server's clock is a month ahead every code
    of the app is wrong. Ten tries locked the person until next month, and the counts that began there made
    every later wrong code lock again. What was written then is forgotten at the first check with the right
    clock; a true lock stands."""
    user, secret = account
    assert _lock(db, user, secret, T + ahead).until == T + ahead + 15 * MIN
    assert type(_miss(db, user, secret, T + MIN)) is mfa.WrongCode              # the clock is right again
    row = _row(db, user)
    assert (row.locked_until, row.lock_level, row.failed_count, row.failed_day_count) == (None, 0, 1, 1)
    assert mfa.check(db, user["id"], _code(secret, T + 2 * MIN), now=T + 2 * MIN) == mfa.BY_APP
    db.commit()
    assert _lock(db, user, secret, T + 40 * MIN).until == T + 55 * MIN          # and the ladder starts below


def test_nor_does_it_lock_anybody_when_that_day_comes(db, account):
    """Nobody signs in meanwhile: a day before its end the old lock would look like one made now."""
    user, secret = account
    ends = _lock(db, user, secret, T + timedelta(days=30)).until
    at = ends - HOUR
    assert mfa.check(db, user["id"], _code(secret, at), now=at) == mfa.BY_APP


def test_the_longest_true_lock_still_stands(db, account):
    user, secret = account
    row = _row(db, user)
    row.locked_until, row.lock_level = T + mfa.LOCK_FOR[-1], 4            # made this very moment
    db.commit()
    assert type(_miss(db, user, secret, T)) is mfa.Locked
    assert type(_miss(db, user, secret, T - timedelta(seconds=59))) is mfa.Locked     # two servers' clocks
    assert (_row(db, user).lock_level, _row(db, user).failed_count) == (4, 0)


def test_thirty_wrong_codes_in_a_day_lock_however_slowly_they_come(db, account):
    user, secret = account
    start = T + 5 * MIN
    times = _slowly(start, 30)
    for at in times[:29]:
        assert type(_miss(db, user, secret, at)) is mfa.WrongCode
    row = _row(db, user)
    assert (row.failed_day_count, as_utc(row.failed_day_since), row.locked_until, row.lock_level) == (
        29, start, None, 0)
    locked = _miss(db, user, secret, times[29])
    assert type(locked) is mfa.Locked and locked.just_now
    assert locked.until == times[29] + 15 * MIN
    assert _row(db, user).failed_day_count == 30


def test_from_the_thirtieth_on_every_wrong_code_of_that_day_locks_again_and_longer(db, account):
    user, secret = account
    start = T + 5 * MIN
    for at in _slowly(start, 29):
        _miss(db, user, secret, at)
    at = start + 60 * MIN
    for lasts in LADDER:
        locked = _miss(db, user, secret, at)
        assert type(locked) is mfa.Locked and locked.until - at == lasts
        at = locked.until                                 # the moment the lock ends
    # ... the last one outlasts the day: a new day, a new count, the same ladder
    assert at > start + 24 * HOUR
    assert type(_miss(db, user, secret, at)) is mfa.WrongCode
    row = _row(db, user)
    assert (row.failed_day_count, as_utc(row.failed_day_since), row.lock_level) == (1, at, 4)


@pytest.mark.parametrize("late, answer", [(-1, mfa.Locked), (0, mfa.WrongCode)])
def test_the_day_runs_from_its_first_wrong_code(db, account, late, answer):
    user, secret = account
    start = T + 5 * MIN
    for at in _slowly(start, 29):
        _miss(db, user, secret, at)
    last = start + 24 * HOUR + late * SEC
    assert type(_miss(db, user, secret, last)) is answer
    row = _row(db, user)
    assert (row.failed_day_count, as_utc(row.failed_day_since)) == (
        (30, start) if answer is mfa.Locked else (1, last))


def test_a_right_code_does_not_forgive_the_days_wrong_codes(db, account):
    user, secret = account
    start = T + 5 * MIN
    for at in _slowly(start, 29):
        _miss(db, user, secret, at)
    later = start + 2 * HOUR
    assert mfa.check(db, user["id"], _code(secret, later), now=later) == mfa.BY_APP
    db.commit()
    assert type(_miss(db, user, secret, later + MIN)) is mfa.Locked


def test_one_accounts_day_never_locks_another(db, account):
    user, secret = account
    other = make_user(None, "super_admin", two_step=False)
    other_secret = mfa.begin(db, other["id"], "s-other")
    mfa.confirm(db, other["id"], "s-other", _code(other_secret, T), now=T)
    db.commit()
    start = T + 5 * MIN
    for at in _slowly(start, 30):
        _miss(db, user, secret, at)
    row = _row(db, other)
    assert (row.failed_day_count, row.failed_day_since, row.lock_level) == (0, None, 0)
    assert type(_miss(db, other, other_secret, start + HOUR)) is mfa.WrongCode


def test_a_new_authenticator_starts_without_the_old_ones_count_or_ladder(db, account):
    """Replacing: the owner has just proved themselves with a code - what the
    guesses at the old authenticator added up to goes with it."""
    user, secret = account
    first = _lock(db, user, secret, T + 5 * MIN)
    at = first.until + MIN
    new = mfa.begin(db, user["id"], "s-replace", replace=True)
    mfa.confirm(db, user["id"], "s-replace", _code(new, at), replace=True, now=at)
    db.commit()
    row = _row(db, user)
    assert (row.failed_count, row.failed_since, row.failed_day_count, row.failed_day_since,
            row.locked_until, row.lock_level) == (0, None, 0, None, None, 0)
    again = _lock(db, user, new, at + 5 * MIN)
    assert again.until - (at + 5 * MIN) == 15 * MIN


# --- what the routes answer -----------------------------------------------------------
A = "/api/v1/auth"


@pytest.fixture
def clock(monkeypatch):
    now = [T]
    monkeypatch.setattr(sessions, "_now", lambda: now[0])
    monkeypatch.setattr(mfa, "_now", lambda: now[0])
    monkeypatch.setattr(totp, "_time", lambda: now[0].timestamp())
    return now


def _ten_wrong_codes(client, user, clock):
    """Two sign-ins, five wrong codes each: the answer to the tenth."""
    for _ in range(2):
        step = step_headers(password_step(client, user["email"], user["password"]))
        for _ in range(5):
            r = client.post(f"{A}/login/code", headers=step,
                            json={"code": _wrong(user["totp_secret"], clock[0])})
    return r


def test_the_answer_says_until_when_however_long_the_lock_lasts(fresh_db, dev_mail, clock):
    user = make_user(None, "super_admin")
    client = TestClient(app)
    first = _ten_wrong_codes(client, user, clock)
    said = "Too many wrong codes for this account - codes are not checked again for a while."
    assert (first.status_code, first.json(), first.headers["Retry-After"]) == (
        429, {"detail": said, "code": "locked", "until": (T + 15 * MIN).isoformat()}, "900")
    clock[0] += 16 * MIN
    second = _ten_wrong_codes(client, user, clock)
    assert (second.status_code, second.json(), second.headers["Retry-After"]) == (
        429, {"detail": said, "code": "locked", "until": (clock[0] + HOUR).isoformat()}, "3600")
    # an hour is an hour: the right code is not looked at 59 minutes in, and is at 60
    clock[0] += 59 * MIN
    step = step_headers(password_step(client, user["email"], user["password"]))
    code = {"code": _code(user["totp_secret"], clock[0])}
    assert client.post(f"{A}/login/code", headers=step, json=code).status_code == 429
    clock[0] += MIN
    code = {"code": _code(user["totp_secret"], clock[0])}
    assert client.post(f"{A}/login/code", headers=step, json=code).status_code == 200
