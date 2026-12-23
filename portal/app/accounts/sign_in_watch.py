"""The sign-in watch for employees (Phase 7a; design calls N2-N4, N7, N14, N25-N27
and the Gate 1 answers Q2, Q4 (b)) - the backend's rules (backend
app/accounts/sign_in_watch.py), for the portal: what an employee is told about
their sign-ins - and, when it is high risk, their administrators.

* A completed sign-in (signed_in) gives its browser the device cookie, renewed
  every time, and is recorded as that employee's device. Its browser is a NEW
  DEVICE unless it carries the employee's device cookie; its network
  (sessions.ip_prefix) is NEW when none of the employee's completed sign-ins
  used it in the last LOOK_BACK. The account's first sign-in is quiet; so is -
  the upgrade day (N3) - the first one from a browser and network that
  completed a sign-in in the last LOOK_BACK while the employee has no device
  yet. A new device: an email, at most one per NEW_DEVICE_EVERY per employee
  and browser (a browser that refuses cookies is told about once a day); a
  known device on a new network: an email, at most one per NEW_NETWORK_EVERY
  per account (Q4 b); both at once: ONE email. The employee's device cookie
  from another browser (sessions.same_browser) was COPIED: the browser gets a
  fresh cookie, the sign-in stands (both steps passed), and the employee is
  told at once.
* The password right, then too many wrong codes (tries_used_up): the employee
  is told at once - at most once per TRIES_EVERY.
* Wrong codes locked the account's code checks (code_locked): the employee is
  told, once per lock (the lock ladder bounds them).
* A session used from another browser than it signed in with ended
  (different_browser - security.require_same_browser, N6 (i)): the employee
  is told at once - once: a session ends once.
* A session asked for the code on a network it had not used (N19 -
  app/accounts/networks.py writes the network_paused event, which the upkeep
  job tells DELAY later unless the code came); the code wrong too often
  there ended it (network_code_failed): the employee is told at once.
* The password right, then the sign-in stopped part-way (unfinished - no
  code, or the set-up of two-step sign-in not finished): told DELAY after
  that unfinished sign-in ran out, by the upkeep job (still_news says when
  not; stopped_notice is the one email) - its event is deleted when the
  sign-in is completed or its tries are used up (told at once then).
* A sign-in from outside the organisation's trusted countries (Phase 7b, N189,
  N190 - outside_country, THE writer of its two kinds): Alert lets it in - on
  record and on the administrators' list, the employee told (a new-device or
  new-network email of the same sign-in goes inside that one, N189), at most
  once per OUTSIDE_EVERY per country; Block stops it - the same, as
  blocked_country, at most once per BLOCKED_EVERY per country; Block with an
  allowance lets it in quietly (on the Security page only). Once per session,
  network and kind; at most OUTSIDE_PER_SESSION_HOUR a session an hour (S4).
* Copied cookies, too many wrong codes, locks and the ended sessions wait on the administrators'
  list (listed_at - N20, the Activity list). The high-risk ones (HIGH_RISK,
  Q2) are also for the organisation's administrators: the portal does not
  know who they are - PhishAwareness does - so such an event waits
  (`admins_after`) until the upkeep job has given it to PhishAwareness's
  alert endpoint (N12; `admins_told_at`): an outbox.

Every event is a row of portal_sign_in_events, and the throttles read those
rows - not memory: a restart or a second worker must not send again (N14).
Everything runs in the caller's transaction, under the person's lock, and
RETURNS the emails: the caller sends them (two_step.notify) once it has
COMMITTED - nothing is mailed for what rolls back. The User-Agent is the
browser's own claim: this tells a different browser apart, it proves nothing.
"""
from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import replace
from datetime import datetime, timedelta
from functools import partial
from typing import NamedTuple

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app import models as m
from app import sessions
from app.accounts import devices, trusted_countries
from app.countries import country_of, name_of
from app.countries.lookup import CREDIT, NO_COUNTRY
from app.countries.standing import Standing
from app.db import SessionLocal
from app.mail import mailer, templates
from app.timeutil import AHEAD, as_utc

log = logging.getLogger(__name__)

# the kinds of event (portal_sign_in_events.kind) this module writes
NEW_DEVICE_KIND = "new_device"          # a completed sign-in from a browser not seen before
NEW_NETWORK_KIND = "new_network"        # ... from a known one, on a network not used for 90 days
COPIED_KIND = "copied_device"           # ... with a device cookie another browser was given
TRIES_KIND = "tries_used_up"            # the password was right, then too many wrong codes
LOCK_KIND = "code_lock"                 # wrong codes locked the account's code checks
DIFFERENT_BROWSER_KIND = "different_browser"   # a session used from another browser - it ended (N6 i)
NETWORK_PAUSED_KIND = "network_paused"   # a session asked for the code on a new network (N19) - told later
NETWORK_CODES_KIND = "network_code_failed"   # ... and the code was wrong too often there - it ended
DEVICE_FORGOTTEN_KIND = "device_forgotten"   # the employee forgot a device (the Security page, N40)
WASNT_ME_KIND = "wasnt_me"               # the employee said a sign-in wasn't them (N9, Q3)
WRONG_PASSWORD_KIND = "wrong_password"   # wrong passwords typed for the account, per minute (Q5)
UNFINISHED_KIND = "unfinished"           # the password was right, the second step still to come - told later
HEAVY_GUESSING_KIND = "heavy_guessing"   # many wrong passwords on the account in an hour - listed (Q5)
WASNT_ME_MAIL_FAILED_KIND = "wasnt_me_mail_failed"   # "This wasn't me": its reset link not sent - listed
OUTSIDE_KIND = "outside_country"         # from outside the trusted countries, let in (Phase 7b, N189)
BLOCKED_KIND = "blocked_country"         # ... stopped by Block (N190) - both listed, high risk
# what the organisation's administrators hear of too, through PhishAwareness (Q2) -
# exactly the kinds its alert endpoint takes (N12; a test reads them from its source)
HIGH_RISK = frozenset({COPIED_KIND, LOCK_KIND, DIFFERENT_BROWSER_KIND, NETWORK_CODES_KIND, WASNT_ME_KIND,
                       OUTSIDE_KIND, BLOCKED_KIND})
