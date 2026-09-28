"""Replace a super administrator who lost their mailbox - run ON THE SERVER:

    python -m app.admin_recovery            print a recovery code (valid 1 hour)
    python -m app.admin_recovery --cancel   end an open recovery now

The code is printed on this console. Enter it on the console's setup screen
with the NEW administrator's email address; the setup link goes there, and
when that account is set up the previous super administrator is disabled.
The link ends with the code: a recovery that expires or is cancelled leaves
nothing that could take over later. (A lost password needs none of this:
"Forgot password?" on the sign-in page.) Being able to run this on the server
is the proof - nothing is sent anywhere. Phase 5b-1, Gate 1 Q5; see
app/accounts/setup.py.

It first prints which database it works on (without credentials) - run it
where the server runs (inside its container), with the same DATABASE_URL.
Exit status: 0 done, 2 bad arguments, 3 refused (nothing was changed).
"""
from __future__ import annotations

import argparse
import sys

from app.accounts import setup
from app.db import base
from app.db import models as m

REFUSED = 3
ACTOR = "server-console"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.admin_recovery",
        description="Print a one-time recovery code for a replacement super administrator.")
    parser.add_argument("--cancel", action="store_true",
                        help="end an open recovery: its code stops working and the "
                             "replacement it invited is removed")
    return parser


def _refuse(message: str) -> int:
    print(message, file=sys.stderr)
    return REFUSED


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)     # --help and unknown arguments stop here
    print(f"Database: {base.engine.url.render_as_string(hide_password=True)}")
    with base.SessionLocal() as db:
        if not setup.has_active_super_admin(db):
            return _refuse("There is no active super administrator yet: use the setup code "
                           "the server prints when it starts.")
        if args.cancel:
            row = db.get(m.SetupCode, setup.ROW)
            if (row is None or row.purpose != m.SetupPurpose.recovery) \
                    and not setup.pending_super_admins(db):
                return _refuse("No recovery is open - nothing to cancel.")
            removed = setup.end_recovery(db, reason="cancelled", actor=ACTOR)
            db.commit()
            print("The recovery was cancelled: its code no longer works"
                  + (f"; removed the pending account {', '.join(removed)}." if removed else "."))
            return 0
        # a recovery still open (a leaked code the operator reacts to) ends
        # first - with the replacement it invited (focused review M1)
        setup.end_recovery(db, reason="replaced", actor=ACTOR)
        code = setup.issue(db, m.SetupPurpose.recovery)
        db.add(m.AuditLog(tenant_id=None, actor=ACTOR, action="recovery_code_issued"))
        db.commit()
    setup.announce(code, m.SetupPurpose.recovery)
    return 0


if __name__ == "__main__":
    sys.exit(main())
