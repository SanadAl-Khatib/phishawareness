"""
The remediation / escalation engine - the automatic policy that ties the
portal to PhishAwareness:

  sign-up            -> map to PhishAwareness + assign mandatory onboarding
  onboarding done    -> push a MODERATE baseline floor to PhishAwareness
  phishing failure   -> assign remediation (a ladder: standard -> extended)
  new org policy     -> assign remediation to everyone + require acknowledgement
  stuck High/Critical-> mark 'needs in-person awareness' in PhishAwareness AND
                        raise a ticket to the org's ticketing system

Everything here is idempotent and safe to run repeatedly (the sync loop calls
it on a schedule).
"""
from __future__ import annotations

import logging
import math
import re
import threading
import unicodedata
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import object_session

from app import leavers, sessions, ticket
from app import models as m
from app import pa_client as pa
from app.config import settings
from app.db import NulInText
from app.leavers import looks_misbound
from app.logging_config import one_line
from app.mail.mailer import mask
from app.timeutil import AHEAD

log = logging.getLogger(__name__)

# One sync at a time: two overlapping ones (a double click, two admins, a
# manual sync during the automatic one) could both escalate the same person
# and send duplicate tickets.
_SYNC_LOCK = threading.Lock()
# A failed in-person escalation is retried at most this often (M2).
_ESCALATION_RETRY = timedelta(hours=1)


class SyncBusy(Exception):
    """Another sync is running."""


# why the sync could not sync someone (N1816): said with them in its answer
NOT_SYNCED = ("A text for them holds a NUL character (0x00), which cannot be stored or used - the server log "
              "says where.")

_BAND_RANK = {"Low": 0, "Moderate": 1, "High": 2, "Critical": 3}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _band_rank(b: str) -> int:
    return _BAND_RANK.get(b or "Low", 0)


def ensure_setting(db) -> m.Setting:
    s = db.query(m.Setting).filter_by(id="singleton").first()
    if s is None:
        s = m.Setting(id="singleton")
        db.add(s)
        db.commit()
    return s


# the policy's two numbers: what Settings takes (routes_admin.SettingsIn) and what is used
FLOOR_RANGE = (0, 100)            # an HRS: PhishAwareness refuses any other floor
DAYS_RANGE = (0, 3650)            # 0: at the first sync that sees them elevated
_out_of_range_said: set[tuple] = set()


def _in_range(what: str, limits: tuple[int, int], *candidates):
    """The first of `candidates` (the stored number, the environment's, the
    portal's own) that is set and within `limits`. One that is not in range -
    stored before Settings checked it, or set in the environment - is not
    used, and the log says so once (the final review's po-app-11)."""
    low, high = limits
    refused = []
    for value in candidates:
        if value is None:
            continue
        if low <= value <= high:                     # never true of a NaN
            for bad in refused:
                if (what, str(bad)) not in _out_of_range_said:
                    _out_of_range_said.add((what, str(bad)))
                    log.warning("%s: %s is outside %d to %d and is not used - the portal goes by %s; put it "
                                "right in Settings, or in the environment", what, bad, low, high, value)
            return value
        refused.append(value)
    raise ValueError(f"{what}: the portal's own value is out of range")


def onboarding_floor(db) -> float:
    s = ensure_setting(db)
    return float(_in_range("onboarding floor", FLOOR_RANGE, s.onboarding_floor,
                           settings.ONBOARDING_FLOOR, 35.0))


def inperson_days(db) -> int:
    s = ensure_setting(db)
    return int(_in_range("days before the in-person step", DAYS_RANGE, s.inperson_after_days,
                         settings.INPERSON_AFTER_DAYS, 30))


# --- assignment helpers --------------------------------------------------
def _active_assignment(db, user, module_id):
    return (db.query(m.Assignment)
            .filter(m.Assignment.user_id == user.id,
                    m.Assignment.module_id == module_id,
                    m.Assignment.status != "completed")
            .first())


def _hold(db, user) -> None:
    """One look at what a person has open, and one gift after it, at a time: a
    no-op UPDATE of their row as the first write (as sessions.lock_subject:
    SQLite's write lock; another database: the row's), kept until the caller
    commits. A sync that met the end of somebody's onboarding gave the same
    module twice, because both looked before either wrote (the final security
    review, py-8; N3801). Where a person's sessions are held too, they come
    first (_changes_hands, leavers)."""
    db.execute(update(m.PortalUser).where(m.PortalUser.id == user.id).values(id=m.PortalUser.id)
               .execution_options(synchronize_session=False))


def assign(db, user, module, reason) -> m.Assignment:
    """Assign a module unless the user already has it open (idempotent)."""
    _hold(db, user)
    existing = _active_assignment(db, user, module.id)
    if existing:
        return existing
    a = m.Assignment(user_id=user.id, module_id=module.id, reason=reason)
    db.add(a)
    db.flush()
    return a


def outstanding_assignments(db, user) -> list[m.Assignment]:
    return (db.query(m.Assignment)
            .filter(m.Assignment.user_id == user.id,
                    m.Assignment.status != "completed").all())


