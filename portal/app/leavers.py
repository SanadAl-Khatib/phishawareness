"""People who left the organisation, as the sync finds them (app/remediation.py):
marked as departed in PhishAwareness, or removed from its roster - and accounts
that open again, or go to another person. Closing an account, or taking away
what opens it, costs a person something, so everything it is decided by is
here, and what was done is on the portal's record (the Activity list).
"""
from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import delete, select

from app import models as m
from app import pa_client as pa
from app import sessions
from app.accounts import links, mfa
from app.mail import mailer, templates
from app.mail.mailer import mask
from app.security import RESET_BY_OWNER

log = logging.getLogger(__name__)

# who did it, on the portal's record, when no person did (the backend's "portal-service")
SYNC_ACTOR = "the portal's sync"


def on_record(db, user, action: str, *, actor: m.PortalUser | None = None, **detail) -> None:
    """What was done to an account on the portal's record (the Activity
    list), in the caller's transaction: the action says why, `detail` the
    rest. By the sync, unless by `actor` (the employee, using a link)."""
    db.add(m.PortalAuditLog(action=action, actor_id=actor.id if actor else None,
                            actor_email=actor.email if actor else SYNC_ACTOR, subject_id=user.id,
                            subject_email=user.email, detail=detail or None))


def on_record_once(db, user, action: str, **detail) -> None:
    """The same for what a sync finds again at every run: a row only when the
    account's last one of this action says something else."""
    row = m.PortalAuditLog
    last = db.execute(select(row.detail).where(row.subject_id == user.id, row.action == action)
                      .order_by(row.at.desc(), row.id.desc()).limit(1)).scalar()
    if last != detail:
        on_record(db, user, action, **detail)


def close(db, user, now: datetime, action: str) -> None:
    """Someone left: no training, no escalation, no sign-in until they come
    back - signed out wherever they are (audit N9), on the record, all in the
    caller's transaction: a sign-in waiting for the lock then reads
    "departed" and is refused."""
    user.status = m.STATUS_DEPARTED
    user.elevated_since = None
    user.escalation_attempted_at = None
    ended = sessions.revoke_all(db, sessions.EMPLOYEE, user.id, sessions.REMOVED, now=now)
    on_record(db, user, action, sessions_ended=ended)


# --- an account that opens again, or goes to another person (the final review's po-app-2) --
def take_ways_in_away(db, user, now: datetime, *, by_link: bool = False) -> dict:
    """Nothing that was set up for the account until now opens it: every
    sign-in and half-made sign-in ends, the authenticator and the recovery
    codes go, every device is forgotten, the password is set aside
    (RESET_BY_OWNER) and earlier links stop working. The way in is "Forgot
    password?", for whoever reads the mailbox now. `by_link`: they have just
    come that way, with a password of their own - it stays. In the caller's
    transaction; what it did, for the record."""
    ended = sessions.revoke_all(db, sessions.EMPLOYEE, user.id, sessions.ACCESS_CHANGED, now=now)
    if not by_link:
        user.password_hash = RESET_BY_OWNER
        links.revoke(db, user.email, now=now)
    had = mfa.reset(db, user.id)
    forgotten = db.execute(delete(m.PortalDevice).where(m.PortalDevice.user_id == user.id)
                           .execution_options(synchronize_session=False)).rowcount
    return {"sessions_ended": ended, "had_two_step": had, "devices_forgotten": forgotten}


def tell_the_mailbox(email: str, *, new_record: bool) -> None:
    """Why the old password does not work any more, and what to do - the
    sign-in page tells nobody. Once the change is committed; an email that
    cannot go is logged and fails nothing."""
    why = ("your organisation's staff list has a new record for this address, so the onboarding starts again"
           if new_record else
           "your account was closed and is open again: you are on your organisation's staff list")
    try:
        mailer.enqueue(templates.security_notice(
            email, headline="Your account waits for a new password",
            facts=[("Why", why),
                   ("What happens now", "the old password and authenticator app no longer work - open "
                                        "the portal, choose Forgot password on the sign-in page, then "
                                        "set up your authenticator app")],
            closing="Nobody can sign in to the account until then. If you do not expect this, tell your "
                    "administrator."))
    except mailer.MailError as exc:
        log.warning("sync: the notice to %s was not queued: %s", mask(email), exc)


def looks_misbound(out: dict) -> bool:
    """More than half the accounts on no roster record: the portal is most
    likely bound to the wrong PhishAwareness organisation (review SF-3)."""
    return out["not_on_roster"] * 2 > out["synced"]


# --- people removed from the roster (the final review's po-app-1) --------------------------
# why accounts that are not on the staff list stayed open - in the sync's answer, for the administrator
MOST_MISSING = ("More than half of the accounts are not on the staff list, or have another record there, so "
                "nobody was closed - is the tenant ID in Settings the right one? If these people did leave, "
                "add them to the staff list again and mark them as departed.")