COUNTRY_KINDS = (OUTSIDE_KIND, BLOCKED_KIND)
# the Security page's events list: every kind but the wrong passwords (their own list) -
# named, so ix_portal_sign_in_events_user_kind reads only these (review DB5): an
# account under guessing has many wrong_password rows. A new kind goes here too (a
# test reads the *_KIND names)
EVENT_KINDS = (NEW_DEVICE_KIND, NEW_NETWORK_KIND, COPIED_KIND, TRIES_KIND, LOCK_KIND, DIFFERENT_BROWSER_KIND,
               NETWORK_PAUSED_KIND, NETWORK_CODES_KIND, DEVICE_FORGOTTEN_KIND, WASNT_ME_KIND, UNFINISHED_KIND,
               HEAVY_GUESSING_KIND, WASNT_ME_MAIL_FAILED_KIND, OUTSIDE_KIND, BLOCKED_KIND)
DELAY = timedelta(minutes=15)            # a sign-in that stopped part-way: told this long after (N7)
DELAYED_EVERY = timedelta(hours=1)       # at most one such email per employee
DELAYED_GIVE_UP = timedelta(days=1)      # refused when its event is this old: given up, still listed (N131)
DELAYED_KINDS = (UNFINISHED_KIND, NETWORK_PAUSED_KIND)
LISTED_WHEN_TOLD = (UNFINISHED_KIND,)    # the password was right (N20) - on the administrators' list
LINES_MAX = 10                           # such sign-ins listed in one email - then how many more (N123)
_TOLD_OR_DONE = (sessions.COMPLETED, sessions.TOO_MANY_CODES, sessions.ENDED_BY_OWNER, sessions.REPORTED)

LOOK_BACK = timedelta(days=90)           # a network, a browser "seen before" (N3, N4)
NEW_DEVICE_EVERY = timedelta(hours=24)   # per employee and browser (N14)
NEW_NETWORK_EVERY = timedelta(hours=24)  # per account (Q4 b)
TRIES_EVERY = timedelta(hours=1)         # per employee (N7)
OUTSIDE_EVERY = timedelta(hours=24)      # Alert: one employee's email, one administrators' alert a country
BLOCKED_EVERY = timedelta(hours=1)       # Block: the same, per hour
OUTSIDE_PER_SESSION_HOUR = 20            # a session's outside events an hour at most (S4, N326) ...
OVER_LOG_EVERY = timedelta(days=1)       # ... and the line that says so: at once, then about once a day

# the emails' headlines - the backend's words
NEW_DEVICE = "Your account was signed in from a new device"
NEW_NETWORK = "Your account was signed in from a new network"
OUTSIDE = "Your account was signed in from outside the countries your organisation trusts"
BLOCKED = "A sign-in to your account was stopped: it came from outside the countries your organisation trusts"
BLOCKED_IF_YOU = ("If this was you, an administrator of your organisation must allow sign-ins from there "
                  "first - your administrators have been told. Sign in again once they have allowed it.")
NEW_DEVICE_FACT = ("New device", "yes - this browser had not signed in to your account before")
RUNNING_OUTSIDE = "Your signed-in account was used from outside the countries your organisation trusts"
RUNNING_BLOCKED = ("Your signed-in account was refused on a network outside the countries your organisation "
                   "trusts")
RUNNING_BLOCKED_IF_YOU = ("If this was you, an administrator of your organisation must allow it first - "
                          "your administrators have been told. You can go on from there once they have "
                          "allowed it.")
# the employee's headline - by (running, stopped)
_OUTSIDE_WORDS = {(False, False): OUTSIDE, (False, True): BLOCKED, (True, False): RUNNING_OUTSIDE,
                  (True, True): RUNNING_BLOCKED}
COPIED = "Your account was signed in with a device cookie copied from another browser"
TRIES_USED_UP = "Your password was typed, then too many wrong codes"
LOCKED = "Code checks for your account are locked after too many wrong codes"
DIFFERENT_BROWSER = "Your sign-in was used from another browser and was ended"
NETWORK_CODES = "Wrong codes were typed for your sign-in from a new network - it was ended"
WASNT_ME = "You said a sign-in to your account wasn't you - it waits for a new password"
STOPPED = "A sign-in to your account stopped part-way"
_STOPPED_WORDS = {
    (UNFINISHED_KIND, "code"): "the password was typed - then no code",
    (UNFINISHED_KIND, "set_up"): ("the password was typed - then the set-up of two-step sign-in was not "
                                  "finished"),
    NETWORK_PAUSED_KIND: "your sign-in was used from a new network - and no code was typed there",
}
_STOPPED_FACT = ("What it means", "whoever did it knows your password - or, on a new network, has your "
                                  "sign-in; if it was not you, change your password or say \"This wasn't "
                                  "me\" on the portal's Security page")