# the modules that keep an onboarded account in REMEDIATION while open: given
# after a phishing failure, for a new policy, or as an escalation
_REMEDIATION_REASONS = (m.REASON_FAILURE, m.REASON_POLICY, m.REASON_ESCALATION)


def _remediation_open(db, user) -> bool:
    """Has the account such a module open? Its status then is REMEDIATION
    once it is onboarded - when it comes back (_return), when a module is done
    (_maybe_clear_remediation) and when its onboarding ends
    (_complete_onboarding: the Python review's S4)."""
    return any(a.reason in _REMEDIATION_REASONS for a in outstanding_assignments(db, user))


def unacked_policies(db, user) -> list[m.Policy]:
    acked = {a.policy_id for a in
             db.query(m.PolicyAck).filter_by(user_id=user.id).all()}
    return [p for p in db.query(m.Policy).filter_by(active=True, requires_ack=True).all()
            if p.id not in acked]


def _count(value) -> int | None:
    """A count as PhishAwareness sends it: a whole number, 0 or more. Anything
    else - none sent, null, a text, a fraction, true or false - is no count:
    None (N2921, N2943)."""
    return value if type(value) is int and value >= 0 else None


def _apply_snapshot(user, sig: dict) -> None:
    user.last_hrs = float(sig.get("hrs") or 0.0)
    user.last_band = sig.get("hrs_band") or "Low"
    user.last_campaigns_scored = int(sig.get("campaigns_scored") or 0)
    # None (NULL) when PhishAwareness sends no count of them: one from before
    # Phase 9b sends none, and since its F2 fix (N2926) it sends null for a
    # person whose stored scores are from before its first recompute after its
    # upgrade. Either way - or for an account from before the portal's own
    # Phase 9b upgrade, NULL until its first sync - sync_user goes by the
    # scored campaigns for that sync (N2921)
    user.last_campaigns_engaged = _count(sig.get("campaigns_engaged"))
    if sig.get("employee_id"):
        user.pa_employee_id = sig["employee_id"]


def _has_score(sig: dict) -> bool:
    """Does the signal carry a score? PhishAwareness keeps none for somebody
    who left, and for one who is back none until its next recompute: its 0 /
    Low then is no score, and nothing to judge by (the final review's py-1).
    Only a clear False says so: an older PhishAwareness sends no such key."""
    return sig.get("scored") is not False


def _onboarding_modules(db):
    return (db.query(m.Module)
            .filter_by(kind=m.KIND_ONBOARDING, active=True)
            .order_by(m.Module.level).all())


# --- lifecycle: sign-up + onboarding ------------------------------------
def on_activated(db, user, person: dict) -> None:
    """A new account (its activation link was just used): link it to the
    roster record the activation was checked against (`person`, the
    PhishAwareness by-email signal - audit M1: never left unmapped) and
    assign the mandatory onboarding. The account cannot become 'active'
    until onboarding is complete. The roster is never written to (H3: the
    old sign-up called PhishAwareness's `ensure`). The caller commits."""
    _apply_snapshot(user, person)
    for mod in _onboarding_modules(db):
        assign(db, user, mod, m.REASON_ONBOARDING)
    user.status = m.STATUS_ONBOARDING


def on_confirmed(user, person: dict) -> None:
    """An account made before Phase 5c confirmed its address (Gate 1 Q1):
    link it to the roster record the confirmation was checked against - its
    training history stays as it is (audit M1: such accounts were often never
    mapped). Only the link: the score fields stay for the sync to compare, or a
    failure scored meanwhile would never be remediated (review CR M1).

    The address has another record than the account knew: of the same person
    (_same_name), the account is linked to it (_relink). Else it is another
    person's now, and they were faster than the sync (_changes_hands). The
    password they have just chosen stays; everything else of the old person's
    goes, or their authenticator would stand in the new one's way."""
    if not person.get("employee_id"):
        return
    if _another_person(user, person):
        db = object_session(user)
        was_closed = user.status == m.STATUS_DEPARTED
        done = leavers.take_ways_in_away(db, user, _now(), by_link=True)
        done.update(_start_as_new(db, user, person), was_closed=was_closed)
        leavers.on_record(db, user, "account_reset_new_record", actor=user, **done)
    elif _another_record(user, person):
        _relink(object_session(user), user, person, actor=user)
    user.pa_employee_id = person["employee_id"]


def _another_record(user, sig: dict) -> bool:
    """Has the address another roster record than the one this account is
    linked to? An account never linked has none to compare: its first link is
    no change."""
    return bool(user.pa_employee_id) and sig["employee_id"] != user.pa_employee_id


