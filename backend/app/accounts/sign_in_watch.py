"""The sign-in watch (Phase 7a; design calls N1-N8, N13, N14, N22 and the Gate 1
answers Q1, Q2, Q4 (b)): what a person is told about their sign-ins - and, when
it is high risk, their administrators.

* A completed sign-in (signed_in) gives its browser the device cookie, renewed
  every time, and is recorded as that person's device in that app. Its
  browser is a NEW DEVICE unless it carries the person's device cookie of
  this app; its network (sessions.ip_prefix) is NEW when none of the person's
  completed sign-ins - any app - used it in the last LOOK_BACK. The account's
  first sign-in is quiet; so is - the upgrade day (N3) - the first one from a
  browser and network that completed a sign-in in the last LOOK_BACK while the
  person has no device in the app yet. A new device: an email, at most one per
  NEW_DEVICE_EVERY per person, app and browser (a browser that refuses
  cookies is told about once a day); a known device on a new network: an
  email, at most one per NEW_NETWORK_EVERY per account (Q4 b); both at once:
  ONE email. A known device cookie from another browser (sessions.same_browser)
  was COPIED: the browser gets a fresh cookie, the sign-in stands (both steps
  passed), and the person and their administrators are told at once.
* The password right, then too many wrong codes (tries_used_up): the person is
  told at once - at most once per TRIES_EVERY per app.
* Wrong codes locked the account's code checks (code_locked): the person and
  their administrators are told, once per lock (the lock ladder bounds them).
* Copied cookies, too many wrong codes and locks wait on the administrators'
  "To review" list (listed_at - N20); copied cookies and locks are the high
  risk ones (Q2). Who else hears of those: admins_to_tell.
* A sign-in from outside the organisation's trusted countries (Phase 7b,
  N189, N190): ONE writer, outside_country - for a sign-in and for a running
  session - puts it on record once per session and network: `outside_country`
  (let in: Alert, or Block with an allowance) or `blocked_country` (stopped).
  Both are high risk; an allowed one is on the Security page only and mails
  nobody. The owner and the administrators are told - one email each per
  person and country a day (Alert), an hour (Block); a sign-in's new-device or
  new-network email goes into the owner's email (one email per sign-in).

Every event is a row of sign_in_events, and the throttles read those rows -
not memory: a restart or a second worker must not send again (N14).
Everything runs in the caller's transaction, under the person's lock, and
RETURNS the emails: the caller sends them (two_step.notify) once it has
COMMITTED - nothing is mailed for what rolls back. The User-Agent is the
browser's own claim: this tells a different browser apart, it proves nothing.
"""
from __future__ import annotations

import threading
import uuid
from dataclasses import replace
from datetime import datetime, timedelta
from functools import partial
from typing import NamedTuple

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from app.accounts import devices, sessions, trusted_countries
from app.countries import country_of, name_of
from app.countries.lookup import CREDIT, NO_COUNTRY
from app.countries.standing import Standing
from app.db import base
from app.db import models as m
from app.logging_config import get_logger
from app.mail import mailer, templates
from app.timeutil import AHEAD, as_utc

log = get_logger(__name__)

K = m.SignInEventKind

LOOK_BACK = timedelta(days=90)           # a network, a browser "seen before" (N3, N4)
NEW_DEVICE_EVERY = timedelta(hours=24)   # per person, app and browser (N14)
NEW_NETWORK_EVERY = timedelta(hours=24)  # per account (Q4 b)
TRIES_EVERY = timedelta(hours=1)         # per person and app (N7)

# the emails' headlines (their subjects carry them)
NEW_DEVICE = "Your account was signed in from a new device"
NEW_NETWORK = "Your account was signed in from a new network"
COPIED = "Your account was signed in with a device cookie copied from another browser"
TRIES_USED_UP = "Your password was typed, then too many wrong codes"
LOCKED = "Code checks for your account are locked after too many wrong codes"
COPIED_ADMIN = "A sign-in used a device cookie copied from another browser"
LOCKED_ADMIN = "Code checks for an account were locked after too many wrong codes"
DIFFERENT_BROWSER = "Your sign-in was used from another browser and was ended"
DIFFERENT_BROWSER_ADMIN = "A sign-in was used from another browser and was ended"
# the high-risk kinds (Q2): told to the administrators at once, marked on their "To review" list
HIGH_RISK = frozenset({K.copied_device, K.code_lock, K.different_browser, K.network_code_failed, K.wasnt_me,
                       K.outside_country, K.blocked_country})
# outside the trusted countries (Phase 7b, N189, N190, N199)
OUTSIDE_EVERY = timedelta(hours=24)      # Alert: one owner's, one administrators' email a person, country
BLOCKED_EVERY = timedelta(hours=1)       # Block: the same, per hour
OUTSIDE_PER_SESSION_HOUR = 20            # a session's outside events an hour at most (S4, N326) ...
OVER_LOG_EVERY = timedelta(days=1)       # ... and the line that says so: at once, then about once a day
OUTSIDE = "Your account was signed in from outside the countries your organisation trusts"
OUTSIDE_ADMIN = "An account was signed in from outside the countries its organisation trusts"
BLOCKED = "A sign-in to your account was stopped: it came from outside the countries your organisation trusts"
BLOCKED_ADMIN = "A sign-in was stopped: it came from outside the countries its organisation trusts"
BLOCKED_IF_YOU = ("If this was you, an administrator of your organisation must allow sign-ins from there "
                  "first - your administrators have been told. Sign in again once they have allowed it.")
BLOCKED_ADMIN_FACT = ("What to do", "if the owner really is there, you can allow it: in the console, open "
                      "To review - the choice is on this sign-in's entry.")
NEW_DEVICE_FACT = ("New device", "yes - this browser had not signed in to your account before")
# a RUNNING session's (Phase 7b step 5, N304): the words of a session, not of a sign-in
RUNNING_OUTSIDE = "Your signed-in account was used from outside the countries your organisation trusts"
RUNNING_OUTSIDE_ADMIN = "A signed-in account was used from outside the countries its organisation trusts"
RUNNING_BLOCKED = ("Your signed-in account was refused on a network outside the countries your organisation "
                   "trusts")