_NEW_NETWORK_FACT = ("New network", "yes - your account had not used it in the last 90 days")
_COPIED_FACT = ("What it means", "the browser that signed in carried the device cookie the portal "
                                 "gave another browser - it was probably copied; your administrators "
                                 "are told too")
_TRIES_FACT = ("What it means", "whoever typed it knows your password - if it was not you, change it")
_LOCKED_FACT = ("What it means", "until then no code is checked, not even a right one")
# a fact's value is cut at 200 characters by the template (templates.security_notice)
_DIFFERENT_BROWSER_FACT = ("What it means", "your sign-in's cookie was probably copied to another browser - "
                                            "it was ended and your administrators are told; if you did not "
                                            "switch browsers, check that computer and the portal's "
                                            "Security page")
_NETWORK_CODES_FACT = ("What it means", "your sign-in was used from a network it had not used and the code "
                                        "asked for there was wrong too often - it was ended and your "
                                        "administrators are told; if it was not you, see the portal's "
                                        "Security page")
_WASNT_ME_DONE = ("What happened", "every sign-in ended, the password stopped working (a link to choose a "
                                   "new one went to this address), devices were forgotten, unused recovery "
                                   "codes cancelled; your administrators are told")
_WASNT_ME_APP = ("The authenticator app", "it still works - if someone may know its key, change it after "
                                          "signing in; without it, an administrator must reset two-step "
                                          "sign-in")
_AT_WORDS = {"sign_in": "signing in to the portal", "network": "going on with a sign-in from a new network"}
_AT_OTHER = "a change that asked for the account's code"


class Watched(NamedTuple):
    notices: list[mailer.Mail]       # to send once the caller has committed
    device: str                      # the device cookie for the browser to keep


class Outside(NamedTuple):
    """A sign-in from outside the trusted countries: where its network stands
    (app/countries/standing.stand - OUTSIDE), the organisation's trusted codes
    and mode ("alert" | "block"). `allowed`: an allowance of the employee
    covers it (N212) - it counts under Block only."""
    standing: Standing
    trusted: tuple
    mode: str
    allowed: bool = False

    @property
    def block(self) -> bool:
        return self.mode == "block"

    @property
    def let_in(self) -> bool:
        """Block, and an allowance covers it: on record, nobody told."""
        return self.block and self.allowed

    @property
    def kind(self) -> str:
        """The event it is: BLOCKED_KIND when Block stops it, else OUTSIDE_KIND."""
        return BLOCKED_KIND if self.block and not self.allowed else OUTSIDE_KIND


class _Fold(NamedTuple):
    """A sign-in's new-device or new-network notice, about to go: `lines` is
    what it adds when it goes inside the sign-in's outside email (N189)."""
    row: m.PortalSignInEvent
    headline: str
    facts: list
    lines: list


def _now() -> datetime:
    return sessions._now()


# --- a completed sign-in ------------------------------------------------------------
def signed_in(db: Session, user: m.PortalUser, session: m.PortalSession, *, device,
              outside: Outside | None = None) -> Watched:
    """Look at a completed sign-in: `session` is the session it made (its
    address and browser are the employee's own), `device` the device cookie
    its browser presented (anything that is no device cookie counts as none).
    `outside`: it came from outside the trusted countries and was let in -
    outside_country puts it on record, and its new-device or new-network
    email goes inside that one (N189)."""
    now = as_utc(session.created_at)
    family, network = session.ua_family, session.ip_prefix
    before = _signed_in_before(db, user.id, session.id)
    new_network = bool(before and network is not None
                       and not network_seen(db, user.id, network, session.id, now))
    value = devices.well_formed(device)
    known = devices.find(db, user.id, value)
    if known is not None and not sessions.same_browser(known.ua_family, family):
        kind, value = COPIED_KIND, devices.new_value()
    elif known is not None:
        kind = NEW_NETWORK_KIND if new_network else None
    else:
        quiet = not before or (not devices.any_for(db, user.id)
                               and not _devices_forgotten(db, user.id, now)
                               and _seen_from(db, user.id, family, network, session.id, now))
        kind = None if quiet else NEW_DEVICE_KIND
        value = value or devices.new_value()
    devices.remember(db, user.id, value, family=family, network=network, now=now)
    # the unfinished sign-in this one completed is no news (N50)
    s = m.PortalSession
    _forget_unfinished(db, user.id, select(s.id).where(s.kind == sessions.EMPLOYEE, s.subject == user.id,
                                                       s.replaced_by == session.id))
    notices, fold = ([], None) if kind is None else _tell(db, user, session, kind, new_network, now)
    if outside is not None:
        notices += outside_country(db, user, session_id=session.id, family=family, network=network,
                                   outside=outside, fold=fold)
    elif fold is not None:
        notices.append(_notice(fold.row, user.email, fold.headline, fold.facts))
    return Watched(notices, value)