def _name_words(name) -> list[str]:
    """The words of a name, sorted: without case and accents, whatever stands
    between them - "Al-Khatib, Sanad" has those of "Sanad Al-Khatib"."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", name or "") if not unicodedata.combining(c))
    return sorted(re.findall(r"[^\W_]+", plain.casefold()))


def _same_name(a, b) -> bool:
    """One person's name? One that is missing, on either side, is nobody's."""
    words = _name_words(a)
    return bool(words) and words == _name_words(b)


def _another_person(user, sig: dict) -> bool:
    """Another record with another name than the roster last gave the account.
    With the same name it is the same person's: a roster emptied and imported
    again, or another organisation they were imported into, gives everybody a
    new record - that must lock nobody out (N3830). A name that is missing
    counts as another person, the safe side."""
    return _another_record(user, sig) and not _same_name(user.full_name, sig.get("full_name"))


def _relink(db, user, sig: dict, *, actor=None) -> None:
    """The same person under another record: the account is linked to it, on
    the record, and nothing that is theirs changes. The score is the new
    record's from here on, not compared with the old one's: each record
    counts its own campaigns, and the difference is no failure. That holds
    when the old campaigns are back on the new record by now. When a sync here
    comes first, it keeps 0, and at the next one they count as new: one module
    too many. A campaign deleted and synced again does the same."""
    leavers.on_record(db, user, "roster_record_changed", actor=actor, record_before=user.pa_employee_id,
                      record=sig["employee_id"])
    _apply_snapshot(user, sig)


def _start_as_new(db, user, sig: dict) -> dict:
    """The account is another person's from now on: they start as after an
    activation - the onboarding again, no policy read yet, the score as
    PhishAwareness has theirs now with nothing before it to compare, none of
    the old person's weeks at High or marks, and none of the modules they had
    open: "After a phishing failure" was theirs (N3848). The training done
    stays in the list. What it took, for the record."""
    withdrawn = db.execute(select(m.PolicyAck, m.Policy.title)
                           .join(m.Policy, m.Policy.id == m.PolicyAck.policy_id)
                           .where(m.PolicyAck.user_id == user.id)
                           .order_by(m.PolicyAck.acknowledged_at, m.PolicyAck.id)).all()
    done = {"name_before": user.full_name, "record_before": user.pa_employee_id,
            "record": sig["employee_id"],
            "acknowledgements_withdrawn": [{"policy": title, "at": ack.acknowledged_at.isoformat()}
                                           for ack, title in withdrawn]}
    for ack, _ in withdrawn:
        db.delete(ack)
    unfinished = outstanding_assignments(db, user)
    done["modules_withdrawn"] = [a.module.title for a in unfinished]
    db.execute(delete(m.ExamAttempt).where(m.ExamAttempt.assignment_id.in_([a.id for a in unfinished]))
               .execution_options(synchronize_session=False))       # they hang on the assignment
    for a in unfinished:
        db.delete(a)
    db.flush()
    user.onboarded_at = user.elevated_since = user.escalation_attempted_at = None
    user.inperson_escalated = False
    _apply_snapshot(user, sig)
    for mod in _onboarding_modules(db):
        assign(db, user, mod, m.REASON_ONBOARDING)
    user.status = m.STATUS_ONBOARDING
    return done


def _changes_hands(db, user, sig: dict, now: datetime, res: dict) -> None:
    """A closed account opens again, or its address has another roster record.
    Another record of the same person is only linked (_relink). Otherwise the
    person there now may not be the one who set the account up: it has
    another name - or it was closed, and a directory gives a new hire with the
    same address the old record, whom the portal cannot tell from the same
    person coming back, whatever the name. So nothing of before opens it
    (leavers.take_ways_in_away). Another person starts anew (_start_as_new);
    for one who is back, what was finished stays. One transaction,
    the name with it: a record that cannot be kept (N1816) opens nothing. Then
    the mailbox is told. Judged on the account as it is under the person's
    lock: a link used while PhishAwareness answered (on_confirmed) has made it
    the new person's already, with the password they chose."""
    sessions.lock_subject(db, sessions.EMPLOYEE, user.id)
    db.refresh(user)
    back, another = user.status == m.STATUS_DEPARTED, _another_person(user, sig)
    if _another_record(user, sig) and not another:
        _relink(db, user, sig)
        res["actions"].append("record_changed")
    if not (back or another):
        db.commit()
        return
    done = leavers.take_ways_in_away(db, user, now)
    if another:
        done.update(_start_as_new(db, user, sig), was_closed=back)
        res["actions"].append("new_record")
    if back:
        _return(db, user)
        res["actions"].append("returned")
    _follow_roster(user, sig)
    leavers.on_record(db, user, "account_reset_new_record" if another else "account_reset_returned", **done)
    db.commit()
    leavers.tell_the_mailbox(user.email, new_record=another)


def _finished_by_another(db, user):
    """Was a module finished by the person who had the account before (_start_as_new)? Asked of its status
    and its end. It stays in the list, but it is no training of the person there now (N3849). A change of
    hands recorded while the clock was ahead says nothing: their own training would count as the other's."""
    row = m.PortalAuditLog
    since = db.execute(select(func.max(row.at)).where(
        row.subject_id == user.id, row.action == "account_reset_new_record",
        row.at <= _now() + AHEAD)).scalar()
    return lambda status, at: since is not None and status == "completed" and (at is None or at <= since)


