"""Two-step sign-in at the same moment (Phase 6b step 3): what must hold when
requests of ONE person race - run on SQLite (test_mfa.py) and on Postgres
(test_postgres.py) alike, on whatever database the application is bound to.

Each request has a database session of its own and commits whatever the
answer, as the routes do. Nothing of app/accounts/mfa.py is replaced: only a
pause is added to something that runs between reading the account's row and
writing to it, so every request has read before the first one writes -
unless the person's lock makes it wait.
"""
import threading
import time
from datetime import datetime, timedelta, timezone

import app.db.base as base
from app.accounts import mfa, sessions, totp
from app.db import models as m
from app.tests.accounts import make_user

T = datetime(2026, 10, 10, 9, 0, 15, tzinfo=timezone.utc)      # the middle of a step
LATER = T + timedelta(minutes=5)


def code(secret, at=T, steps=0):
    """What the authenticator app shows at `at` (or `steps` steps later)."""
    return totp.code_at(secret, totp.step_at(at.timestamp()) + steps)


def wrong(secret, at):
    """Six digits that are no code of `secret` around `at`."""
    near = {code(secret, at, steps) for steps in (-1, 0, 1)}
    return next(c for c in ("000000", "111111", "222222", "333333") if c not in near)


def person(session="s-enrol", at=T):
    """A new account with a confirmed authenticator: (user, secret, codes)."""
    user = make_user(None, "super_admin", two_step=False)
    with base.SessionLocal() as s:
        secret = mfa.begin(s, user["id"], session)
        codes = mfa.confirm(s, user["id"], session, code(secret, at), now=at)
        s.commit()
    return user, secret, codes


