"""Two-step sign-in's store, the portal's copy (Phase 6c step 2: ported from the
backend's app/tests/test_mfa.py, on portal employees; Phase 6b step 3; decision "2FA"; Phase 6 Gate 1
Q6): app/accounts/mfa.py on a migrated SQLite file - setting an authenticator
app up, each code once, the ten recovery codes, and how many wrong codes are
allowed. The clock is passed in (`now=`); the sign-in routes around it come
with their own tests.
"""
import hashlib
import re
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

import app.db as base
from app import models as m
from app.accounts import mfa, totp
from app.timeutil import as_utc

T = datetime(2026, 10, 10, 9, 0, 15, tzinfo=timezone.utc)      # the middle of a step
MIN = timedelta(minutes=1)
SEC = timedelta(seconds=1)


@pytest.fixture
def db():
    s = base.SessionLocal()
    yield s
    s.close()


@pytest.fixture
def user():
    return _person()


def _person():
    """A portal employee's account (the backend's tests use a console one)."""
    with base.SessionLocal() as s:
        u = m.PortalUser(email=f"p{uuid.uuid4().hex[:12]}@acme.test", full_name="Pat P",
                         password_hash="x", confirmed_at=T)
        s.add(u)
        s.commit()
        return {"id": u.id, "email": u.email}


def _code(secret, at=T, steps=0):
    """What the authenticator app shows at `at` (or `steps` steps later)."""
    return totp.code_at(secret, totp.step_at(at.timestamp()) + steps)


def _set_up(db, user, at=T, session="s-enrol"):
    """An account with a confirmed authenticator: (its secret, its codes)."""
    secret = mfa.begin(db, user["id"], session)
    codes = mfa.confirm(db, user["id"], session, _code(secret, at), now=at)
    db.commit()
    return secret, codes


def _row(db, user):
    db.expire_all()
    return db.query(m.PortalUserTotp).filter_by(user_id=user["id"]).one_or_none()


def _refused(db, user, typed, at):
    """The refusal of a check - committed, as the routes do."""
    with pytest.raises(mfa.Refused) as caught:
        mfa.check(db, user["id"], typed, now=at)
    db.commit()
    return caught.value


def _wrong(secret, at):
    """Six digits that are no code of `secret` around `at`."""
    near = {_code(secret, at, steps) for steps in (-1, 0, 1)}
    return next(c for c in ("000000", "111111", "222222", "333333") if c not in near)


# --- setting up ---------------------------------------------------------------
def test_nothing_is_set_up_until_a_code_made_from_the_secret_is_typed(db, user):
    secret = mfa.begin(db, user["id"], "s1")
    db.commit()
    assert re.fullmatch(r"[A-Z2-7]{32}", secret)
    row = _row(db, user)
    assert (row.secret, row.confirmed_at, row.pending_secret, row.pending_session_id) == (
        None, None, secret, "s1")
    assert not mfa.is_set_up(db, user["id"])
    assert isinstance(_refused(db, user, _code(secret), T), mfa.NotSetUp)   # nothing to check against

    with pytest.raises(mfa.WrongCode):
        mfa.confirm(db, user["id"], "s1", _wrong(secret, T), now=T)
    db.commit()
    assert not mfa.is_set_up(db, user["id"]) and _row(db, user).pending_secret == secret

    codes = mfa.confirm(db, user["id"], "s1", _code(secret), now=T)
    db.commit()
    row = _row(db, user)
    assert mfa.is_set_up(db, user["id"])
    assert (row.secret, as_utc(row.confirmed_at), row.last_used_step) == (
        secret, T, totp.step_at(T.timestamp()))
    assert (row.pending_secret, row.pending_session_id) == (None, None)
    assert len(codes) == mfa.RECOVERY_CODES == 10


def test_an_account_without_a_row_is_not_set_up(db, user):
    assert not mfa.is_set_up(db, user["id"])
    assert isinstance(_refused(db, user, "123456", T), mfa.NotSetUp)
    with pytest.raises(mfa.NotSetUp):
        mfa.confirm(db, user["id"], "s1", "123456", now=T)


