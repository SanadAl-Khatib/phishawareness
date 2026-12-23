"""
Auth routes: sign in, sign out, and "am I still signed in?" - for the
console, and for the portal's administrators (verify).

A console sign-in has TWO steps (Phase 6b; decision "2FA": an authenticator
app is required for every account). The password (/login) signs nobody in:
it starts an UNFINISHED sign-in, kept in two cookies of its own, that opens
nothing. The second step completes it - the authenticator's code or a
recovery code (/login/code), or, for an account without an authenticator,
setting one up (/totp/start, /totp/confirm) - into a server-side session
(app/accounts/sessions.py) with a new token, which travels only in the
httpOnly session cookie: no answer ever carries it. Signing out ends the
session on the server. See app/api/security.py's module docstring.

The portal's admin sign-in (Phase 6a-1, Gate 1 Q5 A) never touches the
console session: /verify checks the password AND the code in one call and
starts a PORTAL ADMIN session, whose token goes to the portal server only;
the portal re-checks it (/portal-session) and ends it (/portal-session/logout).
"""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta
from functools import partial
from typing import NamedTuple, Optional

from fastapi import APIRouter, Body, Depends, Form, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.accounts import (
    devices,
    mfa,
    networks,
    qr,
    sessions,
    sign_in_watch,
    totp,
    trusted_countries,
    wrong_passwords,
)
from app.accounts.passwords import MAX_LENGTH, normalise
from app.api import audit_context, security, two_step
from app.api import schemas as s
from app.api.csrf import verify_csrf
from app.api.routes_portal import NOT_SENT, _mailed, _off_the_record
from app.api.routes_review import ALLOW_DAYS
from app.api.security import (
    CurrentUser,
    SessionEnded,
    StepRefused,
    bearer_token,
    check_tab,
    clear_pending_cookies,
    clear_session_cookies,
    client_ip,
    csrf_value,
    device_value,
    forwarded_claim,
    forwarded_device,
    get_confirming_user,
    get_current_user,
    get_portal_admin,
    get_session_user,
    get_staying_user,
    hash_password,
    is_password_hash,
    portal_forwarded,
    presented_token,
    require_inside_country,
    require_same_browser,
    set_device_cookie,
    set_pending_cookies,
    set_session_cookies,
    start_again,
    unfinished_sign_in,
    verify_password,
)
from app.config import settings
from app.countries import lookup, standing
from app.db import models as m
from app.db.base import get_db, give_back
from app.logging_config import get_logger
from app.mail import mailer, templates
from app.tenancy import lock_roster
from app.timeutil import AHEAD, as_utc

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
log = get_logger(__name__)

_UNKNOWN_USER_HASH = hash_password(secrets.token_urlsafe(16))

REFUSED = "incorrect email or password"
# the portal's admin sign-in sends all three at once: one answer whichever is wrong
VERIFY_REFUSED = "incorrect email, password or code"
TOO_MANY_CODES = "Too many wrong codes - sign in again with your password."
NO_SECRET = "There is nothing to confirm yet - show the QR code again and scan it first."
LAST_TRY = "That code is not right, and that was the last try for this key - start again."
NOT_FOR_THE_PORTAL = "This account cannot sign in to this portal's admin pages."
FROM_ANOTHER_SITE = ("This sign-in did not come from the console's own page - open the console and sign in "
                     "there.")
SET_UP_FIRST = ("This account has not set up two-step sign-in yet - sign in to the "
                "PhishAwareness console once to set it up, then sign in here.")
# Block (Phase 7b, N190, N21's sentence) - it names no country: whoever typed the code may not be the
# person, and the trusted list would tell them where to move (the early review's S1, N324)
NEEDS_APPROVAL = ("This sign-in is from outside the countries your organisation trusts. An administrator "
                  "must approve it. Your administrators have been told - sign in again once they have "
                  "approved it.")
LOOKUP_WAIT_S = 2        # Block waits this long at most for the lookup's answer at a sign-in (N207)


def _profile(role, tenant_id, email, department_scope, session: m.AuthSession) -> dict:
    return {"role": role.value if hasattr(role, "value") else role, "tenant_id": tenant_id,
            "email": email, "department_scope": department_scope,
            "signed_in_until": as_utc(session.expires_at).isoformat()}


def _check_password(db: Session, form: OAuth2PasswordRequestForm, refused: str = REFUSED, *,
                    app: m.SessionApp = m.SessionApp.console, ip: str | None = None,
                    ua: str | None = None, claim=None) -> m.User:
    """The account these credentials open, or 401. `username` is the user's
    email (any case). A wrong password typed for an existing, active account
    is noted - in memory, for the upkeep job to write (Q5): it lists on the
    person's Security page, and heavy guessing goes on their administrators'
    "To review" list. `claim`: what a portal forwarding claims (security.
    forwarded_claim) - the job believes it only if it carried the
    organisation's portal token."""
    email = form.username.strip().lower()
    user = db.query(m.User).filter(func.lower(m.User.email) == email).first()
    # Only an ACTIVE account with a password can sign in. Every other case -
    # unknown address, invited (no password yet), disabled, wrong password -
    # costs exactly one password hash and gets the same answer, so neither the
    # timing nor the text says which accounts exist or what state they are in
    # (audit M14, Phase 5b-1). Passwords are checked in their stored form.
    usable = (user is not None and user.status == m.UserStatus.active
              and is_password_hash(user.password_hash))      # a lock costs a hash too (FX19)
    stored = user.password_hash if usable else _UNKNOWN_USER_HASH
    typed = normalise(form.password) if len(form.password) <= 4 * MAX_LENGTH else ""
    if not verify_password(typed, stored) or not usable or not typed:
        if typed and user is not None and user.status == m.UserStatus.active:
            # memory only - no write, no wait: the answer and its time stay the same
            wrong_passwords.note(user.id, app, family=sessions.ua_family(ua), network=sessions.ip_prefix(ip),
                                 claim=claim)
        raise HTTPException(401, refused)
    return user


# a sign-in, a sign-out and a two-step change wait the same, at most
# two_step.SIGN_IN_WAIT_MS (review P2)
_short_wait = two_step.short_wait
BUSY = two_step.BUSY


def _checked_account(db: Session, user: m.User, refused: str) -> m.User:
    """The account of a checked password as it is NOW, the person's lock
    taken first: a reset, a disabling or a removal written while the password
    was being checked (~180 ms) refuses this sign-in like a wrong password.
    Else a sign-in that checked the OLD password would outlive the reset that
    ended every other session (review FX1). A new role applies at once. Call
    inside _short_wait."""
    checked = user.password_hash
    sessions.lock_person(db, user.id)
    now = db.execute(select(m.User).where(m.User.id == user.id)
                     .execution_options(populate_existing=True)).scalar_one_or_none()
    if now is None or now.status != m.UserStatus.active or now.password_hash != checked:
        raise HTTPException(401, refused)        # get_db rolls the lock back
    return now


# --- the console's sign-in: the password, then the second step -----------------
def _step(user: m.User, session: m.AuthSession) -> dict:
    return {"next": "code" if session.stage == m.SessionStage.pending else "set_up",
            "expires_at": as_utc(session.expires_at).isoformat(), "email": user.email}


def _from_another_site(request: Request) -> bool:
    """A browser request that another site's page made - a form it posted
    (review S6): the browser says so in Sec-Fetch-Site, unless it comes from
    an origin the console is served from (CORS_ORIGINS: a console on an
    origin of its own). No Sec-Fetch-Site: not a browser, or one too old to
    say - the console's own page still sends the proof of the sign-in it
    began at every second step (review FX14)."""
    if request.headers.get("sec-fetch-site", "same-origin") in ("same-origin", "none"):
        return False
    return request.headers.get("origin") not in settings.cors_origins_list()


@router.post("/login", response_model=s.SignInStep, responses={
    **s.SIGN_IN_REFUSALS,
    403: {"model": s.ErrorOut, "description": "The request came from another site's page (as the browser "
                                              "says) - no password was checked, nothing was set."}})
