"""
The demo database's kept copy (Phase 9c, L4; decision 8 (1); SR-18): Keep-Demo.bat takes it, Reset-Demo.bat
puts it back.

    Run by Keep-Demo.bat and Reset-Demo.bat, from backend/:
        .venv\\Scripts\\python.exe scripts\\demo_kept.py keep
        .venv\\Scripts\\python.exe scripts\\demo_kept.py reset

keep    copies the demo database, phishawareness-demo.db, to its kept copy, phishawareness-demo.kept.db -
        after 9c's rehearsal, when the demo is as the judges should see it. A kept copy taken before is set
        aside first, as phishawareness-demo.kept.db.pre-keep-<UTC time>.bak.
reset   puts the kept copy back over the demo database. The database it replaces is set aside first, as
        phishawareness-demo.db.pre-reset-<UTC time>.bak, with its -wal and -shm under that name.

Both work only while the demo is stopped - nothing may answer on its ports, 8000 (its API) and 5173 (its
console), the launcher's own question (demo_ready.py): a database copied while the API writes to it is torn -
and only in the demo folder (<repo>/demo, or DEMO_DIR, as Start-Demo.bat and the seed take it), on these fixed
names, so the real install's database can never be one of them; a file there that is a link (another name for
a file that may be outside the folder) is refused. They read no setting - backend/.env is never opened - and
start nothing.

The copy is SQLite's own online backup (as app.db.migrate.copy_sqlite makes its copies): the source is read
with its write-ahead log - the -wal that a stopped API can leave beside the file holds its last writes, which
a copy of the file alone would lose - into a temporary file beside the target, checked by SQLite's quick check
and moved into place only when complete. Nothing is deleted: what is replaced is set aside, its -wal, -shm and
-journal with it - left beside the copy put in its place, a -wal would be replayed onto that copy, which would
then read as the database it replaced. All or nothing: a step that fails midway puts back what it set aside.

The kept copy, and every copy set aside, hold what the demo database holds - your password hash, your two-step
secret and your Claude key (encrypted): never share them, and delete the demo folder after the judges (SR-18).
Nothing here prints a file's content.

Exit status: 0 = done, 1 = refused or failed - the message says why, and what was changed and what was not.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import stat
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))      # the launcher's readiness check, beside this file

import demo_ready  # noqa: E402  - its ports' question; it reads no setting unless asked about the keys

REPO = Path(__file__).resolve().parents[2]
DEMO_DB_NAME = "phishawareness-demo.db"           # the demo database: the launcher's, the seed's fixed name
KEPT_NAME = "phishawareness-demo.kept.db"         # its kept copy, beside it
SIDES = ("-wal", "-shm", "-journal")              # SQLite's files beside a database: they belong to it


class Refused(Exception):
    """Why nothing was changed. It names paths and ports - never a file's content."""


def demo_folder(environ=None) -> Path:
    """The demo folder: DEMO_DIR when it is set (the main session's dry run of the launcher), else
    <repo>/demo - the seed's rule (demo_seed.demo_folder), so that all of them mean one folder."""
    given = (os.environ if environ is None else environ).get("DEMO_DIR", "").strip()
    return Path(given) if given else REPO / "demo"


def _beside(path: Path, suffix: str) -> Path:
    return path.with_name(path.name + suffix)


def _lstat(path: Path):
    """`path`'s own status, a link not followed - in one place, so that a test can stand in for a symbolic
    link this machine may not let it make."""
    return os.lstat(path)


def _there(path: Path) -> bool:
    """Is there a file at `path` - a plain one? A symbolic link, or a second name of a file (a hard link),
    could be a database outside the demo folder: refused, before anything is read or moved."""
    try:
        status = _lstat(path)
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(status.st_mode):
        raise Refused(f"{path} is a link - it may lead outside the demo folder")
    if not stat.S_ISREG(status.st_mode):
        raise Refused(f"{path} is not a file")
    if status.st_nlink > 1:
        raise Refused(f"{path} has another name too (a hard link) - it may be a file outside the demo folder")
    return True