def test_the_waiting_secret_belongs_to_the_one_sign_in_that_began_it(db, user):
    """A reload shows the same secret again - but another unfinished sign-in
    to the account (someone else who knows the password) is never shown it,
    and cannot confirm it: beginning there makes a new one."""
    first = mfa.begin(db, user["id"], "s1")
    assert mfa.begin(db, user["id"], "s1") == first
    other = mfa.begin(db, user["id"], "s2")
    db.commit()
    assert other != first
    with pytest.raises(mfa.NotSetUp):                        # s1's secret is gone
        mfa.confirm(db, user["id"], "s1", _code(first), now=T)
    with pytest.raises(mfa.NotSetUp):                        # and s2's is not s1's to confirm
        mfa.confirm(db, user["id"], "s1", _code(other), now=T)
    assert not mfa.is_set_up(db, user["id"])
    again = mfa.begin(db, user["id"], "s1")
    assert again not in (first, other)
    assert mfa.confirm(db, user["id"], "s1", _code(again), now=T)


def test_the_code_that_confirmed_cannot_sign_in_as_well(db, user):
    secret, _ = _set_up(db, user)
    assert isinstance(_refused(db, user, _code(secret), T), mfa.WrongCode)
    assert mfa.check(db, user["id"], _code(secret, steps=1), now=T) == mfa.BY_APP


# --- each code once -----------------------------------------------------------
def test_a_code_signs_in_once(db, user):
    secret, _ = _set_up(db, user)
    later = T + 5 * MIN
    assert mfa.check(db, user["id"], _code(secret, later), now=later) == mfa.BY_APP
    db.commit()
    assert _row(db, user).last_used_step == totp.step_at(later.timestamp())
    assert isinstance(_refused(db, user, _code(secret, later), later), mfa.WrongCode)


def test_an_earlier_code_never_counts_after_a_later_one(db, user):
    secret, _ = _set_up(db, user)
    later = T + 5 * MIN
    assert mfa.check(db, user["id"], _code(secret, later, 1), now=later) == mfa.BY_APP
    db.commit()
    for steps in (0, -1):                                    # both still inside the window
        assert isinstance(_refused(db, user, _code(secret, later, steps), later), mfa.WrongCode)
    assert _row(db, user).last_used_step == totp.step_at(later.timestamp()) + 1


def test_another_accounts_code_does_not_count(db, user):
    secret, _ = _set_up(db, user)
    other = _person()
    other_secret, _ = _set_up(db, other, session="s-other")
    later = T + 5 * MIN
    assert isinstance(_refused(db, user, _code(other_secret, later), later), mfa.WrongCode)
    assert mfa.check(db, user["id"], _code(secret, later), now=later) == mfa.BY_APP


def test_without_a_given_time_the_authenticators_clock_is_read(db, user, monkeypatch):
    secret, _ = _set_up(db, user)
    at = (T + 9 * MIN).timestamp()
    monkeypatch.setattr(totp, "_time", lambda: at)
    assert mfa.check(db, user["id"], totp.code_at(secret, totp.step_at(at))) == mfa.BY_APP


# --- recovery codes -----------------------------------------------------------
def test_ten_recovery_codes_shown_once_and_kept_as_hashes(db, user):
    _, codes = _set_up(db, user)
    assert len(set(codes)) == 10
    for code in codes:
        assert re.fullmatch(rf"[{mfa.ALPHABET}]{{4}}(-[{mfa.ALPHABET}]{{4}}){{3}}", code)
    hashes = {hashlib.sha256(c.replace("-", "").encode()).hexdigest() for c in codes}
    rows = db.query(m.PortalRecoveryCode).filter_by(user_id=user["id"]).all()
    assert {r.code_hash for r in rows} == hashes and {r.used_at for r in rows} == {None}
    assert {as_utc(r.created_at) for r in rows} == {T}
    with base.engine.connect() as c:
        stored = [str(v) for table in ("portal_recovery_codes", "portal_user_totp")
                  for r in c.execute(text(f"SELECT * FROM {table}")) for v in r]
    assert not [v for v in stored for code in codes
                if code in v or code.replace("-", "") in v]
    assert mfa.recovery_codes_left(db, user["id"]) == 10


