"""First-run setup and super-administrator recovery (Phase 5b-1, audit N6;
decisions C and H; Gate 1 Q5).

While no ACTIVE super administrator exists, every start of the server prints a
new one-time SETUP CODE on the server console - stdout only, never the
application log (logs may be shipped elsewhere). Whoever can read the server
console enters it in the console with the super administrator's email
address: that creates the account (invited) and emails a setup link (24 h);
setting a password through the link confirms the address, activates the
account and closes setup for good.

`python -m app.admin_recovery`, run on the server, prints a RECOVERY CODE
(1 hour) for a super administrator who lost their mailbox: the same screen
with a NEW address; when that account is activated, the previous super
administrator is disabled (there is one super administrator). A setup link
works only while setup or its recovery is still open, and a recovery's link
ends with its code: once a recovery has ended (expired, or `--cancel`), the
replacement it invited is removed and can take over nothing (review SEC-M1).

Only the SHA-256 of a code is stored (80 random bits, so a hash is enough).
Wrong codes are counted and every WARN_EVERY-th is logged, but the code stays
valid: 80 random bits cannot be guessed at the rate the login budget allows,
while replacing or ending it after misses let anyone who can reach the server
keep cancelling a setup or a recovery (review FA-L3, SEC-L2). Input that
cannot be a code at all is refused without counting.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import sys
from datetime import datetime, timedelta, timezone

from sqlalchemy import text, update
from sqlalchemy.orm import Session

from app.config import settings
from app.db import models as m
from app.logging_config import get_logger
from app.timeutil import as_utc

log = get_logger(__name__)

ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"   # 32 symbols: no 0/O, no 1/I
LENGTH = 16                                     # 80 bits, shown as XXXX-XXXX-XXXX-XXXX
WARN_EVERY = 10                                 # wrong codes between two log lines
RECOVERY_HOURS = 1
ROW = m.SETUP_CODE_ROW
SETUP_LOCK_KEY = 7_154_302_982           # next to app.db.migrate's: "setup code"


class SetupClosed(Exception):
    """No setup or recovery is open: the route answers as if it did not exist."""


class WrongCode(Exception):
    """The code does not match (the miss has been counted)."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _normalise(text) -> str | None:
    """What the person typed, without spaces or dashes, in capitals - or None
    if it cannot be a code at all."""
    if not isinstance(text, str) or len(text) > 64:
        return None
    code = "".join(text.split()).replace("-", "").upper()
    return code if len(code) == LENGTH and all(c in ALPHABET for c in code) else None


def _hash(code: str) -> str:
    return hashlib.sha256(code.encode("ascii")).hexdigest()


def _display(code: str) -> str:
    return "-".join(code[i:i + 4] for i in range(0, LENGTH, 4))


def has_active_super_admin(db: Session) -> bool:
    return db.query(m.User.id).filter(m.User.role == m.UserRole.super_admin,
                                      m.User.status == m.UserStatus.active).first() is not None


def open_code(db: Session, now: datetime | None = None) -> m.SetupCode | None:
    """The code setup accepts right now, if any."""
    row = db.get(m.SetupCode, ROW)
    if row is None:
        return None
    if row.purpose == m.SetupPurpose.first_run:
        return None if has_active_super_admin(db) else row
    return row if row.expires_at and as_utc(row.expires_at) > (now or _now()) else None


def pending_super_admins(db: Session) -> list[m.User]:
    """Super administrators invited by a setup or recovery, not set up yet."""
    return (db.query(m.User).filter(m.User.role == m.UserRole.super_admin,
                                    m.User.status == m.UserStatus.invited)
            .order_by(m.User.email).all())


def end_recovery(db: Session, *, reason: str, actor: str) -> list[str]:
    """End a recovery in the caller's transaction: its code goes, and so does
    the replacement it invited (with its setup link) - an ended recovery can
    replace nobody later. Returns the removed addresses."""
    row = db.get(m.SetupCode, ROW)
    was_recovery = row is not None and row.purpose == m.SetupPurpose.recovery
    if row is not None:
        db.delete(row)
    pending = pending_super_admins(db)
    removed = [u.email for u in pending]
    for user in pending:
        db.delete(user)                  # its links go with it
    if was_recovery or removed:
        db.add(m.AuditLog(tenant_id=None, actor=actor, action="recovery_ended",
                          detail={"reason": reason, "removed": removed}))
    return removed