def _completed(user_id: str, exclude: str, column=m.PortalSession.id, kind: str = sessions.EMPLOYEE):
    """The person's completed sign-ins of `kind` (running or ended) but `exclude`."""
    s = m.PortalSession
    return select(column).where(s.kind == kind, s.subject == user_id,
                                s.stage == sessions.ACTIVE, s.id != exclude)


def _signed_in_before(db: Session, user_id: str, exclude: str) -> bool:
    return db.execute(_completed(user_id, exclude).limit(1)).first() is not None


def network_seen(db: Session, user_id: str, network: str, exclude: str, now: datetime, *,
                 kind: str = sessions.EMPLOYEE, reported_at: datetime | None = None) -> bool:
    """Did a completed sign-in of the person (`kind`: an employee, or an
    administrator's here) but `exclude` come from `network` in the last
    LOOK_BACK? (N4 - and N19's known network.) Only one made AFTER the
    employee last said "This wasn't me" counts (N121): that disowns every
    sign-in before it - the one it was said from too, as no one can tell
    which of them were the employee's - so their networks are new again, as
    their browsers are (N40). An administrator says it at PhishAwareness,
    which tells their session when - `reported_at`, by this portal's clock
    (N129): the same rule, at that time (the same instant disowns too)."""
    s, e = m.PortalSession, m.PortalSignInEvent
    reported = select(e.id).where(e.user_id == s.subject, e.kind == WASNT_ME_KIND,
                                  e.created_at >= s.created_at)
    seen = _completed(user_id, exclude, kind=kind).where(
        s.ip_prefix == network, s.created_at >= now - LOOK_BACK, ~reported.exists())
    if reported_at is not None:
        seen = seen.where(s.created_at > reported_at)
    return db.execute(seen.limit(1)).first() is not None


def _seen_from(db: Session, user_id: str, family: str | None, network: str | None, exclude: str,
               now: datetime) -> bool:
    """Did this browser, on this network, complete a sign-in of the employee
    in the last LOOK_BACK? (The upgrade day - N3.)"""
    if network is None:
        return False
    s = m.PortalSession
    seen = db.execute(_completed(user_id, exclude, s.ua_family).where(
        s.ip_prefix == network, s.created_at >= now - LOOK_BACK)).scalars()
    return any(sessions.same_browser(earlier, family) for earlier in seen)


def _devices_forgotten(db: Session, user_id: str, now: datetime) -> bool:
    """Were devices of the employee forgotten in the last LOOK_BACK - one by
    them, or all by "This wasn't me"? Then no first sign-in is quiet: the
    upgrade day (N3) is for accounts that never had a device yet, and a
    forgotten browser must be a stranger again (N40)."""
    e = m.PortalSignInEvent
    return db.execute(select(e.id).where(e.user_id == user_id,
                                         e.kind.in_((DEVICE_FORGOTTEN_KIND, WASNT_ME_KIND)),
                                         e.created_at >= now - LOOK_BACK).limit(1)).first() is not None


def device_forgotten(db: Session, user_id: str, device: m.PortalDevice) -> None:
    """The employee forgot `device` (the Security page): on their list, and
    the upgrade day's quiet sign-in is over for them (_devices_forgotten)."""
    _event(db, user_id, DEVICE_FORGOTTEN_KIND, session_id=None, family=device.ua_family,
           network=device.ip_prefix, now=_now())


def _tell(db: Session, user: m.PortalUser, session: m.PortalSession, kind: str, new_network: bool,
          now: datetime) -> tuple[list[mailer.Mail], _Fold | None]:
    """The sign-in's event of `kind`: (the emails it sends at once, the
    new-device or new-network notice that is to go - None: none - for the
    caller to send, or to fold into an outside email)."""
    family, network = session.ua_family, session.ip_prefix
    facts = _where(family, network)
    if kind == COPIED_KIND:
        row = _event(db, user.id, kind, session_id=session.id, family=family, network=network, now=now,
                     detail={"new_network": new_network}, mailed=True, listed=True)
        return [_notice(row, user.email, COPIED, [*facts, _COPIED_FACT])], None
    if kind == NEW_DEVICE_KIND:
        mail = not _mailed_since(db, user.id, kind, now - NEW_DEVICE_EVERY, family=family)
        row = _event(db, user.id, kind, session_id=session.id, family=family, network=network, now=now,
                     detail={"new_network": new_network}, mailed=mail)
        lines = [NEW_DEVICE_FACT, _NEW_NETWORK_FACT] if new_network else [NEW_DEVICE_FACT]
        return [], _Fold(row, NEW_DEVICE, facts + lines[1:], lines) if mail else None
    mail = not _mailed_since(db, user.id, kind, now - NEW_NETWORK_EVERY)       # per account (Q4 b)
    row = _event(db, user.id, kind, session_id=session.id, family=family, network=network, now=now,
                 mailed=mail)
    return [], _Fold(row, NEW_NETWORK, facts, [_NEW_NETWORK_FACT]) if mail else None


