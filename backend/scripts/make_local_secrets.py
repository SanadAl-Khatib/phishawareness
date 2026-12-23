"""
Give this install its own keys (Phase 5d, audit N8).

The one-click install (setup.ps1, Start-PhishAwareness.bat) runs both apps in
development mode. Without this script they would sign sign-in tokens and
encrypt the secrets they store with keys that are published in the source
code. It writes, for each app, the file that app reads at start (a variable
already set in the environment wins over it):

    backend/.env   SECRET_KEY, ENCRYPTION_KEY
    portal/.env    PORTAL_SECRET_KEY, PORTAL_ENCRYPTION_KEY

    Run with the backend's Python:  backend/.venv/Scripts/python.exe backend/scripts/make_local_secrets.py

- A signing key is 64 random URL-safe characters; an encryption key a new
  Fernet key. Keys are never printed, logged or put on a command line.
- A key already set is never changed - unless it is a published value (the
  development default or the .env.example placeholder), which counts as
  missing. Every other line of an existing file is kept.
- When an app gets a new encryption key, the secrets its database already
  holds (made under the development key) are moved to it with the app's own
  scripts/rotate_encryption_key.py --backup. Crash-safe order: the new key
  goes into .env first with the development key listed as an old key - the
  app keeps working whatever happens - and that old key is taken out only
  once every stored secret opens with the new key alone. A run that stopped
  half-way is finished by the next one. An app that is running (its port
  answers) is not re-keyed.
- One run at a time: a second one (the launcher started twice, or beside
  setup) waits for the first one's end, says so, and then reads the files
  afresh. Two at once could leave the database under a key that the other run
  had overwritten in .env - every stored secret lost. The lock is the
  operating system's, on an empty file beside backend/.env: it goes with the
  process that has it, however that ends. A run that cannot have it changes
  nothing.
- Only this Windows account, SYSTEM and the Administrators can read the
  files (chmod 600 elsewhere); if that cannot be set, a warning says so.
- Back the .env files up WITH the databases: without them the stored
  secrets cannot be read.

Exit status: 0 = every key in place (or nothing to do), 1 = something needs
you - the message says what. Running it again is always safe.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import contextlib
import functools
import os
import re
import secrets
import socket
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from cryptography.fernet import Fernet
from dotenv import dotenv_values

sys.path.append(str(Path(__file__).resolve().parent))      # beside this file, wherever it is run from

import demo_lock  # noqa: E402  - the operating system's lock on a byte of a file; standard library only

ROOT = Path(__file__).resolve().parents[2]
_SYSTEM32 = Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32"
ICACLS = str(_SYSTEM32 / "icacls.exe")
WHOAMI = str(_SYSTEM32 / "whoami.exe")
_SYSTEM, _ADMINISTRATORS = "S-1-5-18", "S-1-5-32-544"

HEADER = [
    "# This install's own keys - written by backend/scripts/make_local_secrets.py.",
    "# Keep this file private and back it up WITH the database: without it the",
    "# secrets stored in the database cannot be read. Git ignores it.",
]


@dataclass(frozen=True)
class App:
    name: str
    folder: Path                              # where the app (and its scripts/) lives
    env_file: Path
    port: int                                 # the one-click install's port
    secret_var: str
    encryption_var: str
    old_keys_var: str
    published_secrets: frozenset[str]         # the config default + the .env.example value
    published_encryption_keys: frozenset[str]
    dev_encryption_key: str                   # what an install without its own key used
    dotenv_switch: str                        # USE_DOTENV / PORTAL_USE_DOTENV: "0" = no .env read

    @property
    def shown(self) -> str:
        try:
            return self.env_file.relative_to(ROOT).as_posix()
        except ValueError:
            return str(self.env_file)


# Every key value published with PhishAwareness - both apps' defaults and every
# .env.example placeholder, past ones too: the same lists as both apps' configs
# (PUBLISHED_SECRETS / PUBLISHED_ENCRYPTION_KEYS - tests compare them; this
# script imports neither app).
_BACKEND_DEV_KEY = "FXPBSe4qk56uo9FnmzrI6wqXj4YjnEdOKHeJiipZqiM="
_PORTAL_DEV_KEY = "JtPEm73SDlQUbkhEOtyiUrb5csd-3OTetBCSIGjvGPM="
PUBLISHED_SECRETS = frozenset({"dev-only-change-me", "replace-with-64-random-hex-chars",
                               "dev-portal-secret-change-me", "change-me-to-a-long-random-string"})
PUBLISHED_ENCRYPTION_KEYS = frozenset({_BACKEND_DEV_KEY, _PORTAL_DEV_KEY,
                                       "replace-with-a-generated-fernet-key"})
APPS = (
    App("backend", ROOT / "backend", ROOT / "backend" / ".env", 8000,
        "SECRET_KEY", "ENCRYPTION_KEY", "ENCRYPTION_OLD_KEYS",
        PUBLISHED_SECRETS, PUBLISHED_ENCRYPTION_KEYS, _BACKEND_DEV_KEY, "USE_DOTENV"),
    App("portal", ROOT / "portal", ROOT / "portal" / ".env", 8100,
        "PORTAL_SECRET_KEY", "PORTAL_ENCRYPTION_KEY", "PORTAL_ENCRYPTION_OLD_KEYS",
        PUBLISHED_SECRETS, PUBLISHED_ENCRYPTION_KEYS, _PORTAL_DEV_KEY, "PORTAL_USE_DOTENV"),
)


# not __doc__: python -OO strips docstrings
_DESCRIPTION = (
    'Give this install its own keys (Phase 5d, audit N8).'
)


# --- the file ------------------------------------------------------------------
class _Unreadable(Exception):
    """A .env this account cannot read as text: saved as UTF-16 (Windows
    PowerShell 5.1's `>`), a folder of that name, another account's file."""


def _read(path: Path) -> dict[str, str | None]:
    if not path.exists():
        return {}
    try:
        return dotenv_values(path, interpolate=False, encoding="utf-8-sig")
    except (OSError, UnicodeError) as e:
        raise _Unreadable(type(e).__name__) from None


def _lines(path: Path) -> list[str]:
    if not path.exists():
        return list(HEADER)
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as e:
        raise _Unreadable(type(e).__name__) from None
    lines = [ln.rstrip("\r") for ln in text.split("\n")]
    return lines[:-1] if lines and lines[-1] == "" else lines


def _sets(key: str) -> re.Pattern[str]:
    return re.compile(rf"^\s*(?:export\s+)?{re.escape(key)}\s*=")


def _with(lines: list[str], key: str, value: str) -> list[str]:
    """KEY=value in place of the first line that sets KEY (later ones go),
    or appended."""
    sets, out, done = _sets(key), [], False
    for line in lines:
        if sets.match(line):
            if not done:
                out.append(f"{key}={value}")
                done = True
            continue
        out.append(line)
    if not done:
        out.append(f"{key}={value}")
    return out


def _without(lines: list[str], key: str) -> list[str]:
    sets = _sets(key)
    return [line for line in lines if not sets.match(line)]


_SID = re.compile(rb'"(S-1-[0-9]+(?:-[0-9]+)+)"\s*$')


@functools.cache
def _my_sid() -> str:
    """This account's SID from whoami's raw bytes: whoami writes the console
    code page, which Python cannot always decode (an account name with a
    letter outside it) - the SID itself is plain ASCII (review PY-H1). Asked
    once: every file and folder is limited to the same account."""
    out = subprocess.run([WHOAMI, "/user", "/fo", "csv", "/nh"], capture_output=True,
                         check=True, timeout=30).stdout
    found = _SID.search(out)
    if not found:
        raise ValueError("whoami gave no SID")
    return found.group(1).decode("ascii")


def _owner_only(path: Path, *, folder: bool = False) -> bool:
    """Only this account (+ SYSTEM and the Administrators on Windows) may
    open the file - or the folder and whatever is created in it later."""
    try:
        if os.name != "nt":
            os.chmod(path, 0o700 if folder else 0o600)
            return True
        rights = "(OI)(CI)F" if folder else "F"
        run = subprocess.run([ICACLS, str(path), "/inheritance:r", "/grant:r",
                              f"*{_my_sid()}:{rights}", f"*{_SYSTEM}:{rights}",
                              f"*{_ADMINISTRATORS}:{rights}"],
                             capture_output=True, timeout=30)     # output unused: never decoded
        return run.returncode == 0
    except (OSError, subprocess.SubprocessError, ValueError, IndexError, StopIteration):
        return False


def _limit(app: App, path: Path, *, folder: bool = False) -> None:
    if not _owner_only(path, folder=folder):
        print(f"warning: could not limit who can read {app.shown} - other accounts on this "
              "computer may be able to; protect the folder yourself")


def _private_folders(app: App) -> re.Pattern[str]:
    """The names _write gives its private folders: .<env name>.<8 hex>.tmp"""
    return re.compile(rf"\.{re.escape(app.env_file.name)}\.[0-9a-f]{{8}}\.tmp")


def _clear_leftovers(app: App) -> None:
    """Private folders an earlier run could not remove (_write) - one may
    still hold a copy of the keys. Only this script's own folders and its own
    file in them are touched (re-review RR4) - never through a symbolic link
    or a junction of that name: it would reach another folder's file, with an
    administrator's rights when setup runs this (final review L2)."""
    ours = _private_folders(app)
    for folder in sorted(app.env_file.parent.glob(f".{app.env_file.name}.*.tmp")):
        if (not ours.fullmatch(folder.name) or folder.is_symlink() or folder.is_junction()
                or not folder.is_dir()):
            continue
        try:
            (folder / app.env_file.name).unlink(missing_ok=True)
            folder.rmdir()
        except OSError:
            print(f"warning: could not remove {folder} - it may hold a copy of this install's keys; "
                  "delete it yourself")


def _write(app: App, lines: list[str]) -> None:
    """All or nothing, and never readable by others: the file is created in a
    private folder already limited to this account (a file limited after it
    was created could be opened in between, and such a handle keeps reading -
    review SEC-F2), moved over the old one, then limited on its own. A virus
    scanner or a sync client holding the folder never turns a written file
    into a failure, nor hides why a write failed; what is left goes at the
    next run (re-review RR4)."""
    private = app.env_file.with_name(f".{app.env_file.name}.{secrets.token_hex(4)}.tmp")
    tmp = private / app.env_file.name
    os.mkdir(private, 0o700)
    try:
        _limit(app, private, folder=True)
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w",
                       encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(lines) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, app.env_file)
        _limit(app, app.env_file)
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
        with contextlib.suppress(OSError):
            private.rmdir()