def login(request: Request, response: Response, form: OAuth2PasswordRequestForm = Depends(),
          db: Session = Depends(get_db)):
    """The console's sign-in, first step: the password (OAuth2 password
    form). It signs nobody in and ends no session - it starts an unfinished
    sign-in, kept in two cookies of its own, and says what comes next: the
    authenticator's `code`, or - for an account without one - to `set_up`
    two-step sign-in. Another site's page cannot start one in your browser."""
    if _from_another_site(request):
        raise HTTPException(403, FROM_ANOTHER_SITE)
    user = _check_password(db, form, ip=client_ip(request), ua=request.headers.get("user-agent"))
    with _short_wait(db):
        user = _checked_account(db, user, REFUSED)
        stage = m.SessionStage.pending if mfa.is_set_up(db, user.id) else m.SessionStage.enrol
        token, session = sessions.issue(db, user.id, m.SessionApp.console, stage=stage,
                                        ip=client_ip(request),
                                        ua=request.headers.get("user-agent"))
        sign_in_watch.unfinished(db, user, session)    # told later if it stops here (Phase 7a, N7)
    db.commit()
    _ask_early(db, user, session.ip_prefix)          # the lookup, in the background (Phase 7b, N207)
    set_pending_cookies(response, token, session)
    return _step(user, session)


@router.get("/login/state", response_model=s.SignInStep, responses=s.STEP_REFUSALS)
def login_state(request: Request, db: Session = Depends(get_db)):
    """The unfinished sign-in this browser is in the middle of - what a page
    asks after a reload. It is not a try."""
    row = unfinished_sign_in(request, db)
    user = db.get(m.User, row.user_id)
    if user is None or user.status != m.UserStatus.active:
        raise start_again()
    return _step(user, row)


def _second_step(db: Session, request: Request, stage: m.SessionStage) -> tuple[m.AuthSession, m.User]:
    """This browser's unfinished sign-in at `stage` and its account, both as
    they are NOW - read again once the person's lock is held, so one person's
    second steps run one at a time: a sign-in that was reset, used up its
    tries or was completed by another request meanwhile is over. Call inside
    _short_wait."""
    row = unfinished_sign_in(request, db, (stage,))
    sessions.lock_person(db, row.user_id)
    row = unfinished_sign_in(request, db, (stage,))
    audit_context.note_session(row.id)       # what this request puts on the record says which sign-in
    user = db.execute(select(m.User).where(m.User.id == row.user_id)
                      .execution_options(populate_existing=True)).scalar_one_or_none()
    if user is None or user.status != m.UserStatus.active:
        raise start_again()
    return row, user


def _refusal(db: Session, row: m.AuthSession, user: m.User, refused: mfa.Refused) -> StepRefused:
    """What to answer a second step that app/accounts/mfa.py refused, with
    this sign-in's own try counted - and, when that was its last or the code
    locked the account, on the record (review S1) and told (Phase 7a: the
    refusal carries the emails, from the browser and network that typed the
    password). The caller commits, then raises it through two_step.refuse."""
    if isinstance(refused, mfa.Locked):
        notices = two_step.note_lock(db, user, refused, "sign_in", family=row.ua_family,
                                     network=row.ip_prefix)
        return two_step.locked(refused, notices)
    if isinstance(refused, mfa.WrongCode):
        if sessions.miss(db, row.id, mfa.TRIES_PER_SIGN_IN):
            step = _step(user, row)["next"]
            two_step.record(db, user, "sign_in_tries_used_up", app="console", step=step)
            return StepRefused(401, TOO_MANY_CODES, "start_again", forget=True,
                               notices=sign_in_watch.tries_used_up(db, user, row, step))
        used = db.execute(select(m.AuthSession.mfa_failures)
                          .where(m.AuthSession.id == row.id)).scalar()
        return StepRefused(401, two_step.WRONG_CODE, "wrong_code",
                           tries_left=mfa.TRIES_PER_SIGN_IN - used)
    # the account's two-step sign-in changed under this sign-in (set up or
    # reset meanwhile): it is over
    sessions.revoke(db, row.id, sessions.SIGNED_OUT)
    return start_again()


def _promote(db: Session, request: Request, row: m.AuthSession) -> tuple[str, m.AuthSession]:
    """An unfinished console sign-in becomes a session: a new token, the
    newest sign-in wins (sessions.promote). In the caller's transaction; the
    caller then passes the session to _signed_in."""
    try:
        return sessions.promote(db, row.id, ip=client_ip(request),
                                ua=request.headers.get("user-agent"))
    except sessions.Ended:
        raise start_again() from None


class _Countries(NamedTuple):
    """Where a sign-in stands against the trusted countries (_countries)."""
    outside: sign_in_watch.Outside | None = None    # let in from outside: on record (_signed_in)
    trust_until: datetime | None = None             # inside: its device is trusted until then (N188)
    refusal: StepRefused | None = None              # Block: refused - the sign-in has ended
    late: str | None = None                         # on by the files alone: ask about this network after
    allowed_late: str | None = None                 # let in from outside by an allowance, by the files alone:
                                                    # ask after too, with no callback (FX126)


def _countries(db: Session, user: m.User, *, app: m.SessionApp, judged: str | None, network: str | None,
               family: str | None, sign_in: m.AuthSession | None = None) -> _Countries:
    """THE country check of a sign-in (Phase 7b, N188-N191, N193) - the
    console's and the portal administrators' - once the password AND the code
    are right and before a session is made (N190: no answer before that
    differs from today). `judged`: the network that is checked; `network`: the
    one the sign-in records (the portal's unproved forwarding judges the
    caller's own address and records none - N193, N124); `sign_in`: the
    console's unfinished sign-in (None: /verify has none).
    Off (no organisation, no setting, the install's switch) and no country data
    (N184): nothing. Inside: on - and, with a network, the device is trusted
    until the end of the organisation's day. Outside: Alert - on, on record;
    Block with an allowance that covers it - on, on the Security page; Block
    without - REFUSED: an unfinished sign-in ends (`outside_country`), the code
    stays used, the owner and the administrators are told. Under the person's
    lock, in the caller's transaction.
    With the lookup ticked (N201, N205), its remembered answer is the second
    source - never waited for here (the caller waited before the lock, N207);
    inside by the files with no answer yet: `late` - the caller asks once it
    has committed, and the answer is dealt with when it comes (security.late_answer).
    Let in from outside by an allowance with no answer yet: `allowed_late` -
    the caller asks too (FX126, N637); the answer judges a console session's
    next request and the person's next sign-in from that network - not a
    portal administrator's session, which the portal judges by its own data
    (N193; SECURITY.md residual (12), FX137)."""
    setting, where = trusted_countries.where_now(db, user.tenant_id, judged)
    if not setting.on or where.where == standing.SKIPPED:
        return _Countries()
    now = sessions._now()
    if where.where == standing.INSIDE:
        return _Countries(trust_until=None if network is None
                          else trusted_countries.end_of_day(setting.time_zone, now),
                          late=judged if where.ask and where.second is None else None)
    if setting.mode == m.CountryMode.alert.value:
        return _Countries(sign_in_watch.Outside(where, setting.countries, setting.mode))
    if trusted_countries.covered(db, user.id, where.outside, now):
        after = judged if setting.second_source and lookup.available() and where.second is None else None
        return _Countries(sign_in_watch.Outside(where, setting.countries, setting.mode, allowed=True),
                          allowed_late=after)
    if sign_in is not None:
        sessions.revoke(db, sign_in.id, sessions.OUTSIDE_COUNTRY)
    notices = sign_in_watch.outside_country(
        db, user, app=app, session_id=None if sign_in is None else sign_in.id, family=family,
        network=network, outside=sign_in_watch.Outside(where, setting.countries, setting.mode))
    return _Countries(refusal=StepRefused(403, NEEDS_APPROVAL, "needs_approval", forget=True,
                                          notices=notices))


def _checked_countries(db: Session, request: Request, user: m.User, row: m.AuthSession) -> _Countries:
    """_countries for the console's second step: the network and browser of
    the request that typed the code - the ones its session would get."""
    network = sessions.ip_prefix(client_ip(request))
    return _countries(db, user, app=m.SessionApp(row.app), judged=network, network=network,
                      family=sessions.ua_family(request.headers.get("user-agent")), sign_in=row)


