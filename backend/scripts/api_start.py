"""
The API as run_api.bat starts it (final security review, scripts-2): uvicorn, as `python -m uvicorn
app.main:app` runs it, once this process has made sure that it is the only one.

    Run by run_api.bat, from backend/:   .venv\\Scripts\\python.exe scripts\\api_start.py --port 8000

An API that finds its port taken ends, but only after the app's whole start. That start brings the database to
the newest migration and, while there is no super administrator, puts a new setup code in the place of the one
the running API's window shows, which was then refused. So the port is asked before the app is loaded. An API
that is still starting does not answer yet: this process has the operating system's lock on LOCK for as long
as it runs, as the demo's API has its own (demo_api.py). The lock goes with the process: closing the window,
Ctrl+C or a crash ends both, and the next start works.

What is given goes to uvicorn as it is, and backend/.env with it: uvicorn takes FORWARDED_ALLOW_IPS (the
proxies whose X-Forwarded-For it believes) before it loads the app, and the app reads that file only then.

Exit status: 1 = not started, and it says why; else uvicorn's own.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))      # beside this file, wherever it is run from

import demo_lock  # noqa: E402  - the lock itself, and
import demo_ready  # noqa: E402  - the question whether a port answers; neither reads a setting

BACKEND = Path(__file__).resolve().parents[1]
LOCK = BACKEND / ".api.lock"      # an empty file, always
ENV_FILE = BACKEND / ".env"
LOCK_WAIT_S = 3         # the window before this one just closed: Windows may take a moment to give it back


def _refuse(why: str) -> int:
    print(f"[ERROR] The API was not started: {why}", file=sys.stderr)
    return 1


def _env_file() -> list[str]:
    """uvicorn's option for backend/.env, by the app's own rule: not when USE_DOTENV switches the file off."""
    off = os.environ.get("USE_DOTENV", "").strip().lower() in ("0", "false", "no", "off")
    return [] if off or not ENV_FILE.is_file() else ["--env-file", str(ENV_FILE)]


def main(argv: list[str]) -> int:
    asked = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    asked.add_argument("--port", type=int, default=8000)       # uvicorn's own default
    port = asked.parse_known_args(argv)[0].port
    try:
        lock = os.open(LOCK, os.O_RDWR | os.O_CREAT, 0o600)    # never closed: let go when the process ends
    except OSError as e:
        return _refuse(f"it could not make sure that it is the only one ({e}).")
    if not demo_lock.take(lock, 0, LOCK_WAIT_S):
        return _refuse("it is starting or running already, in a window of its own. Close this window.")
    if demo_ready.answering(port):
        return _refuse(f"something already answers on port {port} - the demo, or another program. Close that "
                       "first. Nothing was changed.")
    import uvicorn  # after both: it and the app take seconds

    uvicorn.main(["app.main:app", *_env_file(), *argv], prog_name="uvicorn")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