def is_needed(db: Session) -> bool:
    """Should the console show the setup screen?"""
    return not has_active_super_admin(db) or open_code(db) is not None


def issue(db: Session, purpose: m.SetupPurpose, now: datetime | None = None) -> str:
    """A new code (replacing any other) in the caller's transaction; returns
    it for announce() - it is never stored or logged."""
    now = now or _now()
    if db.get_bind().dialect.name == "postgresql":
        # one process at a time (until the caller's transaction ends): two
        # servers starting together both inserted the one row and the second
        # start crashed (review DB-L10)
        db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": SETUP_LOCK_KEY})
    code = "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))
    old = db.get(m.SetupCode, ROW)
    if old is not None:
        db.delete(old)
        db.flush()
    db.add(m.SetupCode(
        id=ROW, purpose=purpose, code_hash=_hash(code), created_at=now, failed_attempts=0,
        expires_at=now + timedelta(hours=RECOVERY_HOURS)
        if purpose == m.SetupPurpose.recovery else None))
    db.flush()
    return _display(code)


def announce(code: str, purpose: m.SetupPurpose) -> bool:
    """Print the code on the server console (stdout), never into the log.
    False when this process has no console (a service, pythonw): the log then
    says so - without the code (review SF-L3)."""
    if sys.stdout is None:
        log.error("the %s code could not be printed: this server process has no console "
                  "(stdout) - start it from a console, or where its output is kept, to see it",
                  "recovery" if purpose == m.SetupPurpose.recovery else "setup")
        return False
    console = settings.CONSOLE_URL
    if purpose == m.SetupPurpose.recovery:
        lines = ["PhishAwareness - super administrator RECOVERY",
                 f"Recovery code:  {code}   (valid for {RECOVERY_HOURS} hour)",
                 f"Open {console} and enter it with the NEW administrator's email",
                 "address. When that account is set up, the current super",
                 "administrator is disabled. Keep this code private."]
    else:
        lines = ["PhishAwareness - first-run setup",
                 f"Setup code:  {code}",
                 f"Open {console} and enter it with the email address of the",
                 "super administrator. It works until that account is set up;",
                 "every restart prints a new one. Keep this code private."]
    rule = "=" * 70
    print("\n".join(["", rule, *(" " + line for line in lines), rule, ""]), file=sys.stdout,
          flush=True)
    return True


def on_startup() -> None:
    """At every start: a new first-run code while no super administrator is
    active; otherwise end an expired recovery (and remove a stale code or a
    replacement left without an open recovery)."""
    from app.db.base import SessionLocal
    with SessionLocal() as db:
        if not has_active_super_admin(db):
            code = issue(db, m.SetupPurpose.first_run)
            db.commit()
            if announce(code, m.SetupPurpose.first_run):
                log.warning("no super administrator yet: the setup code is printed on the "
                            "server console")
            return
        row = db.get(m.SetupCode, ROW)
        if open_code(db) is None and (row is not None or pending_super_admins(db)):
            end_recovery(db, reason="expired", actor="system")
            db.commit()


def check(db: Session, typed, now: datetime | None = None) -> m.SetupCode:
    """The open code if `typed` matches it. A wrong code is counted (and
    committed: the request then fails) and every WARN_EVERY-th is logged - the
    code stays valid. Input that cannot be a code is refused uncounted."""
    now = now or _now()
    row = open_code(db, now)
    if row is None:
        raise SetupClosed()
    given = _normalise(typed)
    if given is None:
        raise WrongCode()                # not a code at all: nothing to count
    if hmac.compare_digest(_hash(given), row.code_hash):
        return row
    db.execute(update(m.SetupCode).where(m.SetupCode.id == ROW)
               .values(failed_attempts=m.SetupCode.failed_attempts + 1))
    db.refresh(row)
    db.commit()
    if row.failed_attempts % WARN_EVERY == 0:
        kind = "setup" if row.purpose == m.SetupPurpose.first_run else "recovery"
        log.warning("%d wrong %s codes so far - the code stays valid (80 random bits; the "
                    "attempts are rate-limited per address)", row.failed_attempts, kind)
    raise WrongCode()


def close(db: Session) -> None:
    """The super administrator is active: no code is accepted any more (in the
    caller's transaction)."""
    row = db.get(m.SetupCode, ROW)
    if row is not None:
        db.delete(row)