def test_a_recovery_code_signs_in_once_however_it_is_typed(db, user):
    secret, codes = _set_up(db, user)
    later = T + 5 * MIN
    assert mfa.check(db, user["id"], codes[0], now=later) == mfa.BY_RECOVERY_CODE
    db.commit()
    used = db.query(m.PortalRecoveryCode).filter(m.PortalRecoveryCode.used_at.isnot(None)).one()
    assert as_utc(used.used_at) == later
    assert isinstance(_refused(db, user, codes[0], later), mfa.WrongCode)
    typed = "  " + codes[1].replace("-", " ").lower() + " "
    assert mfa.check(db, user["id"], typed, now=later) == mfa.BY_RECOVERY_CODE
    db.commit()
    assert mfa.recovery_codes_left(db, user["id"]) == 8
    assert _row(db, user).last_used_step == totp.step_at(T.timestamp())    # the app's codes: untouched


def test_a_recovery_code_is_its_owners_only(db, user):
    _, codes = _set_up(db, user)
    other = _person()
    _, other_codes = _set_up(db, other, session="s-other")
    later = T + 5 * MIN
    assert isinstance(_refused(db, user, other_codes[0], later), mfa.WrongCode)
    assert mfa.recovery_codes_left(db, other["id"]) == 10
    assert mfa.check(db, other["id"], other_codes[0], now=later) == mfa.BY_RECOVERY_CODE


@pytest.mark.parametrize("typed", ["ABCD-EFGH-JKLM-NPQR", "abcd efgh jklm npqr", "ABCDEFGHJKLMNPQR"])
def test_what_reads_as_a_recovery_code(typed):
    assert mfa.recovery_code(typed) == "ABCDEFGHJKLMNPQR"


@pytest.mark.parametrize("typed", ["", "ABCD-EFGH-JKLM-NPQ", "ABCD-EFGH-JKLM-NPQRS", "ABCD-EFGH-JKLM-NPQ0",
                                   "ABCD-EFGH-JKLM-NPQO", "ABCD-EFGH-JKLM-NPQ1", "ABCD-EFGH-JKLM-NPQI",
                                   "ABCD_EFGH_JKLM_NPQR", "ABCD-EFGH-JKLM-NPQR" + " " * 60,
                                   None, 1234567890123456])
def test_what_is_not_a_recovery_code(typed):
    assert mfa.recovery_code(typed) is None


def test_new_recovery_codes_replace_the_earlier_ones(db, user):
    _, codes = _set_up(db, user)
    later = T + 5 * MIN
    assert mfa.check(db, user["id"], codes[0], now=later) == mfa.BY_RECOVERY_CODE
    new = mfa.new_recovery_codes(db, user["id"], now=later)
    db.commit()
    assert len(set(new)) == 10 and not set(new) & set(codes)
    assert db.query(m.PortalRecoveryCode).filter_by(user_id=user["id"]).count() == 10
    assert mfa.recovery_codes_left(db, user["id"]) == 10
    assert isinstance(_refused(db, user, codes[1], later), mfa.WrongCode)   # an old one, never used
    assert mfa.check(db, user["id"], new[0], now=later) == mfa.BY_RECOVERY_CODE


def test_new_recovery_codes_need_an_authenticator(db, user):
    with pytest.raises(mfa.NotSetUp):
        mfa.new_recovery_codes(db, user["id"], now=T)
    assert db.query(m.PortalRecoveryCode).count() == 0


# --- wrong codes ---------------------------------------------------------------
def _miss(db, user, secret, at):
    return _refused(db, user, _wrong(secret, at), at)


def test_ten_wrong_codes_in_fifteen_minutes_lock_checking_for_fifteen(db, user):
    assert (mfa.LOCK_AFTER, mfa.LOCK_WINDOW, mfa.LOCK_FOR[0]) == (10, 15 * MIN, 15 * MIN)
    secret, codes = _set_up(db, user)
    start = T + 5 * MIN
    for n in range(9):
        assert type(_miss(db, user, secret, start + n * MIN)) is mfa.WrongCode
    row = _row(db, user)
    assert (row.failed_count, as_utc(row.failed_since), row.locked_until) == (9, start, None)

    tenth = start + 14 * MIN
    locked = _miss(db, user, secret, tenth)
    assert type(locked) is mfa.Locked and locked.until == tenth + 15 * MIN
    row = _row(db, user)
    assert (row.failed_count, as_utc(row.locked_until)) == (10, tenth + 15 * MIN)

    # locked: nothing is checked, nothing is counted, nothing is used up
    during = tenth + 15 * MIN - SEC
    step_before = row.last_used_step
    for typed in (_code(secret, during), codes[0], _wrong(secret, during)):
        refusal = _refused(db, user, typed, during)
        assert type(refusal) is mfa.Locked and refusal.until == tenth + 15 * MIN
    row = _row(db, user)
    assert (row.failed_count, row.last_used_step) == (10, step_before)
    assert mfa.recovery_codes_left(db, user["id"]) == 10

    # ... and it ends by itself; the next miss starts a new count
    after = tenth + 15 * MIN
    assert type(_miss(db, user, secret, after)) is mfa.WrongCode
    row = _row(db, user)
    assert (row.failed_count, as_utc(row.failed_since)) == (1, after)
    assert mfa.check(db, user["id"], _code(secret, after), now=after) == mfa.BY_APP