def _all_onboarding_done(db, user) -> bool:
    before = _finished_by_another(db, user)
    ob = [a.status for a in db.query(m.Assignment).filter_by(user_id=user.id, reason=m.REASON_ONBOARDING)
          if not before(a.status, a.completed_at)]
    return bool(ob) and all(status == "completed" for status in ob)


def _complete_onboarding(db, user) -> None:
    user.onboarded_at = _now()
    if user.status == m.STATUS_ONBOARDING:
        # a module given during onboarding - after a failure a sync saw, for a
        # new policy, as an escalation - changed no status then: open, it makes
        # her REMEDIATION now, as when someone comes back (_return; S4)
        user.status = m.STATUS_REMEDIATION if _remediation_open(db, user) else m.STATUS_ACTIVE
    # saved first: whatever PhishAwareness answers next, the finished onboarding
    # stays (the sync pushes a floor that did not arrive) - review SF-1
    db.commit()
    # push the MODERATE baseline into PhishAwareness (audit M1: a failure is
    # logged and the sync pushes it later - _push_missing_floor)
    if user.pa_employee_id:
        floor = onboarding_floor(db)
        before = _snapshot(user)
        try:
            _apply_answer(user, pa.set_risk_floor(db, user.pa_employee_id, floor))
        except pa.PAError as e:
            _floor_failed(user, e, "onboarding floor of %s not pushed yet (%s) - the next sync "
                                   "pushes it")
        else:
            # the answer is a recompute of the whole organisation: a click made
            # during onboarding is in it - judged as at a sync (N3001)
            if _fresh_failure(before, user, floor=floor):
                _remediate(db, user)
    db.commit()


def _apply_answer(user, answer: dict) -> None:
    """The snapshot of a floor write's answer - unless it carries no score:
    they left while it was written, and what was known of them stays."""
    if _has_score(answer):
        _apply_snapshot(user, answer)


def _standing(db, user) -> str:
    """The status of an open account by what is true of it: marked for
    in-person awareness, else the onboarding still to finish, else a module of
    _REMEDIATION_REASONS open, else in good standing."""
    if user.inperson_escalated:
        return m.STATUS_FLAGGED
    if not user.onboarded_at:
        return m.STATUS_ONBOARDING
    return m.STATUS_REMEDIATION if _remediation_open(db, user) else m.STATUS_ACTIVE


# an end is only lost once the request that made it is long over: it saves the pass, then marks the person
# onboarded and writes the floor - a sync in between would do the same beside it
_END_LOST_AFTER = timedelta(minutes=5)


def _mend_onboarding(db, user, now: datetime, res: dict) -> None:
    """Somebody whose onboarding is not over (the final review's po-app-10).
    Every module of it done, and that a while ago: its end was lost (a crash
    between two commits) - it ends here, and _push_missing_floor writes the
    floor by its own rules. None given (they signed up while no onboarding
    module was active): the active ones are given now. None there is: they
    wait, and the sync's answer says so - nobody is called trained who had no
    training. An onboarding module counts whatever it was given for: the
    page gives one by hand as "manual". The person is held before the look
    (_hold), and the end asked for again: another request may have made it."""
    if user.onboarded_at or user.status not in (m.STATUS_ONBOARDING, m.STATUS_FLAGGED):
        return
    _hold(db, user)
    if db.execute(select(m.PortalUser.onboarded_at).where(m.PortalUser.id == user.id)).scalar() is not None:
        return
    given = db.execute(select(m.Assignment.status, m.Assignment.completed_at)
                       .join(m.Module, m.Module.id == m.Assignment.module_id)
                       .where(m.Assignment.user_id == user.id,
                              or_(m.Assignment.reason == m.REASON_ONBOARDING,
                                  m.Module.kind == m.KIND_ONBOARDING))).all()
    before = _finished_by_another(db, user)
    given = [(status, at) for status, at in given if not before(status, at)]
    if not given:
        modules = _onboarding_modules(db)
        for mod in modules:
            assign(db, user, mod, m.REASON_ONBOARDING)
        res["actions"].append("onboarding_given" if modules else "no_onboarding_module")
    elif all(status == "completed" and (at is None or at <= now - _END_LOST_AFTER) for status, at in given):
        user.onboarded_at = now
        user.status = _standing(db, user)
        res["actions"].append("onboarding_ended")


def _maybe_clear_remediation(db, user) -> None:
    if not _remediation_open(db, user) and user.status == m.STATUS_REMEDIATION:
        user.status = m.STATUS_ACTIVE
        db.commit()


def on_module_completed(db, user, assignment) -> None:
    """Called when an assignment is freshly marked completed (dwell + exam)."""
    if assignment.reason == m.REASON_ONBOARDING or user.status == m.STATUS_ONBOARDING:
        if _all_onboarding_done(db, user):
            _complete_onboarding(db, user)
    _maybe_clear_remediation(db, user)