# --- outside the trusted countries (Phase 7b) ----------------------------------------
def on_record(db: Session, user_id: str, session_id: str, network: str | None, kind: str) -> bool:
    """Is there already the session's `kind` event on `network` (N273, N303)?
    A plain read - the events' (user_id, kind, created_at) index finds the
    employee's rows of that kind."""
    e = m.PortalSignInEvent
    return db.execute(select(e.id).where(        # no session lives past ABSOLUTE: a bounded search (S4)
        e.user_id == user_id, e.kind == kind, e.created_at >= _now() - sessions.ABSOLUTE,
        e.session_id == session_id,
        e.ip_prefix.is_(None) if network is None else e.ip_prefix == network).limit(1)).first() is not None


_over_lock = threading.Lock()
_over_said: list = [None, 0]             # [when last said, how many since] (S4)


def _session_full(db: Session, user_id: str, session_id: str, now: datetime) -> bool:
    """S4 (N326): has the session put OUTSIDE_PER_SESSION_HOUR outside events
    on record in the last hour? A bounded index search."""
    e = m.PortalSignInEvent
    rows = db.execute(select(e.id).where(
        e.user_id == user_id, e.kind.in_(COUNTRY_KINDS), e.created_at >= now - timedelta(hours=1),
        e.created_at <= now + AHEAD, e.session_id == session_id).limit(OUTSIDE_PER_SESSION_HOUR)).all()
    return len(rows) >= OUTSIDE_PER_SESSION_HOUR


def _over(now: datetime) -> None:
    """The line past the cap - at once, then about once a day while it lasts,
    with how many were left out; never the session, the employee or a network."""
    with _over_lock:
        when, since = _over_said
        if when is not None and now - when < OVER_LOG_EVERY:
            _over_said[1] += 1
            return
        _over_said[:] = [now, 0]
    more = f" - {since} more since the last such line" if since else ""
    log.warning("sign-in watch: a session was used from more than %d networks outside the trusted countries "
                "within an hour - the setting still applies to each, but no more of them are put on record "
                "or mailed that hour%s", OUTSIDE_PER_SESSION_HOUR, more)


def past_the_cap(db: Session, user_id: str, session_id: str) -> bool:
    """S4 (N326) - the writer's check, and a running session's request's
    before the writer (FX6 - the late python review's P3, N427): is the
    session full (_session_full - a plain, bounded index read)? Then the
    cap's line is said (_over) and nothing is to be written: a request from
    a network the cap left off the record takes no write lock."""
    now = _now()
    if not _session_full(db, user_id, session_id, now):
        return False
    _over(now)
    return True


def outside_country(db: Session, user: m.PortalUser, *, session_id: str, family: str | None,
                    network: str | None, outside: Outside, fold: _Fold | None = None,
                    running: bool = False, late: bool = False) -> list[mailer.Mail]:
    """THE writer of an employee's use of a network outside the trusted
    countries (N189, N190, N207): at most one event per session, network and
    kind, whoever writes it first (the person's lock, taken here, makes two
    writers wait for each other; the second finds the first's row) - at most
    OUTSIDE_PER_SESSION_HOUR a session an hour (S4). BLOCKED_KIND when Block
    stops it, else OUTSIDE_KIND; listed on the Activity list; the employee
    told and - through PhishAwareness, the outbox (`admins_after`, N12) - the
    organisation's administrators, each at most once per OUTSIDE_EVERY
    (Alert) or BLOCKED_EVERY (Block) per country (N276). Block with an
    allowance: on the Security page only, nobody told. Returns the emails, for
    the caller to send once it has COMMITTED. `fold`: the sign-in's
    new-device or new-network notice - inside the employee's email when that
    goes, else on its own as before. `running`: it is about a session that is
    signed in (the lookup's late answer under Block - N304): the session's
    words, `"running": true` in the detail, and no `unfinished` event is
    touched. `late`: the lookup service's late answer writes it - `"late":
    true` in the detail, so the lists can say so (W1, N508)."""
    sessions.lock_subject(db, sessions.EMPLOYEE, user.id)
    folded = [] if fold is None else [_notice(fold.row, user.email, fold.headline, fold.facts)]
    where, kind = outside.standing, outside.kind
    stopped = kind == BLOCKED_KIND
    if on_record(db, user.id, session_id, network, kind):
        return folded
    if past_the_cap(db, user.id, session_id):
        return folded                                         # S4: no row, no email - the refusal stands
    now = _now()
    if stopped and not running:
        _forget_unfinished(db, user.id, [session_id])        # a stopped sign-in is told now, not later
    detail = {"country": where.files, "outside": list(where.outside)}
    if where.second is not None and where.second != NO_COUNTRY:
        detail["second"] = where.second
    if running:
        detail["running"] = True
    if late:
        detail["late"] = True
    if outside.let_in:
        detail["allowed"] = True
        _event(db, user.id, kind, session_id=session_id, family=family, network=network, now=now,
               detail=detail, admins=False)
        return folded
    since = now - (BLOCKED_EVERY if stopped else OUTSIDE_EVERY)
    mail = not _told_of(db, user.id, kind, since, where.outside)
    admins = not _told_of(db, user.id, kind, since, where.outside, admins=True)
    if admins:
        detail["admins"] = True
    row = _event(db, user.id, kind, session_id=session_id, family=family, network=network, now=now,
                 detail=detail, mailed=mail, listed=True, admins=admins)
    if not mail:
        return folded
    facts = [*from_facts(where.files, where.second),
             ("Trusted countries", trusted_words(tuple(outside.trusted))), *_where(family, network)]
    lines, told = ([], (row.id,)) if fold is None else (fold.lines, (row.id, fold.row.id))
    if_you = templates.IF_YOU if not stopped else RUNNING_BLOCKED_IF_YOU if running else BLOCKED_IF_YOU
    notice = templates.security_notice(user.email, headline=_OUTSIDE_WORDS[(running, stopped)],
                                       facts=facts + lines, if_you=if_you)
    return [replace(notice, not_sent=partial(_untold, *told))]


