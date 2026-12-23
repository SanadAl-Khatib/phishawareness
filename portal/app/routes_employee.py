"""
Employee-facing portal API (prefix /api/portal). Native sign-in (sign-up and
account links: app/routes_account.py), 'my training' dashboard, non-skippable lessons (server-tracked dwell),
exams, and policy acknowledgement.
"""
from __future__ import annotations

import hashlib
import hmac
import random
import secrets
from datetime import datetime, timedelta, timezone
from functools import partial
from typing import NamedTuple

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app import models as m
from app import policy_files, security, sessions, two_step
from app import remediation as rem
from app.accounts import (
    devices,
    mfa,
    networks,
    qr,
    sign_in_watch,
    signup,
    totp,
    trusted_countries,
    wrong_passwords,
)
from app.accounts.passwords import MAX_LENGTH, normalise
from app.config import settings
from app.countries import lookup, standing
from app.db import get_db, give_back
from app.sanitize import safe_video_embed
from app.security import (
    BUSY,
    FROM_ANOTHER_SITE,
    SessionEnded,
    StepRefused,
    check_tab,
    clear_pending_cookies,
    clear_session_cookies,
    client_ip,
    confirming_employee,
    csrf_value,
    current_employee,
    device_value,
    employee_session,
    from_another_site,
    from_this_page,
    hash_password,
    is_password_hash,
    presented_token,
    quiet_employee,
    require_same_browser,
    set_device_cookie,
    set_pending_cookies,
    set_session_cookies,
    short_wait,
    signed_employee,
    start_again,
    staying_employee,
    unfinished_sign_in,
    verify_csrf,
    verify_password,
)
from app.timeutil import as_utc

router = APIRouter(prefix="/api/portal", tags=["employee"])

# Lesson dwell is credited from the server's own clock (audit H5): a heartbeat
# earns at most the time that really passed since the previous one, never more
# than it claims, never more than HEARTBEAT_MAX_CREDIT, and a silence longer
# than HEARTBEAT_MAX_GAP (tab closed, laptop asleep) restarts the clock unpaid.
HEARTBEAT_MAX_CREDIT = 30
HEARTBEAT_MAX_GAP = 45
# Failed exam attempts allowed before the lesson must be studied again (H4).
MAX_FAILED_ATTEMPTS = 3


def _now() -> datetime:
    """The dwell clock. A module-level seam so tests can drive elapsed time."""
    return datetime.now(timezone.utc)


def _choice_order(assignment_id: str, question_id: str, n: int) -> list[int]:
    """How one assignment displays a question's choices: position i shows
    original choice order[i]. Seeded per assignment, so it is stable across
    reloads and attempts but differs between employees - "the answer is
    always B" and a colleague's answer list both stop working (audit H4).
    Keyed with the server secret, so the order can't be computed offline.
    (Colleagues sharing the *wording* of a right answer is out of reach of
    any shuffle - that residual risk is accepted.)"""
    seed = hmac.new(settings.SECRET_KEY.encode(),
                    f"{assignment_id}:{question_id}".encode(), hashlib.sha256).digest()
    order = list(range(n))
    random.Random(seed).shuffle(order)
    return order


class LoginIn(BaseModel):
    email: str
    password: str


def _module_brief(mod: m.Module) -> dict:
    return {"key": mod.key, "title": mod.title, "kind": mod.kind,
            "level": mod.level, "min_seconds": mod.min_seconds,
            "description": mod.description}


def _assignment_view(db, a: m.Assignment) -> dict:
    mod = a.module or db.query(m.Module).filter_by(id=a.module_id).first()
    return {
        "id": a.id, "reason": a.reason, "status": a.status,
        "watched_seconds": a.watched_seconds, "attempts": a.attempts,
        "best_score": round(a.best_score, 2),
        "assigned_at": a.assigned_at.isoformat() if a.assigned_at else None,
        "completed_at": a.completed_at.isoformat() if a.completed_at else None,
        "module": _module_brief(mod) if mod else None,
        "unlocked": a.watched_seconds >= (mod.min_seconds if mod else 0),
    }


# --- auth ---------------------------------------------------------------
_UNKNOWN_USER_HASH = hash_password(secrets.token_urlsafe(16))


# Sign-up is roster-only since Phase 5c (audit H3): app/routes_account.py.


# The answer to a correct password on an account made before Phase 5c.
CONFIRM_FIRST = ("Check your email: this account must confirm its address before it can be "
                 "used. If the address is on your organisation's staff list, a link to confirm "
                 "it and choose a new password is on its way.")