def test_a_lock_made_while_the_clock_was_ahead_ends_when_it_is_right_again(db, user):
    """Chat 76 (N3880; py-5 of the check of the fixes), as in the backend: a month ahead every code of the app
    is wrong. Ten tries locked the person until next month, and every later wrong code locked again."""
    secret, _ = _set_up(db, user)
    ahead = T + timedelta(days=30)
    for n in range(10):
        refusal = _miss(db, user, secret, ahead + n * SEC)
    assert type(refusal) is mfa.Locked
    assert type(_miss(db, user, secret, T + MIN)) is mfa.WrongCode              # the clock is right again
    row = _row(db, user)
    assert (row.locked_until, row.lock_level, row.failed_count, row.failed_day_count) == (None, 0, 1, 1)
    assert mfa.check(db, user["id"], _code(secret, T + 2 * MIN), now=T + 2 * MIN) == mfa.BY_APP


def test_nor_does_it_lock_anybody_when_that_day_comes(db, user):
    """Nobody signs in meanwhile: a day before its end the old lock would look like one made now."""
    secret, _ = _set_up(db, user)
    for n in range(10):
        refusal = _miss(db, user, secret, T + timedelta(days=30) + n * SEC)
    at = refusal.until - timedelta(hours=1)
    assert mfa.check(db, user["id"], _code(secret, at), now=at) == mfa.BY_APP


def test_the_longest_true_lock_still_stands(db, user):
    secret, _ = _set_up(db, user)
    row = _row(db, user)
    row.locked_until, row.lock_level = T + mfa.LOCK_FOR[-1], 4                  # made this very moment
    db.commit()
    assert type(_miss(db, user, secret, T)) is mfa.Locked
    assert (_row(db, user).lock_level, _row(db, user).failed_count) == (4, 0)


def test_wrong_codes_older_than_fifteen_minutes_are_forgotten(db, user):
    secret, _ = _set_up(db, user)
    start = T + 5 * MIN
    for n in range(9):
        _miss(db, user, secret, start + n * SEC)
    assert type(_miss(db, user, secret, start + 15 * MIN)) is mfa.WrongCode     # a new count
    row = _row(db, user)
    assert (row.failed_count, as_utc(row.failed_since), row.locked_until) == (
        1, start + 15 * MIN, None)


def test_the_fifteen_minutes_run_from_the_first_wrong_code(db, user):
    secret, _ = _set_up(db, user)
    start = T + 5 * MIN
    for n in range(9):
        _miss(db, user, secret, start + n * SEC)
    last = start + 15 * MIN - SEC                             # still inside the window
    assert type(_miss(db, user, secret, last)) is mfa.Locked


def test_a_right_code_does_not_forgive_earlier_wrong_ones(db, user):
    secret, codes = _set_up(db, user)
    start = T + 5 * MIN
    for n in range(9):
        _miss(db, user, secret, start + n * SEC)
    assert mfa.check(db, user["id"], _code(secret, start + MIN), now=start + MIN) == mfa.BY_APP
    assert mfa.check(db, user["id"], codes[0], now=start + MIN) == mfa.BY_RECOVERY_CODE
    db.commit()
    assert type(_miss(db, user, secret, start + 2 * MIN)) is mfa.Locked


def test_a_used_code_and_a_used_recovery_code_count_as_wrong(db, user):
    secret, codes = _set_up(db, user)
    later = T + 5 * MIN
    mfa.check(db, user["id"], _code(secret, later), now=later)
    mfa.check(db, user["id"], codes[0], now=later)
    db.commit()
    _refused(db, user, _code(secret, later), later)
    _refused(db, user, codes[0], later)
    _refused(db, user, "not a code at all", later)
    assert _row(db, user).failed_count == 3


