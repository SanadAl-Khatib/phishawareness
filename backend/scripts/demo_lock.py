"""
The demo's one lock (Phase 9c; N3695, N3730): which start of Start-Demo.bat has the demo. Its seed takes it
(demo_seed.py), then its API for as long as that runs (demo_api.py); a second start is refused meanwhile.

It is the operating system's own, on a small file of the demo folder (LOCK_NAME, always empty): it goes with
the process that took it, however that ends - the file stays, the lock never does. Two bytes of the file are
locked, each for itself:

START   the start that has the demo: its seed, then its API. A second start's seed asks for it once.
API     an API that was opened, which takes it before it waits for START. Between a seed's end and its API a
        moment is left - a window opens, Python starts - in which a second start's seed can take START: that
        seed looks here before it lets go (seen), and gives way.

The standard library only: the API asks for its lock before it loads anything that takes time.
"""

from __future__ import annotations

import os
import time

LOCK_NAME = "demo-start.lock"
START, API = 0, 1                 # which byte of the file; an empty file may have them locked too
_EVERY_S = 0.05


def opened(folder) -> int:
    """The lock's file, open; closing it lets go of what was taken on it, and so does the process's end."""
    return os.open(os.path.join(folder, LOCK_NAME), os.O_RDWR | os.O_CREAT)


def _ask(fd: int, byte: int, take: bool) -> bool:
    """Take `byte`, or let it go: done?"""
    try:
        if os.name == "nt":
            import msvcrt
            os.lseek(fd, byte, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK if take else msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB if take else fcntl.LOCK_UN, 1, byte)
    except OSError:
        return False
    return True


def take(fd: int, byte: int, seconds: float = 0) -> bool:
    """Is `byte` this process's now? Asked again until it is, for at most `seconds` (0: asked once)."""
    end = time.monotonic() + seconds
    while not _ask(fd, byte, True):
        if time.monotonic() >= end:
            return False
        time.sleep(_EVERY_S)
    return True


def seen(fd: int, byte: int, seconds: float = 0) -> bool:
    """Does another process have `byte`, now or within `seconds`? It is taken for a moment to find out, so
    whoever wants it for itself asks more than once."""
    end = time.monotonic() + seconds
    while _ask(fd, byte, True):
        _ask(fd, byte, False)
        if time.monotonic() >= end:
            return False
        time.sleep(_EVERY_S)
    return True