# --- one app -------------------------------------------------------------------
def _missing(value: str | None, published: frozenset[str]) -> bool:
    return value is None or not value.strip() or value.strip() in published


def _fernet_bytes(value: str) -> bytes | None:
    """What Fernet decodes a key to - another spelling is the same key."""
    try:
        raw = base64.urlsafe_b64decode(value.strip())
    except (ValueError, binascii.Error):
        return None
    return raw if len(raw) == 32 else None


def _published_key(app: App, value: str | None) -> bool:
    raw = _fernet_bytes(value or "")
    return _missing(value, app.published_encryption_keys) or (raw is not None and raw in {
        _fernet_bytes(k) for k in app.published_encryption_keys})


def _keys(value: str | None) -> list[str]:
    return [k.strip() for k in (value or "").split(",") if k.strip()]


def _answering(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


MIN_SECRET_LENGTH = 32     # as both apps' configs (RFC 7518: 32 bytes for an HS256 key)
ROTATE_TIMEOUT_S = 600     # a database another program holds would make SQLite wait for ever
NOT_COMPACTED = 75         # the rotation scripts' exit status: moved and checked, not compacted
LOCK_WAIT_S = 2 * ROTATE_TIMEOUT_S + 60     # another run may be moving both databases


def _reencrypt(app: App, values: dict[str, str | None]) -> str:
    """The app's own rotation script, keys through its environment only; its
    output in UTF-8 (a path outside the ANSI code page broke it - review
    PY-L3), unbuffered (its stdout and stderr lines stay in order) and never
    waited on for ever (review PY-L1). "moved", "not compacted" (moved and
    checked; the file still holds old values in its free space) or "failed"
    (nothing moved)."""
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1",
           app.encryption_var: values[app.encryption_var],
           app.old_keys_var: values.get(app.old_keys_var) or ""}
    print(f"{app.name}: moving the stored secrets to the new key ...")
    try:
        run = subprocess.run([sys.executable, str(app.folder / "scripts" / "rotate_encryption_key.py"),
                              "--backup"], cwd=app.folder, env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
                             timeout=ROTATE_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        print(f"{app.name}: moving the stored secrets did not finish within {ROTATE_TIMEOUT_S} s - is "
              "another program using the database? The app still works - "
              f"{app.shown} keeps the development key listed as an old key. Run this again.")
        return "failed"
    for line in run.stdout.splitlines():
        print(f"    {line}")
    if run.returncode == NOT_COMPACTED:
        print(f"{app.name}: every stored secret opens with the new key, but old copies of them may "
              f"remain in the database file's free space - {app.shown} keeps the development key "
              "listed, so the next run compacts the file (close any program that has it open)")
        return "not compacted"
    if run.returncode != 0:
        print(f"{app.name}: the stored secrets were NOT moved. The app still works - {app.shown} "
              "keeps the development key listed as an old key. Fix what is named above, then "
              "run this again.")
        return "failed"
    return "moved"


def ensure(app: App) -> bool:
    _clear_leftovers(app)
    in_env = [v for v in (app.secret_var, app.encryption_var, app.old_keys_var) if v in os.environ]
    if in_env:
        print(f"{app.name}: {', '.join(in_env)} set in the environment wins over {app.shown} - "
              "nothing changed")
        return True
    if os.environ.get(app.dotenv_switch, "").strip().lower() in ("0", "false", "no", "off"):
        print(f"{app.name}: {app.dotenv_switch} tells the app not to read {app.shown} - keys "
              "written there would not be used; nothing changed")
        return True
    values = _read(app.env_file)
    secret = values.get(app.secret_var)
    # too short to sign with is as good as missing - the apps warn and point here (review CR-L2)
    new_secret = (_missing(secret, app.published_secrets)
                  or len((secret or "").strip()) < MIN_SECRET_LENGTH)
    new_key = _published_key(app, values.get(app.encryption_var))
    olds = _keys(values.get(app.old_keys_var))
    unfinished = any(_published_key(app, k) for k in olds)     # secrets may still be under one
    if not (new_secret or new_key or unfinished):
        _limit(app, app.env_file)       # one restored from a backup, say (review SEC-F2)
        print(f"{app.shown}: this install's own keys are in place")
        return True
    if (new_key or unfinished) and _answering(app.port):
        print(f"{app.name}: something is answering on port {app.port} - close the PhishAwareness "
              "windows, then run this again (nothing changed)")
        return False
    made, lines = [], _lines(app.env_file)
    if new_secret:
        lines = _with(lines, app.secret_var, secrets.token_urlsafe(48))
        made.append(app.secret_var)
    if new_key:
        lines = _with(lines, app.encryption_var, Fernet.generate_key().decode())
        made.append(app.encryption_var)
        # the secrets are under the key in .env when that is a real (published) Fernet key -
        # another app's, say - and under the built-in one the app used without it: list both,
        # each once and in its plain spelling (re-review RR1)
        for used in (values.get(app.encryption_var), app.dev_encryption_key):
            raw = _fernet_bytes(used or "")
            if raw is not None and raw not in {_fernet_bytes(k) for k in olds}:
                olds.append(base64.urlsafe_b64encode(raw).decode())
        lines = _with(lines, app.old_keys_var, ",".join(olds))
    if made:
        try:
            _write(app, lines)
        except OSError as e:
            print(f"{app.name}: could not write {app.shown} ({e}) - nothing changed")
            return False
        print(f"{app.shown}: made {' and '.join(made)} (this install's own)")
    if not (new_key or unfinished):
        return True
    values = _read(app.env_file)
    outcome = _reencrypt(app, values)
    if outcome != "moved":
        # moved but not compacted: the apps may start; the listed key marks the work left (RR2)
        return outcome == "not compacted"
    keep =[k for k in _keys(values.get(app.old_keys_var)) if not _published_key(app, k)]
    lines = _lines(app.env_file)
    lines = _with(lines, app.old_keys_var, ",".join(keep)) if keep else _without(lines, app.old_keys_var)
    try:
        _write(app, lines)
    except OSError as e:
        print(f"{app.name}: could not write {app.shown} ({e}) - the development key is still "
              "listed there as an old key; run this again")
        return False
    print(f"{app.name}: every stored secret opens with the new key alone - the development key "
          f"is no longer listed in {app.shown}")
    return True


def _my_turn(lock: int) -> bool:
    """Is this the only run now? Another one's end is waited for, and that is said."""
    if demo_lock.take(lock, 0):
        return True
    print("another run is making this install's keys (a second start, or setup) - waiting for its end ...",
          flush=True)
    if demo_lock.take(lock, 0, LOCK_WAIT_S):
        return True
    print(f"The other run did not end within {LOCK_WAIT_S} s. Nothing was changed here. Close the other "
          "PhishAwareness windows, then run this again.")
    return False


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=_DESCRIPTION).parse_args(argv)
    beside = APPS[0].env_file
    try:
        lock = os.open(beside.with_name(f"{beside.name}.lock"), os.O_RDWR | os.O_CREAT, 0o600)
    except OSError as e:
        print(f"This run could not make sure that it is the only one ({e}). Nothing was changed.")
        return 1
    try:
        return _ensure_all() if _my_turn(lock) else 1
    finally:
        os.close(lock)          # lets go of the lock, as the process's end does


def _ensure_all() -> int:
    ok = True
    for app in APPS:
        try:
            done = ensure(app)
        except _Unreadable as e:            # never a traceback that skips the other app
            print(f"{app.name}: could not read {app.shown} ({e}) - run this as the Windows account "
                  "that runs PhishAwareness, and keep the file plain UTF-8 text")
            done = False
        ok = done and ok
    if not ok:
        print("Not every key is in place - see above. Running this again is safe.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
