"""A server's clock that was ahead and is right again (out-4 and py-5 of the check of the fixes; design calls
N3866 and N3867; the job and the emails: test_clock_put_back.py; the portal's twin has the same name): a
session last seen next month never ran out, ten codes typed while the clock was wrong locked their owner out
until next month, and the sign-in limit waited for next month too.

And the other side: somebody at work when the clock is put back a few minutes stays signed in."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.accounts import mfa, sessions
from app.api import ratelimit
from app.config import settings
from app.db import models as m
from app.main import app
from app.tests.accounts import make_user, secret_of
from app.timeutil import as_utc

MIN, DAY = timedelta(minutes=1), timedelta(days=1)
MONTH = 30 * DAY
T = datetime(2026, 6, 16, 12, tzinfo=timezone.utc)


# --- sessions ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("ahead, ended", [(MONTH, "idle"), (30 * MIN, "idle"), (29 * MIN, None),
                                          (3 * MIN, None), (0 * MIN, None), (-29 * MIN, None),
                                          (-30 * MIN, "idle")])
def test_a_session_last_seen_in_the_future_has_run_out_like_one_long_past(ahead, ended):
    row = m.AuthSession(stage=m.SessionStage.active, last_seen_at=T + ahead, expires_at=T + 2 * MONTH)
    assert sessions.why_ended(row, T) == ended
    row.stage = m.SessionStage.pending                  # an unfinished sign-in has its own end alone
    assert sessions.why_ended(row, T) is None


@pytest.mark.parametrize("app_", [m.SessionApp.console, m.SessionApp.portal_admin])
def test_one_made_a_month_ahead_opens_nothing_once_the_clock_is_right(fresh_db, app_):
    user = make_user(None, "super_admin")
    with base.SessionLocal() as db:
        token, _ = sessions.issue(db, user["id"], app_, now=T + MONTH)
        db.commit()
        with pytest.raises(sessions.Ended) as ended:
            sessions.find(db, token, app_, now=T)
        assert ended.value.code == "idle"
        token, row = sessions.issue(db, user["id"], app_, now=T + 3 * MIN)
        db.commit()
        assert sessions.find(db, token, app_, now=T).id == row.id


# --- the two-step lock -------------------------------------------------------------------------------------
@pytest.fixture
def person(fresh_db):
    return make_user(None, "super_admin")


def _wrong(user, at, n=1) -> list:
    """What `n` wrong codes at `at` were answered: the lock's end, or None."""
    said = []
    for _ in range(n):
        with base.SessionLocal() as db:
            try:
                mfa.check(db, user["id"], "000000", now=at)
            except mfa.Locked as e:
                said.append(e.until)
            except mfa.WrongCode:
                said.append(None)
            db.commit()
    return said


def _right(user, at) -> str:
    from app.accounts import totp
    code = totp.code_at(secret_of(user["email"]), int(at.timestamp()) // totp.STEP)
    with base.SessionLocal() as db:
        how = mfa.check(db, user["id"], code, now=at)
        db.commit()
        return how


def test_a_lock_of_a_clock_that_was_ahead_holds_nobody_back(person):
    """A month ahead no code of the app is right: ten tries, and its owner was locked out for that month."""
    assert _wrong(person, T + MONTH, 10)[-1] == T + MONTH + 15 * MIN
    assert _right(person, T) == mfa.BY_APP


def test_the_tries_of_that_day_count_no_more_either(person):
    """Else the first slip of the day locked at once, and every one after it, until the month was over."""
    _wrong(person, T + MONTH, 10)
    assert _wrong(person, T, 10) == [None] * 9 + [T + 15 * MIN]         # a lock of today, the first step
    with base.SessionLocal() as db:
        row = db.query(m.UserTotp).filter_by(user_id=person["id"]).one()
        assert (row.lock_level, row.failed_day_count) == (1, 10)
        assert (as_utc(row.failed_since), as_utc(row.failed_day_since)) == (T, T)


@pytest.mark.parametrize("left, held", [(timedelta(hours=24), True), (timedelta(hours=24, seconds=40), True),
                                        (timedelta(hours=24, minutes=2), False)])
def test_the_longest_lock_there_is_still_holds(person, left, held):
    """24 hours, and another process's clock may be a little before this one's."""
    with base.SessionLocal() as db:
        db.query(m.UserTotp).filter_by(user_id=person["id"]).one().locked_until = T + left
        db.commit()
    if held:
        assert _wrong(person, T) == [T + left]
    else:
        assert _right(person, T) == mfa.BY_APP


# --- the sign-in limit -------------------------------------------------------------------------------------
def test_the_limit_is_over_after_a_minute_whatever_the_clock_did(fresh_db, monkeypatch):
    """Sixty tries in the last minute of a clock that was ahead refused an office until the next month."""
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 1)
    wall, runs = [T.timestamp() + MONTH.total_seconds()], [1_000.0]
    monkeypatch.setattr(ratelimit.time, "time", lambda: wall[0])
    monkeypatch.setattr(ratelimit, "_clock", lambda: runs[0])
    ratelimit._reset()

    def refused() -> bool:
        return TestClient(app, client=("192.0.2.9", 50000)).post(
            "/api/v1/auth/login", json={"email": "x@y.test", "password": "n"}).status_code == 429
    try:
        assert [refused(), refused()] == [False, True]
        wall[0], runs[0] = T.timestamp(), runs[0] + 61
        assert [refused(), refused()] == [False, True]
    finally:
        ratelimit._reset()