# --- the lookup service at a sign-in (Phase 7b, N201, N205, N207) ---------------
def _to_ask(db: Session, user: m.User, network: str | None) -> tuple[bool, trusted_countries.Setting]:
    """(is the lookup to be asked about `network` for `user` - N201: a
    service, the organisation's tick, the files put it inside by a country's
    code; the setting that applies). Under Block with the tick, a network the
    files put OUTSIDE is asked about too (the early review's S5, N325): the
    code step then waits for the answer from inside and from outside alike,
    so its timing cannot map the trusted countries for whoever holds only the
    password. That answer can only add a stop (N205): the files decide."""
    setting = trusted_countries.effective(db, user.tenant_id)
    available = lookup.available()
    where = standing.stand(setting.on, setting.countries, network, second_source=setting.second_source,
                           available=available)
    alike = (where.where == standing.OUTSIDE and setting.mode == m.CountryMode.block.value
             and setting.second_source and available)
    return where.ask or alike, setting


def _ask_early(db: Session, user: m.User, network: str | None) -> None:
    """The password was right and the unfinished sign-in is committed: the
    question goes out in the background, for Alert and for Block - its answer
    is normally there before the code is typed (N207). Nothing in the
    password step's answer changes. A refusal here is not counted as not
    asked: a sign-in counts once, by its late ask (_ask_late - FX121)."""
    ask, _ = _to_ask(db, user, network)
    if ask:
        lookup.ask(network, account=user.id, counted=True)


def _wait_for_the_lookup(db: Session, user: m.User, network: str | None) -> None:
    """Block only: wait at most LOOKUP_WAIT_S for the lookup's answer about
    `network` when there is no fresh one (N207). Called BEFORE the person's
    lock is taken - no database write lock is held, so other writers go on -
    and whatever the code turns out to be (the same wait for a right and a
    wrong one: N190). No answer in time: the files decide, the question goes
    on in the background. Nor is a database connection held while it waits
    (give_back - the database review's D3, N444): the caller reads again,
    under the lock, what it decides on. A refusal here is not counted as not
    asked: the sign-in's late ask counts it (FX121)."""
    ask, setting = _to_ask(db, user, network)
    if ask and setting.mode == m.CountryMode.block.value and lookup.remembered(network, db=db) is None:
        account = user.id
        give_back(db)
        lookup.wait(network, LOOKUP_WAIT_S, account=account, counted=True)


def _wait_at_the_second_step(db: Session, request: Request, stage: m.SessionStage) -> None:
    """_wait_for_the_lookup for the console's second step: this browser's
    unfinished sign-in, read without a lock (no sign-in: the step answers)."""
    try:
        row = unfinished_sign_in(request, db, (stage,))
    except StepRefused:
        return
    user = db.get(m.User, row.user_id)
    if user is not None:
        _wait_for_the_lookup(db, user, sessions.ip_prefix(client_ip(request)))


def _ask_late(countries: _Countries, user: m.User, session: m.AuthSession, device: str | None) -> None:
    """A sign-in went on by the files alone (N207): its question goes on with
    a callback - security.late_answer, the one late answer of a sign-in and a
    running session - once the sign-in is committed. Refused, it is the
    sign-in's one count as not asked (FX121). One from outside that an
    allowance let in (`allowed_late`) asks too, with no callback - it joins
    the question in flight or starts one: its answer is remembered, and a
    console session's next request is judged with it
    (security.require_inside_country); a portal administrator's session is
    the portal's to judge (N193) and does not follow it - it judges their
    next sign-in from that network (SECURITY.md residual (12), FX137).
    Nothing is written at the answer itself; no answer, it counts once as
    every late ask does (FX126, N637)."""
    if countries.allowed_late is not None:
        lookup.ask(countries.allowed_late, account=user.id)
    if countries.late is None:
        return
    asked = lookup.ask(countries.late, partial(
            security.late_answer, user_id=user.id, app=m.SessionApp(session.app), session_id=session.id,
            judged=countries.late, network=session.ip_prefix, family=session.ua_family, device=device,
            trusted=countries.trust_until, sign_in=True), account=user.id)
    if not asked:                          # its text says why (FX76)
        security.refused_unsent(session.id, countries.late, lookup._now(), why=asked, device=device,
                                trusted=countries.trust_until, sign_in=True)   # its session asks: FX16, FX82


def _signed_in(db: Session, user: m.User, session: m.AuthSession, app: str,
               how: str | None = None, device: str | None = None,
               tracked: bool = True,
               countries: _Countries = _Countries()) -> tuple[list[mailer.Mail], str | None]:
    """Someone has signed in - the ONE place every completed sign-in passes:
    the console's (login_code, totp_confirm) and the portal admin's (verify).
    `session` is the session it made: its address and browser are the
    person's own (for the portal's admin, as the portal forwarded them -
    never read them from the request here). `how`: mfa.BY_APP,
    mfa.BY_RECOVERY_CODE, or None when two-step sign-in was just set up.
    `device`: the device cookie the browser presented (the portal's admin's
    as the portal forwarded it); `tracked=False`: this sign-in cannot carry
    one (a portal that forwards none) - Phase 7a's watch then looks at the
    network only (app/accounts/sign_in_watch.py). Returns (the notices for
    the caller to send - two_step.notify - once it has COMMITTED: nothing is
    mailed for a sign-in that rolls back; the device cookie for the browser
    to keep, None: none). `countries`: what _countries found - put on record
    from outside, or the device trusted for the day. In the caller's
    transaction."""
    audit_context.note_session(session.id)       # the audit rows of this request say so
    watched = sign_in_watch.signed_in(db, user, session, device=device, tracked=tracked,
                                      outside=countries.outside)
    if countries.trust_until is not None and watched.device is not None:
        devices.trust(db, user.id, m.SessionApp(session.app), watched.device, countries.trust_until,
                      family=session.ua_family)
    notices = list(watched.notices)
    if how == mfa.BY_RECOVERY_CODE:
        notices.append(_recovery_code_used(db, user, app, family=session.ua_family,
                                           network=session.ip_prefix, ip=session.ip, ua=session.ua))
    return notices, watched.device


RECOVERY_CODE_USED = "A recovery code was used to sign in to your account"
RECOVERY_CODE_STOPPED = "A recovery code was used up on a sign-in that was stopped"     # FX17, N434


def _recovery_code_used(db: Session, user: m.User, app: str, *, family: str | None,
                        network: str | None, ip: str | None, ua: str | None,
                        stopped: bool = False) -> mailer.Mail:
    """A recovery code signed `user` in - or was spent on a sign-in Block
    stopped (`stopped`, N284): on the record, and - once the caller has
    committed - a notice to the account (no link; decision "Email"). A
    stopped sign-in has words of its own - no "signed in", the Block email's
    "if this was you" - and `stopped` in the record's detail (FX17, the
    silent-failure review's F4, N434). `ip`, `ua`: who typed it - the portal's
    server calls for its administrator, so the record says it itself (N3764)."""
    left = mfa.recovery_codes_left(db, user.id)
    two_step.record(db, user, "recovery_code_used", ip=ip, user_agent=ua, app=app, left=left,
                    **({"stopped": True} if stopped else {}))
    return templates.security_notice(
        user.email, headline=RECOVERY_CODE_STOPPED if stopped else RECOVERY_CODE_USED,
        facts=[("Tried to sign in to" if stopped else "Signed in to",
                "the portal's admin pages" if app == "portal_admin" else "the console"),
               ("Browser", family or "unknown"),
               ("Network", network or "unknown"),
               ("Recovery codes left", str(left))],
        if_you=sign_in_watch.BLOCKED_IF_YOU if stopped else templates.IF_YOU)