# --- policy uploads ------------------------------------------------------
def _default_policy_module(db):
    mod = db.query(m.Module).filter_by(kind=m.KIND_POLICY, active=True).first()
    if mod:
        return mod
    return (db.query(m.Module)
            .filter_by(kind=m.KIND_REMEDIATION, active=True)
            .order_by(m.Module.level).first())


def _policy_module(db, policy):
    mod = None
    if policy.remediation_module_key:
        mod = (db.query(m.Module)
               .filter_by(key=policy.remediation_module_key, active=True).first())
    return mod or _default_policy_module(db)


def on_policy_created(db, policy) -> int:
    """A new policy (or version) is uploaded: everyone must acknowledge it, and
    (if configured) everyone is assigned a remediation module to re-train."""
    if not policy.triggers_remediation:
        db.commit()
        return 0
    mod = _policy_module(db, policy)
    n = 0
    if mod:
        for user in db.query(m.PortalUser).filter(
                m.PortalUser.status != m.STATUS_DEPARTED):
            assign(db, user, mod, m.REASON_POLICY)
            if user.status == m.STATUS_ACTIVE:
                user.status = m.STATUS_REMEDIATION
            n += 1
    db.commit()
    return n


# --- failure ladder ------------------------------------------------------
def _next_remediation_module(db, user):
    """The remediation ladder: first not-yet-completed level; if the user has
    an open one already, keep it; if all levels are done, repeat the deepest
    (the 'extended' module) for a persistent re-offender."""
    completed = {a.module_id for a in db.query(m.Assignment)
                 .filter_by(user_id=user.id, status="completed").all()}
    ladder = (db.query(m.Module)
              .filter_by(kind=m.KIND_REMEDIATION, active=True)
              .order_by(m.Module.level).all())
    if not ladder:
        return None
    for mod in ladder:
        open_a = _active_assignment(db, user, mod.id)
        if open_a:
            return mod            # already working this level
        if mod.id not in completed:
            return mod            # next fresh level
    return ladder[-1]             # all done -> repeat the deepest


# --- in-person escalation ------------------------------------------------
# An escalation is only recorded once PhishAwareness has the flag and the
# ticket went out or may have (or ticketing is off); otherwise nothing changes locally
# and the next sync tries again - it used to be recorded regardless, so a
# failed flag or ticket was never retried (audit M2).
def _why_inperson(user, days: int) -> str:
    return (f"Stuck {user.last_band} for {days} days despite automated "
            f"remediation (HRS {user.last_hrs}).")


def _escalate_inperson(db, user, days: int, pa_flagged: bool = False) -> bool:
    reason = _why_inperson(user, days)
    _save_before_calling_out(db)
    if user.pa_employee_id and not pa_flagged:
        try:
            pa.set_inperson_flag(db, user.pa_employee_id, True, reason)
        except pa.PAError as e:
            log.warning("in-person escalation of %s postponed: PhishAwareness "
                        "did not take the flag (%s)", mask(user.email), pa.describe(e))
            return False
    sent = ticket.raise_inperson_ticket(db, user, days, reason)
    if sent.get("maybe_sent"):
        # done with: the same ticket every hour is what the ticketing system would get (the final review's
        # critic-7). PhishAwareness has the mark; the ticket log says that this one is to be looked for
        log.warning("in-person escalation of %s: the ticket %s", mask(user.email),
                    one_line(sent.get("response"), 300))
    elif not sent.get("ok") and not sent.get("disabled"):
        log.warning("in-person escalation of %s postponed: the ticket failed (%s)", mask(user.email),
                    one_line(sent.get("response") or sent.get("reason") or f"HTTP {sent.get('status_code')}"))
        return False
    user.inperson_escalated = True
    user.status = m.STATUS_FLAGGED
    return True


def _mark_again(db, user, days: int) -> bool:
    """The mark is here and not in PhishAwareness, which keeps it on the staff record: the person has a new
    one (_relink). It is set there again. No second ticket (N3847)."""
    _save_before_calling_out(db)
    try:
        pa.set_inperson_flag(db, user.pa_employee_id, True, _why_inperson(user, days))
    except pa.PAError as e:
        log.warning("the in-person mark of %s was not set again (%s)", mask(user.email), pa.describe(e))
        return False
    return True


def _deescalate_inperson(db, user) -> bool:
    _save_before_calling_out(db)
    if user.pa_employee_id:
        try:
            pa.set_inperson_flag(db, user.pa_employee_id, False, None)
        except pa.PAError as e:
            log.warning("clearing the in-person flag of %s postponed (%s)",
                        mask(user.email), pa.describe(e))
            return False
    user.inperson_escalated = False
    if user.status == m.STATUS_FLAGGED:
        user.status = _standing(db, user)
    return True


def _save_before_calling_out(db) -> None:
    """Commit what the sync has decided so far before it waits on
    PhishAwareness or the ticket webhook: a pending write holds SQLite's write
    lock, and a sign-up's link write behind it gave up with "database is
    locked" - the activation email was lost (review DB-1)."""
    db.commit()