def test_one_accounts_wrong_codes_never_lock_another(db, user):
    secret, _ = _set_up(db, user)
    other = _person()
    other_secret, _ = _set_up(db, other, session="s-other")
    later = T + 5 * MIN
    for n in range(10):
        _miss(db, user, secret, later + n * SEC)
    assert _row(db, other).failed_count == 0
    assert mfa.check(db, other["id"], _code(other_secret, later), now=later) == mfa.BY_APP


# --- setting up again, and reset ----------------------------------------------
def test_a_new_authenticator_replaces_the_old_one_only_when_confirmed(db, user):
    """Replacing: the old app keeps working until the new one has proved
    itself; then the old app, the old recovery codes and the old count are
    gone."""
    old, old_codes = _set_up(db, user)
    later = T + 5 * MIN
    for n in range(3):
        _miss(db, user, old, later + n * SEC)
    new = mfa.begin(db, user["id"], "s-replace", replace=True)
    db.commit()
    assert new != old and mfa.is_set_up(db, user["id"])
    assert mfa.check(db, user["id"], _code(old, later), now=later) == mfa.BY_APP
    db.commit()

    at = later + 2 * MIN
    new_codes = mfa.confirm(db, user["id"], "s-replace", _code(new, at), replace=True, now=at)
    db.commit()
    row = _row(db, user)
    assert (row.secret, as_utc(row.confirmed_at), row.failed_count, row.failed_since) == (
        new, at, 0, None)
    assert not set(new_codes) & set(old_codes)
    assert db.query(m.PortalRecoveryCode).filter_by(user_id=user["id"]).count() == 10
    after = at + MIN
    assert isinstance(_refused(db, user, _code(old, after), after), mfa.WrongCode)
    assert isinstance(_refused(db, user, old_codes[0], after), mfa.WrongCode)
    assert mfa.check(db, user["id"], _code(new, after), now=after) == mfa.BY_APP
    assert mfa.check(db, user["id"], new_codes[0], now=after) == mfa.BY_RECOVERY_CODE


def test_setting_up_is_for_an_account_without_an_authenticator(db, user):
    """Two unfinished sign-ins at the set-up step (the owner's, and someone
    else's who knows the password): once the owner has finished, the other
    can neither confirm the secret it was shown nor begin again - only a
    replacement asked for on purpose changes the authenticator."""
    theirs = mfa.begin(db, user["id"], "s-other")
    mine = mfa.begin(db, user["id"], "s-owner")
    mfa.confirm(db, user["id"], "s-owner", _code(mine), now=T)
    db.commit()
    with pytest.raises(mfa.AlreadySetUp):
        mfa.confirm(db, user["id"], "s-other", _code(theirs), now=T)
    with pytest.raises(mfa.AlreadySetUp):
        mfa.begin(db, user["id"], "s-other")
    with pytest.raises(mfa.AlreadySetUp):
        mfa.begin(db, user["id"], "s-owner")
    waiting = mfa.begin(db, user["id"], "s-owner", replace=True)     # asked for on purpose
    db.commit()
    with pytest.raises(mfa.AlreadySetUp):                            # ... but not confirmed by chance
        mfa.confirm(db, user["id"], "s-owner", _code(waiting), now=T)
    db.rollback()
    row = _row(db, user)
    assert (row.secret, row.pending_secret) == (mine, waiting)
    later = T + 5 * MIN
    assert mfa.check(db, user["id"], _code(mine, later), now=later) == mfa.BY_APP


def test_a_reset_removes_the_authenticator_and_every_code_of_that_account_only(db, user):
    _set_up(db, user)
    other = _person()
    other_secret, _ = _set_up(db, other, session="s-other")
    assert mfa.reset(db, user["id"]) is True
    db.commit()
    assert not mfa.is_set_up(db, user["id"]) and _row(db, user) is None
    assert db.query(m.PortalRecoveryCode).filter_by(user_id=user["id"]).count() == 0
    assert mfa.reset(db, user["id"]) is False                 # nothing left to reset
    later = T + 5 * MIN
    assert mfa.is_set_up(db, other["id"]) and mfa.recovery_codes_left(db, other["id"]) == 10
    assert mfa.check(db, other["id"], _code(other_secret, later), now=later) == mfa.BY_APP