def _place(code: str | None) -> dict | None:
    return {"code": code, "name": name_of(code)} if code else None


def where_from(row: m.PortalSignInEvent) -> dict | None:
    """Where an Activity entry's network is (Phase 7b, N339's twin for the
    portal): the two country kinds as they were written - the files'
    answer, the lookup service's, the countries outside (what "these
    countries only" allows, N212); any other kind the files' answer for its
    network now (in memory, no read). None: nothing to say (no network, or
    no country data)."""
    if row.kind in COUNTRY_KINDS:
        detail = row.detail or {}
        return {"files": _place(detail.get("country")), "lookup": _place(detail.get("second")),
                "outside": [_place(code) for code in detail.get("outside") or ()]}
    files = country_of(row.ip_prefix)
    return None if files is None else {"files": _place(files), "lookup": None, "outside": []}


def how(row: m.PortalSignInEvent) -> str | None:
    """How an entry of the outside kinds came about, for the lists' words
    (W1, N508): "late" - the lookup service's answer, after the files let
    the sign-in or the request through; "session" - a running session's
    request; "sign_in" - a sign-in's own check. None for any other kind."""
    if row.kind not in COUNTRY_KINDS:
        return None
    detail = row.detail or {}
    return "late" if detail.get("late") else "session" if detail.get("running") else "sign_in"


def _second_said(files: str, second: str | None) -> bool:
    """Is the lookup service's answer said besides the files' (N205): it gave one, and it differs."""
    return second is not None and second != NO_COUNTRY and second != files


def from_words(files: str, second: str | None) -> str:
    """Where a network is, in words: both answers when they differ (N205)."""
    if not _second_said(files, second):
        return name_of(files)
    return f"registered in {name_of(files)}; the lookup service places it in {name_of(second)}"


def from_facts(files: str, second: str | None) -> list[tuple[str, str]]:
    """An email's "From" - and, when it names the lookup service's answer,
    IPinfo's credit on the line after it (FX35): its data is under CC BY-SA
    4.0; the screens link the credit, an email carries no link - plain text."""
    credit = [("Credit", CREDIT)] if _second_said(files, second) else []
    return [("From", from_words(files, second)), *credit]


TRUSTED_WORDS_MAX = 190      # an email's fact holds 200 characters (templates._value)


def trusted_words(codes: tuple) -> str:
    """The trusted countries in words - with many, the first of them and how
    many more, so the line is never cut off."""
    said, k = trusted_countries.names(codes), len(codes)
    while len(said) > TRUSTED_WORDS_MAX and k > 1:
        k -= 1
        said = ", ".join(name_of(code) for code in codes[:k]) + f" and {len(codes) - k} more"
    return said


def _told_of(db: Session, user_id: str, kind: str, since: datetime, countries, *,
             admins: bool = False) -> bool:
    """Was the employee - or, `admins`, their administrators - told since
    `since` of a `kind` event from each of `countries`? The throttle is per
    employee and country: a sign-in from a country not told of yet is told."""
    e = m.PortalSignInEvent
    # these kinds are mailed when written (notified_at == created_at): both read the index's window (S4)
    q = select(e.detail).where(e.user_id == user_id, e.kind == kind, e.created_at >= since,
                               e.created_at <= _now() + AHEAD)      # not of a clock that was ahead (N3784)
    q = q if admins else q.where(e.notified_at >= since)
    told = set()
    for detail in db.execute(q).scalars():
        if not admins or (detail or {}).get("admins"):
            told.update((detail or {}).get("outside") or ())
    return set(countries) <= told


# --- the password right, then too many wrong codes; a lock --------------------------
def tries_used_up(db: Session, user: m.PortalUser, sign_in: m.PortalSession,
                  step: str) -> list[mailer.Mail]:
    """An unfinished sign-in used up its tries at `step` ("code" or
    "set_up"): whoever typed the password knows it. On the administrators'
    list; the employee is told - at most once per TRIES_EVERY."""
    now = _now()
    mail = not _mailed_since(db, user.id, TRIES_KIND, now - TRIES_EVERY)
    row = _event(db, user.id, TRIES_KIND, session_id=sign_in.id, family=sign_in.ua_family,
                 network=sign_in.ip_prefix, now=now, detail={"step": step}, mailed=mail, listed=True)
    _forget_unfinished(db, user.id, [sign_in.id])                  # told now, not later
    if not mail:
        return []
    return [_notice(row, user.email, TRIES_USED_UP,
                    [*_where(sign_in.ua_family, sign_in.ip_prefix), _TRIES_FACT])]


