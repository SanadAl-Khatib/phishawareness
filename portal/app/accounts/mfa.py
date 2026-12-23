# A deliberate copy of backend/app/accounts/mfa.py - test_two_step_copy.py keeps the two the same.
"""Two-step sign-in: a person's authenticator app, their recovery codes, and
how many wrong codes are allowed (Phase 6b; decision "2FA"; Phase 6 Gate 1 Q6).

* Setting up: a secret WAITS (begin) for the one sign-in it was shown to,
  until that sign-in proves the app works by typing a code made from it
  (confirm). Only then is it the account's authenticator - and ten recovery
  codes are made: shown once, kept as SHA-256. Another unfinished sign-in to
  the same account is never shown a waiting secret, and cannot confirm it.
  A secret waits WAITS_FOR at most and takes TRIES_PER_SIGN_IN wrong codes -
  then it is gone - and cancel() drops it at once (review S2): whoever holds
  a session later cannot guess at it for hours. A guess at it is no guess at
  the account's code: the account's count is not touched.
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
  first (sessions.lock_subject): a person's checks happen one at a time, so a
  burst of guesses gets LOCK_AFTER checks and not one more. The caller
  COMMITS a refusal before answering it - a counted miss must never be
  rolled back with the request.
* An authenticator's key this server cannot read (saved under an encryption
  key it no longer has) is still one: the account is set up, a reset removes
  it, and a recovery code signs in - they are hashes. Only its own codes
  cannot be checked (Unreadable). So the two keys are left out of the row's
  load, each read only where it is wanted. A key that WAITS and cannot be
  read is no longer waiting: the next ask makes a new one.

The code arithmetic is app/accounts/totp.py's.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, case, delete, func, literal, or_, select, update
from sqlalchemy.orm import Session, defer

from app import models as m
from app import sessions
from app.accounts import totp
from app.crypto import CryptoError
from app.timeutil import AHEAD, as_utc

# recovery codes look like the backend's setup codes
ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"   # 32 symbols: no 0/O, no 1/I
LENGTH = 16                                     # 80 bits, shown as XXXX-XXXX-XXXX-XXXX
TRIES_PER_SIGN_IN = 5                  # wrong codes one unfinished sign-in - or waiting secret - may see
WAITS_FOR = sessions.ENROL_FOR         # how long a secret waits for its first code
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
    """Not a code of this account that can still be used - counted. When
    confirming: `left` wrong codes more are taken for the waiting secret (0:
    it is gone)."""

    def __init__(self, left: int | None = None):
        super().__init__("wrong code")
        self.left = left


class Locked(Refused):
    """Too many wrong codes: nothing is checked until `until`. `just_now`:
    the code this check refused is the one that locked the account - the
    refusals that follow have checked nothing."""

    def __init__(self, until: datetime, *, just_now: bool = False):
        super().__init__("locked")
        self.until = until
        self.just_now = just_now


class Unreadable(Exception):
    """The account's authenticator key cannot be read on this server, so its
    code was not checked - no Refused: nothing was counted, there is nothing
    to commit. main.py answers it, wherever a code is asked for. `why`: the
    CryptoError's own words (they name a setting, never a value)."""

    def __init__(self, user_id: str, why: str):
        super().__init__(why)
        self.user_id = user_id
        self.why = why


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _clocks(now: datetime | None) -> tuple[datetime, float | None]:
    """(the time for the record, the time for the code): `now` for both when
    given - else each module's own clock."""
    return (now if now is not None else _now()), (now.timestamp() if now is not None else None)


def _row(db: Session, user_id: str) -> m.PortalUserTotp | None:
    return db.execute(select(m.PortalUserTotp).where(m.PortalUserTotp.user_id == user_id)
                      .options(defer(m.PortalUserTotp.secret), defer(m.PortalUserTotp.pending_secret))
                      .execution_options(populate_existing=True)).scalar_one_or_none()


def is_set_up(db: Session, user_id: str) -> bool:
    """Does the account have a confirmed authenticator? The ONE definition
    of "set up" - lists ask set_up_ids (review C4)."""
    return user_id in set_up_ids(db, [user_id])


def set_up_ids(db: Session, user_ids) -> set[str]:
    """Which of these accounts have a confirmed authenticator (is_set_up, for
    a list in one query). `secret` is set by confirm() only - and the column
    is asked, never the key: whether this server can read it is another
    question (N3760)."""
    return set(db.execute(select(m.PortalUserTotp.user_id).where(
        m.PortalUserTotp.user_id.in_(list(user_ids)), m.PortalUserTotp.secret.isnot(None))).scalars())


# --- setting up ---------------------------------------------------------------
def _expired(row: m.PortalUserTotp, when: datetime) -> bool:
    """Has the waiting secret waited WAITS_FOR? (One without a start was
    shown before the upgrade that gave it one: it waits no longer.)"""
    return row.pending_since is None or as_utc(row.pending_since) <= when - WAITS_FOR


