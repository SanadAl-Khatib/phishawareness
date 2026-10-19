"""Replace a super administrator who lost their mailbox - run ON THE SERVER:

    python -m app.admin_recovery            print a recovery code (valid 1 hour)
    python -m app.admin_recovery --cancel   end an open recovery now
    python -m app.admin_recovery --reset-two-step [--email ADDRESS]
                                            reset the super administrator's
                                            two-step sign-in (lost authenticator
                                            AND recovery codes)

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

from sqlalchemy import func

from app.accounts import mfa, sessions, setup
from app.api import two_step
from app.db import base
from app.db import models as m
from app.mail import mailer

REFUSED = 3
ACTOR = "server-console"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.admin_recovery",
        description="Print a one-time recovery code for a replacement super administrator.")
    parser.add_argument("--cancel", action="store_true",
                        help="end an open recovery: its code stops working and the "
                             "replacement it invited is removed")
    parser.add_argument("--reset-two-step", action="store_true",
                        help="reset the super administrator's two-step sign-in: the "
                             "authenticator and the recovery codes go, and the next "
                             "sign-in sets it up again")
    parser.add_argument("--email", metavar="ADDRESS",
                        help="with --reset-two-step: which super administrator, when "
                             "there are several")
    return parser


def _refuse(message: str) -> int:
    print(message, file=sys.stderr)
    return REFUSED


def _reset_two_step(db, email: str | None) -> int:
    """The super administrator lost their authenticator and their recovery
    codes, and nobody stands above them to reset it: being able to run this
    on the server is the proof. The password is still needed to sign in."""
    if email is not None and not email.strip():        # an unset shell variable: not "no address"
        return _refuse("--email is empty - name the super administrator whose two-step sign-in "
                       "to reset.")
    found = db.query(m.User).filter(m.User.role == m.UserRole.super_admin,
                                    m.User.status == m.UserStatus.active)
    if email is not None:
        found = found.filter(func.lower(m.User.email) == email.strip().lower())
    admins = found.order_by(m.User.email).all()
    if not admins:
        return _refuse("There is no active super administrator"
                       + (f" with the address {email.strip()}." if email else "."))
    if len(admins) > 1:
        return _refuse("There are several super administrators - say which one with "
                       "--email: " + ", ".join(u.email for u in admins))
    user = admins[0]
    sessions.lock_person(db, user.id)
    # the one definition (review C4): a secret still waiting - half way through
    # setting it up - is nothing to reset, as for the route
    if not mfa.is_set_up(db, user.id):
        return _refuse(f"{user.email} has not set up two-step sign-in - there is "
                       "nothing to reset.")
    mfa.reset(db, user.id)
    sessions.revoke_all(db, user.id, sessions.ACCESS_CHANGED)
    db.add(m.AuditLog(tenant_id=None, actor=ACTOR, action="reset_two_step",
                      detail={"id": user.id, "email": user.email}))
    address = user.email
    db.commit()
    two_step.notify(two_step.reset_notice(address, "the server console"))
    if not mailer.wait_until_sent():     # this process ends right after
        print(f"Warning: the notice to {address} may not have gone out - check the mail "
              "settings and tell them yourself.", file=sys.stderr)
    print(f"Two-step sign-in of {address} was reset: every sign-in of the account has "
          "ended, and its next sign-in sets it up again.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)        # --help and unknown arguments stop here
    if args.email is not None and not args.reset_two_step:
        parser.error("--email goes with --reset-two-step")
    if args.cancel and args.reset_two_step:
        parser.error("--cancel and --reset-two-step are two different things")
    print(f"Database: {base.engine.url.render_as_string(hide_password=True)}")
    with base.SessionLocal() as db:
        if args.reset_two_step:
            return _reset_two_step(db, args.email)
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