RUNNING_BLOCKED_ADMIN = ("A signed-in account was refused on a network outside the countries its "
                         "organisation trusts")
RUNNING_BLOCKED_IF_YOU = ("If this was you, an administrator of your organisation must allow it first - "
                          "your administrators have been told. You can go on from there once they have "
                          "allowed it.")
# the owner's headline, the administrators' - by (running, stopped)
_OUTSIDE_WORDS = {(False, False): (OUTSIDE, OUTSIDE_ADMIN), (False, True): (BLOCKED, BLOCKED_ADMIN),
                  (True, False): (RUNNING_OUTSIDE, RUNNING_OUTSIDE_ADMIN),
                  (True, True): (RUNNING_BLOCKED, RUNNING_BLOCKED_ADMIN)}
DELAY = timedelta(minutes=15)            # a sign-in that stopped part-way: told this long after (N7)
DELAYED_EVERY = timedelta(hours=1)       # at most one such email per person
DELAYED_GIVE_UP = timedelta(days=1)      # refused when its event is this old: given up, still listed (N131)
DELAYED_KINDS = (K.unfinished, K.bad_code, K.network_paused)
LISTED_WHEN_TOLD = (K.unfinished, K.bad_code)           # the password was right (N20) - on the list
_TOLD_OR_DONE = (sessions.COMPLETED, sessions.TOO_MANY_CODES, sessions.ENDED_BY_OWNER, sessions.REPORTED)
LINES_MAX = 10                           # such sign-ins listed in one email - then how many more (N123)
STOPPED = "A sign-in to your account stopped part-way"
_STOPPED_WORDS = {
    (K.unfinished, "code"): "the password was typed - then no code",
    (K.unfinished, "set_up"): "the password was typed - then the set-up of two-step sign-in was not finished",
    K.bad_code: "the password was typed - then a wrong code",
    K.network_paused: "your sign-in was used from a new network - and the code asked for there was not typed",
}
# the portal's one-call sign-in, refused right after its password (turned_away; the event's `step`)
_TURNED_AWAY = {
    "not_for_the_portal": "the password was typed - this account cannot sign in there",
    "set_up_first": "the password was typed - two-step sign-in is not set up yet, so it went no further",
    "two_step_unreadable": "the password was typed - its two-step sign-in cannot be read on the server",
}
_STOPPED_WORDS.update({(K.unfinished, why): words for why, words in _TURNED_AWAY.items()})
_STOPPED_FACT = ("What it means", "whoever did it knows your password - or, on a new network, has your "
                 "sign-in; if it was not you, change your password or say \"This wasn't me\" under "
                 "Security")         # where Security is: the notice's closing (G2-F 1)
WASNT_ME = "You said a sign-in to your account wasn't you - it waits for a new password"
WASNT_ME_ADMIN = "Someone said a sign-in to their account wasn't them"
_WASNT_ME_DONE = ("What happened", "every sign-in of the account ended, its password stopped working (a "
                  "link to choose a new one went to the account's address), its devices were forgotten "
                  "and its unused recovery codes were cancelled")
_WASNT_ME_APP = ("The authenticator app", "it still works - if someone may know its key, replace it in "
                 "the Account view after signing in; without it, an administrator must reset two-step "
                 "sign-in")
# what the reported account made lately and that no "This wasn't me" takes back (N3765): the audit log's
# actions, by the sign-ins that wrote them
MADE_SINCE = timedelta(days=7)
_MADE = ("invite_user", "create_service_token", "rotate_secret", "update_user", "create_organisation")
_MADE_LATER = {"update_user": 1, "rotate_secret": 2}     # said after the accounts, tokens and organisations
_SECRETS = {"webhook_secret": "GoPhish webhook secret", "ingest_token": "beacon ingest token",
            "portal_service_token": "portal service token"}
_SCOPES = {"events:write": "send events", "campaigns:link": "link campaigns",          # the console's words
           "scores:recompute": "recompute scores"}
_ROLES = {"org_admin": "organisation administrator", "operator": "operator",
          "dept_viewer": "department viewer"}
_MADE_FACT = ("What it made", "in its sign-ins of the last 7 days the account made what follows. None of it "
              "was taken back: look under Manage, in Users and Integration, and remove what its owner did "
              "not make")
NETWORK_CODES = "Wrong codes were typed for your sign-in from a new network - it was ended"
NETWORK_CODES_ADMIN = "Wrong codes were typed for a sign-in from a new network - it was ended"
_NETWORK_CODES_FACT = ("What it means", "your sign-in was used from a network it had not used, and the "
                       "code asked for there was wrong too often - it was ended at once; if it was not "
                       "you, look under Security")
_DIFFERENT_BROWSER_FACT = ("What it means", "the sign-in's cookie was probably copied to another browser - "
                           "it was ended at once; if you did not switch browsers, check that "
                           "computer and look under Security")

_APP_WORDS = {m.SessionApp.console: "the console", m.SessionApp.portal_admin: "the portal's admin pages"}
_STEP_WORDS = {"code": "the code from the authenticator app", "set_up": "setting up two-step sign-in"}
_NEW_NETWORK_FACT = ("New network", "yes - your account had not used it in the last 90 days")
_COPIED_FACT = ("What it means", "the browser that signed in carried the device cookie PhishAwareness "
                                 "gave another of your browsers - unless you moved your browser data "
                                 "yourself, someone may have copied it")


class Watched(NamedTuple):
    notices: list[mailer.Mail]       # to send once the caller has committed
    device: str | None               # the device cookie for the browser to keep (None: not looked at)


