"""The operator's import of the registries' file (Phase 7b, N183, N215) - for
an install with COUNTRY_DOWNLOAD off, or to load a file now:

    python -m app.countries import <file or folder>...

The NRO's combined file (nro-delegated-stats) or the five registries' own
(delegated-<registry>-extended-...); a folder gives the registry files in it.
The checks of the daily download apply: the parse, each registry at least 80 %
of the table in use; the table is written beside the old one and swapped in.
A running app reads it at its next upkeep run (within 5 minutes)."""
from __future__ import annotations

import sys

from app.countries import refresh

USAGE = "usage: python -m app.countries import <file or folder>..."


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] != "import":
        print(USAGE, file=sys.stderr)
        return 2
    done, said = refresh.import_files(argv[1:])
    print(said)
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