def _start_session(db: Session, request: Request, user: m.PortalUser):
    """The UNFINISHED sign-in a checked password starts (6c: the code - or
    setting two-step sign-in up - is still to come): the person's lock first, then the
    account read again under it - a reset, a confirmation or a departure
    written while the password was being checked (~200 ms) refuses this
    sign-in as the first check would have. Else a sign-in that checked the
    OLD password would outlive the reset that ended every other session (the
    backend's review FX1). Waits at most security.SIGN_IN_WAIT_MS (503 busy)."""
    checked = user.password_hash
    with short_wait(db):
        sessions.lock_subject(db, sessions.EMPLOYEE, user.id)
        now = db.execute(select(m.PortalUser).where(m.PortalUser.id == user.id)
                         .execution_options(populate_existing=True)).scalar_one_or_none()
        if now is None or now.password_hash != checked or now.confirmed_at is None:
            raise HTTPException(401, "incorrect email or password")   # get_db rolls back
        if now.status == m.STATUS_DEPARTED:
            raise HTTPException(403, "this account is closed")
        stage = sessions.PENDING if mfa.is_set_up(db, now.id) else sessions.ENROL
        token, session = sessions.issue(db, sessions.EMPLOYEE, now.id, stage=stage,
                                        ip=client_ip(request),
                                        ua=request.headers.get("user-agent"))
        sign_in_watch.unfinished(db, now, session)     # told later if it stops here (Phase 7a, N7)
    db.commit()                   # the lock is held: no wait (and the connection's back)
    return now, token, session


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response,
          db: Session = Depends(get_db)):
    """An employee's sign-in, first step: the password. It signs nobody in
    and ends no session (6c) - it starts an unfinished sign-in, kept in two
    cookies of its own, and says what comes next: the authenticator's
    `code`, or - for an employee without one (after an activation, or an
    account older than 6c) - to `set_up` two-step sign-in. Another site's
    page cannot start one in your browser."""
    if from_another_site(request):
        raise HTTPException(403, FROM_ANOTHER_SITE)
    email = body.email.strip().lower()
    user = (db.query(m.PortalUser)
            .filter(func.lower(m.PortalUser.email) == email).one_or_none())
    # Only an account whose stored password is a real hash can be signed in
    # to. Every other case - an unknown address, a password its owner set
    # aside ("This wasn't me": security.RESET_BY_OWNER, Phase 7a N9), anything
    # else that is no hash, a wrong password, one too long to be a password -
    # costs exactly one password hash and gets the same answer, so neither the
    # timing nor the text says which accounts exist or what state they are in
    # (audit M14; the backend's FX19). An oversized password is not even
    # normalised. Passwords set since Phase 5c are kept in NFKC form (as in
    # the backend); an account made before it still has the password its
    # creator typed.
    old = user is not None and user.confirmed_at is None
    usable = user is not None and is_password_hash(user.password_hash)
    stored = user.password_hash if usable else _UNKNOWN_USER_HASH
    typed = body.password if len(body.password) <= 4 * MAX_LENGTH else ""
    given = typed if old else normalise(typed)
    if not verify_password(given, stored) or not usable or not typed:
        if typed and user is not None and not old and user.status != m.STATUS_DEPARTED:
            # memory only - no write, no wait: the answer and its time stay the
            # same (Phase 7a, Q5: the upkeep job writes it for the Security page)
            wrong_passwords.note(user.id, family=sessions.ua_family(request.headers.get("user-agent")),
                                 network=sessions.ip_prefix(client_ip(request)))
        raise HTTPException(401, "incorrect email or password")
    if user.status == m.STATUS_DEPARTED:
        raise HTTPException(403, "this account is closed")
    if old:
        # Gate 1 Q1: its address was never proven - whoever signed up chose
        # it (audit H3). No session: the confirmation link goes to the
        # address (the sign-up worker: only an active roster person, at most
        # 3 links an hour), and it sets a new password.
        signup.confirm_after_sign_in(email)
        raise HTTPException(403, CONFIRM_FIRST)
    user, token, session = _start_session(db, request, user)
    _ask_early(db, user, session.ip_prefix)          # the lookup, in the background (Phase 7b, N207)
    set_pending_cookies(response, token, session)
    return _step(user, session)


# --- the second step (Phase 6c; decision "2FA") --------------------------------
TOO_MANY_CODES = "Too many wrong codes - sign in again with your password."
NO_SECRET = "There is nothing to confirm yet - show the QR code again and scan it first."


class CodeIn(BaseModel):
    # an empty code is no try: 422, nothing counted (review PY5; as the backend)
    code: str = Field(min_length=1, max_length=64)


def _step(user: m.PortalUser, session: m.PortalSession) -> dict:
    return {"next": "code" if session.stage == sessions.PENDING else "set_up",
            "expires_at": as_utc(session.expires_at).isoformat(), "email": user.email}


def _may_sign_in(user: m.PortalUser | None) -> bool:
    """Still an account that may sign in: there, confirmed, not departed."""
    return user is not None and user.confirmed_at is not None and user.status != m.STATUS_DEPARTED


@router.get("/auth/login/state")
def login_state(request: Request, db: Session = Depends(get_db)):
    """The unfinished sign-in this browser is in the middle of - what the
    page asks after a reload. It is not a try."""
    row = unfinished_sign_in(request, db)
    if not _may_sign_in(db.get(m.PortalUser, row.subject)):
        raise start_again()
    return _step(db.get(m.PortalUser, row.subject), row)


def _second_step(db: Session, request: Request, stage: str) -> tuple[m.PortalSession, m.PortalUser]:
    """This browser's unfinished sign-in at `stage` and its account, both as
    they are NOW - read again once the person's lock is held, so one person's
    second steps run one at a time: a sign-in that was reset, used up its
    tries or was completed by another request meanwhile is over. Call inside
    short_wait."""
    row = unfinished_sign_in(request, db, (stage,))
    sessions.lock_subject(db, sessions.EMPLOYEE, row.subject)
    row = unfinished_sign_in(request, db, (stage,))
    user = db.execute(select(m.PortalUser).where(m.PortalUser.id == row.subject)
                      .execution_options(populate_existing=True)).scalar_one_or_none()
    if not _may_sign_in(user):
        raise start_again()
    return row, user


def _refusal(db: Session, row: m.PortalSession, user: m.PortalUser,
             refused: mfa.Refused) -> StepRefused:
    """What to answer a second step that app/accounts/mfa.py refused, with
    this sign-in's own try counted - and, when that was its last or the code
    locked the account, on the record. The caller commits, then raises it."""
    if isinstance(refused, mfa.Locked):
        notices = two_step.note_lock(db, user, refused, "sign_in", family=row.ua_family,
                                     network=row.ip_prefix, ip=row.ip, session_id=row.id)
        return two_step.locked(refused, notices)
    if isinstance(refused, mfa.WrongCode):
        if sessions.miss(db, row.id, mfa.TRIES_PER_SIGN_IN):
            step = _step(user, row)["next"]
            two_step.record(db, user, "sign_in_tries_used_up", ip=row.ip, session_id=row.id,
                            step=step)
            # whoever typed the password knows it: told now (Phase 7a, N7)
            return StepRefused(401, TOO_MANY_CODES, "start_again", forget=True,
                               notices=sign_in_watch.tries_used_up(db, user, row, step))
        used = db.execute(select(m.PortalSession.mfa_failures)
                          .where(m.PortalSession.id == row.id)).scalar()
        return StepRefused(401, two_step.WRONG_CODE, "wrong_code",
                           tries_left=mfa.TRIES_PER_SIGN_IN - used)
    # the account's two-step sign-in changed under this sign-in (set up or
    # reset meanwhile): it is over
    sessions.revoke(db, row.id, sessions.SIGNED_OUT)
    return start_again()