class Outside(NamedTuple):
    """A sign-in (or a request) from outside the trusted countries: where its
    network stands (app/countries/standing.stand - OUTSIDE), the
    organisation's trusted codes and mode ("alert" | "block"). `allowed`: an
    allowance of the person covers it (N212) - it counts under Block only:
    under Alert an allowance changes nothing (N212)."""
    standing: Standing
    trusted: tuple
    mode: str
    allowed: bool = False

    @property
    def block(self) -> bool:
        return self.mode == m.CountryMode.block.value

    @property
    def let_in(self) -> bool:
        """Block, and an allowance covers it: on record, nobody told."""
        return self.block and self.allowed

    @property
    def kind(self) -> K:
        """The event it is: `blocked_country` when Block stops it, else `outside_country`."""
        return K.blocked_country if self.block and not self.allowed else K.outside_country


class _Fold(NamedTuple):
    """A sign-in's new-device or new-network notice, about to go: `lines` is
    what it adds when it goes inside the sign-in's outside email (N189)."""
    row: m.SignInEvent
    headline: str
    facts: list
    lines: list


def _now() -> datetime:
    return sessions._now()


# --- a completed sign-in ------------------------------------------------------------
def signed_in(db: Session, user, session: m.AuthSession, *, device, tracked: bool = True,
              outside: Outside | None = None) -> Watched:
    """Look at a completed sign-in: `session` is the session it made (its
    address and browser are the person's own), `device` the device cookie
    its browser presented (anything that is no device cookie counts as none).
    `tracked=False`: this sign-in cannot carry a device cookie (a portal that
    forwards none) - only the network is looked at, and no cookie is set.
    `outside`: it came from outside the trusted countries and was let in -
    outside_country puts it on record, and its new-device or new-network
    email goes inside that one (N189)."""
    app = m.SessionApp(session.app)
    now = as_utc(session.created_at)
    family, network = session.ua_family, session.ip_prefix
    before = _signed_in_before(db, user.id, session.id)
    new_network = bool(before and network is not None
                       and not network_seen(db, user.id, network, session.id, now))
    value = None
    if not tracked:
        kind = K.new_network if new_network else None
    else:
        value = devices.well_formed(device)
        known = devices.find(db, user.id, app, value)
        if known is not None and not sessions.same_browser(known.ua_family, family):
            kind, value = K.copied_device, devices.new_value()
        elif known is not None:
            kind = K.new_network if new_network else None
        else:
            quiet = not before or (not devices.any_for(db, user.id, app)
                                   and not _devices_forgotten(db, user.id, now)
                                   and _seen_from(db, user.id, family, network, session.id, now))
            kind = None if quiet else K.new_device
            value = value or devices.new_value()
        devices.remember(db, user.id, app, value, family=family, network=network, now=now)
    s = m.AuthSession
    _forget_unfinished(db, user.id, select(s.id).where(s.user_id == user.id, s.replaced_by == session.id))
    notices, fold = ([], None) if kind is None else _tell(db, user, session, app, kind, new_network, now)
    if outside is not None:
        notices += outside_country(db, user, app=app, session_id=session.id, family=family, network=network,
                                   outside=outside, fold=fold)
    elif fold is not None:
        notices.append(_notice(fold.row, user.email, fold.headline, fold.facts))
    return Watched(notices, value)


def _completed(user_id: str, exclude: str, column=m.AuthSession.id):
    """The person's completed sign-ins (any app, running or ended) but `exclude`."""
    s = m.AuthSession
    return select(column).where(s.user_id == user_id, s.stage == m.SessionStage.active, s.id != exclude)


def _signed_in_before(db: Session, user_id: str, exclude: str) -> bool:
    return db.execute(_completed(user_id, exclude).limit(1)).first() is not None


def network_seen(db: Session, user_id: str, network: str, exclude: str, now: datetime) -> bool:
    """Did a completed sign-in of the person (any app, but `exclude`) come
    from `network` in the last LOOK_BACK? (N4 - and N19's known network.)
    Only one made AFTER the person last said "This wasn't me" counts (N121):
    that disowns every sign-in before it - the one it was said from too, as
    no one can tell which of them were the owner's - so their networks are
    new again, as their browsers are (N40)."""
    s, e = m.AuthSession, m.SignInEvent
    reported = select(e.id).where(e.user_id == s.user_id, e.kind == K.wasnt_me, e.created_at >= s.created_at)
    return db.execute(_completed(user_id, exclude).where(
        s.ip_prefix == network, s.created_at >= now - LOOK_BACK, ~reported.exists())
        .limit(1)).first() is not None


def last_reported(db: Session, user_id: str) -> datetime | None:
    """When the person last said "This wasn't me" (None: never, in the events
    kept - LOOK_BACK). The portal is told it: its administrators say it here,
    and the portal sets aside the networks of their portal sign-ins before it
    (N121 for the portal's administrators - N129)."""
    e = m.SignInEvent
    at = db.execute(select(func.max(e.created_at)).where(e.user_id == user_id, e.kind == K.wasnt_me)).scalar()
    return as_utc(at)


def _seen_from(db: Session, user_id: str, family: str | None, network: str | None, exclude: str,
               now: datetime) -> bool:
    """Did this browser, on this network, complete a sign-in of the person in
    the last LOOK_BACK? (The upgrade day - N3.)"""
    if network is None:
        return False
    s = m.AuthSession
    seen = db.execute(_completed(user_id, exclude, s.ua_family).where(
        s.ip_prefix == network, s.created_at >= now - LOOK_BACK)).scalars()
    return any(sessions.same_browser(earlier, family) for earlier in seen)


def _devices_forgotten(db: Session, user_id: str, now: datetime) -> bool:
    """Were devices of the person forgotten in the last LOOK_BACK - one by
    them, or all by "This wasn't me"? Then no first sign-in in an app is quiet:
    the upgrade day (N3) is for accounts that never had a device there yet, and
    a forgotten browser must be a stranger again (N40)."""
    e = m.SignInEvent
    return db.execute(select(e.id).where(e.user_id == user_id, e.kind.in_((K.device_forgotten, K.wasnt_me)),
                                         e.created_at >= now - LOOK_BACK).limit(1)).first() is not None