# --- the sync: pull PA signal, apply the whole policy --------------------
def _failed_again(engaged_before: int | None, engaged_now: int | None,
                  scored_before: int, scored_now: int) -> bool:
    """A new phishing failure since the last sync: more of the person's
    campaigns ENGAGED with - a click or deeper, as PhishAwareness counts them
    (Phase 9b, the user's answer 6, N2920). A report or an open alone engages
    nothing: the count of SCORED campaigns the sync went by before rises for
    those too, and an elevated person who reported a new simulation was given
    a module "after a phishing failure" (GATE1_PHASE9B.md 6.1).

    Not known on one side - an account from before the portal's Phase 9b
    upgrade at its first sync (NULL kept); a PhishAwareness that sends no
    count (an older one); a person whose stored scores PhishAwareness keeps
    from before its first recompute after its own upgrade (it sends null for
    them until then - its F2 fix, N2926) - the old rule for that sync, a new
    campaign scored (N2921): a failure that rule sees is not passed over for
    want of the count, at the cost of a module after a report or an open, as
    every sync gave before. The count is kept from then on."""
    if engaged_before is None or engaged_now is None:
        return scored_now > scored_before
    return engaged_now > engaged_before


_ELEVATED = ("High", "Critical")


def _snapshot(user) -> tuple[int, int | None, str]:
    """What the account keeps of the last look that a fresh failure is judged
    by: the campaigns scored, those engaged with, the band."""
    return user.last_campaigns_scored, user.last_campaigns_engaged, user.last_band


def _floor_held(sig: dict) -> float | None:
    """The floor PhishAwareness says it holds the person at: its signal's
    risk_floor when that is a number a score can be held at - a whole or a
    decimal number, finite (JSON has no other), never a yes or no. None
    otherwise: no floor to judge by."""
    value = sig.get("risk_floor")
    if type(value) in (int, float) and math.isfinite(value):
        return float(value)
    return None


def _fresh_failure(before: tuple[int, int | None, str], user, *,
                   floor: float | None = None) -> bool:
    """A fresh phishing failure between `before` - the account's snapshot until
    now (_snapshot) - and the one just kept from what PhishAwareness says now:
    elevated now (High or Critical) AND a new campaign engaged with
    (_failed_again) or the band climbed.

    The one rule of every look (N3001, the review's P5): the sync's signal, and
    the answer of a floor write (`floor`: the value the portal sent; at a sync,
    the one its signal says is held, _floor_held - the Python review's S2) -
    PhishAwareness recomputes the whole organisation for it, so the answer can
    hold a click no sync has seen (since its F2 fix the signal serves the
    scores the last recompute stored); kept unseen, as before, that failure
    was lost, not delayed. The band the floor itself sets is no failure: a
    score below the floor comes back held at it - round(floor, 1), the HRS's
    one decimal (its scoring/service.py) - with the floor's band. The default
    floor (35) is Moderate; an administrator's floor of 50 or more is High.

    Nor is a climb at the one look where the count of campaigns engaged with
    first becomes known - none kept, a count now (N3000, the review's P1 =
    M1): that look always comes after PhishAwareness's first recompute under
    the version that stores the count (since its F2 fix it sends null for
    scores stored before), and that recompute applies its 180-day half-life
    too, which alone lifts people a band with nothing new done - a lone
    Tier-3 click and submission 60 days old: 45.4 Moderate at 90 days, 57.1
    High at 180 (at Tier 2 or 1 it stays Moderate at both). Nor at the look
    where it stops - a count kept, none now (the MLE review's T1): the way
    back (PhishAwareness restored to the copy its upgrade kept, or on its old
    version again) puts the 90-day scores back, which lift others a band. A
    new campaign scored is still a failure at either look (_failed_again: a
    side not known); before it and after it a climb is one."""
    scored, engaged, band = before
    if user.last_band not in _ELEVATED:
        return False
    if _failed_again(engaged, user.last_campaigns_engaged, scored, user.last_campaigns_scored):
        return True
    if (engaged is None) != (user.last_campaigns_engaged is None):
        return False                     # the count's first look, or its last (N3000, T1)
    if floor is not None and user.last_hrs <= round(floor, 1):
        return False
    return _band_rank(user.last_band) > _band_rank(band)


def _remediate(db, user, res: dict | None = None) -> None:
    """A fresh failure: the next remediation module on the ladder, the status
    REMEDIATION. A second one at the same sync (its signal and its floor
    write's answer) finds that module open - the same one, said once. The
    person is held before the ladder is asked, so two looks at one moment
    choose one after the other."""
    _hold(db, user)
    mod = _next_remediation_module(db, user)
    if mod:
        assign(db, user, mod, m.REASON_FAILURE)
        if user.status == m.STATUS_ACTIVE:
            user.status = m.STATUS_REMEDIATION
        action = f"remediation:{mod.key}"
        if res is not None and action not in res["actions"]:
            res["actions"].append(action)