def _promote(db: Session, request: Request, row: m.PortalSession) -> tuple[str, m.PortalSession]:
    """An unfinished sign-in becomes a session: a new token, the newest
    sign-in wins (sessions.promote). In the caller's transaction."""
    try:
        return sessions.promote(db, row.id, ip=client_ip(request),
                                ua=request.headers.get("user-agent"))
    except sessions.Ended:
        raise start_again() from None


# Block (Phase 7b, N190): the sentence names no country - whoever typed the code may not be
# the employee, and the trusted list would tell them where to move (the early review's S1, N324)
NEEDS_APPROVAL = ("This sign-in is from outside the countries your organisation trusts. An administrator "
                  "must approve it. Your administrators have been told - sign in again once they have "
                  "approved it.")


class _Countries(NamedTuple):
    """Where a sign-in stands against the trusted countries (_countries)."""
    outside: sign_in_watch.Outside | None = None    # let in from outside: on record (_signed_in)
    trust_until: datetime | None = None             # inside: its device is trusted until then (N188)
    refusal: StepRefused | None = None              # Block: refused - the sign-in has ended
    late: str | None = None                         # on by the files alone: ask about this network after
    allowed_late: str | None = None                 # let in from outside by an allowance, by the files alone:
                                                    # ask after too, with no callback (FX126)


def _countries(db: Session, request: Request, user: m.PortalUser, row: m.PortalSession) -> _Countries:
    """THE country check of an employee's sign-in (Phase 7b, N188-N191,
    N205) - once the password AND the code are right, and before the sign-in
    becomes a session (N190: no answer before that differs from today). The
    network and the browser are those of the request that typed the code
    (N281). Off (no copy of the setting, mode off, this install switched off)
    and no country data (N184): nothing. Inside: on - and, with a network,
    the device is trusted until the end of the organisation's day. Outside:
    Alert - on, on record; Block with an allowance that covers it - on, on
    the Security page; Block without - REFUSED: the unfinished sign-in ends
    (outside_country), the code stays used, the employee and the
    administrators are told. With the lookup ticked, its remembered answer is
    the second source (trusted_countries.where_now); let in from outside by
    an allowance with no answer yet: `allowed_late` - the caller asks after,
    and the answer judges the session's next request (FX126, N637). Under the
    person's lock, in the caller's transaction."""
    network = sessions.ip_prefix(client_ip(request))
    setting, where = trusted_countries.where_now(db, network)
    if not setting.on or where.where == standing.SKIPPED:
        return _Countries()
    now = sessions._now()
    if where.where == standing.INSIDE:
        return _Countries(trust_until=None if network is None
                          else trusted_countries.end_of_day(setting.time_zone, now),
                          late=network if where.ask and where.second is None else None)
    if setting.mode == "alert":
        return _Countries(sign_in_watch.Outside(where, setting.countries, setting.mode))
    if trusted_countries.covered(db, user.id, where.outside, now):
        after = network if setting.second_source and where.second is None else None   # ticked: a service
        return _Countries(sign_in_watch.Outside(where, setting.countries, setting.mode, allowed=True),
                          allowed_late=after)
    sessions.revoke(db, row.id, sessions.OUTSIDE_COUNTRY, now=now)
    notices = sign_in_watch.outside_country(
        db, user, session_id=row.id, family=sessions.ua_family(request.headers.get("user-agent")),
        network=network, outside=sign_in_watch.Outside(where, setting.countries, setting.mode))
    return _Countries(refusal=StepRefused(403, NEEDS_APPROVAL, "needs_approval", forget=True,
                                          notices=notices))


# --- the lookup service at a sign-in (Phase 7b, N201, N205, N207) ---------------
LOOKUP_WAIT_S = 2        # Block waits this long at most for the lookup's answer at a sign-in (N207)


def _to_ask(db: Session, network: str | None) -> tuple[bool, trusted_countries.Setting]:
    """(is the lookup to be asked about `network` - N201: a service on this
    portal, the organisation's tick, the files put it inside by a country's
    code; the setting that applies). Under Block with the tick, a network
    the files put OUTSIDE is asked about too (the early review's S5, N325):
    the code step then waits alike from inside and from outside, so its
    timing cannot map the trusted countries for whoever holds only the
    password. That answer can only add a stop (N205). The effective tick
    holds only where this portal has a service of its own (N351)."""
    setting = trusted_countries.effective(db)
    where = standing.stand(setting.on, setting.countries, network, second_source=setting.second_source,
                           available=lookup.available())
    alike = where.where == standing.OUTSIDE and setting.mode == "block" and setting.second_source
    return where.ask or alike, setting


def _ask_early(db: Session, user: m.PortalUser, network: str | None) -> None:
    """The password was right and the unfinished sign-in is committed: the
    question goes out in the background, for Alert and for Block - its answer
    is normally there before the code is typed (N207). Counted on the
    employee (S4). Nothing in the password step's answer changes. A refusal
    here is not counted as not asked: a sign-in counts once, by its late ask
    (_ask_late - FX121)."""
    ask, _ = _to_ask(db, network)
    if ask:
        lookup.ask(network, account=user.id, counted=True)


def _wait_for_the_lookup(db: Session, user: m.PortalUser, network: str | None) -> None:
    """Block only: wait at most LOOKUP_WAIT_S for the lookup's answer about
    `network` when there is no fresh one (N207) - BEFORE the person's lock is
    taken (no write lock held) and whatever the code turns out to be (N190).
    No answer in time: the files decide; the question goes on. Nor is a
    database connection held while it waits (give_back - the database
    review's D3, N444): the caller reads again, under the lock, what it
    decides on. A refusal here is not counted as not asked: the sign-in's
    late ask counts it (FX121)."""
    ask, setting = _to_ask(db, network)
    if ask and setting.mode == "block" and lookup.remembered(network, db=db) is None:
        account = user.id
        give_back(db)
        lookup.wait(network, LOOKUP_WAIT_S, account=account, counted=True)