def _waiting(row: m.PortalUserTotp | None, session_id: str, when: datetime) -> bool:
    """Does a secret wait for the sign-in (or session) `session_id`? One
    this server cannot read waits for nobody."""
    if row is None or row.pending_session_id != session_id or _expired(row, when):
        return False
    try:
        return bool(row.pending_secret)
    except CryptoError:
        return False


def _drop_waiting(row: m.PortalUserTotp) -> None:
    row.pending_secret = row.pending_session_id = row.pending_since = None
    row.pending_misses = 0


def begin(db: Session, user_id: str, session_id: str, *, replace: bool = False,
          now: datetime | None = None) -> str:
    """The secret for the person to add to their authenticator app, waiting
    for the sign-in `session_id`: the same one when that sign-in asks again
    (a reload) while it waits, a NEW one - with all its tries and WAITS_FOR
    again - when another sign-in asks, which ends the earlier sign-in's
    attempt, or once it has waited WAITS_FOR. AlreadySetUp when the account
    has an authenticator, unless this is its owner's replacement
    (`replace`): a sign-in that was still at the set-up step when the owner
    finished theirs can change nothing. A confirmed authenticator keeps
    working until the new one is."""
    sessions.lock_subject(db, sessions.EMPLOYEE, user_id)
    when = _clocks(now)[0]
    row = _row(db, user_id)
    if not replace and is_set_up(db, user_id):
        raise AlreadySetUp()
    if row is None:
        row = m.PortalUserTotp(user_id=user_id)
        db.add(row)
    if not _waiting(row, session_id, when):
        row.pending_secret, row.pending_session_id = totp.new_secret(), session_id
        row.pending_since, row.pending_misses = when, 0
    db.flush()
    return row.pending_secret


def waits_until(db: Session, user_id: str) -> datetime | None:
    """Until when the account's secret waits for its first code (None: none
    waits)."""
    row = _row(db, user_id)
    if row is None or row.pending_since is None:       # (set and cleared with the secret)
        return None
    return as_utc(row.pending_since) + WAITS_FOR


def cancel(db: Session, user_id: str, session_id: str) -> None:
    """The sign-in (or session) `session_id` gives its waiting secret up:
    nobody can confirm it any more. A secret that waits for another one
    stays."""
    sessions.lock_subject(db, sessions.EMPLOYEE, user_id)
    row = _row(db, user_id)
    if row is not None and row.pending_session_id == session_id:    # (set and cleared with the secret)
        _drop_waiting(row)
        db.flush()