def device_forgotten(db: Session, user_id: str, device: m.Device) -> None:
    """The person forgot `device` (the Security page): on their list, and the
    upgrade day's quiet sign-in is over for them (_devices_forgotten)."""
    _event(db, user_id, m.SessionApp(device.app), K.device_forgotten, session_id=None,
           family=device.ua_family, network=device.ip_prefix, now=_now())


def _tell(db: Session, user, session: m.AuthSession, app: m.SessionApp, kind: K, new_network: bool,
          now: datetime) -> tuple[list[mailer.Mail], _Fold | None]:
    """The sign-in's event of `kind`: (the emails it sends at once, the
    new-device or new-network notice that is to go - None: none - for the
    caller to send, or to fold into an outside email)."""
    family, network = session.ua_family, session.ip_prefix
    facts = _where(app, family, network)
    if kind == K.copied_device:
        row = _event(db, user.id, app, kind, session_id=session.id, family=family, network=network, now=now,
                     detail={"new_network": new_network}, mailed=True, listed=True)
        facts.append(_COPIED_FACT)
        return [_notice(row, user.email, COPIED, facts), *_alert_admins(db, user, COPIED_ADMIN, facts)], None
    if kind == K.new_device:
        mail = not _mailed_since(db, user.id, kind, now - NEW_DEVICE_EVERY, app=app, family=family)
        row = _event(db, user.id, app, kind, session_id=session.id, family=family, network=network, now=now,
                     detail={"new_network": new_network}, mailed=mail)
        lines = [NEW_DEVICE_FACT, _NEW_NETWORK_FACT] if new_network else [NEW_DEVICE_FACT]
        return [], _Fold(row, NEW_DEVICE, facts + lines[1:], lines) if mail else None
    mail = not _mailed_since(db, user.id, kind, now - NEW_NETWORK_EVERY)       # per account (Q4 b)
    row = _event(db, user.id, app, kind, session_id=session.id, family=family, network=network, now=now,
                 mailed=mail)
    return [], _Fold(row, NEW_NETWORK, facts, [_NEW_NETWORK_FACT]) if mail else None


# --- outside the trusted countries (Phase 7b) ----------------------------------------
def on_record(db: Session, user_id: str, session_id: str, network: str | None, kind: K) -> bool:
    """Is there already the session's `kind` event on `network` (N273, N303)?
    A plain read - the events' (user_id, kind, created_at) index finds the
    person's rows of that kind."""
    e = m.SignInEvent
    return db.execute(select(e.id).where(        # no session lives past ABSOLUTE: a bounded search (S4)
        e.user_id == user_id, e.kind == kind, e.created_at >= _now() - sessions.ABSOLUTE,
        e.session_id == session_id,
        e.ip_prefix.is_(None) if network is None else e.ip_prefix == network).limit(1)).first() is not None


_over_lock = threading.Lock()
_over_said: list = [None, 0]             # [when last said, how many since] (S4)


def _session_full(db: Session, user_id: str, session_id: str, now: datetime) -> bool:
    """S4 (N326): has the session put OUTSIDE_PER_SESSION_HOUR outside events
    on record in the last hour? Networks are many (residential proxies; an
    IPv6 /32 holds 65,536 /48s), so "once per network" bounds nothing for one
    stolen session. A bounded index search: at most that many rows."""
    e = m.SignInEvent
    rows = db.execute(select(e.id).where(
        e.user_id == user_id, e.kind.in_((K.outside_country, K.blocked_country)),
        e.created_at >= now - timedelta(hours=1), e.created_at <= now + AHEAD, e.session_id == session_id)
        .limit(OUTSIDE_PER_SESSION_HOUR)).all()
    return len(rows) >= OUTSIDE_PER_SESSION_HOUR


def _over(now: datetime) -> None:
    """The line past the cap - at once, then about once a day while it lasts,
    with how many were left out; never the session, the person or a network."""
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


def outside_country(db: Session, user, *, app: m.SessionApp, session_id: str | None, family: str | None,
                    network: str | None, outside: Outside, fold: _Fold | None = None,
                    running: bool = False, late: bool = False) -> list[mailer.Mail]:
    """THE writer of a sign-in's - or a running session's - use of a network
    outside the trusted countries (N189, N190, N207): at most one event per
    session and network, whoever writes it first (the person's lock, taken
    here, makes two writers - a request and the lookup's late answer - wait
    for each other; the second finds the first's row). Without a session
    (`session_id` None: the portal's one-call sign-in) every call writes its
    event - one call per attempt. `blocked_country` when
    Block stops it, else `outside_country`. Returns the emails, for the
    caller to send once it has COMMITTED. `fold`: the sign-in's new-device or
    new-network notice - inside the owner's email when that goes, else on its
    own as before. `running`: it is about a session that is signed in (a
    request of it, or the lookup's late answer under Block - N304): the
    session's words, `"running": true` in the detail, and no `unfinished`
    event is touched. `late`: the lookup service's late answer writes it -
    `"late": true` in the detail, so the lists can say so (W1, N508)."""
    sessions.lock_person(db, user.id)
    folded = [] if fold is None else [_notice(fold.row, user.email, fold.headline, fold.facts)]
    where, kind = outside.standing, outside.kind
    stopped = kind == K.blocked_country
    # the once-check is for a SESSION's event - its two writers, a request and the late answer - per
    # kind (N303: a session let in, then refused, is told of the refusal). With no session (/verify
    # has no unfinished sign-in) every call is an attempt of its own: each is put on record; the
    # throttles (_told_of) still bound the mail (step 4 review, N305)
    if session_id is not None and on_record(db, user.id, session_id, network, kind):
        return folded
    if session_id is not None and past_the_cap(db, user.id, session_id):
        return folded                                         # S4: no row, no email - the refusal stands
    now = _now()
    if stopped and session_id is not None and not running:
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
        _event(db, user.id, app, kind, session_id=session_id, family=family, network=network, now=now,
               detail=detail)
        return folded
    since = now - (BLOCKED_EVERY if stopped else OUTSIDE_EVERY)
    mail = not _told_of(db, user.id, kind, since, where.outside)
    told_admins = _told_of(db, user.id, kind, since, where.outside, admins=True)
    admins = [] if told_admins else admins_to_tell(db, user)
    if admins:
        detail["admins"] = True
    row = _event(db, user.id, app, kind, session_id=session_id, family=family, network=network, now=now,
                 detail=detail, mailed=mail, listed=True)
    facts = [("Signing in to" if stopped and not running else "Signed in to", _APP_WORDS[app]),
             *from_facts(where.files, where.second),
             ("Trusted countries", trusted_words(tuple(outside.trusted))),
             ("Browser", family or "unknown"), ("Network", network or "unknown")]
    headline, admin_headline = _OUTSIDE_WORDS[(running, stopped)]
    notices = []
    if mail:
        lines, told = ([], (row.id,)) if fold is None else (fold.lines, (row.id, fold.row.id))
        if_you = (templates.IF_YOU if not stopped else RUNNING_BLOCKED_IF_YOU if running else BLOCKED_IF_YOU)
        notice = templates.security_notice(user.email, headline=headline, facts=facts + lines, if_you=if_you)
        notices.append(replace(notice, not_sent=partial(_untold, *told)))
        folded = []
    about = [("Account", user.email), *facts, *([BLOCKED_ADMIN_FACT] if stopped else [])]
    refused = _AllRefused(row.id, len(admins))          # N127 for the administrators too (FX15, N432)
    return [*notices, *folded, *(replace(templates.admin_alert(to, headline=admin_headline, facts=about),
                                         not_sent=refused.one) for to in admins)]


