"""Fail when a package is locked to different versions for the backend and
the portal (audit M11 follow-up).

setup.ps1 and run_portal.bat install the portal's lock into the backend's
environment, so a mismatch would silently change a package the backend was
tested with. The portal locks are compiled with the backend's as
constraints; this catches a lock regenerated out of order. Regenerate in
this order: backend/requirements.txt, backend/requirements-dev.txt,
portal/requirements.txt, portal/requirements-dev.txt.

    python backend/scripts/check_lock_versions.py      (from the repository root)
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCKS = ("backend/requirements.txt", "backend/requirements-dev.txt",
         "portal/requirements.txt", "portal/requirements-dev.txt")
_PIN = re.compile(r"^([A-Za-z0-9_.-]+)==([^\s;\\]+)")


def mismatches(root: Path = ROOT) -> list[str]:
    seen: dict[str, tuple[str, str]] = {}
    found = []
    for lock in LOCKS:
        for line in (root / lock).read_text(encoding="utf-8").splitlines():
            m = _PIN.match(line)
            if not m:
                continue
            name = re.sub(r"[-_.]+", "-", m[1]).lower()
            version, first = seen.setdefault(name, (m[2], lock))
            if version != m[2]:
                found.append(f"{name}: {version} in {first}, {m[2]} in {lock}")
    return found


if __name__ == "__main__":
    problems = mismatches()
    for p in problems:
        print(p)
    print(f"{len(problems)} version mismatch(es) across {len(LOCKS)} locks")
    sys.exit(1 if problems else 0)
