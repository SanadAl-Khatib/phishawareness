"""Replace a super administrator who lost their mailbox - run ON THE SERVER:

    python -m app.admin_recovery

It prints a one-time recovery code (valid for 1 hour) on this console. Enter
it on the console's setup screen with the NEW administrator's email address;
the setup link goes there, and when that account is set up the previous super
administrator is disabled. (A lost password needs none of this: "Forgot
password?" on the sign-in page.) Being able to run this on the server is the
proof - nothing is sent anywhere. Phase 5b-1, Gate 1 Q5; see
app/accounts/setup.py.
"""
from __future__ import annotations

import sys

from app.accounts import setup
from app.db import models as m
from app.db.base import SessionLocal


def main(argv: list[str] | None = None) -> int:
    with SessionLocal() as db:
        if not setup.has_active_super_admin(db):
            print("There is no active super administrator yet: use the setup code the "
                  "server prints when it starts.")
            return 1
        code = setup.issue(db, m.SetupPurpose.recovery)
        db.add(m.AuditLog(tenant_id=None, actor="server-console", action="recovery_code_issued"))
        db.commit()
    setup.announce(code, m.SetupPurpose.recovery)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