class _AllRefused:
    """The administrators' alerts of one event (FX15 - the silent-failure
    review's F1, N432): N127's rule for them - one administrator reached
    counts as told; once EVERY alert was refused (the mailer found out -
    Mail.not_sent), the event's `admins` mark is taken back, so the next
    such event tells them (the throttle reads the mark)."""

    def __init__(self, event_id: str, alerts: int):
        self._event_id, self._left = event_id, alerts
        self._lock = threading.Lock()            # the mailer's thread, or a caller's when the queue is full

    def one(self) -> None:
        with self._lock:
            self._left -= 1
            last = self._left == 0
        if last:
            _admins_untold(self._event_id)


def _admins_untold(event_id: str) -> None:
    """None of the administrators' alerts of the event `event_id` was
    delivered: its `admins` mark is taken back, in a short write of its own
    (FX15, N432). Should that write fail, the mailer logs it - this line has
    named the event already."""
    log.warning("sign-in event %s: none of its administrators' alerts was delivered - they count as not told",
                event_id)
    with base.SessionLocal() as db:
        row = db.get(m.SignInEvent, event_id)
        if row is not None and (row.detail or {}).get("admins"):
            row.detail = {key: value for key, value in row.detail.items() if key != "admins"}
            db.commit()


COUNTRY_KINDS = frozenset({K.outside_country, K.blocked_country})


def _place(code: str | None) -> dict | None:
    return {"code": code, "name": name_of(code)} if code else None


def where_from(row: m.SignInEvent) -> dict | None:
    """Where an event's network is, for the Security page and "To review"
    (Phase 7b, N195, N205; N339): the two country kinds as they were written
    - the files' answer, the lookup service's, the countries outside; any
    other kind the files' answer for its network now (in memory, no read).
    None: nothing to say (no network, or no country data)."""
    if row.kind in COUNTRY_KINDS:
        detail = row.detail or {}
        return {"files": _place(detail.get("country")), "lookup": _place(detail.get("second")),
                "outside": [_place(code) for code in detail.get("outside") or ()]}
    files = country_of(row.ip_prefix)
    return None if files is None else {"files": _place(files), "lookup": None, "outside": []}


def how(row: m.SignInEvent) -> str | None:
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
    """Where a network is, in words: both answers when they differ (N205) -
    a sign-in's here, an employee's as the portal reports it (N12, N341)."""
    if not _second_said(files, second):
        return name_of(files)
    return f"registered in {name_of(files)}; the lookup service places it in {name_of(second)}"


def from_facts(files: str, second: str | None) -> list[tuple[str, str]]:
    """An email's "From" - and, when it names the lookup service's answer,
    IPinfo's credit on the line after it (FX35): its data is under CC BY-SA
    4.0; the screens link the credit, an email carries no link - plain text."""
    credit = [("Credit", CREDIT)] if _second_said(files, second) else []
    return [("From", from_words(files, second)), *credit]


TRUSTED_WORDS_MAX = 190      # an email's fact holds 200 characters (templates._lines)


def trusted_words(codes: tuple) -> str:
    """The trusted countries in words - with many, the first of them and how
    many more, so the line is never cut off."""
    said, k = trusted_countries.names(codes), len(codes)
    while len(said) > TRUSTED_WORDS_MAX and k > 1:
        k -= 1
        said = ", ".join(name_of(code) for code in codes[:k]) + f" and {len(codes) - k} more"
    return said


def _told_of(db: Session, user_id: str, kind: K, since: datetime, countries, *, admins: bool = False) -> bool:
    """Was the person - or, `admins`, their administrators - told since
    `since` of a `kind` event from each of `countries`? The throttle is per
    person and country: a sign-in from a country not told of yet is told."""
    e = m.SignInEvent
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
def tries_used_up(db: Session, user, sign_in: m.AuthSession, step: str) -> list[mailer.Mail]:
    """An unfinished sign-in used up its tries at `step` ("code" or
    "set_up"): whoever typed the password knows it. On the "To review" list;
    the person is told - at most once per TRIES_EVERY per app."""
    app, now = m.SessionApp(sign_in.app), _now()
    _forget_unfinished(db, user.id, [sign_in.id])                  # told now, not later
    mail = not _mailed_since(db, user.id, K.tries_used_up, now - TRIES_EVERY, app=app)
    row = _event(db, user.id, app, K.tries_used_up, session_id=sign_in.id, family=sign_in.ua_family,
                 network=sign_in.ip_prefix, now=now, detail={"step": step}, mailed=mail, listed=True)
    if not mail:
        return []
    return [_notice(row, user.email, TRIES_USED_UP, [
        ("Signing in to", _APP_WORDS[app]), ("Step", _STEP_WORDS[step]),
        ("Browser", sign_in.ua_family or "unknown"), ("Network", sign_in.ip_prefix or "unknown"),
        ("What it means", "whoever typed it knows your password - if it was not you, change it")])]