def _with_sides(path: Path) -> list[Path]:
    """`path` and its SQLite files beside it that are there, the database first - each a plain file."""
    return [p for p in (path, *(_beside(path, s) for s in SIDES)) if _there(p)]


def _plain_files(*databases: Path) -> None:
    """Every file a step reads, replaces or sets aside - each database and its SQLite files - a plain file
    (refused otherwise), before anything is read or moved."""
    for database in databases:
        _with_sides(database)


def _stopped() -> None:
    busy = demo_ready.taken(demo_ready.PORTS)
    if busy:
        raise Refused(f"something answers on port {busy[0]} - the demo, the real install or the preview "
                      "servers are running. Close the demo's two windows first: a database copied while the "
                      "API writes to it is torn")


def _clear(tmp: Path) -> None:
    """This step's own temporary file and SQLite's files beside it - left by a run killed mid-copy."""
    for p in (tmp, *(_beside(tmp, s) for s in SIDES)):
        p.unlink(missing_ok=True)


def _copy(source: Path, tmp: Path) -> None:
    """`source`, read by SQLite with its -wal, into `tmp` - a new file, whole and checked, or none at all."""
    _clear(tmp)
    try:
        # mode=rw: the source is never made when it is not there
        src = sqlite3.connect(f"{source.absolute().as_uri()}?mode=rw", uri=True)
        try:
            dst = sqlite3.connect(tmp)
            try:
                src.backup(dst)
                if dst.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                    raise Refused(f"{source} could not be copied: SQLite finds it damaged")
            finally:
                dst.close()
        finally:
            src.close()
        if [p for p in (_beside(tmp, s) for s in SIDES) if p.exists()]:
            raise Refused(f"{source} could not be copied: SQLite did not finish writing the copy")
        with open(tmp, "rb+") as fh:
            os.fsync(fh.fileno())
    except sqlite3.Error as e:
        _clear(tmp)
        raise Refused(f"{source} could not be copied: {e}") from None
    except BaseException:
        _clear(tmp)
        raise


def swap(tmp: Path | None, target: Path, kind: str, now: datetime) -> list[Path]:
    """Set aside `target` and its SQLite files (renamed to <name>.pre-<kind>-<UTC time>.bak and the same with
    each side's suffix, so that SQLite still reads it whole), then move `tmp` into its place - with no `tmp`,
    only set aside. On any failure what was set aside goes back: all or nothing. The names set aside, the
    database's first. The seed's start uses it too, for a new demo database (demo_seed.py; N3696)."""
    aside = target.with_name(f"{target.name}.pre-{kind}-{now.astimezone(timezone.utc):%Y%m%dT%H%M%SZ}.bak")
    moved: list[tuple[Path, Path]] = []
    try:
        for p in _with_sides(target):
            to = _beside(aside, p.name[len(target.name):])
            if os.path.lexists(to):
                raise Refused(f"{to.name} is already there - wait a second and run it again")
            os.rename(p, to)                      # the database first: held open, it refuses - nothing moved
            moved.append((p, to))
        if tmp is not None:
            os.replace(tmp, target)
    except BaseException as e:
        for p, to in reversed(moved):
            os.rename(to, p)
        if isinstance(e, OSError):
            raise Refused(f"{target} could not be {'set aside' if tmp is None else 'replaced'} "
                          f"({e.strerror or e}) - is a program holding it open?") from None
        raise
    return [to for _, to in moved]


def _kept_when(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime).strftime("%d %b %Y, %H:%M")


def _said_aside(aside: list[Path], replaced: str, what: str, name: str) -> str:
    """What was set aside, said: `replaced` (its database and its sides), or SQLite's files left without
    their database, or nothing."""
    if not aside:
        return f"[i] There was no {what} before."
    first = aside[0].name
    if not first.endswith(".bak"):
        return (f"[i] SQLite's files left without their database are set aside as "
                f"{', '.join(p.name for p in aside)} - they would have been replayed onto the copy.")
    sides = [p.name[len(first):] for p in aside[1:]]
    return (f"[i] {replaced} is set aside as {first}" + (f", with its {' and '.join(sides)}" if sides else "")
            + f" - rename it back to {name} to undo.")