def sync_user(db, user, now: datetime | None = None) -> dict:
    now = now or _now()
    res = {"email": user.email, "actions": []}
    try:
        sig = pa.get_by_email(db, user.email)
    except pa.PAError as e:
        # no last_synced_at: PhishAwareness did not answer for this account
        # (the admin overview's "last sync" said it had - review SF-3)
        if pa.not_on_roster(e) and user.status == m.STATUS_DEPARTED:
            res["actions"].append("stays_closed")            # closed here already: nothing to do, or to say
            return res
        if pa.not_on_roster(e):          # audit M1: not an outage - tell the operator
            log.warning("sync: %s has a portal account but is on no roster record",
                        mask(user.email))
            res["actions"].append("not_on_roster")
        else:
            res["actions"].append("pa_unreachable")
            res["why"] = pa.describe(e)      # one summary line per sync (_sync_all)
        res["error"] = str(e)
        return res

    # Someone PhishAwareness marks as departed (M6) is closed here too: no
    # training, no escalation, no sign-in - until they come back.
    if sig.get("active") is False:
        if user.status != m.STATUS_DEPARTED:
            leavers.close(db, user, now, "account_closed_inactive")
            res["actions"].append("departed")
        user.last_synced_at = now
        db.commit()
        res.update(status=user.status)
        return res
    if user.status == m.STATUS_DEPARTED or _another_record(user, sig):
        _changes_hands(db, user, sig, now, res)
    if not _has_score(sig):
        return _sync_unscored(db, user, sig, now, res)

    before = _snapshot(user)
    _apply_snapshot(user, sig)           # also (re)maps pa_employee_id (audit M1)
    _follow_roster(user, sig)
    band = user.last_band
    elevated = band in _ELEVATED

    # a fresh failure (a new campaign engaged with, or band climbed) while elevated -
    # the band of the floor PhishAwareness holds is none: a floor write whose
    # answer was lost may have stored it, and this is the first look at it (S2)
    if _fresh_failure(before, user, floor=_floor_held(sig)):
        _remediate(db, user, res)

    # elevated-duration tracking -> in-person + ticket
    if elevated:
        # a time later than now is of a clock that was ahead, here and below: it counts as none (N3850)
        if user.elevated_since is None or user.elevated_since > now + AHEAD:
            user.elevated_since = now
        days = (now - user.elevated_since).days
        # False alone: a PhishAwareness that sends no mark says nothing about it
        lost = user.inperson_escalated and sig.get("needs_inperson_awareness") is False
        if lost or (days >= inperson_days(db) and not user.inperson_escalated):
            last = user.escalation_attempted_at
            if last is not None and now - _ESCALATION_RETRY < last <= now + AHEAD:
                res["actions"].append("inperson_pending")        # not every sync
            else:
                user.escalation_attempted_at = now
                done = _mark_again(db, user, days) if lost else _escalate_inperson(
                    db, user, days, pa_flagged=bool(sig.get("needs_inperson_awareness")))
                if done:
                    user.escalation_attempted_at = None
                res["actions"].append(("inperson_marked_again" if lost else "inperson_escalated") if done
                                      else "inperson_pending")
    else:
        if user.elevated_since is not None:
            user.elevated_since = None
        user.escalation_attempted_at = None
        # PhishAwareness's own flag counts too: it can be set without a local
        # escalation (the ticket failed) or survive a departure (review of M2)
        if user.inperson_escalated or sig.get("needs_inperson_awareness"):
            done = _deescalate_inperson(db, user)
            res["actions"].append("inperson_cleared" if done else "inperson_clear_pending")

    _mend_onboarding(db, user, now, res)
    _push_missing_floor(db, user, sig, res)
    user.last_synced_at = now
    db.commit()
    res.update(hrs=user.last_hrs, band=band, status=user.status)
    return res


def _sync_unscored(db, user, sig: dict, now: datetime, res: dict) -> dict:
    """An active person without a score (_has_score): who they are is
    followed, a missing floor pushed (its answer comes after a recompute, so
    it has one) - and what the portal last knew of their risk stays: the
    snapshot, the weeks at High, the mark. Nothing is judged."""
    user.pa_employee_id = sig["employee_id"]
    _follow_roster(user, sig)
    _mend_onboarding(db, user, now, res)
    _push_missing_floor(db, user, sig, res)
    user.last_synced_at = now
    db.commit()
    res.update(hrs=user.last_hrs, band=user.last_band, status=user.status)
    return res


def _follow_roster(user, sig: dict) -> None:
    """Who someone is comes from the roster (H3): the sync keeps the name,
    department, job title and seniority as PhishAwareness has them."""
    for field in ("full_name", "department", "job_title", "seniority_level"):
        if sig.get(field):
            setattr(user, field, sig[field])


def _floor_failed(user, e: pa.PAError, not_pushed: str) -> None:
    """Log a floor write that failed. PhishAwareness stores the floor before
    it recomputes, so when the request reached it whole and no usable answer
    came back - a read timed out (a large organisation's recompute can outlast
    the portal's wait), a 500 - the floor may be there (pa.may_have_been_done):
    said so, and the next sync looks - its signal's risk_floor; it pushes the
    floor only if there is none. Otherwise `not_pushed` (the Python review's
    S2)."""
    said = ("onboarding floor of %s may have been stored (%s) - the next sync looks"
            if pa.may_have_been_done(e) else not_pushed)
    log.warning(said, mask(user.email), pa.describe(e))