def confirm(db: Session, user_id: str, session_id: str, typed, *, replace: bool = False,
            now: datetime | None = None) -> list[str]:
    """The sign-in `session_id` proves its waiting secret works: from now on
    it is the account's authenticator (an earlier one, its recovery codes and
    its count of wrong codes are gone), and the code just typed is used up.
    Returns the ten new recovery codes - the only time they exist in the
    clear. AlreadySetUp: as begin(); NotSetUp: no secret waits for this
    sign-in (any more - one whose time is up is dropped); WrongCode: not its
    code - counted on the waiting secret, never on the account (a sign-in's
    own tries are its caller's), with how many more it takes: after the
    last, it is gone. The caller commits either way."""
    sessions.lock_subject(db, sessions.EMPLOYEE, user_id)
    when, at = _clocks(now)
    row = _row(db, user_id)
    if not replace and is_set_up(db, user_id):
        raise AlreadySetUp()
    if row is not None and row.pending_session_id is not None and _expired(row, when):
        _drop_waiting(row)                  # its time is up: it is nobody's to confirm
        db.flush()
    if not _waiting(row, session_id, when):
        raise NotSetUp()
    step = totp.matching_step(row.pending_secret, typed, now=at)
    if step is None:
        row.pending_misses += 1
        left = max(TRIES_PER_SIGN_IN - row.pending_misses, 0)
        if not left:
            _drop_waiting(row)
        db.flush()
        raise WrongCode(left)
    row.secret, row.confirmed_at, row.last_used_step = row.pending_secret, when, step
    _drop_waiting(row)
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
    one typed here is wrong and stays unused. Unreadable: the key does not
    open here and what was typed is no recovery code - nothing is counted."""
    sessions.lock_subject(db, sessions.EMPLOYEE, user_id)
    when, at = _clocks(now)
    row = _row(db, user_id)
    if row is None or not is_set_up(db, user_id):
        raise NotSetUp()
    if _forget_what_is_ahead(row, when):
        db.flush()
    if row.locked_until is not None and as_utc(row.locked_until) > when:
        raise Locked(as_utc(row.locked_until))
    code = recovery_code(typed) if recovery else None
    try:
        step = totp.matching_step(row.secret, typed, now=at)
    except CryptoError as unreadable:
        if code is None:
            raise Unreadable(user_id, str(unreadable)) from None
        step = None
    if step is not None and _use_step(db, row.id, step):
        return BY_APP
    if code is not None and _use_recovery_code(db, user_id, code, when):
        return BY_RECOVERY_CODE
    until = _count_miss(db, row.id, when)
    raise Locked(until, just_now=True) if until is not None else WrongCode()


def _forget_what_is_ahead(row, when: datetime) -> bool:
    """A count that begins later than now was written while this server's clock was ahead - when every code of
    the app is wrong (N3880) -, and so was the lock it led to, or one that ends later than the longest made
    now. They end with that clock: the lock would hold on its day, and until then each wrong code lock again.
    True when there was one."""
    def later(at, than) -> bool:
        return at is not None and as_utc(at) > than + AHEAD
    quick, daily = later(row.failed_since, when), later(row.failed_day_since, when)
    lock = row.locked_until is not None and (quick or later(row.locked_until, when + LOCK_FOR[-1]))
    if lock:
        row.locked_until, row.lock_level = None, 0
    if quick:
        row.failed_count, row.failed_since = 0, None
    if daily:
        row.failed_day_count, row.failed_day_since = 0, None
    return lock or quick or daily


def _use_step(db: Session, row_id: str, step: int) -> bool:
    """Each code once, and never an earlier one after a later one: the step
    is taken only if it is past the last one used - in ONE statement, so two
    requests with the same code cannot both take it."""
    taken = db.execute(
        update(m.PortalUserTotp)
        .where(m.PortalUserTotp.id == row_id,
               or_(m.PortalUserTotp.last_used_step.is_(None), m.PortalUserTotp.last_used_step < step))
        .values(last_used_step=step).execution_options(synchronize_session=False))
    return taken.rowcount == 1


def _stamp(value: datetime):
    return literal(value, type_=m.PortalUserTotp.failed_since.type)


def _count_miss(db: Session, row_id: str, when: datetime) -> datetime | None:
    """One more wrong code, in ONE statement. It is counted twice: the quick
    count starts again when its first is LOCK_WINDOW old, the day's when its
    first is DAY old. When the quick count is full - or the day's, and then
    with every further one of that day - checking is locked: for LOCK_FOR[0],
    or one step longer than the last lock when that one ended less than
    LOCK_AGAIN ago. Returns the lock's end if the account is now locked."""
    t = m.PortalUserTotp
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
        update(m.PortalRecoveryCode)
        .where(m.PortalRecoveryCode.user_id == user_id, m.PortalRecoveryCode.code_hash == _hash(code),
               m.PortalRecoveryCode.used_at.is_(None))
        .values(used_at=when).execution_options(synchronize_session=False))
    return taken.rowcount == 1


def _replace_recovery_codes(db: Session, user_id: str, when: datetime) -> list[str]:
    db.execute(delete(m.PortalRecoveryCode).where(m.PortalRecoveryCode.user_id == user_id)
               .execution_options(synchronize_session=False))
    codes = ["".join(secrets.choice(ALPHABET) for _ in range(LENGTH))
             for _ in range(RECOVERY_CODES)]
    db.add_all(m.PortalRecoveryCode(user_id=user_id, code_hash=_hash(code), created_at=when)
               for code in codes)
    return [_shown(code) for code in codes]


def new_recovery_codes(db: Session, user_id: str, *, now: datetime | None = None) -> list[str]:
    """Ten new recovery codes for an account with an authenticator; the
    earlier ones - used or not - stop working. Returned as shown, once."""
    sessions.lock_subject(db, sessions.EMPLOYEE, user_id)
    if not is_set_up(db, user_id):
        raise NotSetUp()
    codes = _replace_recovery_codes(db, user_id, _clocks(now)[0])
    db.flush()
    return codes


def recovery_codes_left(db: Session, user_id: str) -> int:
    return db.execute(select(func.count(m.PortalRecoveryCode.id)).where(
        m.PortalRecoveryCode.user_id == user_id, m.PortalRecoveryCode.used_at.is_(None))).scalar()


# --- reset --------------------------------------------------------------------
def reset(db: Session, user_id: str) -> bool:
    """Two-step sign-in is to be set up again: the authenticator (with a
    waiting secret and the count of wrong codes) and every recovery code go.
    False if there was nothing to remove."""
    sessions.lock_subject(db, sessions.EMPLOYEE, user_id)
    db.execute(delete(m.PortalRecoveryCode).where(m.PortalRecoveryCode.user_id == user_id)
               .execution_options(synchronize_session=False))
    gone = db.execute(delete(m.PortalUserTotp).where(m.PortalUserTotp.user_id == user_id)
                      .execution_options(synchronize_session=False))
    return gone.rowcount == 1