def _wait_at_the_second_step(db: Session, request: Request, stage: str) -> None:
    """_wait_for_the_lookup for the second step: this browser's unfinished
    sign-in, read without a lock (no sign-in: the step answers), and the
    network of the request that types the code (N281)."""
    try:
        row = unfinished_sign_in(request, db, (stage,))
    except StepRefused:
        return
    user = db.get(m.PortalUser, row.subject)
    if user is not None:
        _wait_for_the_lookup(db, user, sessions.ip_prefix(client_ip(request)))


def _ask_late(countries: _Countries, user: m.PortalUser, session: m.PortalSession,
              device: str | None) -> None:
    """A sign-in went on by the files alone (N207): its question goes on
    with a callback - security.late_answer - once the sign-in is committed.
    Refused, it is the sign-in's one count as not asked (FX121). One from
    outside that an allowance let in (`allowed_late`) asks too, with no
    callback - it joins the question in flight or starts one: its answer is
    remembered and judges the session's next request
    (security.require_inside_country), nothing is written at the answer
    itself; no answer, it counts once as every late ask does (FX126, N637)."""
    if countries.allowed_late is not None:
        lookup.ask(countries.allowed_late, account=user.id)
    if countries.late is None:
        return
    asked = lookup.ask(countries.late, partial(
            security.late_answer, user_id=user.id, session_id=session.id, judged=countries.late,
            network=session.ip_prefix, family=session.ua_family, device=device, trusted=countries.trust_until,
            sign_in=True), account=user.id)
    if not asked:                          # its text says why (FX76)
        security.refused_unsent(session.id, countries.late, lookup._now(), why=asked, device=device,
                                trusted=countries.trust_until, sign_in=True)   # its session asks: FX16, FX82


def _recovery_code_spent(db: Session, request: Request, user: m.PortalUser, row: m.PortalSession):
    """A recovery code was spent on a sign-in Block stopped (N284): on the
    record, and - once the caller has committed - a notice to the employee,
    with the browser and network that typed it."""
    left = mfa.recovery_codes_left(db, user.id)
    two_step.record(db, user, "recovery_code_used", ip=client_ip(request), session_id=row.id, left=left,
                    stopped=True)
    return two_step.recovery_code_notice(user, left,
                                         family=sessions.ua_family(request.headers.get("user-agent")),
                                         network=sessions.ip_prefix(client_ip(request)), stopped=True)


def _signed_in(db: Session, user: m.PortalUser, session: m.PortalSession,
               how: str | None = None, device: str | None = None,
               countries: _Countries = _Countries()) -> tuple[list, str]:
    """An employee has signed in - the ONE place every completed sign-in
    passes (the code step and the set-up; G47). `how`: mfa.BY_APP,
    mfa.BY_RECOVERY_CODE, or None when two-step sign-in was just set up.
    `device`: the device cookie the browser presented (security.device_value)
    - Phase 7a's watch looks at it and the network (app/accounts/
    sign_in_watch.py). Returns (the notices for the caller to send -
    two_step.notify - once it has COMMITTED: nothing is mailed for a sign-in
    that rolls back; the device cookie for the browser to keep). `countries`:
    what _countries found - put on record from outside, or the device trusted
    for the day (Phase 7b). Under the person's lock (_second_step)."""
    watched = sign_in_watch.signed_in(db, user, session, device=device, outside=countries.outside)
    if countries.trust_until is not None:
        devices.trust(db, user.id, watched.device, countries.trust_until, family=session.ua_family)
    notices = list(watched.notices)
    if how == mfa.BY_RECOVERY_CODE:
        left = mfa.recovery_codes_left(db, user.id)
        two_step.record(db, user, "recovery_code_used", ip=session.ip, session_id=session.id,
                        left=left)
        notices.append(two_step.recovery_code_notice(user, left, family=session.ua_family,
                                                     network=session.ip_prefix))
    return notices, watched.device


def _signed_in_answer(db: Session, user: m.PortalUser, session: m.PortalSession, **more) -> dict:
    return {"user": _me(db, user), "signed_in_until": as_utc(session.expires_at).isoformat(), **more}


@router.post("/auth/login/code")
def login_code(body: CodeIn, request: Request, response: Response,
               db: Session = Depends(get_db)):
    """An employee's sign-in, second step: the code the authenticator app
    shows now - each code works once - or one of their recovery codes. Right:
    signed in (the session cookies; the newest sign-in wins). Wrong: counted -
    this sign-in gets a few tries, and too many wrong codes lock the
    account's code checks for a while."""
    refusal = left = None
    _wait_at_the_second_step(db, request, sessions.PENDING)          # before the lock (N207)
    with short_wait(db):
        row, user = _second_step(db, request, sessions.PENDING)
        try:
            how = mfa.check(db, user.id, body.code)
        except mfa.Refused as refused:
            refusal = _refusal(db, row, user, refused)
        else:
            countries = _countries(db, request, user, row)
            if countries.refusal is not None:        # Block: the code stays used (N190)
                refusal = countries.refusal
                if how == mfa.BY_RECOVERY_CODE:      # ... and a recovery code is told as spent (N284)
                    refusal.more["recovery_used"] = True         # on the page too (C1, N645)
                    refusal.notices += (_recovery_code_spent(db, request, user, row),)
            else:
                token, session = _promote(db, request, row)
                notices, device = _signed_in(db, user, session, how, device_value(request), countries)
                if how == mfa.BY_RECOVERY_CODE:
                    left = mfa.recovery_codes_left(db, user.id)
    db.commit()                          # a counted miss stays counted
    if refusal is not None:
        raise two_step.refuse(refusal)
    two_step.notify(*notices)
    _ask_late(countries, user, session, device)
    set_session_cookies(response, sessions.EMPLOYEE, token, session)
    set_device_cookie(response, device)
    clear_pending_cookies(request, response)
    return _signed_in_answer(db, user, session, recovery_codes_left=left)