_SECRETS = ("your password hash, your two-step secret and your Claude key (encrypted): never share them, and "
            "delete the demo folder after the judges.")


def keep(folder: Path, now: datetime | None = None) -> list[str]:
    """The demo database copied to its kept copy; a kept copy taken before set aside. What was done, said."""
    demo, kept = folder / DEMO_DB_NAME, folder / KEPT_NAME
    _stopped()
    if not _there(demo):
        raise Refused(f"there is no demo database to keep: {demo}")
    _plain_files(demo, kept)
    tmp = _beside(kept, ".tmp")
    _copy(demo, tmp)
    try:
        aside = swap(tmp, kept, "keep", now or datetime.now(timezone.utc))
    finally:
        _clear(tmp)
    return [
        f"[OK] The kept copy was taken: {kept} - the demo database as it is now, its last writes included.",
        _said_aside(aside, "The kept copy taken before", "kept copy", KEPT_NAME),
        "[i] The demo database itself is as it was - SQLite only moved any last writes of its -wal into it.",
        f"[i] Nothing outside {folder} was touched, and nothing was started. Reset-Demo.bat puts the kept "
        "copy back.",
        f"[!] The kept copy holds {_SECRETS}",
    ]


def reset(folder: Path, now: datetime | None = None) -> list[str]:
    """The kept copy put back over the demo database; the database it replaces set aside. What was done,
    said."""
    demo, kept = folder / DEMO_DB_NAME, folder / KEPT_NAME
    _stopped()
    if not _there(kept):
        raise Refused(f"there is no kept copy to put back: {kept} - Keep-Demo.bat takes it")
    _plain_files(kept, demo)
    taken = _kept_when(kept)
    tmp = _beside(demo, ".tmp")
    _copy(kept, tmp)
    try:
        aside = swap(tmp, demo, "reset", now or datetime.now(timezone.utc))
    finally:
        _clear(tmp)
    return [
        f"[OK] The kept copy (taken {taken}) was put back: {demo}.",
        _said_aside(aside, "The demo database it replaced", "demo database", DEMO_DB_NAME),
        "[i] The kept copy itself is as it was - reset again whenever you like.",
        f"[i] Nothing outside {folder} was touched, and nothing was started. Start-Demo.bat starts the demo "
        "on the database put back.",
        f"[!] The copies set aside hold what the kept copy holds - {_SECRETS}",
    ]


# not __doc__: python -OO strips docstrings
_DESCRIPTION = (
    "The demo database's kept copy (Phase 9c): keep takes it, reset puts it back - only while the demo is "
    "stopped (ports 8000 and 5173 free), only in the demo folder (<repo>/demo, or DEMO_DIR). What either "
    "replaces is set aside, never deleted."
)


def main(argv: list[str] | None = None, environ=None, now: datetime | None = None) -> int:
    parser = argparse.ArgumentParser(description=_DESCRIPTION)
    parser.add_argument("step", choices=("keep", "reset"),
                        help="keep: take the kept copy of the demo database; reset: put it back")
    step = parser.parse_args(argv).step
    folder = demo_folder(environ)
    try:
        said = (keep if step == "keep" else reset)(folder, now=now)
    except Refused as e:
        print(f"[ERROR] {str(e)[:1].upper()}{str(e)[1:]}.", file=sys.stderr)
        print("        Nothing was changed.", file=sys.stderr)
        return 1
    except OSError as e:                          # a file it could not read - or not put back after a failure
        print(f"[ERROR] The {step} stopped ({e}). Nothing is deleted, but look in {folder} before running it "
              f"again: a file set aside under a .pre-{step}- name may not have been put back.",
              file=sys.stderr)
        return 1
    for line in said:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
