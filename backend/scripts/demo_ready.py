"""
Is this PC ready for the demo (Start-Demo.bat; Phase 9c, L1 - decisions 8 (1), 41 (1); SR-15)?

    Run by Start-Demo.bat, from backend/:   .venv\\Scripts\\python.exe scripts\\demo_ready.py [--wait]

Before the demo starts: this install's own keys - settings.key_problems() empty, the bar every start
outside development meets (in development the API would still start on a published key, but the
Claude key could not be saved) - and nothing answering on the demo's ports, 8000 (its API) and 5173
(its console): the real install or the preview servers would be running there, on other databases. It
names the settings, never their values.

With --wait, after the launcher has started the demo's API and console: until both answer (at most
WAIT_S), so that the console is opened once it is there.

Its question about the ports alone is also the keep and reset steps' (demo_kept.py, L4): the settings are
read only when the keys are asked about, so those steps never load them (nor backend/.env).

Exit status: 0 = ready (with --wait: both answer), 1 = not - the message says why.
"""

from __future__ import annotations

import argparse
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

PORTS = (8000, 5173)              # the demo's API (uvicorn) and its console (Vite's dev server)
HOSTS = ("127.0.0.1", "::1")      # both loopbacks: Vite's "localhost" may be either
ASK_S = 0.5                       # each question's wait: Windows answers a closed loopback port no sooner
WAIT_S = 90                       # --wait: at most this long for both to answer
_EVERY_S = 0.5


def answering(port: int) -> bool:
    """Does something answer on `port` of this PC's loopback, IPv4 or IPv6?"""
    for host in HOSTS:
        try:
            with socket.create_connection((host, port), timeout=ASK_S):
                return True
        except OSError:           # refused, timed out, or no IPv6 here
            continue
    return False


def taken(ports) -> list[int]:
    return [port for port in ports if answering(port)]


def wait_for(ports, seconds: float) -> list[int]:
    """Ask until every port answers, at most `seconds`: those that still do not (none: all do)."""
    end = time.monotonic() + seconds
    while True:
        left = [port for port in ports if not answering(port)]
        if not left or time.monotonic() >= end:
            return left
        time.sleep(_EVERY_S)


# not __doc__: python -OO strips docstrings
_DESCRIPTION = (
    "Is this PC ready for the demo (Start-Demo.bat)? This install's own keys, and nothing answering on "
    "ports 8000 and 5173. With --wait: until the demo's API and console answer there."
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=_DESCRIPTION)
    parser.add_argument("--wait", action="store_true",
                        help="wait until the demo's API and console answer (after the launcher started them)")
    args = parser.parse_args(argv)
    if args.wait:
        left = wait_for(PORTS, WAIT_S)
        for port in left:
            print(f"[!] Nothing answers on port {port} after {WAIT_S} seconds - read the demo's windows.",
                  file=sys.stderr)
        return 1 if left else 0
    # imported here: the ports' question alone (the keep and reset steps' too) reads no setting (L4)
    from app.config import settings
    problems = settings.key_problems()           # names the settings, never their values (SR-15)
    for problem in problems:
        print(f"[ERROR] {problem}.", file=sys.stderr)
    if problems:
        print("        The demo needs this install's own keys in backend\\.env - "
              "backend\\scripts\\make_local_secrets.py writes them.", file=sys.stderr)
    busy = taken(PORTS)
    for port in busy:
        print(f"[ERROR] Something already answers on port {port}. The demo itself, started already? Close "
              "this window only. The real install or the preview servers? Close that first: the demo needs "
              "the port for itself.", file=sys.stderr)
    return 1 if problems or busy else 0


if __name__ == "__main__":
    sys.exit(main())