@router.post("/auth/login/cancel")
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
        with short_wait(db):
            sessions.revoke(db, row.id, sessions.SIGNED_OUT)
        db.commit()
    clear_pending_cookies(request, response)
    return {"status": "cancelled"}


@router.post("/auth/totp/start")
def totp_start(request: Request, db: Session = Depends(get_db)):
    """The secret for the employee's authenticator app - as a QR code to scan
    and as text to type. It waits for THIS sign-in: asking again shows the
    same one; nobody else's sign-in to the account is shown it."""
    refusal = secret = None
    with short_wait(db):
        row, user = _second_step(db, request, sessions.ENROL)
        try:
            secret = mfa.begin(db, user.id, row.id)
        except mfa.Refused as refused:           # set up meanwhile: this sign-in is over
            refusal = _refusal(db, row, user, refused)
    db.commit()
    if refusal is not None:
        raise two_step.refuse(refusal)
    address = totp.uri(secret, user.email)
    return {"secret": totp.grouped(secret), "uri": address, "qr": qr.rows(address)}


@router.post("/auth/totp/confirm")
def totp_confirm(body: CodeIn, request: Request, response: Response,
                 db: Session = Depends(get_db)):
    """The employee types a code their app made from the secret: two-step
    sign-in is set up, they are signed in, and the ten recovery codes are
    shown - this once."""
    refusal = None
    _wait_at_the_second_step(db, request, sessions.ENROL)            # before the lock (N207)
    with short_wait(db):
        row, user = _second_step(db, request, sessions.ENROL)
        try:
            codes = mfa.confirm(db, user.id, row.id, body.code)
        except mfa.NotSetUp:
            refusal = StepRefused(409, NO_SECRET, "no_secret")
        except mfa.Refused as refused:
            refusal = _refusal(db, row, user, refused)
        else:
            countries = _countries(db, request, user, row)
            if countries.refusal is not None:
                # Block: the set-up is undone - whoever had only the password must not leave an
                # authenticator of theirs on the account (N280); it is set up again once allowed
                mfa.reset(db, user.id)
                refusal = countries.refusal
            else:
                token, session = _promote(db, request, row)
                notices, device = _signed_in(db, user, session, device=device_value(request),
                                             countries=countries)
                two_step.record(db, user, "two_step_set_up", ip=session.ip, session_id=session.id)
    db.commit()
    if refusal is not None:
        raise two_step.refuse(refusal)
    two_step.notify(*notices)
    _ask_late(countries, user, session, device)
    set_session_cookies(response, sessions.EMPLOYEE, token, session)
    set_device_cookie(response, device)
    clear_pending_cookies(request, response)
    return _signed_in_answer(db, user, session, recovery_codes=codes)


# --- an employee's own two-step sign-in (6c step 4; 6c Gate 1 Q1) ----------------
LAST_TRY = "That code is not right, and that was the last try for this key - start again."


@router.get("/two-step")
def two_step_state(user=Depends(current_employee), db: Session = Depends(get_db)):
    """How many recovery codes the signed-in employee has left (whoever is
    signed in has an authenticator - nobody signs in without)."""
    return {"recovery_codes_left": mfa.recovery_codes_left(db, user.id)}


def _own_change(db: Session, user: m.PortalUser, session: m.PortalSession, action: str,
                headline: str):
    """A change the employee made to their own two-step sign-in: on the
    record, and - once the caller has committed - a notice to them."""
    two_step.record(db, user, action, ip=session.ip, session_id=session.id)
    return two_step.changed_notice(user, headline, session)


@router.post("/two-step/recovery-codes")
def renew_recovery_codes(body: CodeIn, signed=Depends(signed_employee),
                         db: Session = Depends(get_db)):
    """Ten new recovery codes - the earlier ones stop working. `code`: the
    code the authenticator shows now (a recovery code is no step-up here)."""
    user, session = signed
    codes = notice = None
    with short_wait(db):
        refusal, _ = two_step.step_up(db, user, body.code, "recovery_codes", session=session)
        if refusal is None:
            codes = mfa.new_recovery_codes(db, user.id)
            notice = _own_change(db, user, session, "recovery_codes_renewed",
                                 "New recovery codes were made for your account")
    db.commit()                          # a counted miss stays counted
    if refusal is not None:
        raise two_step.refuse(refusal)
    two_step.notify(notice)
    return {"recovery_codes": codes}


@router.post("/two-step/replace/start")
def replace_start(body: CodeIn, signed=Depends(signed_employee), db: Session = Depends(get_db)):
    """A new phone, or a lost one: the key for the NEW authenticator app,
    waiting for this session until it is confirmed, `until` at the latest -
    the old app works until then. `code`: the old app's code, or - when it is
    gone - one of the recovery codes (used up)."""
    user, session = signed
    secret = until = notice = None
    with short_wait(db):
        refusal, how = two_step.step_up(db, user, body.code, "replace", recovery=True,
                                        session=session)
        if refusal is None:
            secret = mfa.begin(db, user.id, session.id, replace=True)
            until = mfa.waits_until(db, user.id)
            if how == mfa.BY_RECOVERY_CODE:
                left = mfa.recovery_codes_left(db, user.id)
                two_step.record(db, user, "recovery_code_used", ip=session.ip,
                                session_id=session.id, at="replace", left=left)
                notice = two_step.replace_by_recovery_code_notice(user, session, left)
    db.commit()
    if refusal is not None:
        raise two_step.refuse(refusal)
    two_step.notify(notice)
    address = totp.uri(secret, user.email)
    return {"secret": totp.grouped(secret), "uri": address, "qr": qr.rows(address),
            "until": until.isoformat()}