@router.post("/login/code", response_model=s.SignedInOut, responses=s.STEP_REFUSALS)
def login_code(body: s.CodeIn, request: Request, response: Response,
               db: Session = Depends(get_db)):
    """The console's sign-in, second step: the code the authenticator app
    shows now - each code works once - or one of the account's recovery
    codes. Right: signed in (the session cookies; the newest sign-in wins).
    Wrong: counted - this sign-in gets a few tries, and too many wrong codes
    lock the account's code checks for a while."""
    refusal = left = None
    _wait_at_the_second_step(db, request, m.SessionStage.pending)      # before the lock (N207)
    with _short_wait(db):
        row, user = _second_step(db, request, m.SessionStage.pending)
        try:
            how = mfa.check(db, user.id, body.code)
        except mfa.Refused as refused:
            refusal = _refusal(db, row, user, refused)
        else:
            countries = _checked_countries(db, request, user, row)
            if countries.refusal is not None:        # Block: the code stays used (N190)
                refusal = countries.refusal
                if how == mfa.BY_RECOVERY_CODE:      # ... and a recovery code is told as spent
                    refusal.more["recovery_used"] = True         # on the page too (C1, N645)
                    refusal.notices += (_recovery_code_used(
                        db, user, "console", family=sessions.ua_family(request.headers.get("user-agent")),
                        network=sessions.ip_prefix(client_ip(request)), ip=client_ip(request),
                        ua=request.headers.get("user-agent"), stopped=True),)
            else:
                token, session = _promote(db, request, row)
                notices, device = _signed_in(db, user, session, "console", how, device_value(request),
                                             countries=countries)
                if how == mfa.BY_RECOVERY_CODE:
                    left = mfa.recovery_codes_left(db, user.id)
    db.commit()                          # a counted miss stays counted
    if refusal is not None:
        raise two_step.refuse(refusal)
    two_step.notify(*notices)
    _ask_late(countries, user, session, device)
    set_session_cookies(response, token, session)
    set_device_cookie(response, device)
    clear_pending_cookies(request, response)
    return {**_profile(user.role, user.tenant_id, user.email, user.department_scope, session),
            "recovery_codes_left": left}


@router.post("/login/cancel", responses={
    **s.refusals(503),
    403: {"model": s.StepRefusedOut,
          "description": "The request does not carry the CSRF value of the sign-in this browser is in "
                         "the middle of (`not_this_sign_in`): nothing was given up."}})
def login_cancel(request: Request, response: Response, db: Session = Depends(get_db)):
    """Gives this browser's unfinished sign-in up ("Use another account").
    Without one it only removes the cookies it was presented with
    (idempotent); a page that shows an earlier sign-in gives up nothing."""
    try:
        row = unfinished_sign_in(request, db)
    except StepRefused as refused:
        if refused.code != "start_again":    # not this page's sign-in to give up: nothing ends
            raise
        row = None
    if row is not None:
        with _short_wait(db):
            sessions.revoke(db, row.id, sessions.SIGNED_OUT)
        db.commit()
    clear_pending_cookies(request, response)
    return {"status": "cancelled"}


# --- setting two-step sign-in up (an account without an authenticator) ----------
@router.post("/totp/start", response_model=s.TwoStepSecret, responses=s.STEP_REFUSALS)
def totp_start(request: Request, db: Session = Depends(get_db)):
    """The secret for the person's authenticator app - as a QR code to scan
    and as text to type. It waits for THIS sign-in: asking again shows the
    same one; nobody else's sign-in to the account is shown it."""
    refusal = secret = None
    with _short_wait(db):
        row, user = _second_step(db, request, m.SessionStage.enrol)
        try:
            secret = mfa.begin(db, user.id, row.id)
        except mfa.Refused as refused:           # set up meanwhile: this sign-in is over
            refusal = _refusal(db, row, user, refused)
    db.commit()
    if refusal is not None:
        raise two_step.refuse(refusal)
    address = totp.uri(secret, user.email)
    return {"secret": totp.grouped(secret), "uri": address, "qr": qr.rows(address)}


@router.post("/totp/confirm", response_model=s.TwoStepSetUp, responses=s.STEP_REFUSALS)
def totp_confirm(body: s.CodeIn, request: Request, response: Response,
                 db: Session = Depends(get_db)):
    """The person types a code their app made from the secret: two-step
    sign-in is set up, they are signed in, and the ten recovery codes are
    shown - this once."""
    refusal = None
    _wait_at_the_second_step(db, request, m.SessionStage.enrol)        # before the lock (N207)
    with _short_wait(db):
        row, user = _second_step(db, request, m.SessionStage.enrol)
        try:
            codes = mfa.confirm(db, user.id, row.id, body.code)
        except mfa.NotSetUp:
            refusal = StepRefused(409, NO_SECRET, "no_secret")
        except mfa.Refused as refused:
            refusal = _refusal(db, row, user, refused)
        else:
            countries = _checked_countries(db, request, user, row)
            if countries.refusal is not None:
                # Block: the set-up is undone - whoever had only the password must not leave an
                # authenticator of theirs on the account (N280); it is set up again once allowed
                mfa.reset(db, user.id)
                refusal = countries.refusal
            else:
                token, session = _promote(db, request, row)
                notices, device = _signed_in(db, user, session, "console", device=device_value(request),
                                             countries=countries)
                db.add(m.AuditLog(tenant_id=user.tenant_id, actor=user.email,
                                  action="two_step_set_up"))
    db.commit()
    if refusal is not None:
        raise two_step.refuse(refusal)
    two_step.notify(*notices)
    _ask_late(countries, user, session, device)
    set_session_cookies(response, token, session)
    set_device_cookie(response, device)
    clear_pending_cookies(request, response)
    return {**_profile(user.role, user.tenant_id, user.email, user.department_scope, session),
            "recovery_codes": codes}