def code_locked(db: Session, user, *, at: str, until: datetime, family: str | None,
                network: str | None) -> list[mailer.Mail]:
    """Wrong codes locked the account's code checks until `until` (once per
    lock - the caller knows it locked just now). `at`: what was being done
    (two_step.note_lock's), `family` / `network`: from where. High risk: on
    the "To review" list, the person and their administrators told."""
    app = m.SessionApp.portal_admin if at.startswith("portal_") else m.SessionApp.console
    now = _now()
    row = _event(db, user.id, app, K.code_lock, session_id=None, family=family, network=network, now=now,
                 detail={"at": at, "until": as_utc(until).isoformat()}, mailed=True, listed=True)
    facts = [("While", _at_words(at)), ("Locked until", f"{as_utc(until):%Y-%m-%d %H:%M} UTC"),
             ("Browser", family or "unknown"), ("Network", network or "unknown"),
             ("What it means", "until then no code is checked, not even a right one")]
    return [_notice(row, user.email, LOCKED, facts), *_alert_admins(db, user, LOCKED_ADMIN, facts)]


def different_browser(db: Session, user, session: m.AuthSession, *, family: str | None,
                      network: str | None) -> list[mailer.Mail]:
    """`session` - just ended - was used from another browser (`family`,
    from `network`) than the one it signed in with (N6 (i)): its token was
    copied. High risk: on the "To review" list, the person and their
    administrators told. Once per session - the caller ended it just now."""
    app = m.SessionApp(session.app)
    row = _event(db, user.id, app, K.different_browser, session_id=session.id, family=family,
                 network=network, now=_now(), detail={"signed_in_with": session.ua_family}, mailed=True,
                 listed=True)
    facts = [("Signed in to", _APP_WORDS[app]), ("Signed in with", session.ua_family or "unknown"),
             ("Used from", family or "unknown"), ("Network", network or "unknown"),
             _DIFFERENT_BROWSER_FACT]
    return [_notice(row, user.email, DIFFERENT_BROWSER, facts),
            *_alert_admins(db, user, DIFFERENT_BROWSER_ADMIN, facts)]


def network_code_failed(db: Session, user, session: m.AuthSession, *, family: str | None,
                        network: str | None) -> list[mailer.Mail]:
    """`session` - just ended - was used from `network`, one it had not used,
    and the code asked for there was wrong too often (N19): whoever has it
    does not have the owner's authenticator. High risk: on the "To review"
    list, the person and their administrators told. Once per session - the
    caller ended it just now."""
    app = m.SessionApp(session.app)
    row = _event(db, user.id, app, K.network_code_failed, session_id=session.id, family=family,
                 network=network, now=_now(), detail={"signed_in_from": session.ip_prefix},
                 mailed=True, listed=True)
    facts = [("Signed in to", _APP_WORDS[app]), ("Signed in from", session.ip_prefix or "unknown"),
             ("Used from", network or "unknown"), ("Browser", family or "unknown"),
             _NETWORK_CODES_FACT]
    return [_notice(row, user.email, NETWORK_CODES, facts),
            *_alert_admins(db, user, NETWORK_CODES_ADMIN, facts)]


def wasnt_me(db: Session, user, session: m.AuthSession) -> list[mailer.Mail]:
    """The person said a sign-in wasn't them, from `session` (N9, Q3) - the
    caller has ended every sign-in, locked the password and forgotten the
    devices. High risk: on the "To review" list, the person and their
    administrators told - and with it what the account made lately
    (_made_lately): an invitation, a token or a role given with its sign-in
    outlives the sign-in."""
    app, family, network, now = m.SessionApp(session.app), session.ua_family, session.ip_prefix, _now()
    row = _event(db, user.id, app, K.wasnt_me, session_id=session.id, family=family, network=network,
                 now=now, mailed=True, listed=True)
    facts = [("Said in", _APP_WORDS[app]), ("Browser", family or "unknown"),
             ("Network", network or "unknown"), _WASNT_ME_DONE, _WASNT_ME_APP,
             *_made_lately(db, user.id, now)]
    return [_notice(row, user.email, WASNT_ME, facts), *_alert_admins(db, user, WASNT_ME_ADMIN, facts)]


def _made_lately(db: Session, user_id: str, now: datetime) -> list[tuple[str, str]]:
    """What the account's sign-ins of the last MADE_SINCE made that gives
    someone a way in and still stands (N3765): accounts invited, service
    tokens and organisations, then roles changed, then secrets made new - the
    newest first of each, LINES_MAX at most and how many more; [] when there
    is none. From the audit log, by the sign-ins' ids (its index) - so whatever
    organisation it was in, and whatever address the account had then. What
    was taken back since - an account removed, a token revoked - is left out.
    Nobody can bury a line under other work (N3851): every row is read, but
    for the edits of an account that changed no role, and an account, a token
    or a secret has one line, its last."""
    a, s, u, t = m.AuditLog, m.AuthSession, m.User, m.ServiceToken
    since = now - MADE_SINCE
    own = select(s.id).where(s.user_id == user_id, s.created_at > since - sessions.ABSOLUTE)
    last = {}                            # of each account, token, secret: its newest row
    for row in db.execute(select(a.action, a.tenant_id, a.detail, a.created_at).where(
            a.session_id.in_(own), a.action.in_(_MADE), a.created_at >= since,
            or_(a.action != "update_user", a.detail["role"].as_string().is_not(None)))
            .order_by(a.created_at.desc()).execution_options(yield_per=500)):
        d = row.detail or {}
        what = d.get("id") or d.get("email") or d.get("admin_email") or d.get("field")
        last.setdefault((row.action, row.tenant_id, what), row)
    rows = sorted(last.values(), key=lambda row: _MADE_LATER.get(row.action, 0))
    details = [row.detail or {} for row in rows]
    people = set(db.execute(select(u.email).where(u.email.in_(
        {d.get("email") or d.get("admin_email") for d in details} - {None}))).scalars()) if rows else set()
    tokens = set(db.execute(select(t.id).where(t.id.in_({d.get("id") for d in details} - {None}),
                                               t.revoked_at.is_(None), t.expires_at > now)).scalars())
    made = [(f"{as_utc(row.created_at):%Y-%m-%d %H:%M} UTC", said)
            for row, detail in zip(rows, details, strict=True)
            if (said := _made_words(row.action, detail, people, tokens)) is not None]
    if not made:
        return []
    more = [("And", f"{len(made) - LINES_MAX} more")] if len(made) > LINES_MAX else []
    return [_MADE_FACT, *made[:LINES_MAX], *more]