def code_locked(db: Session, user: m.PortalUser, *, at: str, until: datetime, family: str | None,
                network: str | None) -> list[mailer.Mail]:
    """Wrong codes locked the account's code checks until `until` (once per
    lock - the caller knows it locked just now). `at`: what was being done
    (two_step.note_lock's), `family` / `network`: from where. High risk: on
    the administrators' list, the employee told now, the administrators
    through PhishAwareness (admins_after)."""
    row = _event(db, user.id, LOCK_KIND, session_id=None, family=family, network=network, now=_now(),
                 detail={"at": at, "until": as_utc(until).isoformat()}, mailed=True, listed=True)
    facts = [("While", _AT_WORDS.get(at, _AT_OTHER)),
             ("Locked until", f"{as_utc(until):%Y-%m-%d %H:%M} UTC"), *_where(family, network),
             _LOCKED_FACT]
    return [_notice(row, user.email, LOCKED, facts)]


# --- a session used from somewhere it should not be -------------------------------
def different_browser(db: Session, user: m.PortalUser, session: m.PortalSession, *, family: str | None,
                      network: str | None) -> list[mailer.Mail]:
    """`session` - just ended - was used from another browser (`family`, from
    `network`) than the one it signed in with (N6 (i)): its token was
    copied. High risk: on the administrators' list, the employee told now,
    the administrators through PhishAwareness (admins_after). Once per
    session - the caller ended it just now."""
    row = _event(db, user.id, DIFFERENT_BROWSER_KIND, session_id=session.id, family=family, network=network,
                 now=_now(), detail={"signed_in_with": session.ua_family}, mailed=True, listed=True)
    facts = [("Signed in with", session.ua_family or "unknown"), ("Used from", family or "unknown"),
             ("Network", network or "unknown"), _DIFFERENT_BROWSER_FACT]
    return [_notice(row, user.email, DIFFERENT_BROWSER, facts)]


def network_code_failed(db: Session, user: m.PortalUser, session: m.PortalSession, *, family: str | None,
                        network: str | None) -> list[mailer.Mail]:
    """`session` - just ended - was used from `network`, one it had not used,
    and the code asked for there was wrong too often (N19): whoever has it
    does not have the employee's authenticator. High risk: on the
    administrators' list, the employee told now, the administrators through
    PhishAwareness (admins_after). Once per session - the caller ended it
    just now."""
    row = _event(db, user.id, NETWORK_CODES_KIND, session_id=session.id, family=family, network=network,
                 now=_now(), detail={"signed_in_from": session.ip_prefix}, mailed=True, listed=True)
    facts = [("Signed in from", session.ip_prefix or "unknown"), ("Used from", network or "unknown"),
             ("Browser", family or "unknown"), _NETWORK_CODES_FACT]
    return [_notice(row, user.email, NETWORK_CODES, facts)]


def wasnt_me(db: Session, user: m.PortalUser, session: m.PortalSession) -> list[mailer.Mail]:
    """The employee said a sign-in wasn't them, from `session` (N9, Q3) - the
    caller has ended every sign-in, set the password aside and forgotten the
    devices. High risk: on the administrators' list, the employee told now,
    the administrators through PhishAwareness (admins_after)."""
    family, network = session.ua_family, session.ip_prefix
    row = _event(db, user.id, WASNT_ME_KIND, session_id=session.id, family=family, network=network,
                 now=_now(), mailed=True, listed=True)
    facts = [*_where(family, network), _WASNT_ME_DONE, _WASNT_ME_APP]
    return [_notice(row, user.email, WASNT_ME, facts)]


def wasnt_me_mail_failed(db: Session, user_id: str, *, session_id: str, family: str | None,
                         network: str | None) -> None:
    """The reset link of "This wasn't me" could not be sent (FX27, N128): the
    account waits for a new password its employee has no link to choose. On the
    administrators' list, so they see it (the employee's "Forgot password?"
    sends a new link); not mailed - the mail has just failed - and not high
    risk (no outbox entry): the report itself is."""
    _event(db, user_id, WASNT_ME_MAIL_FAILED_KIND, session_id=session_id, family=family,
           network=network, now=_now(), listed=True)


# --- what is told later: a sign-in that stopped part-way (N7, N19) -------------------
def unfinished(db: Session, user: m.PortalUser, sign_in: m.PortalSession) -> None:
    """The password was right: `sign_in` waits for its second step. Should it
    stop there, the employee hears of it DELAY after it ran out (the upkeep
    job; still_news says when not). No `bad_code` kind as the backend's
    one-call portal sign-in has: an employee's password step always starts
    such a sign-in, and this event covers a wrong code too."""
    step = "set_up" if sign_in.stage == sessions.ENROL else "code"
    _event(db, user.id, UNFINISHED_KIND, session_id=sign_in.id, family=sign_in.ua_family,
           network=sign_in.ip_prefix, now=as_utc(sign_in.created_at), detail={"step": step},
           notify_after=as_utc(sign_in.expires_at) + DELAY)


def _forget_unfinished(db: Session, user_id: str, sign_ins) -> None:
    """The employee's `unfinished` events of `sign_ins` (ids, or a select of
    their sessions) are no news: the sign-in was completed, or its tries
    were used up and told. Limited to the employee, so the events' (user_id,
    kind, created_at) index finds them - never a read of the whole table,
    which guessing fills with every employee's rows (review DB1)."""
    e = m.PortalSignInEvent
    db.execute(delete(e).where(e.user_id == user_id, e.kind == UNFINISHED_KIND, e.session_id.in_(sign_ins))
               .execution_options(synchronize_session=False))


