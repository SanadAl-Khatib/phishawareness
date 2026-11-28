"""The empty file another program shows for a moment beside a file just deleted (FX118).

On the development machine (Windows, with a real-time scanner), right after a file is deleted an
EMPTY file appears beside it, named after it in capitals plus ".tmp" - "FRESH.DB-SHM.tmp" after
SQLite deletes "fresh.db-shm", "REKEY.DB.PRE-ROTATION-<stamp>.BAK.tmp" after the key rotation
deletes its copy - and is deleted again a few milliseconds later. A test that lists the folder
in that moment sees it: on a busy machine, now and then (FX54, FX118). Watched 1,111 times in one
backend suite's folder (24 Nov 2026): always 0 bytes with nothing allocated, from its making to its
deletion, and a file of its own - never the deleted one kept under another name. So it never holds
a secret.

No tool of PhishAwareness and nothing SQLite makes in the tools' folders has such a name: every
name they give has small letters - a copy "<db>.pre-rotation-<stamp>.bak", its "<copy>.tmp" and
"<copy>.tmp-journal", a key file's private folder ".<env file>.<hex>.tmp".
"""
import re
from pathlib import Path

_PASSING = re.compile(r"[^a-z]*[A-Z][^a-z]*\.tmp")


def passing(name: str) -> bool:
    """The name of such a file: capitals and no small letter before its ".tmp"."""
    return _PASSING.fullmatch(name) is not None


def names(folder: Path) -> list[str]:
    """The names in `folder`, sorted - not such a file's (FX123)."""
    return sorted(p.name for p in folder.iterdir() if not passing(p.name))