def _made_words(action: str, detail: dict, people: set[str], tokens: set[str]) -> str | None:
    """One of _MADE's rows in words; None when it stands no more, or gave nobody anything."""
    if action == "create_service_token":
        if detail.get("id") not in tokens:
            return None
        may = ", ".join(_SCOPES.get(scope, scope) for scope in detail.get("scopes") or ())
        return f"a service token, \"{detail.get('name')}\", that may {may}"
    if action == "rotate_secret":
        field = detail.get("field")
        return f"a new {_SECRETS.get(field, field)} - its value was shown once"
    who = detail.get("email") or detail.get("admin_email")
    if who not in people:
        return None
    if action == "create_organisation":
        return f"the organisation {detail.get('name')}, with {who} as its administrator"
    if action == "invite_user":
        return f"an invitation as {_ROLES.get(detail.get('role'), detail.get('role'))}: {who}"
    role = detail.get("role")                            # update_user: [from, to] when the role changed
    return (f"another role, {_ROLES.get(role[1], role[1])}: {who}"
            if isinstance(role, list) and len(role) == 2 else None)


def wasnt_me_mail_failed(db: Session, user_id: str, app: m.SessionApp, *, session_id: str,
                         family: str | None, network: str | None) -> None:
    """The reset link of "This wasn't me" could not be sent (FX27, N128): the
    account waits for a new password its owner has no link to choose. On the
    "To review" list, so an administrator sees it (an administrator's reset,
    or the owner's "Forgot password?", sends a new link); not mailed - the
    mail has just failed - and not high risk: the report itself (wasnt_me) is."""
    _event(db, user_id, app, K.wasnt_me_mail_failed, session_id=session_id, family=family,
           network=network, now=_now(), listed=True)


# --- what is told later: a sign-in that stopped part-way (N7, N19) -------------------
def unfinished(db: Session, user, sign_in: m.AuthSession) -> None:
    """The password was right: `sign_in` waits for its second step. Should it
    stop there, the person hears of it DELAY after it ended (the upkeep job;
    still_news says when not)."""
    step = "set_up" if m.SessionStage(sign_in.stage) == m.SessionStage.enrol else "code"
    _event(db, user.id, m.SessionApp(sign_in.app), K.unfinished, session_id=sign_in.id,
           family=sign_in.ua_family, network=sign_in.ip_prefix, now=_now(), detail={"step": step},
           notify_after=as_utc(sign_in.expires_at) + DELAY)


def _forget_unfinished(db: Session, user_id: str, sign_ins) -> None:
    """The person's `unfinished` events of `sign_ins` (ids, or a select of
    the person's sessions) are no news: the sign-in was completed, or its
    tries were used up and told. Limited to the person, so the events'
    (user_id, kind, created_at) index finds them - never a read of the whole
    table, which guessing fills with every account's rows (review DB1)."""
    e = m.SignInEvent
    db.execute(delete(e).where(e.user_id == user_id, e.kind == K.unfinished, e.session_id.in_(sign_ins))
               .execution_options(synchronize_session=False))


def bad_code(db: Session, user, *, family: str | None, network: str | None) -> None:
    """The portal's one-call sign-in had the right password and a wrong code:
    the person hears of it DELAY later, unless a sign-in of the portal's admin
    pages completes meanwhile (still_news)."""
    now = _now()
    _event(db, user.id, m.SessionApp.portal_admin, K.bad_code, session_id=None, family=family,
           network=network, now=now, notify_after=now + DELAY)


def turned_away(db: Session, user, why: str, *, family: str | None, network: str | None) -> None:
    """The portal's one-call sign-in had the right password and was refused
    before its code was looked at (`why`: the refusal's code - _TURNED_AWAY).
    That answer says the password was right, so the owner hears of it as of
    any sign-in that stops there: DELAY later, and on the "To review" list,
    unless a completed sign-in follows (still_news) - never in silence
    (N3763). It has no session: no sign-in was started."""
    now = _now()
    _event(db, user.id, m.SessionApp.portal_admin, K.unfinished, session_id=None, family=family,
           network=network, now=now, detail={"step": why}, notify_after=now + DELAY)