# --- a signed-in person's own two-step sign-in (Phase 6b, Gate 1 Q3) -------------
@router.get("/two-step", response_model=s.TwoStepState, responses=s.refusals(401))
def two_step_state(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """How many recovery codes the signed-in person has left (whoever is
    signed in has an authenticator - nobody signs in without)."""
    return {"recovery_codes_left": mfa.recovery_codes_left(db, user.id)}


def _own_change(db: Session, user: CurrentUser, action: str, headline: str) -> mailer.Mail:
    """A change the person made to their own two-step sign-in: on the record,
    and - once the caller has committed - a notice to the account."""
    db.add(m.AuditLog(tenant_id=user.tenant_id, actor=user.email, action=action))
    return two_step.changed_notice(user.email, headline, user.session)


def _recovery_code_spent(db: Session, user: CurrentUser) -> mailer.Mail:
    """A recovery code opened "Change authenticator app" (the old phone is
    gone): on the record like one that signed in, and - once the caller has
    committed - a notice to the account. Else a change that is then given up
    leaves a spent code nobody can explain (review S5)."""
    left = mfa.recovery_codes_left(db, user.id)
    db.add(m.AuditLog(tenant_id=user.tenant_id, actor=user.email, action="recovery_code_used",
                      detail={"at": "replace", "left": left}))
    return templates.security_notice(
        user.email, headline="A recovery code was used to begin changing your authenticator app",
        facts=[("Browser", user.session.ua_family or "unknown"),
               ("Network", user.session.ip_prefix or "unknown"),
               ("Recovery codes left", str(left)),
               ("What happens now", "the new app takes over once you confirm it with a code - until "
                                    "then the old one keeps working")])


@router.post("/two-step/recovery-codes", response_model=s.RecoveryCodesOut,
             responses=s.STEP_UP_REFUSALS)
def renew_recovery_codes(body: s.CodeIn, user: CurrentUser = Depends(get_current_user),
                         db: Session = Depends(get_db)):
    """Ten new recovery codes - the earlier ones stop working. `code`: the
    code your authenticator shows now."""
    codes = notice = None
    with _short_wait(db):
        refusal, _ = two_step.step_up(db, user, body.code, "recovery_codes")
        if refusal is None:
            codes = mfa.new_recovery_codes(db, user.id)
            notice = _own_change(db, user, "recovery_codes_renewed",
                                 "New recovery codes were made for your account")
    db.commit()                          # a counted miss stays counted
    if refusal is not None:
        raise two_step.refuse(refusal)
    two_step.notify(notice)
    return {"recovery_codes": codes}


@router.post("/two-step/replace/start", response_model=s.NewAppKey,
             responses=s.STEP_UP_REFUSALS)
def replace_start(body: s.CodeIn, user: CurrentUser = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    """A new phone, or a lost one: the secret for the NEW authenticator app,
    waiting for this session until it is confirmed, `until` at the latest -
    the old one works until then. `code`: the old authenticator's code, or -
    when it is gone - one of your recovery codes (used up)."""
    secret = until = notice = None
    with _short_wait(db):
        refusal, how = two_step.step_up(db, user, body.code, "replace", recovery=True)
        if refusal is None:
            secret = mfa.begin(db, user.id, user.session.id, replace=True)
            until = mfa.waits_until(db, user.id)
            if how == mfa.BY_RECOVERY_CODE:
                notice = _recovery_code_spent(db, user)
    db.commit()
    if refusal is not None:
        raise two_step.refuse(refusal)
    two_step.notify(notice)
    address = totp.uri(secret, user.email)
    return {"secret": totp.grouped(secret), "uri": address, "qr": qr.rows(address), "until": until}


@router.post("/two-step/replace/confirm", response_model=s.RecoveryCodesOut,
             responses=s.STEP_UP_REFUSALS)
def replace_confirm(body: s.CodeIn, user: CurrentUser = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    """A code the NEW app made: it is the account's authenticator from now on.
    The old one and the old recovery codes are gone (ten new ones are shown,
    this once), and every other sign-in of the account ends - this one stays."""
    refusal = codes = notice = None
    with _short_wait(db):
        try:
            codes = mfa.confirm(db, user.id, user.session.id, body.code, replace=True)
        except mfa.NotSetUp:
            refusal = StepRefused(409, NO_SECRET, "no_secret")
        except mfa.WrongCode as wrong:   # a guess at the key only this session was shown, not at
            if wrong.left:               # the account's code: counted on that key (review S2)
                refusal = StepRefused(403, two_step.WRONG_CODE, "wrong_code", tries_left=wrong.left)
            else:                        # ... which is gone now: on the record (review S1)
                two_step.record(db, user, "new_app_tries_used_up")
                refusal = StepRefused(403, LAST_TRY, "wrong_code", tries_left=0)
        else:
            sessions.revoke_others(db, user.id, user.session.id, sessions.ACCESS_CHANGED)
            notice = _own_change(db, user, "two_step_replaced",
                                 "The authenticator app of your account was replaced")
    db.commit()
    if refusal is not None:
        raise refusal
    two_step.notify(notice)
    return {"recovery_codes": codes}


@router.post("/two-step/replace/cancel", response_model=s.CancelledOut,
             responses=s.refusals(401, 403, 503))
def replace_cancel(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Gives a change of authenticator app up: the new app's key stops
    waiting at once - else it waits for this session until its `until`
    (review S2). The current app is untouched. Nothing waiting: the same
    answer."""
    with _short_wait(db):
        mfa.cancel(db, user.id, user.session.id)
    db.commit()
    return {"status": "cancelled"}


@router.post("/logout", responses=s.refusals(401, 403, 503))
def logout(request: Request, response: Response,
           header_token: Optional[str] = Depends(bearer_token), db: Session = Depends(get_db)):
    """Ends this browser's session on the server (audit H1) and clears its
    cookies. By cookie it needs the session's CSRF value - another site
    cannot sign anyone out. A tab that names another account (X-Console-As)
    is refused (409 `other_account`): it signs nobody out (N1005) and
    removes no cookie of another account's ended session (N1127). Without
    a usable session it only removes the cookies it was presented with
    (idempotent)."""
    token, by_cookie = presented_token(request, header_token)
    try:
        session = sessions.find(db, token, m.SessionApp.console)
    except sessions.Ended as ended:
        session = None
        if ended.session is not None:                # that account's own tab is still told why it ended
            check_tab(request, db, ended.session)
    if session is not None:
        require_same_browser(request, db, session)   # a copied token's sign-out is told (N6 (i))
        check_tab(request, db, session)              # never another account's sign-out (N1005): a 409
        if by_cookie:
            verify_csrf(request, csrf_value(session.id))
        with _short_wait(db):            # busy: 503, the session and its cookies stay - try again
            sessions.revoke(db, session.id, sessions.SIGNED_OUT)
        db.commit()
    clear_session_cookies(request, response)
    return {"status": "logged_out"}


def _session_answer(user: CurrentUser) -> dict:
    out = _profile(user.role, user.tenant_id, user.email, user.department_scope, user.session)
    out["idle_until"] = (as_utc(user.session.last_seen_at) + sessions.IDLE).isoformat()
    # the server's clock: the console times its "Still there?" warning on it,
    # so a browser clock that is minutes off cannot let the session end unwarned
    out["now"] = sessions._now().isoformat()
    return out


@router.get("/session", response_model=s.SessionOut, responses=s.refusals(401))
def current_session(user: CurrentUser = Depends(get_session_user)):
    """Who is signed in and until when - without counting as activity, so
    asking never keeps a session alive. 401 with why when it has ended."""
    return _session_answer(user)


@router.post("/session/keepalive", response_model=s.SessionOut, responses=s.refusals(401, 503))
def keepalive(user: CurrentUser = Depends(get_staying_user)):
    """"Still there?" - yes: the request counts as activity (the idle half
    hour starts again); the 8-hour end stays where it is. When that could not
    be written (the database busy) it says so - a 503, never a 200 with the
    old idle end that would let "Stay signed in" seem to work (review FX9)."""
    if sessions.touch_due(user.session):
        raise HTTPException(503, BUSY, headers={"Retry-After": "5"})
    return _session_answer(user)


NOT_SET_UP = "Two-step sign-in is not set up for this account - sign in again."


@router.post("/session/confirm", response_model=s.StepUpOut, responses=s.NETWORK_CONFIRM_REFUSALS)
def confirm_network(body: s.CodeIn, request: Request, user: CurrentUser = Depends(get_confirming_user),
                    db: Session = Depends(get_db)):
    """The owner's code for the network this request comes from, which the
    sign-in has not used (Phase 7a, N19 - its requests from there are paused:
    401 `confirm_again`). Right: the sign-in may be used from that network.
    A network already known goes on at once - no code is looked at, so a
    code typed elsewhere confirms nothing there. Only the authenticator's
    code (a recovery code is for signing in). A wrong one is on the record
    and counted twice - for that network, and on the account's escalating
    lock; the 5th from one network ends the sign-in (`network_code_failed`)
    and tells the person and their administrators.
    The trusted countries (Phase 7b, N188, N192): the country check of every
    request comes first - from outside under Block, without an allowance, 401
    `outside_country` before any code is looked at or counted. A right code
    from a network inside them trusts the request's device - this person's,
    of this browser - until the end of the organisation's day (no device row
    is made); from outside (Alert, or an allowance) it confirms the network
    only. Inside by the files with no answer from the lookup yet, a trust so
    given goes with a question of its own: an answer that puts the network
    outside clears it (security.ask_for_session, N207). Nothing waits."""
    session, network = user.session, sessions.ip_prefix(client_ip(request))
    device, family = device_value(request), sessions.ua_family(request.headers.get("user-agent"))
    setting, where = require_inside_country(request, db, session, db.get(m.User, user.id), network)
    refusal, notices, trusted = None, [], None
    with _short_wait(db):
        if networks.known(db, session, network, tenant_id=user.tenant_id, device=device, family=family):
            return {"status": "ok"}
        try:
            mfa.check(db, user.id, body.code, recovery=False)
        except mfa.NotSetUp:
            refusal = StepRefused(409, NOT_SET_UP, "set_up_first")
        except mfa.Refused as refused:
            if isinstance(refused, mfa.Locked) and not refused.just_now:
                refusal = two_step.locked(refused)                  # nothing was checked
            else:
                misses = networks.missed(db, session.id, network)
                two_step.record(db, user, "network_code_refused", network=network)
                notices = two_step.note_lock(db, user, refused, "network", family=session.ua_family,
                                             network=network)
                refusal = (two_step.locked(refused) if isinstance(refused, mfa.Locked)
                           else StepRefused(403, two_step.WRONG_CODE, "wrong_code"))
                if misses >= networks.TRIES and sessions.revoke(db, session.id,
                                                                 sessions.NETWORK_CODE_FAILED):
                    notices += sign_in_watch.network_code_failed(db, user, session,
                                                                 family=session.ua_family,
                                                                 network=network)
                    refusal = SessionEnded(sessions.NETWORK_CODE_FAILED)
        else:
            networks.confirmed(db, session.id, network)
            if setting.on and where.where == trusted_countries.INSIDE:          # the day trust (N188)
                until = trusted_countries.end_of_day(setting.time_zone, sessions._now())
                if devices.trust(db, user.id, m.SessionApp(session.app), device, until, family=family):
                    trusted = until
    db.commit()                          # a counted miss stays counted
    two_step.notify(*notices)
    if refusal is not None:
        raise refusal
    if trusted is not None:              # after the commit: its callback must find the trust (N207)
        security.ask_for_session(session, user.id, network, where, family=family, device=device,
                                 trusted=trusted)
    return {"status": "ok"}


# --- the portal's administrators (called by the portal SERVER) ----------------
def _portal_answer(db: Session, user_id, role, tenant_id, email, department_scope,
                   session: m.AuthSession) -> dict:
    """Who the portal's admin is and until when - and when the account last
    said "This wasn't me", with this server's clock (Phase 7a, N129): the
    portal sets aside the networks of its admin sign-ins made before it."""
    return {"user_id": user_id, **_profile(role, tenant_id, email, department_scope, session),
            "reported_at": sign_in_watch.last_reported(db, user_id), "now": sessions._now()}


PORTAL_ROLES = (m.UserRole.super_admin, m.UserRole.org_admin, m.UserRole.operator)


class _NotForThePortal(Exception):
    pass


def _never_admitted(user: m.User, forwarded) -> str | None:
    """Why the portal could never admit this account - None: it may (the
    portal judges the rest). Told right after the password, before the code
    is looked at: no code is spent and no session started for a sign-in that
    cannot happen (review P1) - its owner hears of the right password later
    (sign_in_watch.turned_away). "role": not an
    administrator or operator; "other_organisation": the request comes from
    another organisation's portal, as its token proves (a super admin may
    sign in at any). The portal says each in its own words."""
    if user.role not in PORTAL_ROLES:
        return "role"
    if forwarded and user.role != m.UserRole.super_admin and user.tenant_id != forwarded[2]:
        return "other_organisation"
    return None


@router.post("/verify", response_model=s.VerifyOut,
             responses={**s.SIGN_IN_REFUSALS, 403: {"model": s.StepRefusedOut,
                        "description": "The account has not set up two-step sign-in yet "
                                       "(`set_up_first`) - that is done in the console; or the "
                                       "portal could never admit it (`not_for_the_portal`, with "
                                       "`why`: `role` or `other_organisation`) - no code was "
                                       "looked at. Or the password and the code were right but the "
                                       "sign-in came from outside the organisation's trusted "
                                       "countries under Block (`needs_approval`): no session, the "
                                       "code is used, the administrators were told; `recovery_used` "
                                       "(true) when that code was a recovery code - it is used up "
                                       "(absent otherwise)."}})
def verify(request: Request, form: OAuth2PasswordRequestForm = Depends(),
           code: str = Form("", max_length=64), db: Session = Depends(get_db)):
    """The portal's admin sign-in: the password AND the second step in one
    call - `code` is the authenticator's code or a recovery code - checked as
    the console checks them, then a PORTAL ADMIN session - never a console
    one, so it never signs anyone out of the console. Its token is in the
    answer for the portal server to keep; no cookie is set. Whichever of the
    three is wrong: the same 401 (a wrong code is counted on the account, as
    at the console). The session records the admin's own address and browser
    when the organisation's portal forwards them (security.portal_forwarded -
    review S5); else the caller's address - the portal server's - but no
    network (review S2, N124). The portal also forwards the admin's
    device cookie (X-Portal-Client-Device: its value, empty when the browser
    has none - Phase 7a, N5): `device` is the one for the portal to set; null
    when it forwarded none (then only the network is looked at)."""
    # the forwarding is proved only once the password is right (a wrong one costs no database read
    # of the organisation's token); a wrong one notes the claim, for the upkeep job to prove - and no
    # network of its own: the caller is the portal server, its network is no admin's (RS4, N124)
    user = _check_password(db, form, VERIFY_REFUSED, app=m.SessionApp.portal_admin, ip=None,
                           ua=request.headers.get("user-agent"), claim=forwarded_claim(request.headers))
    forwarded = portal_forwarded(request.headers, db)
    ip, ua = ((forwarded[0], forwarded[1]) if forwarded
              else (client_ip(request), request.headers.get("user-agent")))
    # one network for the whole request: unproved, the caller is the portal server - its network is no
    # admin's, on the session, the events, the lock or the alerts (review S2 / RS3, N124)
    network = sessions.ip_prefix(ip) if forwarded else None
    # the admin's device cookie - only from the portal that proved itself (N5)
    presented = forwarded_device(request.headers) if forwarded else None
    # the country check (N193): the forwarded network when proved - else the CALLER's own address is
    # judged, while nothing records it (N124). Block's wait for the lookup comes now: the password is
    # right, the code not yet looked at, and no write lock is held (N207)
    judged = network if forwarded else sessions.ip_prefix(client_ip(request))
    _wait_for_the_lookup(db, user, judged)
    refusal, notices, countries = None, [], _Countries()

    def turned_away(refused: StepRefused) -> StepRefused:
        """Its password was right, and it says so: told later, never in silence (N3763)."""
        sign_in_watch.turned_away(db, user, refused.code, family=sessions.ua_family(ua), network=network)
        return refused
    with _short_wait(db):
        user = _checked_account(db, user, VERIFY_REFUSED)
        why = _never_admitted(user, forwarded)
        try:
            if why is not None:
                raise _NotForThePortal()
            # no code at all - a portal that does not send one yet (it is
            # upgraded with the backend), or a blank field: the same answer,
            # and nothing is counted - that is no guess, and ten of them
            # would lock the account's code checks everywhere (review S4)
            if not code.strip() and mfa.is_set_up(db, user.id):
                raise mfa.WrongCode()
            how = mfa.check(db, user.id, code)
        except _NotForThePortal:
            refusal = turned_away(StepRefused(403, NOT_FOR_THE_PORTAL, "not_for_the_portal", why=why))
        except mfa.NotSetUp:
            refusal = turned_away(StepRefused(403, SET_UP_FIRST, "set_up_first"))
        except mfa.Unreadable as refused:
            refusal = turned_away(two_step.unreadable(refused))
        except mfa.Refused as refused:
            notices = two_step.note_lock(db, user, refused, "portal_sign_in",
                                         family=sessions.ua_family(ua), network=network,
                                         ip=ip, user_agent=ua)
            if code.strip() and not (isinstance(refused, mfa.Locked) and not refused.just_now):
                # the right password and a typed code that was wrong: told later (Phase 7a, N7)
                sign_in_watch.bad_code(db, user, family=sessions.ua_family(ua), network=network)
            refusal = HTTPException(401, VERIFY_REFUSED)
        else:
            countries = _countries(db, user, app=m.SessionApp.portal_admin, judged=judged, network=network,
                                   family=sessions.ua_family(ua))
            if countries.refusal is not None:        # Block: no session; the code stays used (N190)
                refusal, notices = countries.refusal, list(countries.refusal.notices)
                if how == mfa.BY_RECOVERY_CODE:
                    refusal.more["recovery_used"] = True         # the portal says it (C1, N645)
                    notices.append(_recovery_code_used(db, user, "portal_admin",
                                                       family=sessions.ua_family(ua), network=network,
                                                       ip=ip, ua=ua, stopped=True))
            else:
                # unproved: the caller is the portal server - its network is no admin's (review S2, N124)
                token, session = sessions.issue(db, user.id, m.SessionApp.portal_admin, ip=ip, ua=ua,
                                                network=forwarded is not None)
                notices, device = _signed_in(db, user, session, "portal_admin", how, presented,
                                             tracked=presented is not None, countries=countries)
    db.commit()                          # a counted miss stays counted
    two_step.notify(*notices)
    if refusal is not None:
        raise refusal
    _ask_late(countries, user, session, device)
    return {**_portal_answer(db, user.id, user.role, user.tenant_id, user.email,
                             user.department_scope, session), "session_token": token,
            "device": device}


@router.get("/portal-session", response_model=s.PortalSessionOut, responses=s.refusals(401))
def portal_session(user: CurrentUser = Depends(get_portal_admin), db: Session = Depends(get_db)):
    """The portal re-checks its admin's session (Bearer = that session's
    token): who, and until when, and the admin's active allowances (Phase
    7b); 401 with why once it has ended. Counts as the admin's activity."""
    out = _portal_answer(db, user.id, user.role, user.tenant_id, user.email,
                         user.department_scope, user.session)
    out["idle_until"] = (as_utc(user.session.last_seen_at) + sessions.IDLE).isoformat()
    out["allowed"] = trusted_countries.allowances(db, user.id, sessions._now())    # Phase 7b (N342)
    return out


