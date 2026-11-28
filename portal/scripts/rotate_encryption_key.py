"""
Re-encrypt the portal's stored secrets under the current PORTAL_ENCRYPTION_KEY
(audit H16).

    1. Generate a new key:
         python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    2. Set PORTAL_ENCRYPTION_KEY=<new key> and PORTAL_ENCRYPTION_OLD_KEYS=<previous
       key> (portal/.env or the environment) and restart: secrets stay readable.
    3. From portal/:  python scripts/rotate_encryption_key.py --backup
    4. Remove PORTAL_ENCRYPTION_OLD_KEYS and restart.

All or nothing: the secrets are re-encrypted and then every one is checked
with PORTAL_ENCRYPTION_KEY ALONE, in one transaction - if any does not open
(or opens with none of the configured keys), nothing is changed.

--backup first copies a SQLite database file beside it (SQLite's online
backup API), removes the copy once every secret is moved and checked - even
when compacting the file then fails: the copy holds them all under the old
key - and keeps - and names - it after a failure that changed nothing.
backend/scripts/make_local_secrets.py runs it that way when it gives an
install its own key (Phase 5d). Copies taken earlier still hold the secrets
under the previous key: they are named at the end so they can be deleted.

Exit status: 0 = done; 1 = nothing was changed (the message says why);
75 = every secret moved and checked, but the file could not be compacted -
the old encrypted values may still be in its free space until a run does.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.crypto import CryptoError, reencrypt_all, unreadable  # noqa: E402
from app.db import engine  # noqa: E402

# exit status: moved and checked, the file not compacted (re-review RR2) - EX_TEMPFAIL ("try
# again later"); not 3, which a Windows C runtime abort() may exit with (final review L1)
NOT_COMPACTED = 75
CHECKPOINT_WAIT_MS = 5000   # a reader keeping the -wal seldom lets go within seconds (final review)

# not __doc__: python -OO strips docstrings
_DESCRIPTION = (
    "Re-encrypt the portal's stored secrets under the current "
    'PORTAL_ENCRYPTION_KEY (audit H16).'
)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=_DESCRIPTION)
    p.add_argument("--backup", action="store_true",
                   help="copy a SQLite database file first; the copy is removed once every "
                        "secret is moved and checked, and kept after a failure that changed "
                        "nothing")
    return p


def _sqlite_file(eng) -> Path | None:
    if eng.dialect.name != "sqlite":
        return None
    name = eng.url.database
    if not name or name == ":memory:" or name.startswith("file:"):
        return None
    return Path(name)


def _copy_sqlite(path: Path, dest: Path) -> None:
    """A consistent copy (the online backup API), written to a temporary
    file and moved into place only when complete."""
    tmp = dest.with_name(dest.name + ".tmp")
    leftovers = (tmp, tmp.with_name(tmp.name + "-journal"))
    for leftover in leftovers:
        leftover.unlink(missing_ok=True)
    src = sqlite3.connect(path)
    try:
        # every connection sets secure_delete (B1, N650) - though a copy deletes
        # nothing: the backup copies the pages as they are, free space and all
        src.execute("PRAGMA secure_delete=ON")
        dst = sqlite3.connect(tmp)
        try:
            dst.execute("PRAGMA secure_delete=ON")
            src.backup(dst)
        finally:
            dst.close()
        with open(tmp, "rb+") as fh:
            os.fsync(fh.fileno())
        os.replace(tmp, dest)
    except BaseException:
        for leftover in leftovers:          # a half-written copy holds the secrets too (SEC-F5)
            leftover.unlink(missing_ok=True)
        raise
    finally:
        src.close()


def _rekey() -> int:
    """Re-encrypt, then check every secret with the new key alone - one
    transaction, undone by the CryptoError if anything is left behind."""
    with Session(engine) as db, db.begin():
        n = reencrypt_all(db)
        left = unreadable(db)
        if left:
            raise CryptoError("these stored secrets would not open with PORTAL_ENCRYPTION_KEY "
                              "alone: " + ", ".join(left) + "; nothing was changed")
    return n


class _StillRead(Exception):
    """Another connection's open read transaction kept the -wal from being emptied."""


def _compact() -> None:
    """SQLite keeps replaced and deleted values in free pages and in the -wal
    until the file is rewritten - a copy of the .db would still give them up
    to the old key (review SEC-F1). VACUUM rewrites the file; the TRUNCATE
    checkpoint empties the -wal - or, when another connection's open read
    transaction prevents that, says so in its result row instead of raising
    (re-review RR3). The portal's database keeps a rollback journal today (no
    -wal: the checkpoint does nothing) - this holds if it ever moves to WAL.
    The checkpoint waits CHECKPOINT_WAIT_MS, not the engine's 30 s: the next
    launch tries again anyway."""
    engine.dispose()
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.exec_driver_sql("VACUUM")
        conn.exec_driver_sql(f"PRAGMA busy_timeout = {CHECKPOINT_WAIT_MS}")
        busy, _, _ = conn.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)").one()
    engine.dispose()
    if busy:
        raise _StillRead("another program is reading the database")


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    path = _sqlite_file(engine)
    if path is not None and not path.exists():
        print(f"no database yet at {path} - nothing to re-encrypt")
        return 0
    backup = None
    if args.backup:
        if path is None:
            print("no copy taken: the database is not a SQLite file - back it up yourself first")
        else:
            backup = path.with_name(
                f"{path.name}.pre-rotation-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}.bak")
            _copy_sqlite(path, backup)
    try:
        n = _rekey()
    except Exception as e:
        if backup is not None:
            print(f"the copy taken before is kept: {backup}", file=sys.stderr)
        if isinstance(e, CryptoError):
            print(f"error: {e}", file=sys.stderr)
            return 1
        raise
    print(f"re-encrypted {n} stored secret(s) under the current PORTAL_ENCRYPTION_KEY")
    compacted = True
    if path is not None:
        try:
            _compact()
        except Exception as e:  # noqa: BLE001 - reported (exit 3); the next run compacts again
            compacted = False
            why = str(e) if isinstance(e, _StillRead) else type(e).__name__
            print(f"the database could not be compacted ({why}): the old encrypted values may "
                  "still be in its free space - run this again", file=sys.stderr)
    # the secrets are moved and checked: the copy goes even then - it holds every one
    # of them under the old key, worse than what free pages may keep (re-review RR2)
    if backup is not None:
        try:
            backup.unlink()
            print("every stored secret opens with the new key; removed the copy taken before")
        except OSError as e:
            print(f"every stored secret opens with the new key, but the copy {backup.name} could "
                  f"not be removed ({e}) - delete it by hand: it holds them under the old key")
    if path is not None:
        older = sorted(p.name for p in path.parent.glob(f"{path.name}.*bak*") if p != backup)
        if older:
            print("older copies beside the database may still hold its secrets under a previous "
                  "key - delete them once you no longer need them: " + ", ".join(older))
    return 0 if compacted else NOT_COMPACTED


if __name__ == "__main__":
    sys.exit(main())
