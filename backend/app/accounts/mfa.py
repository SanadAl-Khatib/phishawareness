"""Two-step sign-in: a person's authenticator app, their recovery codes, and
how many wrong codes are allowed (Phase 6b; decision "2FA"; Phase 6 Gate 1 Q6).

* Setting up: a secret WAITS (begin) for the one sign-in it was shown to,
  until that sign-in proves the app works by typing a code made from it
  (confirm). Only then is it the account's authenticator - and ten recovery
  codes are made: shown once, kept as SHA-256. Another unfinished sign-in to
  the same account is never shown a waiting secret, and cannot confirm it.
* Checking (check): the authenticator's code - each code ONCE: one
  conditional UPDATE moves last_used_step forward, so of two requests with
  one code exactly one wins - or an unused recovery code (one conditional
  UPDATE marks it used).
* Wrong codes: each is counted on the account - LOCK_AFTER of them within
  LOCK_WINDOW, or DAY_AFTER within DAY (a guesser who stays under the quick
  count - review S1), stop every check: a right code is then not even looked
  at. The first lock lasts LOCK_FOR[0]; one that follows the END of the last
  within LOCK_AGAIN lasts longer, up to LOCK_FOR[-1] each time - never for
  good: whoever holds a password must not be able to lock the owner out
  until an administrator steps in. A lock stops CHECKING; it never ends a
  running sign-in. A right code forgives nothing: the counts run out only
  with time. (How many tries one unfinished sign-in gets is the sessions'
  and the routes' business.)
* Everything runs in the caller's transaction with the person's row locked
  first (sessions.lock_person): a person's checks happen one at a time, so a
  burst of guesses gets LOCK_AFTER checks and not one more. The caller
  COMMITS a refusal before answering it - a counted miss must never be
  rolled back with the request.

The code arithmetic is app/accounts/totp.py's.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, case, delete, func, literal, or_, select, update
from sqlalchemy.orm import Session

from app.accounts import sessions, totp
from app.accounts.setup import ALPHABET, LENGTH  # recovery codes look like setup codes
from app.db import models as m
from app.timeutil import as_utc

TRIES_PER_SIGN_IN = 5                  # wrong codes one unfinished sign-in may see
LOCK_AFTER = 10                        # wrong codes ...
LOCK_WINDOW = timedelta(minutes=15)    # ... within this long ...
DAY_AFTER = 30                         # ... or this many ...
DAY = timedelta(hours=24)              # ... within this long - stop every check:
# for this long the first time, and one step longer each time a lock follows
# the END of the last one within LOCK_AGAIN (the last step repeats)
LOCK_FOR = (timedelta(minutes=15), timedelta(hours=1), timedelta(hours=4), timedelta(hours=24))
LOCK_AGAIN = timedelta(hours=24)
RECOVERY_CODES = 10

# how a check was passed
BY_APP = "authenticator"
BY_RECOVERY_CODE = "recovery_code"


class Refused(Exception):
    """The check did not pass."""


class NotSetUp(Refused):
    """The account has no confirmed authenticator (or, when confirming: no
    secret waiting for this sign-in)."""


class AlreadySetUp(Refused):
    """The account has an authenticator. Setting one up is for an account
    without - or, as a replacement, for its owner who is signed in and has
    just proved it (replace=True)."""


class WrongCode(Refused):
    """Not a code of this account that can still be used - counted."""


class Locked(Refused):
    """Too many wrong codes: nothing is checked until `until`. `just_now`:
    the code this check refused is the one that locked the account - the
    refusals that follow have checked nothing."""

    def __init__(self, until: datetime, *, just_now: bool = False):
        super().__init__("locked")
        self.until = until
        self.just_now = just_now


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _clocks(now: datetime | None) -> tuple[datetime, float | None]:
    """(the time for the record, the time for the code): `now` for both when
    given - else each module's own clock."""
    return (now if now is not None else _now()), (now.timestamp() if now is not None else None)


def _row(db: Session, user_id: str) -> m.UserTotp | None:
    return db.execute(select(m.UserTotp).where(m.UserTotp.user_id == user_id)
                      .execution_options(populate_existing=True)).scalar_one_or_none()


def _confirmed(row: m.UserTotp | None) -> bool:
    return row is not None and bool(row.secret)       # `secret` is set by confirm() only


def is_set_up(db: Session, user_id: str) -> bool:
    """Does the account have a confirmed authenticator?"""
    return _confirmed(_row(db, user_id))


