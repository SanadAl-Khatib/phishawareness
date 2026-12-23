"""
Is anything on the ports PhishAwareness needs (final security review, scripts-2)?

    Run by Start-PhishAwareness.bat, from the project's folder, before it installs anything and again before
    it opens its windows:   py -3.12 backend\\scripts\\ports_free.py

PhishAwareness started already, the judges' demo (it has the API's port and the console's) or another
program: the launcher then starts nothing. A second start would put a new setup code in the place of the one
the first API's window shows; and beside the demo the browser would open the demo's console, and the portal
would send its service token to the demo's API.

The standard library only: at a first start there is no virtual environment yet.

Exit status: 0 = nothing answers on any of them, 1 = something does - it says on which.
"""

from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))      # beside this file, wherever it is run from

import demo_ready  # noqa: E402  - its question whether a port answers; it reads no setting

# run_api.bat's, run_web.bat's and run_portal.bat's
PORTS = {8000: "the API", 5173: "the console", 8100: "the portal"}


def main() -> int:
    with ThreadPoolExecutor(len(PORTS)) as pool:            # at once: a closed port takes a second to say so
        answers = list(pool.map(demo_ready.answering, PORTS))
    taken = [port for port, answered in zip(PORTS, answers, strict=True) if answered]
    for port in taken:
        print(f"[ERROR] Something already answers on port {port}, which {PORTS[port]} needs.",
              file=sys.stderr)
    if taken:
        print("        PhishAwareness itself, started already? It is at http://localhost:5173 - close this\n"
              "        window only, or close its windows first to start it again. The demo or another\n"
              "        program? Close that first.", file=sys.stderr)
    return 1 if taken else 0


if __name__ == "__main__":
    sys.exit(main())
