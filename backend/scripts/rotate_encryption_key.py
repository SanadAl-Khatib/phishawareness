"""
Re-encrypt every stored secret under the current ENCRYPTION_KEY (audit H16).

    1. Generate a new key:
         python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    2. Set ENCRYPTION_KEY=<new key> and ENCRYPTION_OLD_KEYS=<previous key>
       (backend/.env or the environment) and restart: secrets stay readable.
    3. From backend/:  python scripts/rotate_encryption_key.py --backup
    4. Remove ENCRYPTION_OLD_KEYS and restart.

It re-encrypts the one database DATABASE_URL names. The demo's (Start-Demo.bat) is
another, under the same key: its files are named at the end, by their names alone -
none is opened -, and backend/.env.example says what to do for them before step 4.

All or nothing: the secrets are re-encrypted and then every one is checked
with ENCRYPTION_KEY ALONE, in one transaction - if any does not open (or
opens with none of the configured keys), nothing is changed.

--backup first copies a SQLite database file beside it (SQLite's online
backup API), removes the copy once every secret is moved and checked - even
when compacting the file then fails: the copy holds them all under the old
key - and keeps - and names - it after a failure that changed nothing.
scripts/make_local_secrets.py runs it that way when it gives an install its
own key (Phase 5d). Copies taken earlier (by a migration, say) still hold
the secrets under the previous key: they are named at the end so they can
be deleted.

Exit status: 0 = done; 1 = nothing was changed (the message says why);
75 = every secret moved and checked, but the file could not be compacted -
the old encrypted values may still be in its free space until a run does.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine  # noqa: E402

from app.config import settings  # noqa: E402
from app.crypto import CryptoError, reencrypt_all, unreadable  # noqa: E402
from app.db.base import engine_options  # noqa: E402
from app.db.migrate import copy_sqlite, sqlite_file  # noqa: E402

# Its own engine, never showing SQL parameters: in development the app's does,
# and a failed UPDATE here would print the stored secrets - readable with the
# old (published) key (review CR-M1 / SEC-F4).
engine = create_engine(settings.DATABASE_URL,
                       **{**engine_options(settings.DATABASE_URL), "hide_parameters": True})

# exit status: moved and checked, the file not compacted (re-review RR2) - EX_TEMPFAIL ("try
# again later"); not 3, which a Windows C runtime abort() may exit with (final review L1)
NOT_COMPACTED = 75
CHECKPOINT_WAIT_MS = 5000   # a reader keeping the -wal seldom lets go within seconds (final review)
REPO = Path(__file__).resolve().parents[2]
# the demo's databases: its own, the kept copy, the copies set aside and SQLite's files beside each
# (demo_seed.py and demo_kept.py name them)
DEMO_FILES = "phishawareness-demo*.db*"


# not __doc__: python -OO strips docstrings
_DESCRIPTION = (
    'Re-encrypt every stored secret under the current ENCRYPTION_KEY (audit '
    'H16).'
)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=_DESCRIPTION)
    p.add_argument("--backup", action="store_true",
                   help="copy a SQLite database file first; the copy is removed once every "
                        "secret is moved and checked, and kept after a failure that changed "
                        "nothing")
    return p


def _rekey() -> int:
    """Re-encrypt, then check every secret with the new key alone - one
    transaction, undone by the CryptoError if anything is left behind."""
    with engine.begin() as conn:
        n = reencrypt_all(conn)
        left = unreadable(conn)
        if left:
            raise CryptoError("these stored secrets would not open with ENCRYPTION_KEY alone: "
                              + ", ".join(left) + "; nothing was changed")
    return n


class _StillRead(Exception):
    """Another connection's open read transaction kept the -wal from being emptied."""


def _compact() -> None:
    """SQLite keeps replaced and deleted values in free pages and in the -wal
    until the file is rewritten - a copy of the .db would still give them up
    to the old key (review SEC-F1). VACUUM rewrites the file; the TRUNCATE
    checkpoint empties the -wal - or, when another connection's open read
    transaction (a database viewer) prevents that, says so in its result row
    instead of raising (re-review RR3) - after CHECKPOINT_WAIT_MS, not the
    engine's 30 s: the next launch tries again anyway."""
    engine.dispose()
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.exec_driver_sql("VACUUM")
        conn.exec_driver_sql(f"PRAGMA busy_timeout = {CHECKPOINT_WAIT_MS}")
        busy, _, _ = conn.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)").one()
    engine.dispose()
    if busy:
        raise _StillRead("another program is reading the database")


def _name_the_demos(path: Path | None) -> list[str]:
    """Say which files of the demo this run left as they were (SEC-4, N3697), and return their names: every
    database in the demo folder - <repo>/demo, or DEMO_DIR, as Start-Demo.bat takes it - but the one at
    `path`, this run's own. By their names alone: they hold the user's password hash, two-step secret and
    Claude key, and none is opened - so whether one was re-encrypted by an earlier run is not known here."""
    folder = Path(os.environ.get("DEMO_DIR", "").strip() or REPO / "demo")
    own = path is not None and path.resolve().parent == folder.resolve()
    ours = {path.name + side for side in ("", "-wal", "-shm", "-journal")} if own else set()
    left = sorted(p.name for p in folder.glob(DEMO_FILES) if p.name not in ours)
    if left:
        print(f"the demo's {'other ' if own else ''}files hold secrets too, and this run left them as they "
              "were - under the previous key, unless you have re-encrypted them since: " + ", ".join(left)
              + f" (in {folder}; told by their names, none was opened). Before you remove the previous key, "
              "do for them what backend/.env.example says beside ENCRYPTION_OLD_KEYS")
    return left


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    path = sqlite_file(engine)
    if path is not None and not path.exists():
        print(f"no database yet at {path} - nothing to re-encrypt")
        _name_the_demos(path)
        return 0
    backup = None
    if args.backup:
        if path is None:
            print("no copy taken: the database is not a SQLite file - back it up yourself first")
        else:
            backup = path.with_name(
                f"{path.name}.pre-rotation-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}.bak")
            copy_sqlite(path, backup)
    try:
        n = _rekey()
    except Exception as e:
        if backup is not None:
            print(f"the copy taken before is kept: {backup}", file=sys.stderr)
        if isinstance(e, CryptoError):
            print(f"error: {e}", file=sys.stderr)
            return 1
        raise
    print(f"re-encrypted {n} stored secret(s) under the current ENCRYPTION_KEY")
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
    demos = _name_the_demos(path)
    if path is not None:
        older = sorted(p.name for p in path.parent.glob(f"{path.name}.*bak*")
                       if p != backup and p.name not in demos)
        if older:
            print("older copies beside the database may still hold its secrets under a previous "
                  "key - delete them once you no longer need them: " + ", ".join(older))
    return 0 if compacted else NOT_COMPACTED


if __name__ == "__main__":
    sys.exit(main())