# --- setting up ---------------------------------------------------------------
def begin(db: Session, user_id: str, session_id: str, *, replace: bool = False) -> str:
    """The secret for the person to add to their authenticator app, waiting
    for the sign-in `session_id`: the same one when that sign-in asks again
    (a reload), a NEW one when another sign-in asks - which ends the earlier
    sign-in's attempt. AlreadySetUp when the account has an authenticator,
    unless this is its owner's replacement (`replace`): a sign-in that was
    still at the set-up step when the owner finished theirs can change
    nothing. A confirmed authenticator keeps working until the new one is."""
    sessions.lock_person(db, user_id)
    row = _row(db, user_id)
    if _confirmed(row) and not replace:
        raise AlreadySetUp()
    if row is None:
        row = m.UserTotp(user_id=user_id)
        db.add(row)
    if not row.pending_secret or row.pending_session_id != session_id:
        row.pending_secret, row.pending_session_id = totp.new_secret(), session_id
    db.flush()
    return row.pending_secret


def confirm(db: Session, user_id: str, session_id: str, typed, *, replace: bool = False,
            now: datetime | None = None) -> list[str]:
    """The sign-in `session_id` proves its waiting secret works: from now on
    it is the account's authenticator (an earlier one, its recovery codes and
    its count of wrong codes are gone), and the code just typed is used up.
    Returns the ten new recovery codes - the only time they exist in the
    clear. AlreadySetUp: as begin(); NotSetUp: no secret waits for this
    sign-in; WrongCode: not its code (not counted here - the caller counts
    the sign-in's tries)."""
    sessions.lock_person(db, user_id)
    when, at = _clocks(now)
    row = _row(db, user_id)
    if _confirmed(row) and not replace:
        raise AlreadySetUp()
    if row is None or not row.pending_secret or row.pending_session_id != session_id:
        raise NotSetUp()
    step = totp.matching_step(row.pending_secret, typed, now=at)
    if step is None:
        raise WrongCode()
    row.secret, row.confirmed_at, row.last_used_step = row.pending_secret, when, step
    row.pending_secret = row.pending_session_id = None
    row.failed_count, row.failed_since, row.failed_day_count, row.failed_day_since = 0, None, 0, None
    row.locked_until, row.lock_level = None, 0
    codes = _replace_recovery_codes(db, user_id, when)
    db.flush()
    return codes


# --- checking -----------------------------------------------------------------
def check(db: Session, user_id: str, typed, *, recovery: bool = True,
          now: datetime | None = None) -> str:
    """Is `typed` the account's code right now? BY_APP or BY_RECOVERY_CODE -
    and that code is used up. Otherwise Refused: NotSetUp, Locked (nothing
    was looked at) or WrongCode (counted; Locked when this one made the
    count full). The caller commits either way. `recovery=False`: only the
    authenticator's code counts - a recovery code is for getting in, and
    one typed here is wrong and stays unused."""
    sessions.lock_person(db, user_id)
    when, at = _clocks(now)
    row = _row(db, user_id)
    if not _confirmed(row):
        raise NotSetUp()
    if row.locked_until is not None and as_utc(row.locked_until) > when:
        raise Locked(as_utc(row.locked_until))
    step = totp.matching_step(row.secret, typed, now=at)
    if step is not None and _use_step(db, row.id, step):
        return BY_APP
    code = recovery_code(typed) if recovery else None
    if code is not None and _use_recovery_code(db, user_id, code, when):
        return BY_RECOVERY_CODE
    until = _count_miss(db, row.id, when)
    raise Locked(until, just_now=True) if until is not None else WrongCode()


def _use_step(db: Session, row_id: str, step: int) -> bool:
    """Each code once, and never an earlier one after a later one: the step
    is taken only if it is past the last one used - in ONE statement, so two
    requests with the same code cannot both take it."""
    taken = db.execute(
        update(m.UserTotp)
        .where(m.UserTotp.id == row_id,
               or_(m.UserTotp.last_used_step.is_(None), m.UserTotp.last_used_step < step))
        .values(last_used_step=step).execution_options(synchronize_session=False))
    return taken.rowcount == 1


def _stamp(value: datetime):
    return literal(value, type_=m.UserTotp.failed_since.type)