@router.post("/portal-session/step-up", response_model=s.StepUpOut, responses=s.STEP_UP_REFUSALS)
def portal_step_up(body: s.PortalStepUpIn, user: CurrentUser = Depends(get_portal_admin),
                   db: Session = Depends(get_db)):
    """The portal asks before its administrator changes an employee's
    two-step sign-in (Phase 6c: a reset - Phase 6 Gate 1 Q6, the acting admin
    re-enters their own code) or the portal's PhishAwareness connection (P10:
    admin sign-in goes where it points): is `code` the code of THIS admin's own
    authenticator now? Checked here - the portal keeps no copy of an admin's
    key - and used up; a miss is counted on the admin's account (its
    escalating lock) and is on the record with whom it was about (`employee`,
    as the portal names it) and the admin's own address and browser (as the
    portal forwarded them at /verify). A recovery code is no step-up. Outside
    the per-address budget: an organisation's admins all come from the
    portal's one address (G55)."""
    with _short_wait(db):
        refusal, _ = two_step.step_up(db, user, body.code, f"portal_{body.at}",
                                      employee=body.employee, ip=user.session.ip,
                                      user_agent=user.session.ua)
    db.commit()                          # a counted miss stays counted
    if refusal is not None:
        raise two_step.refuse(refusal)
    return {"status": "ok"}