@router.post("/two-step/replace/confirm")
def replace_confirm(body: CodeIn, signed=Depends(signed_employee), db: Session = Depends(get_db)):
    """A code the NEW app made: it is the employee's authenticator from now
    on. The old one and the old recovery codes are gone (ten new ones are
    shown, this once), and every other sign-in of the account ends - this one
    stays."""
    user, session = signed
    refusal = codes = notice = None
    with short_wait(db):
        try:
            codes = mfa.confirm(db, user.id, session.id, body.code, replace=True)
        except mfa.NotSetUp:
            refusal = StepRefused(409, NO_SECRET, "no_secret")
        except mfa.WrongCode as wrong:   # a guess at the key only this session was shown, not at
            if wrong.left:               # the account's code: counted on that key (G51)
                refusal = StepRefused(403, two_step.WRONG_CODE, "wrong_code", tries_left=wrong.left)
            else:                        # ... which is gone now: on the record
                two_step.record(db, user, "new_app_tries_used_up", ip=session.ip,
                                session_id=session.id)
                refusal = StepRefused(403, LAST_TRY, "wrong_code", tries_left=0)
        else:
            sessions.revoke_others(db, sessions.EMPLOYEE, user.id, session.id,
                                   sessions.ACCESS_CHANGED)
            notice = _own_change(db, user, session, "two_step_replaced",
                                 "The authenticator app of your account was replaced")
    db.commit()
    if refusal is not None:
        raise two_step.refuse(refusal)
    two_step.notify(notice)
    return {"recovery_codes": codes}


@router.post("/two-step/replace/cancel")
def replace_cancel(signed=Depends(signed_employee), db: Session = Depends(get_db)):
    """Gives a change of authenticator app up: the new app's key stops
    waiting at once. The current app is untouched. Nothing waiting: the same
    answer."""
    user, session = signed
    with short_wait(db):
        mfa.cancel(db, user.id, session.id)
    db.commit()
    return {"status": "cancelled"}


@router.post("/auth/logout")
def logout(request: Request, response: Response, ended: bool = False,
           db: Session = Depends(get_db)):
    """Ends this browser's employee session on the server and clears its
    cookies. By cookie it needs the session's CSRF value - another site
    cannot sign anyone out. Busy: 503, the session and its cookies stay.
    Without a usable session it only clears the cookies - asked by this
    portal's page; another site's form gets 204 and nothing changes (review
    SEC-L1). `ended=1` (the page, after saying why a session ended): only an
    ended sign-in is forgotten - a usable one (a newer sign-in in another
    tab) is left alone (review CR-L5)."""
    token, by_cookie = presented_token(request, sessions.EMPLOYEE)
    try:
        session = sessions.find(db, token, sessions.EMPLOYEE)
    except sessions.Ended as over:
        session = None
        if over.session is not None:           # that account's own tab is still told why it ended (po-auth-4)
            check_tab(request, over.session)
    if session is not None:
        require_same_browser(request, db, session)      # a copied token's sign-out is told too (N6 i)
    if (session is None and not from_this_page(request)) or (session is not None and ended):
        return Response(status_code=204)
    if session is not None:
        check_tab(request, session)        # not another account's tab (review CR-L2)
        if by_cookie:
            verify_csrf(request, csrf_value(session.id))
        with short_wait(db):
            sessions.revoke(db, session.id, sessions.SIGNED_OUT)
        db.commit()
    clear_session_cookies(response, sessions.EMPLOYEE)
    return {"status": "signed_out"}


def _session_answer(user: m.PortalUser, session: m.PortalSession) -> dict:
    return {"id": user.id, "email": user.email,
            "signed_in_until": as_utc(session.expires_at).isoformat(),
            "idle_until": (as_utc(session.last_seen_at) + sessions.IDLE).isoformat(),
            # the server's clock: the SPA times its "Still there?" on it
            "now": sessions._now().isoformat()}


@router.get("/auth/session")
def current_session(signed=Depends(employee_session)):
    """Who is signed in and until when - without counting as activity, so
    asking never keeps a session alive. 401 with why when it has ended."""
    return _session_answer(*signed)


@router.post("/auth/session/keepalive")
def keepalive(signed=Depends(staying_employee)):
    """"Still there?" - yes: the idle half hour starts again; the 8-hour end
    stays. When that could not be written (the database busy) it says so - a
    503, never a 200 with the old idle end."""
    user, session = signed
    if sessions.touch_due(session):
        raise HTTPException(503, BUSY, headers={"Retry-After": "5"})
    return _session_answer(user, session)


NOT_SET_UP = "Two-step sign-in is not set up for this account - sign in again."


@router.post("/auth/session/confirm")
def confirm_network(body: CodeIn, request: Request, signed=Depends(confirming_employee),
                    db: Session = Depends(get_db)):
    """The employee's code for the network this request comes from, which the
    sign-in has not used (Phase 7a, N19 - its requests from there are paused:
    401 `confirm_again`). Right: the sign-in may be used from that network.
    A network already known goes on at once - no code is looked at, so a
    code typed elsewhere confirms nothing there. Only the authenticator's
    code (a recovery code is for signing in). A wrong one is on the record
    and counted twice - for that network, and on the account's escalating
    lock; the 5th from one network ends the sign-in (`network_code_failed`)
    and tells the employee - and, through PhishAwareness, their
    administrators.
    The trusted countries (Phase 7b, N188, N192 - the backend's
    confirm_network): the country check of every request comes first - from
    outside under Block, without an allowance, 401 `outside_country` before
    any code is looked at or counted. A right code from a network inside them
    trusts the request's device - the employee's, of this browser - until the
    end of the organisation's day (no device row is made); from outside
    (Alert, or an allowance) it confirms the network only. Inside by the files
    with no answer from the lookup yet, a trust so given goes with a question
    of its own: an answer that puts the network outside clears it
    (security.ask_for_session, N207). Nothing waits."""
    user, session = signed
    ip = client_ip(request)
    network = sessions.ip_prefix(ip)
    device, family = device_value(request), sessions.ua_family(request.headers.get("user-agent"))
    setting, where = security.require_inside_country(request, db, session, user, network)
    refusal, notices, trusted = None, [], None
    with short_wait(db):
        if networks.known(db, session, network, device=device, family=family):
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
                two_step.record(db, user, "network_code_refused", ip=ip, session_id=session.id,
                                network=network)
                notices = two_step.note_lock(db, user, refused, "network", family=session.ua_family,
                                             network=network, ip=ip, session_id=session.id)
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
            if setting.on and where.where == standing.INSIDE:          # the day trust (N188)
                until = trusted_countries.end_of_day(setting.time_zone, sessions._now())
                if devices.trust(db, user.id, device, until, family=family):
                    trusted = until
    db.commit()                          # a counted miss stays counted
    two_step.notify(*notices)
    if refusal is not None:
        raise refusal
    if trusted is not None:              # after the commit: its callback must find the trust (N207)
        security.ask_for_session(session, network, where, family=family, device=device, trusted=trusted)
    return {"status": "ok"}