def _count_miss(db: Session, row_id: str, when: datetime) -> datetime | None:
    """One more wrong code, in ONE statement. It is counted twice: the quick
    count starts again when its first is LOCK_WINDOW old, the day's when its
    first is DAY old. When the quick count is full - or the day's, and then
    with every further one of that day - checking is locked: for LOCK_FOR[0],
    or one step longer than the last lock when that one ended less than
    LOCK_AGAIN ago. Returns the lock's end if the account is now locked."""
    t = m.UserTotp
    fresh = or_(t.failed_since.is_(None), t.failed_since <= when - LOCK_WINDOW)
    count = case((fresh, 1), else_=t.failed_count + 1)
    new_day = or_(t.failed_day_since.is_(None), t.failed_day_since <= when - DAY)
    day = case((new_day, 1), else_=t.failed_day_count + 1)
    full = or_(count >= LOCK_AFTER, day >= DAY_AFTER)
    level = case((t.locked_until > when - LOCK_AGAIN, t.lock_level + 1), else_=1)
    steps = [(and_(full, level == n), _stamp(when + lasts))
             for n, lasts in enumerate(LOCK_FOR[:-1], 1)]
    db.execute(update(t).where(t.id == row_id).values(
        failed_count=count,
        failed_since=case((fresh, _stamp(when)), else_=t.failed_since),
        failed_day_count=day,
        failed_day_since=case((new_day, _stamp(when)), else_=t.failed_day_since),
        locked_until=case(*steps, (full, _stamp(when + LOCK_FOR[-1])), else_=t.locked_until),
        lock_level=case((full, level), else_=t.lock_level),
    ).execution_options(synchronize_session=False))
    until = db.execute(select(t.locked_until).where(t.id == row_id)).scalar()
    return as_utc(until) if until is not None and as_utc(until) > when else None


# --- recovery codes -----------------------------------------------------------
def recovery_code(typed) -> str | None:
    """What was typed as a recovery code - without spaces or dashes, in
    capitals - or None when it cannot be one."""
    if not isinstance(typed, str) or len(typed) > 64:
        return None
    code = "".join(typed.split()).replace("-", "").upper()
    return code if len(code) == LENGTH and all(c in ALPHABET for c in code) else None


def _hash(code: str) -> str:
    return hashlib.sha256(code.encode("ascii")).hexdigest()


def _shown(code: str) -> str:
    return "-".join(code[i:i + 4] for i in range(0, LENGTH, 4))


def _use_recovery_code(db: Session, user_id: str, code: str, when: datetime) -> bool:
    taken = db.execute(
        update(m.RecoveryCode)
        .where(m.RecoveryCode.user_id == user_id, m.RecoveryCode.code_hash == _hash(code),
               m.RecoveryCode.used_at.is_(None))
        .values(used_at=when).execution_options(synchronize_session=False))
    return taken.rowcount == 1


def _replace_recovery_codes(db: Session, user_id: str, when: datetime) -> list[str]:
    db.execute(delete(m.RecoveryCode).where(m.RecoveryCode.user_id == user_id)
               .execution_options(synchronize_session=False))
    codes = ["".join(secrets.choice(ALPHABET) for _ in range(LENGTH))
             for _ in range(RECOVERY_CODES)]
    db.add_all(m.RecoveryCode(user_id=user_id, code_hash=_hash(code), created_at=when)
               for code in codes)
    return [_shown(code) for code in codes]


def new_recovery_codes(db: Session, user_id: str, *, now: datetime | None = None) -> list[str]:
    """Ten new recovery codes for an account with an authenticator; the
    earlier ones - used or not - stop working. Returned as shown, once."""
    sessions.lock_person(db, user_id)
    if not is_set_up(db, user_id):
        raise NotSetUp()
    codes = _replace_recovery_codes(db, user_id, _clocks(now)[0])
    db.flush()
    return codes


def recovery_codes_left(db: Session, user_id: str) -> int:
    return db.execute(select(func.count(m.RecoveryCode.id)).where(
        m.RecoveryCode.user_id == user_id, m.RecoveryCode.used_at.is_(None))).scalar()


# --- reset --------------------------------------------------------------------
def reset(db: Session, user_id: str) -> bool:
    """Two-step sign-in is to be set up again: the authenticator (with a
    waiting secret and the count of wrong codes) and every recovery code go.
    False if there was nothing to remove."""
    sessions.lock_person(db, user_id)
    db.execute(delete(m.RecoveryCode).where(m.RecoveryCode.user_id == user_id)
               .execution_options(synchronize_session=False))
    gone = db.execute(delete(m.UserTotp).where(m.UserTotp.user_id == user_id)
                      .execution_options(synchronize_session=False))
    return gone.rowcount == 1