def still_news(db: Session, row: m.SignInEvent) -> bool:
    """Is a delayed event that came due still worth telling? Not when the
    code was typed on that network after all (N19), nor when the sign-in was
    completed, told at once already (tries used up), or ended by the owner -
    nor when a completed sign-in of that app followed: it was the owner. One
    turned away at the portal's admin pages may never complete there: a
    completed sign-in of ANY app settles it (N3763). The
    session is read only when the event has one (FX58: by a NULL id
    SQLAlchemy warns, and may raise in a later release)."""
    s, n = m.AuthSession, m.SessionNetwork
    if row.kind == K.network_paused:
        confirmed = db.execute(select(n.id).where(n.session_id == row.session_id,
                                                  n.ip_prefix == row.ip_prefix,
                                                  n.confirmed_at.is_not(None))).first()
        session = db.get(s, row.session_id) if row.session_id is not None else None
        return confirmed is None and not (session is not None and session.revoked_reason in
                                          (sessions.NETWORK_CODE_FAILED, sessions.REPORTED))
    away = row.kind == K.unfinished and (row.detail or {}).get("step") in _TURNED_AWAY
    if row.kind == K.unfinished and not away:
        sign_in = db.get(s, row.session_id) if row.session_id is not None else None
        if sign_in is None or sign_in.revoked_reason in _TOLD_OR_DONE:
            return False
    later = _completed(row.user_id, "").where(s.created_at > row.created_at)
    if not away:
        later = later.where(s.app == row.app)
    return db.execute(later.limit(1)).first() is None


def stopped_notice(to: str, rows: list[m.SignInEvent]) -> mailer.Mail:
    """ONE email for the sign-ins of the person that stopped part-way: the
    first LINES_MAX of them, then how many more (N123, review S3)."""
    facts = []
    for row in rows[:LINES_MAX]:
        what = _STOPPED_WORDS[(row.kind, (row.detail or {}).get("step"))
                              if row.kind == K.unfinished else row.kind]
        where = _APP_WORDS[m.SessionApp(row.app)].capitalize()
        facts.append((f"{where}, {as_utc(row.created_at):%Y-%m-%d %H:%M} UTC",
                      f"{what} ({row.ua_family or 'unknown browser'}, {row.ip_prefix or 'unknown network'})"))
    if len(rows) > LINES_MAX:
        facts.append(("And", f"{len(rows) - LINES_MAX} more - listed under Security"))
    facts.append(_STOPPED_FACT)
    return templates.security_notice(to, headline=STOPPED, facts=facts)


def _at_words(at: str) -> str:
    if at == "sign_in":
        return "signing in to the console"
    if at == "network":
        return "going on with a sign-in from a new network"
    if at == "portal_sign_in":
        return "signing in to the portal's admin pages"
    if at == "portal_network":
        return "going on with a sign-in to the portal's admin pages from a new network"
    if at.startswith("portal_"):
        return "a change on the portal's admin pages that asked for the account's code"
    return "a change that asked for the account's code"


# --- who else is told ---------------------------------------------------------------
def admins_to_tell(db: Session, user) -> list[str]:
    """Who else hears of a high-risk event on `user`'s account (N13): the
    organisation's other active organisation administrators; for an
    organisation administrator's own account the super administrator too -
    and the super administrator also when nobody else would hear it (N22).
    A super administrator's own: nobody else (there is one)."""
    role = m.UserRole(user.role)
    if role == m.UserRole.super_admin:
        return []
    u = m.User
    told = [] if user.tenant_id is None else list(db.execute(select(u.email).where(
        u.tenant_id == user.tenant_id, u.role == m.UserRole.org_admin, u.status == m.UserStatus.active,
        u.id != user.id).order_by(u.email)).scalars())
    if role == m.UserRole.org_admin or not told:
        told += db.execute(select(u.email).where(
            u.role == m.UserRole.super_admin, u.status == m.UserStatus.active, u.id != user.id)
            .order_by(u.email)).scalars()
    return told


def _alert_admins(db: Session, user, headline: str, facts: list) -> list[mailer.Mail]:
    about = [("Account", user.email), *facts]
    return [templates.admin_alert(to, headline=headline, facts=about) for to in admins_to_tell(db, user)]


# --- the rows -----------------------------------------------------------------------
def _where(app: m.SessionApp, family: str | None, network: str | None) -> list[tuple[str, str]]:
    return [("Signed in to", _APP_WORDS[app]), ("Browser", family or "unknown"),
            ("Network", network or "unknown")]


def _mailed_since(db: Session, user_id: str, kind: K, since: datetime, *, app=None,
                  family=...) -> bool:
    """Was the person told of a `kind` event since `since` (in `app`, from
    `family` - when given)?"""
    e = m.SignInEvent
    q = select(e.id).where(e.user_id == user_id, e.kind == kind, e.notified_at >= since,
                           e.notified_at <= _now() + AHEAD)
    if app is not None:
        q = q.where(e.app == app)
    if family is not ...:
        q = q.where(e.ua_family.is_(None) if family is None else e.ua_family == family)
    return db.execute(q.limit(1)).first() is not None


def _notice(row: m.SignInEvent, to: str, headline: str, facts: list) -> mailer.Mail:
    """The person's notice of `row` - which is marked as told at once (the
    throttles read the mark): should the notice not be delivered, the row
    counts as not told again (N127), so the next such event mails."""
    return replace(templates.security_notice(to, headline=headline, facts=facts),
                   not_sent=partial(_untold, row.id))


def _untold(*event_ids: str) -> None:
    """The notice of the events `event_ids` (one email: an outside email
    tells its folded new-device event too - N189) was not delivered (the
    mailer found out - Mail.not_sent): they count as not told again, in a
    short write of its own. Should that write fail, the mailer logs it - this
    line has named the events already."""
    log.warning("sign-in event %s: its notice was not delivered - it counts as not told",
                ", ".join(event_ids))
    e = m.SignInEvent
    with base.SessionLocal() as db:
        db.execute(update(e).where(e.id.in_(event_ids)).values(notified_at=None)
                   .execution_options(synchronize_session=False))
        db.commit()


def _event(db: Session, user_id: str, app: m.SessionApp, kind: K, *, session_id: str | None,
           family: str | None, network: str | None, now: datetime, detail: dict | None = None,
           mailed: bool = False, listed: bool = False,
           notify_after: datetime | None = None) -> m.SignInEvent:
    row = m.SignInEvent(id=str(uuid.uuid4()), user_id=user_id, app=app, kind=kind, session_id=session_id,
                        ua_family=family, ip_prefix=network, detail=detail, created_at=now,
                        notified_at=now if mailed else None, listed_at=now if listed else None,
                        notify_after=notify_after)
    db.add(row)
    return row