def _push_missing_floor(db, user, sig: dict, res: dict) -> None:
    """Audit M1: the onboarding floor push may have failed (PhishAwareness
    unreachable at that moment). Only the portal sets a floor, so an
    onboarded person without one in PhishAwareness is one to push again -
    but never for an account whose address is not confirmed: it may have been
    made by someone else with this address (audit H3, review S3)."""
    if not (user.onboarded_at and user.pa_employee_id) or sig.get("risk_floor") is not None:
        return
    if user.confirmed_at is None:
        return
    floor = onboarding_floor(db)
    before = _snapshot(user)
    _save_before_calling_out(db)
    try:
        _apply_answer(user, pa.set_risk_floor(db, user.pa_employee_id, floor))
        res["actions"].append("floor_pushed")
    except pa.PAError as e:
        _floor_failed(user, e, "onboarding floor of %s still not pushed (%s)")
        res["actions"].append("floor_pending")
        return
    # the answer is a recompute of the whole organisation, newer than the
    # signal just compared: judged by the same rule before it is kept (N3001)
    if _fresh_failure(before, user, floor=floor):
        _remediate(db, user, res)


def _return(db, user) -> None:
    """Someone who left is back: catch up on policies that asked for
    re-training while they were away, and resume any open work - with the mark
    for in-person awareness they left with, until a score says otherwise."""
    acked = {a.policy_id for a in db.query(m.PolicyAck).filter_by(user_id=user.id)}
    for policy in db.query(m.Policy).filter_by(active=True, triggers_remediation=True):
        mod = _policy_module(db, policy) if policy.id not in acked else None
        if mod:
            assign(db, user, mod, m.REASON_POLICY)
    user.status = _standing(db, user)


# what a sync finds without changing anything
_NO_CHANGE = {"pa_unreachable", "not_on_roster", "not_synced", "stays_closed", "address_changed",
              "no_onboarding_module"}


def sync_all(db, now: datetime | None = None) -> dict:
    if not _SYNC_LOCK.acquire(blocking=False):
        raise SyncBusy()
    try:
        return _sync_all(db, now)
    finally:
        _SYNC_LOCK.release()


def _sync_all(db, now: datetime | None = None) -> dict:
    now = now or _now()
    users = db.query(m.PortalUser).all()
    results, ids = [], []
    for user in users:
        email = user.email
        ids.append(user.id)
        try:
            results.append(sync_user(db, user, now))
        except NulInText as refused:
            # a text met in this person's sync holds a NUL - their record in PhishAwareness, or a
            # text kept from before the guard: nothing of their sync is kept, they are named among
            # those not synced, and everyone else is synced (N1816, review S56b-1)
            db.rollback()
            log.warning("sync: %s was not synced - a text for them holds a NUL character (0x00): %s",
                        mask(email), refused.where)
            results.append({"email": email, "actions": ["not_synced"], "why": NOT_SYNCED})
    down = [r for r in results if "pa_unreachable" in r["actions"]]
    if down:      # review SF-2: a manual sync used to say nothing at all
        log.warning("sync: PhishAwareness could not be asked about %d of %d accounts (%s)",
                    len(down), len(results), "; ".join(sorted({r["why"] for r in down})))
    # an account closed earlier and on no roster record any more is not counted: it is as it should be, and
    # says nothing about the organisation the portal is bound to
    out = {"synced": sum(1 for r in results if "stays_closed" not in r["actions"]), "changed": 0,
           "not_on_roster": sum(1 for r in results if "not_on_roster" in r["actions"]),
           "unreachable": len(down),
           "not_synced": sum(1 for r in results if "not_synced" in r["actions"]), "results": results}
    if looks_misbound(out):
        log.warning("sync: %d of %d accounts are on no roster record - is the portal bound "
                    "to the right PhishAwareness organisation (its tenant id)?",
                    out["not_on_roster"], out["synced"])
    out["reset"] = sum(1 for r in results if {"returned", "new_record"}.intersection(r["actions"]))
    out["record_changed"] = sum(1 for r in results if "record_changed" in r["actions"])
    if out["record_changed"]:
        log.info("sync: %d accounts were linked to a new staff record of the same name - was the staff list "
                 "imported again?", out["record_changed"])
    leavers.close_removed(db, out, ids, now)
    if out["not_closed"]:
        log.warning("sync: %d accounts on no roster record stay open: %s", out["not_closed"],
                    one_line(out["not_closed_why"], 300))
    out["no_onboarding_module"] = sum(1 for r in results if "no_onboarding_module" in r["actions"])
    if out["no_onboarding_module"]:
        log.warning("sync: %d people wait for an onboarding that has no module - make one of the kind "
                    "onboarding (Modules), and the next sync gives it to them", out["no_onboarding_module"])
    out["changed"] = sum(1 for r in results if set(r["actions"]) - _NO_CHANGE)
    return out