def _me(db, user) -> dict:
    outstanding = rem.outstanding_assignments(db, user)
    unacked = rem.unacked_policies(db, user)
    return {
        "id": user.id, "email": user.email, "full_name": user.full_name,
        "department": user.department, "job_title": user.job_title,
        "status": user.status,
        "risk": {"hrs": user.last_hrs, "band": user.last_band},
        "onboarded_at": user.onboarded_at.isoformat() if user.onboarded_at else None,
        "outstanding_count": len(outstanding),
        "unacked_policies": len(unacked),
        "needs_inperson": user.inperson_escalated,
    }


@router.get("/me")
def me(user=Depends(current_employee), db: Session = Depends(get_db)):
    return _me(db, user)


# --- training -----------------------------------------------------------
@router.get("/assignments")
def my_assignments(user=Depends(current_employee), db: Session = Depends(get_db)):
    rows = (db.query(m.Assignment).filter_by(user_id=user.id)
            .order_by(m.Assignment.assigned_at.desc()).all())
    return [_assignment_view(db, a) for a in rows]


@router.get("/assignments/{assignment_id}")
def assignment_detail(assignment_id: str, user=Depends(current_employee),
                      db: Session = Depends(get_db)):
    a = db.query(m.Assignment).filter_by(id=assignment_id, user_id=user.id).first()
    if not a:
        raise HTTPException(404, "assignment not found")
    mod = db.query(m.Module).filter_by(id=a.module_id).first()
    view = _assignment_view(db, a)
    view["module"].update({
        "lesson_html": mod.lesson_html, "resource_url": mod.resource_url,
        "video_embed_url": safe_video_embed(mod.video_embed_url),   # L2
        "pass_threshold": mod.pass_threshold,
    })
    # questions WITHOUT the correct answer, choices in this assignment's order
    view["questions"] = []
    for q in mod.questions:
        order = _choice_order(a.id, q.id, len(q.choices))
        view["questions"].append({"id": q.id, "order": q.order, "text": q.text,
                                  "choices": [q.choices[i] for i in order]})
    return view


class HeartbeatIn(BaseModel):
    seconds: int = Field(ge=0, le=120)


@router.post("/assignments/{assignment_id}/heartbeat")
def heartbeat(assignment_id: str, body: HeartbeatIn,
              user=Depends(quiet_employee), db: Session = Depends(get_db)):
    """Lesson time; never counts as the person's activity (Gate 1)."""
    a = db.query(m.Assignment).filter_by(id=assignment_id, user_id=user.id).first()
    if not a:
        raise HTTPException(404, "assignment not found")
    mod = db.query(m.Module).filter_by(id=a.module_id).first()
    if a.status == "assigned":
        a.status = "in_progress"

    now = _now()
    last = a.last_heartbeat_at
    elapsed = (now - last).total_seconds() if last else None
    if elapsed is None or elapsed < 0 or elapsed > HEARTBEAT_MAX_GAP:
        # first beat, or back after a break: start the clock, pay nothing
        credit = 0
        a.last_heartbeat_at = now
    else:
        whole = int(elapsed)
        credit = min(body.seconds, HEARTBEAT_MAX_CREDIT, whole)
        # Advance the anchor only as far as was paid, so sub-second spam never
        # moves it. Whole seconds the client didn't claim are dropped (nothing
        # is banked for later), but the sub-second remainder carries over, so
        # a heartbeat that lands a few ms early doesn't cost honest time.
        # Either way the anchor never passes `now`: total credit <= wall time.
        advance = whole if elapsed >= body.seconds else credit
        a.last_heartbeat_at = last + timedelta(seconds=advance)
    # never beyond what the lesson requires
    a.watched_seconds = min(mod.min_seconds, a.watched_seconds + credit)
    db.commit()
    return {"watched_seconds": a.watched_seconds, "min_seconds": mod.min_seconds,
            "unlocked": a.watched_seconds >= mod.min_seconds}


class ExamIn(BaseModel):
    answers: list[int]


def _held_assignment(db: Session, user_id: str, assignment_id: str) -> m.Assignment | None:
    """This person's assignment, held until the request's own commit, and read
    as it is then: a no-op UPDATE of its row as the transaction's first write
    (as sessions.lock_subject - SQLite's write lock; another database: the
    row's), then a read past what this session had in memory. What follows is
    decided on it, so nothing may commit in between. None: no such assignment
    of theirs. Busy: short_wait's 503, nothing written (N3800)."""
    with short_wait(db):
        held = db.execute(update(m.Assignment)
                          .where(m.Assignment.id == assignment_id, m.Assignment.user_id == user_id)
                          .values(id=m.Assignment.id)
                          .execution_options(synchronize_session=False)).rowcount == 1
    if not held:
        return None
    return db.execute(select(m.Assignment).where(m.Assignment.id == assignment_id)
                      .execution_options(populate_existing=True)).scalar_one()