LIST_NOT_READ = ("The staff list could not be read whole ({why}), so nobody was closed - the next sync tries "
                 "again.")
NEVER_LINKED = "An account that was never linked to a staff record is not closed by a sync."
NOT_AGREED = "The staff list was changing while it was read - the next sync looks again."
# a result with one of these says nothing about whose organisation this is
_NOT_ANSWERED = {"pa_unreachable", "not_synced", "stays_closed"}
# another record than the account knew, somebody else's or the same person's: when most of the list was made
# anew it may not be whole yet, so nobody is closed by it in that sync (N3830)
_MADE_ANEW = {"new_record", "record_changed"}


def close_removed(db, out: dict, ids: list[str], now: datetime) -> None:
    """A sync's second pass: close the accounts of people who were removed
    from the roster - deleted there, not marked as departed. PhishAwareness is
    asked by address, so its "employee not found" is also what a person with a
    corrected address gets, and everybody when the portal is bound to the
    wrong organisation. So an account is closed only when all of this holds:

    * no more than half of the accounts are missing (looks_misbound), of all
      and of those that were answered for, where one that has just met
      another record counts as missing too: a portal with one account, or most
      of whose people left at once, closes nobody - and says so;
    * the roster's own list came whole: it names everybody the first pass was
      just answered "active" for;
    * neither the account's record (pa_employee_id) nor its address is on that
      list. The record under another address: they work there - reported with
      that address, once on the record, and left open.

    `ids`: the accounts, in the order of out["results"]. What was found is
    said in `out`: closed, address_changed, not_closed (still open and on no
    list) and not_closed_why."""
    results = out["results"]
    pairs = list(zip(ids, results, strict=True))
    off = {uid: res for uid, res in pairs if "not_on_roster" in res["actions"]}
    out.update(closed=0, address_changed=0, not_closed=len(off), not_closed_why=None)
    if not off:
        return
    answered = sum(1 for res in results if not _NOT_ANSWERED.intersection(res["actions"]))
    strangers = len(off) + sum(1 for res in results if _MADE_ANEW.intersection(res["actions"]))
    if looks_misbound(out) or looks_misbound({"not_on_roster": strangers, "synced": answered}):
        out["not_closed_why"] = MOST_MISSING
        return
    linked = dict(db.execute(select(m.PortalUser.id, m.PortalUser.pa_employee_id)).all())
    here = {linked[uid] for uid, res in pairs if res.get("status") not in (None, m.STATUS_DEPARTED)}
    why = [] if all(linked[uid] for uid in off) else [NEVER_LINKED]
    off = {uid: res for uid, res in off.items() if linked[uid]}
    conn = pa.resolve_conn(db)
    db.commit()                      # no transaction is open while PhishAwareness answers
    try:
        people = {one["employee_id"]: one["email"] for one in pa.list_signals(conn)} if off else {}
        if off and not here <= set(people):
            raise pa.PAError("the list names fewer people than were just answered for", kind="answer",
                             detail="it leaves out people who are on it")
    except pa.PAError as exc:
        out["not_closed_why"] = LIST_NOT_READ.format(why=pa.describe(exc))
        return
    addresses = {address.strip().lower() for address in people.values()}
    for uid, res in off.items():
        found = _removed(db, uid, linked[uid], people, addresses, now)
        db.commit()
        if found is None:
            why.append(NOT_AGREED)
            continue
        res["actions"].append(found)
        out["not_closed"] -= 1
        if found == "departed":
            res["status"] = m.STATUS_DEPARTED
            out["closed"] += 1
        else:
            out["address_changed"] += 1
    out["not_closed_why"] = " ".join(dict.fromkeys(why)) or None


def _removed(db, uid: str, record: str, people: dict, addresses: set, now: datetime) -> str | None:
    """One account that is on no roster record, against the whole list:
    "departed" (closed now), "address_changed" (left open), None (the two
    answers do not agree). Read again under the person's lock: a link used
    meanwhile may have given it another record. The caller commits."""
    sessions.lock_subject(db, sessions.EMPLOYEE, uid)
    user = db.get(m.PortalUser, uid, populate_existing=True)
    if user.pa_employee_id != record or user.status == m.STATUS_DEPARTED:
        return None
    address = people.get(record)
    if address is not None and not pa.same_address(address, user.email):
        on_record_once(db, user, "roster_address_changed", address=address)
        return "address_changed"
    if address is not None or user.email.strip().lower() in addresses:
        return None
    close(db, user, now, "account_closed_removed")
    log.info("sync: %s is not on the staff list any more - the account is closed", mask(user.email))
    return "departed"