NOT_THROUGH_THE_PORTAL = "This session was not signed in through the organisation's portal."
_NOT_PROVED = {403: {"model": s.ErrorOut, "description": (
    "The session was not signed in through the organisation's portal: /verify had no forwarding proved by "
    "the organisation's portal service token, so the session has no network (FX1). Nothing is done.")}}


def _through_the_portal(user: CurrentUser) -> None:
    """A portal-admin session that no portal proved at /verify - no
    forwarding with the organisation's portal service token, so it records
    no network (N124) - cannot tell of a network or an allowance (FX1, N422
    (c)): whoever holds an administrator's password and one code can call
    /verify themselves, and the portal checks its administrators' requests
    itself (N193), with the sessions it signed in."""
    if user.session.ip_prefix is None:
        raise HTTPException(403, NOT_THROUGH_THE_PORTAL)


@router.post("/portal-session/outside", response_model=s.StepUpOut,
             responses={**s.refusals(401, 503), **_NOT_PROVED})
def portal_outside(body: s.PortalOutsideIn, user: CurrentUser = Depends(get_portal_admin),
                   db: Session = Depends(get_db)):
    """The portal tells what it saw (Phase 7b, N193, N192): its administrator's
    running session was used from a network outside the organisation's
    trusted countries - only the portal sees its admins' requests, as it
    alone sees their browser (N6, N19). Put on record here as a console
    session's is: the ONE writer, for this portal admin session and that
    network, once per session, network and kind - `blocked_country` when
    Block refuses it there (no allowance of the admin's covers it),
    `outside_country` otherwise - listed and told to the admin and their
    administrators under the throttles; an allowance under Block: on the
    record only. Where the network is comes from the portal's words, judged
    against the organisation's trusted countries as SAVED here now - what the
    portal enforces (N340), whatever this server's own switch says (FX21,
    the silent-failure review's F8, N438): saved Off (the super
    administrator's too), or nothing outside any more - nothing, said in the
    log.
    The session is NOT ended. Counts as the admin's activity. A session no
    portal proved is refused (403, FX1)."""
    _through_the_portal(user)
    account = db.get(m.User, user.id)
    notices = []
    with _short_wait(db):
        setting = (trusted_countries.stored(db, account.tenant_id) if account.tenant_id is not None
                   else trusted_countries.OFF)                  # as saved: what the portal enforces (FX21)
        codes = set(setting.countries)
        outside = tuple(dict.fromkeys(code for code in (body.country, body.second)
                                      if code is not None and code not in codes))
        if setting.on and outside:
            where = standing.Standing(standing.OUTSIDE, body.country, body.second, outside)
            block = setting.mode == m.CountryMode.block.value
            allowed = block and trusted_countries.covered(db, account.id, outside, sessions._now())
            notices = sign_in_watch.outside_country(
                db, account, app=m.SessionApp.portal_admin, session_id=user.session.id, family=body.browser,
                network=body.network, outside=sign_in_watch.Outside(where, setting.countries, setting.mode,
                                                                    allowed), running=True)
        else:
            log.warning("portal admin session %s: the portal's report of a network outside the trusted "
                        "countries was not put on record - %s", user.session.id,
                        "its countries are trusted here" if setting.on else "the setting here is Off")
    db.commit()
    two_step.notify(*notices)
    return {"status": "ok"}


# "Allow until" on the portal's Activity review, WIDER than its entry (Phase 7b, N213, N374): told here -
# only PhishAwareness knows the organisation's administrators (N83)
PORTAL_WIDER = "An employee may sign in to the portal from more countries than they were stopped from"
PORTAL_WIDER_FACT = ("What to do", "if it should not be, remove it: on the portal's admin pages, open "
                                    "Activity, then Allowed - it is on the employee's stopped sign-in.")
PORTAL_WIDER_CLOSING = ("If you do not know why it was given, ask the administrator who gave it. Open the "
                        "portal's admin pages yourself - type their address or use your own bookmark, not a "
                        "link in an email.")              # no reset text: no sign-in was taken (FX34, W5)
NOT_THIS_ORGANISATION = "This account cannot give allowances for that organisation."
BAD_LAST_DAY = "until: a day from today to 30 days on"
_GIVERS = (m.UserRole.org_admin.value, m.UserRole.super_admin.value)
# bounded as N12 is (FX1, N422): its record is the audit log
WIDER_ACTION = "portal_sign_in_allowed"
WIDER_EVERY = timedelta(hours=1)     # the same widening (giver, employee, countries, until) once an hour
WIDER_A_DAY = 20                     # per organisation, a rolling day: a stolen session floods no admins
DAY_FULL = "day_full"
NOT_SENT_CODE = "not_sent"          # the 503 when none could be emailed: the portal says that cause (FX34)
WIDER_DAY_FULL = (f"The organisation's administrators were told of {WIDER_A_DAY} wider allowances in the "
                  "last 24 hours, the most in a day. This one was not told, so it must not be kept.")


def _portal_others(db: Session, tenant_id: str, giver_id: str, employee: str) -> list[str]:
    """N213 for the portal: the organisation's active organisation
    administrators and the active super administrator(s) - never the one who
    gave it, and never an administrator whose address is the employee's
    (the portal told that person as the employee - N333's rule)."""
    u = m.User
    admins = db.execute(select(u.email).where(
        u.tenant_id == tenant_id, u.role == m.UserRole.org_admin, u.status == m.UserStatus.active,
        u.id != giver_id, func.lower(u.email) != employee).order_by(u.email)).scalars().all()
    supers = db.execute(select(u.email).where(
        u.role == m.UserRole.super_admin, u.status == m.UserStatus.active, u.id != giver_id,
        func.lower(u.email) != employee).order_by(u.email)).scalars().all()
    return [*admins, *supers]