def still_news(db: Session, row: m.PortalSignInEvent) -> bool:
    """Is a delayed event that came due still worth telling? Not when the
    code was typed on that network after all (N19) or the session ended for
    it - wrong codes there, "This wasn't me" (told already) -, nor when the
    sign-in was completed, told at once already (tries used up), ended by the
    employee or reported - nor when a completed sign-in of theirs followed:
    it was them. The session is read only when the event has one (FX58: by a
    NULL id SQLAlchemy warns, and may raise in a later release)."""
    s, n = m.PortalSession, m.PortalSessionNetwork
    if row.kind == NETWORK_PAUSED_KIND:
        confirmed = db.execute(select(n.id).where(n.session_id == row.session_id,
                                                  n.ip_prefix == row.ip_prefix,
                                                  n.confirmed_at.is_not(None))).first()
        session = db.get(s, row.session_id) if row.session_id is not None else None
        return confirmed is None and not (session is not None and session.revoked_reason in
                                          (sessions.NETWORK_CODE_FAILED, sessions.REPORTED))
    if row.kind == UNFINISHED_KIND:
        sign_in = db.get(s, row.session_id) if row.session_id is not None else None
        if sign_in is None or sign_in.revoked_reason in _TOLD_OR_DONE:
            return False
    later = db.execute(_completed(row.user_id, "").where(s.created_at > row.created_at).limit(1)).first()
    return later is None


def stopped_notice(to: str, rows: list[m.PortalSignInEvent]) -> mailer.Mail:
    """ONE email for the employee's sign-ins that stopped part-way: when,
    what, from which browser and network - the first LINES_MAX of them, then
    how many more (N123, review S3)."""
    facts = []
    for row in rows[:LINES_MAX]:
        what = _STOPPED_WORDS[(row.kind, (row.detail or {}).get("step"))
                              if row.kind == UNFINISHED_KIND else row.kind]
        facts.append((f"{as_utc(row.created_at):%Y-%m-%d %H:%M} UTC",
                      f"{what} ({row.ua_family or 'unknown browser'}, {row.ip_prefix or 'unknown network'})"))
    if len(rows) > LINES_MAX:
        facts.append(("And", f"{len(rows) - LINES_MAX} more - listed on the portal's Security page"))
    facts.append(_STOPPED_FACT)
    return templates.security_notice(to, headline=STOPPED, facts=facts)


# --- the rows -----------------------------------------------------------------------
def _where(family: str | None, network: str | None) -> list[tuple[str, str]]:
    return [("Browser", family or "unknown"), ("Network", network or "unknown")]


def _mailed_since(db: Session, user_id: str, kind: str, since: datetime, *, family=...) -> bool:
    """Was the employee told of a `kind` event since `since` (from `family` -
    when given)?"""
    e = m.PortalSignInEvent
    q = select(e.id).where(e.user_id == user_id, e.kind == kind, e.notified_at >= since,
                           e.notified_at <= _now() + AHEAD)
    if family is not ...:
        q = q.where(e.ua_family.is_(None) if family is None else e.ua_family == family)
    return db.execute(q.limit(1)).first() is not None


def _notice(row: m.PortalSignInEvent, to: str, headline: str, facts: list) -> mailer.Mail:
    """The employee's notice of `row` - which is marked as told at once (the
    throttles read the mark): should the notice not be delivered, the row
    counts as not told again (N127), so the next such event mails."""
    return replace(templates.security_notice(to, headline=headline, facts=facts),
                   not_sent=partial(_untold, row.id))


def _untold(*event_ids: str) -> None:
    """The notice of the events `event_ids` was not delivered (the mailer
    found out - Mail.not_sent): they count as not told again, in a short write
    of their own. Should that write fail, the mailer logs it - this line has
    named the events already."""
    log.warning("sign-in event %s: its notice was not delivered - it counts as not told",
                ", ".join(event_ids))
    e = m.PortalSignInEvent
    with SessionLocal() as db:
        db.execute(update(e).where(e.id.in_(event_ids)).values(notified_at=None)
                   .execution_options(synchronize_session=False))
        db.commit()


def _event(db: Session, user_id: str, kind: str, *, session_id: str | None, family: str | None,
           network: str | None, now: datetime, detail: dict | None = None, mailed: bool = False,
           listed: bool = False, notify_after: datetime | None = None,
           admins: bool | None = None) -> m.PortalSignInEvent:
    """One event row; a high-risk kind also waits for the administrators
    (admins_after = now: the upkeep job gives it to PhishAwareness) - unless
    `admins` says otherwise (the country kinds' own throttle, N276);
    `notify_after`: when the upkeep job is to tell the employee of it."""
    row = m.PortalSignInEvent(id=str(uuid.uuid4()), user_id=user_id, kind=kind, session_id=session_id,
                              ua_family=family, ip_prefix=network, detail=detail, created_at=now,
                              notify_after=notify_after, notified_at=now if mailed else None,
                              listed_at=now if listed else None,
                              admins_after=now if (kind in HIGH_RISK if admins is None else admins)
                              else None)
    db.add(row)
    return row