def at_once(*calls):
    """Each `call(session)` at the same moment, in a request of its own: what
    it returned, or the name of its refusal, in the order given. Any other
    error is raised here."""
    start, out = threading.Barrier(len(calls)), {}

    def one(n, call):
        with base.SessionLocal() as s:
            start.wait(10)
            try:
                out[n] = call(s)
            except mfa.Refused as refused:
                out[n] = type(refused).__name__
            except sessions.Ended as ended:
                out[n] = f"Ended:{ended.code}"
            except Exception as exc:          # raised again below, on the test's thread
                out[n] = exc
            s.commit()
    threads = [threading.Thread(target=one, args=item) for item in enumerate(calls)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    for answer in out.values():
        if isinstance(answer, Exception):
            raise answer
    return [out[n] for n in range(len(calls))]


def pause(monkeypatch, module, name, seconds):
    """`module.name` takes `seconds` longer."""
    real = getattr(module, name)

    def slow(*args, **kwargs):
        time.sleep(seconds)
        return real(*args, **kwargs)
    monkeypatch.setattr(module, name, slow)


def _row(user):
    with base.SessionLocal() as s:
        return s.query(m.UserTotp).filter_by(user_id=user["id"]).one()


def _codes(user):
    with base.SessionLocal() as s:
        return s.query(m.RecoveryCode).filter_by(user_id=user["id"]).all()


def of_two_requests_with_one_code_exactly_one_signs_in(monkeypatch):
    user, secret, _ = person()
    pause(monkeypatch, totp, "matching_step", 0.2)
    typed = code(secret, LATER)
    answers = at_once(*[lambda s: mfa.check(s, user["id"], typed, now=LATER)] * 2)
    assert sorted(answers) == ["WrongCode", mfa.BY_APP]
    assert _row(user).failed_count == 1


def of_two_requests_with_one_recovery_code_exactly_one_signs_in(monkeypatch):
    user, _, codes = person()
    pause(monkeypatch, totp, "matching_step", 0.2)
    answers = at_once(*[lambda s: mfa.check(s, user["id"], codes[0], now=LATER)] * 2)
    assert sorted(answers) == ["WrongCode", mfa.BY_RECOVERY_CODE]
    assert len([c for c in _codes(user) if c.used_at is None]) == 9


def a_burst_of_wrong_codes_gets_ten_checks_not_one_more(monkeypatch):
    """Twelve wrong codes at the same moment: the person's checks run one at
    a time, so the eleventh and twelfth find the lock - they are not checked
    (and not counted)."""
    user, secret, _ = person()
    pause(monkeypatch, totp, "matching_step", 0.05)
    typed = wrong(secret, LATER)
    answers = at_once(*[lambda s: mfa.check(s, user["id"], typed, now=LATER)] * 12)
    assert sorted(answers) == ["Locked"] * 3 + ["WrongCode"] * 9
    assert _row(user).failed_count == 10


def two_sign_ins_beginning_at_the_same_moment_leave_one_waiting_secret(monkeypatch):
    """Two unfinished sign-ins of an account that has no row yet: neither
    fails, and the secret that waits is the later one's alone."""
    user = make_user(None, "super_admin", two_step=False)
    pause(monkeypatch, totp, "new_secret", 0.2)
    first, second = at_once(lambda s: mfa.begin(s, user["id"], "s1"),
                            lambda s: mfa.begin(s, user["id"], "s2"))
    assert first != second
    row = _row(user)                          # .one(): exactly one row
    assert (row.pending_secret, row.pending_session_id) in ((first, "s1"), (second, "s2"))


def of_two_confirmations_at_the_same_moment_exactly_one_gets_the_codes(monkeypatch):
    """A double click on "Confirm": the second must not make ten more codes
    and so kill the ten the first was just shown."""
    user = make_user(None, "super_admin", two_step=False)
    with base.SessionLocal() as s:
        secret = mfa.begin(s, user["id"], "s1")
        s.commit()
    pause(monkeypatch, totp, "matching_step", 0.2)
    typed = code(secret)
    answers = at_once(*[lambda s: mfa.confirm(s, user["id"], "s1", typed, now=T)] * 2)
    shown = [a for a in answers if isinstance(a, list)]
    assert len(shown) == 1 and [a for a in answers if not isinstance(a, list)] == ["AlreadySetUp"]
    assert len(_codes(user)) == 10
    with base.SessionLocal() as s:
        assert mfa.check(s, user["id"], shown[0][0], now=T) == mfa.BY_RECOVERY_CODE


def two_requests_for_new_recovery_codes_leave_ten(monkeypatch):
    """Asked for twice at the same moment: the account ends up with exactly
    ten codes - the ones the later request was shown."""
    user, _, _ = person()
    pause(monkeypatch, mfa, "_hash", 0.02)    # between removing the old codes and adding the new
    first, second = at_once(*[lambda s: mfa.new_recovery_codes(s, user["id"], now=LATER)] * 2)
    assert len(first) == len(second) == 10 and not set(first) & set(second)
    kept = {c.code_hash for c in _codes(user)}
    assert len(kept) == 10
    assert kept in ({mfa._hash(c.replace("-", "")) for c in first},
                    {mfa._hash(c.replace("-", "")) for c in second})


def a_reset_racing_a_confirmation_never_fails(monkeypatch):
    """An administrator resets the account while its owner is confirming a
    new authenticator: the reset waits for the confirmation, which holds the
    person's lock first - no request fails, the confirmation gets its codes
    and the reset stands (nothing is set up afterwards). The other order:
    a_confirmation_after_a_reset_finds_nothing_to_confirm."""
    user = make_user(None, "super_admin", two_step=False)
    with base.SessionLocal() as s:
        secret = mfa.begin(s, user["id"], "s1")
        s.commit()
    pause(monkeypatch, totp, "matching_step", 0.3)      # the confirmation, between read and write
    pause(monkeypatch, mfa, "reset", 0.1)               # the reset arrives during that pause
    typed = code(secret)
    confirmed, was_reset = at_once(lambda s: mfa.confirm(s, user["id"], "s1", typed, now=T),
                                   lambda s: mfa.reset(s, user["id"]))
    assert was_reset is True
    assert len(confirmed) == 10                         # (review FX27: the pauses force this order)
    with base.SessionLocal() as s:
        assert not mfa.is_set_up(s, user["id"])
        assert s.query(m.UserTotp).filter_by(user_id=user["id"]).count() == 0
    assert _codes(user) == []


def a_confirmation_after_a_reset_finds_nothing_to_confirm(monkeypatch):
    """The reset first, then the owner's confirmation: no secret waits any
    more (NotSetUp) and nothing is set up (review FX27 - the race above
    never ran this branch)."""
    user = make_user(None, "super_admin", two_step=False)
    with base.SessionLocal() as s:
        secret = mfa.begin(s, user["id"], "s1", now=T)
        s.commit()
    with base.SessionLocal() as s:
        assert mfa.reset(s, user["id"]) is True
        s.commit()
    with base.SessionLocal() as s:
        try:
            mfa.confirm(s, user["id"], "s1", code(secret), now=T)
        except mfa.NotSetUp:
            pass
        else:
            raise AssertionError("a reset secret was confirmed")
        assert not mfa.is_set_up(s, user["id"])


def _unfinished(user):
    with base.SessionLocal() as s:
        _, row = sessions.issue(s, user["id"], m.SessionApp.console,
                                stage=m.SessionStage.pending)
        s.commit()
        return row.id


def of_two_completions_of_one_sign_in_exactly_one_gets_a_session(monkeypatch):
    """A double submit of the right code must not start two sessions, the
    second ending the first as "signed in elsewhere"."""
    user = make_user(None, "super_admin", two_step=False)
    pending = _unfinished(user)
    pause(monkeypatch, sessions, "issue", 0.2)      # between checking the sign-in and ending it
    answers = at_once(*[lambda s: sessions.promote(s, pending)[1].id] * 2)
    assert sorted(a if a.startswith("Ended") else "session" for a in answers) == [
        "Ended:completed", "session"]
    with base.SessionLocal() as s:
        active = s.query(m.AuthSession).filter_by(user_id=user["id"],
                                                  stage=m.SessionStage.active).all()
        assert [row.revoked_at for row in active] == [None]


def a_burst_of_wrong_codes_on_one_sign_in_counts_its_tries_and_no_more(monkeypatch):
    user = make_user(None, "super_admin", two_step=False)
    pending = _unfinished(user)
    answers = at_once(*[lambda s: sessions.miss(s, pending, 5)] * 8)
    assert sorted(answers) == [False] * 4 + [True] * 4
    with base.SessionLocal() as s:
        row = s.get(m.AuthSession, pending)
        assert (row.mfa_failures, row.revoked_reason) == (5, sessions.TOO_MANY_CODES)


def a_lock_that_follows_another_lasts_longer_and_a_slow_guesser_is_locked_too(monkeypatch):
    """Review S1, on whatever database (the times are compared by the
    database): ten wrong codes lock for fifteen minutes, ten more within a
    day of that lock's end for an hour - and nine every sixteen minutes,
    never ten in a quarter of an hour, lock with the day's thirtieth."""
    def miss(user, secret, at):
        with base.SessionLocal() as s:
            try:
                mfa.check(s, user["id"], wrong(secret, at), now=at)
            except mfa.Refused as refused:
                s.commit()
                return refused
        raise AssertionError("a wrong code passed")

    user, secret, _ = person()
    start = T + timedelta(minutes=5)
    for n in range(9):
        assert type(miss(user, secret, start + timedelta(seconds=n))) is mfa.WrongCode
    first = miss(user, secret, start + timedelta(seconds=9))
    assert type(first) is mfa.Locked and first.until - start == timedelta(minutes=15, seconds=9)
    again = first.until + timedelta(hours=24, seconds=-10)      # the tenth: a second inside the day
    for n in range(9):
        assert type(miss(user, secret, again + timedelta(seconds=n))) is mfa.WrongCode
    second = miss(user, secret, again + timedelta(seconds=9))
    assert type(second) is mfa.Locked and second.until - again == timedelta(hours=1, seconds=9)

    slow, slow_secret, _ = person(session="s-slow")
    times = [start + timedelta(minutes=16 * burst, seconds=n) for burst in range(4) for n in range(9)]
    for at in times[:29]:
        assert type(miss(slow, slow_secret, at)) is mfa.WrongCode
    thirtieth = miss(slow, slow_secret, times[29])
    assert type(thirtieth) is mfa.Locked and thirtieth.until == times[29] + timedelta(minutes=15)
    assert (_row(slow).failed_day_count, _row(slow).lock_level) == (30, 1)


IN_TURN = (
    a_lock_that_follows_another_lasts_longer_and_a_slow_guesser_is_locked_too,
)

SIGN_INS_AT_ONCE = (
    of_two_completions_of_one_sign_in_exactly_one_gets_a_session,
    a_burst_of_wrong_codes_on_one_sign_in_counts_its_tries_and_no_more,
)

AT_ONCE = (
    a_reset_racing_a_confirmation_never_fails,
    a_confirmation_after_a_reset_finds_nothing_to_confirm,
    of_two_requests_with_one_code_exactly_one_signs_in,
    of_two_requests_with_one_recovery_code_exactly_one_signs_in,
    a_burst_of_wrong_codes_gets_ten_checks_not_one_more,
    two_sign_ins_beginning_at_the_same_moment_leave_one_waiting_secret,
    of_two_confirmations_at_the_same_moment_exactly_one_gets_the_codes,
    two_requests_for_new_recovery_codes_leave_ten,
)