def _widened(db: Session, tenant_id: str, now: datetime) -> list:
    """The organisation's wider allowances told in the last day (FX1, N422)
    - (giver, detail, when), the newest first, at most WIDER_A_DAY: no more
    are told in a day."""
    a = m.AuditLog
    return db.execute(select(a.actor, a.detail, a.created_at).where(
        a.tenant_id == tenant_id, a.action == WIDER_ACTION, a.created_at > now - timedelta(days=1),
        a.created_at <= now + AHEAD)              # none of a clock that was ahead (N3784)
        .order_by(a.created_at.desc()).limit(WIDER_A_DAY)).all()


def _told_within_the_hour(told: list, giver: str, body: s.PortalAllowedIn, now: datetime) -> bool:
    """Was THIS widening - the same giver, employee, countries and last day
    - told within WIDER_EVERY (FX1, N422 (a))? The scope goes with the
    countries: "any" has none, "listed" one at least (PortalAllowedIn)."""
    same = (body.employee, sorted(body.countries or ()), body.until.isoformat())
    for actor, detail, at in told:
        d = detail or {}
        if actor == giver and as_utc(at) > now - WIDER_EVERY and (
                d.get("employee"), sorted(d.get("countries") or ()), d.get("until")) == same:
            return True
    return False


@router.post("/portal-session/allowed", response_model=s.PortalAllowedOut, responses={
    **s.refusals(401, 403, 404), **_NOT_PROVED,
    429: {"model": s.ErrorOut, "description": (
        f"`day_full`: the organisation's administrators were told of {WIDER_A_DAY} wider allowances in the "
        "last 24 hours - this one is not told and not on the record, so the portal must not keep it.")},
    503: {"model": s.ErrorOut, "description": (
        "`not_sent`: none of the administrators could be emailed (nothing on the record); or, with no code, "
        "the database is busy: not told - the portal keeps nothing.")}})
def portal_allowed(body: s.PortalAllowedIn, user: CurrentUser = Depends(get_portal_admin),
                   db: Session = Depends(get_db)):
    """The portal tells of an "Allow until" its administrator - THIS
    session's account - gave an employee on the portal's Activity review,
    WIDER than the stopped sign-in it was given on (Phase 7b, N213, N374):
    the organisation's other active administrators and the active super
    administrator(s) are told who allowed whom, from where and until when -
    never the giver, never an administrator whose address is the
    employee's. The portal tells it BEFORE it keeps the allowance: one
    administrator cannot open an employee to more of the world quietly. An
    organisation administrator names their own organisation (403 otherwise),
    a super administrator the one the portal serves (404: no such); an
    operator may not (403); a session no portal proved may not (403). On
    the record (`portal_sign_in_allowed`); the emails before the answer,
    once the record is committed (N127): none could be sent - off the record
    again, 503 `not_sent`, and the portal keeps nothing. Bounded as N12 is (FX1, N422):
    the same widening told within the hour is `throttled` - not told again,
    the portal keeps it; past WIDER_A_DAY in the organisation's last 24
    hours, 429 `day_full` - not told, the portal keeps nothing (N374: no
    widening is kept that nobody heard of). Counts as the admin's activity."""
    _through_the_portal(user)
    if user.role not in _GIVERS or (user.role == m.UserRole.org_admin.value
                                    and user.tenant_id != body.organisation):
        raise HTTPException(403, NOT_THIS_ORGANISATION)
    # its id and name alone (F-a, N3540)
    t = m.Tenant
    tenant = db.execute(select(t.id, t.name).where(t.id == body.organisation)).one_or_none()
    if tenant is None:
        raise HTTPException(404, "No such organisation.")
    today = sessions._now().date()       # the organisation's today is within a day of UTC's
    if not today - timedelta(days=1) <= body.until <= today + timedelta(days=ALLOW_DAYS + 1):
        raise HTTPException(422, BAD_LAST_DAY)
    where = "any country" if body.scope == "any" else sign_in_watch.trusted_words(tuple(body.countries))
    to = _portal_others(db, tenant.id, user.id, body.employee)
    day = f"{body.until.day} {body.until.strftime('%B %Y')}"
    facts = [("Employee", body.employee), ("Organisation", tenant.name), ("Allowed by", user.email),
             ("Allowed from", where), ("Until", f"the end of {day}"),
             ("Stopped from", trusted_countries.names(body.stopped_from)), PORTAL_WIDER_FACT]
    mails = [templates.employee_alert(x, headline=PORTAL_WIDER, facts=facts, closing=PORTAL_WIDER_CLOSING)
             for x in to]
    now = sessions._now()
    record = m.AuditLog(id=str(uuid.uuid4()), tenant_id=tenant.id, actor=user.email, action=WIDER_ACTION,
                        created_at=now, ip=user.session.ip, user_agent=user.session.ua,   # not the portal's
                        detail={
                            "employee": body.employee, "scope": body.scope, "countries": body.countries,
                            "until": body.until.isoformat(), "stopped_from": body.stopped_from,
                            "admins": len(to)})
    with _short_wait(db):
        lock_roster(db, tenant.id)           # one decision per organisation at a time, as N12's
        told = _widened(db, tenant.id, now)
        # a widening taken away at the portal since it was told is a new one (FX80, N509): never throttled
        bound = ("throttled" if not body.again and _told_within_the_hour(told, user.email, body, now)
                 else DAY_FULL if len(told) >= WIDER_A_DAY else None)
        if bound is None:
            db.add(record)
    if bound is not None:
        db.rollback()                        # nothing written - and the lock let go
        log.warning("portal wider allowance for organisation %s %s", tenant.id,
                    "throttled: told within the hour" if bound == "throttled"
                    else f"refused: {WIDER_A_DAY} told in the last 24 hours")
        if bound == "throttled":
            return {"status": "throttled"}
        return JSONResponse(status_code=429, content={"detail": WIDER_DAY_FULL, "code": DAY_FULL})
    db.commit()           # on the record first (nothing is mailed for what rolls back) - and the lock let go
    if mails and not _mailed(mails, "portal wider allowance alert"):
        _off_the_record(db, record.id, tenant.id, body.scope, what="portal wider allowance alert",
                        then="the same widening within the hour is answered throttled, and the portal "
                             "would keep it")
        return JSONResponse(status_code=503, content={"detail": NOT_SENT, "code": NOT_SENT_CODE})
    return {"status": "ok"}


# the portal's closed reasons (schemas.PortalLogoutIn.why) -> how the session ends here
_PORTAL_ENDS = {"different_browser": sessions.DIFFERENT_BROWSER,
                "network_code_failed": sessions.NETWORK_CODE_FAILED}


@router.post("/portal-session/logout", responses=s.refusals(503))
def portal_logout(body: Optional[s.PortalLogoutIn] = Body(None),
                  header_token: Optional[str] = Depends(bearer_token),
                  db: Session = Depends(get_db)):
    """The portal signs its admin out here too. Idempotent. With a reason
    (Phase 7a): the portal ended the session because it was used from
    another browser (N6 (i)), or because the admin's code was wrong too
    often on a network the session had not used (N19) - only the portal can
    see either, the backend sees the portal server - so it ends with that
    reason here too, and the request that ended it tells the admin and
    their administrators (the browser and network the portal saw; high
    risk: on the "To review" list), after the commit. Only the portal
    server holds the token."""
    try:
        session = sessions.find(db, header_token, m.SessionApp.portal_admin)
    except sessions.Ended:
        session = None
    notices = []
    if session is not None:
        reason = _PORTAL_ENDS[body.why] if body is not None else sessions.SIGNED_OUT
        with _short_wait(db):
            if sessions.revoke(db, session.id, reason) and body is not None:
                account = db.get(m.User, session.user_id)
                if account is not None:
                    tell = (sign_in_watch.network_code_failed if reason == sessions.NETWORK_CODE_FAILED
                            else sign_in_watch.different_browser)
                    notices = tell(db, account, session, family=body.browser, network=body.network)
        db.commit()
    two_step.notify(*notices)
    return {"status": "logged_out"}
