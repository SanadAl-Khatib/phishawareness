"""
The demo's API (Phase 9c, I-c; N3730-N3732): uvicorn, as `python -m uvicorn app.main:app` runs it, in a
process that has the demo's lock (demo_lock.py) for as long as it runs.

    Run by Start-Demo.bat, from backend/, in the API's own window:
        .venv\\Scripts\\python.exe scripts\\demo_api.py --host 127.0.0.1 --port 8000

What is given goes to uvicorn as it is; the settings are the launcher's environment, and backend/.env's where
the launcher sets none - but not the real install's connections (THE_INSTALLS_OWN). The lock is this process's
own and goes with it: closing the window, Ctrl+C or a crash ends both, and the next start works.

A second start of the demo is refused by its seed while this one runs. Should two APIs be opened all the same,
the second ends here, before the app's start writes anything: its start would put a new setup code in the
place of the one the first API's window shows.

Exit status: 1 = another start has the demo; else uvicorn's own.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))      # beside this file, wherever it is run from

import demo_kept  # noqa: E402  - the demo folder; it reads no setting
import demo_lock  # noqa: E402

API_WAIT_S = 3          # a seed takes the API's byte for a moment to look at it; another API keeps it
START_WAIT_S = 60       # a second start's seed that got in between: at most this long for its end
# The real install's server-wide connections and tokens, as backend/.env may name them. They are for the one
# organisation of a single-organisation install, and the demo's database holds exactly one: a press on Sync
# would have put the real install's campaigns and people into the demo (final security review, scripts-3).
THE_INSTALLS_OWN = ("GOPHISH_API_KEY", "GOPHISH_WEBHOOK_SECRET", "BEACON_INGEST_TOKEN", "ENTRA_TENANT_ID",
                    "ENTRA_CLIENT_ID", "ENTRA_CLIENT_SECRET", "LDAP_URI", "LDAP_BIND_DN",
                    "LDAP_BIND_PASSWORD", "LDAP_BASE_DN")


def _refuse() -> int:
    print("[ERROR] No API was opened here: the demo is starting or running already, in windows of its own. "
          "Close this window.", file=sys.stderr)
    return 1


def _leave_out_the_installs_own() -> None:
    """Empty in this process: the app reads backend/.env without replacing a name that is there, an empty one
    too. The launcher cannot do it - cmd's `set "NAME="` takes the name away, and the file's value counts."""
    os.environ.update(dict.fromkeys(THE_INSTALLS_OWN, ""))


def main(argv: list[str]) -> int:
    lock = demo_lock.opened(demo_kept.demo_folder())      # never closed: it is let go when the process ends
    if not demo_lock.take(lock, demo_lock.API, API_WAIT_S):
        return _refuse()
    if not demo_lock.take(lock, demo_lock.START):
        print("[i] Another start of the demo has its database for a moment: the API waits for its end.",
              flush=True)
        if not demo_lock.take(lock, demo_lock.START, START_WAIT_S):
            return _refuse()
    _leave_out_the_installs_own()
    import uvicorn  # after the lock: it and the app take seconds

    uvicorn.main(["app.main:app", *argv], prog_name="uvicorn")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