@router.post("/assignments/{assignment_id}/exam")
def submit_exam(assignment_id: str, body: ExamIn,
                user=Depends(current_employee), db: Session = Depends(get_db)):
    """One try. Answers sent at the same moment are graded one after the
    other, each on what the one before it left (_held_assignment): read
    without a hold, a dozen sent at once were all graded against "no failed
    try yet", and three tries per lesson (audit H4) held nobody back."""
    a = _held_assignment(db, user.id, assignment_id)
    if not a:
        raise HTTPException(404, "assignment not found")
    mod = db.query(m.Module).filter_by(id=a.module_id).first()
    questions = list(mod.questions)
    if a.watched_seconds < mod.min_seconds:
        raise HTTPException(409, "finish the lesson before taking the exam")
    if len(body.answers) != len(questions):
        raise HTTPException(422, f"expected {len(questions)} answers")

    # Answers arrive as positions in this assignment's shuffled display order;
    # map each back to the original choice before grading. Stored attempts
    # keep the original indices, so they read the same for every employee.
    correct = 0
    review = []
    picked = []
    for q, ans in zip(questions, body.answers, strict=True):   # lengths checked above
        order = _choice_order(a.id, q.id, len(q.choices))
        choice = order[ans] if 0 <= ans < len(order) else None
        ok = (choice == q.correct_index)
        correct += 1 if ok else 0
        picked.append(choice)
        # A question stored before answers were validated may point outside
        # its choices: it simply can't be answered right, rather than 500ing.
        shown = order.index(q.correct_index) if q.correct_index in order else None
        review.append({"id": q.id, "correct": ok, "correct_index": shown,
                       "explanation": q.explanation})
    score = correct / len(questions) if questions else 1.0
    passed = score >= mod.pass_threshold

    a.attempts += 1
    a.best_score = max(a.best_score, score)
    db.add(m.ExamAttempt(assignment_id=a.id, user_id=user.id, module_id=mod.id,
                         score=score, passed=passed, answers=picked))
    newly_completed = False
    restudy = False
    if passed:
        a.failed_attempts = 0
        if a.status != "completed":
            a.status = "completed"
            a.completed_at = datetime.now(timezone.utc)
            newly_completed = True
    elif a.status != "completed":
        a.failed_attempts += 1
        if a.failed_attempts >= MAX_FAILED_ATTEMPTS:
            # Out of attempts: back to the lesson. Clearing the dwell makes the
            # 409 above apply until it has been studied again in real time.
            a.watched_seconds = 0
            a.last_heartbeat_at = None
            a.failed_attempts = 0
            restudy = True
    db.commit()

    if newly_completed:
        rem.on_module_completed(db, user, a)

    out = {"passed": passed, "score": round(score, 2),
           "pass_threshold": mod.pass_threshold,
           "correct": correct, "total": len(questions),
           "status": a.status, "user": _me(db, user)}
    if a.status == "completed":
        # The answer review is earned by passing (audit H4). Handing it out
        # on a failed attempt turned "fail once, copy the key" into a pass.
        out["results"] = review
    else:
        out["attempts_left"] = (0 if restudy
                                else MAX_FAILED_ATTEMPTS - a.failed_attempts)
        out["restudy_required"] = restudy
    return out


# --- policies -----------------------------------------------------------
@router.get("/policies")
def my_policies(user=Depends(current_employee), db: Session = Depends(get_db)):
    acked = {a.policy_id: a.acknowledged_at for a in
             db.query(m.PolicyAck).filter_by(user_id=user.id).all()}
    out = []
    for p in (db.query(m.Policy).filter_by(active=True)
              .order_by(m.Policy.created_at.desc()).all()):
        out.append({
            "id": p.id, "title": p.title, "version": p.version,
            "body_html": p.body_html, "file_name": p.file_name,
            "file_available": policy_files.available(p),
            "requires_ack": p.requires_ack,
            "acknowledged": p.id in acked,
            "acknowledged_at": acked[p.id].isoformat() if p.id in acked else None,
        })
    return out


NO_DOCUMENT = "The document of this policy is not on the server."
NOT_OPENED = ("The document of this policy cannot be opened, so it cannot be agreed to yet - tell your "
              "administrator.")


@router.get("/policies/{policy_id}/file")
def policy_document(policy_id: str, user=Depends(current_employee), db: Session = Depends(get_db)):
    """The document an active policy was uploaded with, as a file to save - a
    page or a script in it is never opened as the portal's own (its type says
    nothing, `attachment`, and the middleware's nosniff). 404 when it is not
    there (policy_files.path_of)."""
    p = db.query(m.Policy).filter_by(id=policy_id, active=True).first()
    if not p or not p.file_name:
        raise HTTPException(404, "policy not found")
    path = policy_files.path_of(p)
    if path is None:
        raise HTTPException(404, NO_DOCUMENT)
    name = p.file_name
    give_back(db)                # sent before the session closes: a slow line must not hold a connection
    return FileResponse(path, media_type="application/octet-stream", filename=name)


@router.post("/policies/{policy_id}/ack")
def ack_policy(policy_id: str, user=Depends(current_employee),
               db: Session = Depends(get_db)):
    """"I have read and agree" - of a policy the person can read: one whose
    uploaded document cannot be opened is not agreed to (409, N3802)."""
    p = db.query(m.Policy).filter_by(id=policy_id, active=True).first()
    if not p:
        raise HTTPException(404, "policy not found")
    existing = db.query(m.PolicyAck).filter_by(
        policy_id=policy_id, user_id=user.id).first()
    if not existing:
        if policy_files.available(p) is False:
            raise HTTPException(409, NOT_OPENED)
        db.add(m.PolicyAck(policy_id=policy_id, user_id=user.id))
        db.commit()
    return {"acknowledged": True, "policy_id": policy_id}


@router.get("/history")
def my_history(user=Depends(current_employee), db: Session = Depends(get_db)):
    rows = (db.query(m.ExamAttempt).filter_by(user_id=user.id)
            .order_by(m.ExamAttempt.attempted_at.desc()).all())
    mods = {mod.id: mod.title for mod in db.query(m.Module).all()}
    return [{"module": mods.get(r.module_id, "?"), "score": round(r.score, 2),
             "passed": r.passed,
             "attempted_at": r.attempted_at.isoformat() if r.attempted_at else None}
            for r in rows]
