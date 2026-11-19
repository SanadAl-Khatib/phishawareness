"""
Admin-facing portal API (prefix /api/portal/admin). Admins are the SAME people
who run PhishAwareness: they log in with their PhishAwareness credentials
(verified by delegating the login), then manage policies, training modules,
the ticketing webhook, escalation settings, and view results.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import Literal, NoReturn

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
)
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import models as m
from app import pa_client as pa
from app import remediation as rem
from app import sessions, ticket, two_step
from app.accounts import mfa, networks, sign_in_watch
from app.config import settings
from app.crypto import CryptoError
from app.db import get_db
from app.outbound import HostNotAllowed, check_webhook_url
from app.sanitize import safe_video_embed, sanitize_html
from app.security import (
    BUSY,
    SessionEnded,
    StepRefused,
    acting_org_admin,
    admin_access,
    admin_session,
    admin_session_ended,
    admin_view,
    check_tab,
    clear_session_cookies,
    client_ip,
    confirming_admin,
    csrf_value,
    current_admin,
    current_org_admin,
    device_value,
    from_this_page,
    presented_token,
    require_inside_country,
    require_same_browser,
    set_device_cookie,
    set_session_cookies,
    short_wait,
    staying_admin,
    verify_csrf,
)
from app.timeutil import as_utc

router = APIRouter(prefix="/api/portal/admin", tags=["admin"])
log = logging.getLogger(__name__)

_POLICY_DIR = os.path.join("data", "policies")
_MAX_POLICY_BYTES = 15 * 1024 * 1024   # 15 MB cap on an uploaded policy doc
_ALLOWED_POLICY_EXT = {".pdf", ".doc", ".docx", ".txt", ".md", ".rtf",
                       ".odt", ".html", ".htm"}


def _http_url_or_none(v):
    """Accept only http(s) URLs (blocks javascript:/data: in links & embeds)."""
    v = (v or "").strip()
    return v if v.lower().startswith(("http://", "https://")) else None


class AdminLoginIn(BaseModel):
    """Email, password and the second step - the code of the admin's
    authenticator app, or a recovery code (Phase 6b): PhishAwareness checks
    all three. Which PhishAwareness vouches for the admin is never taken
    from the request (audit C1): a caller who could choose it could point
    it at a server that simply answers "super_admin"."""
    email: str
    password: str
    code: str = Field(min_length=1, max_length=64)


def _bound_tenant(s: m.Setting) -> str | None:
    """The one PhishAwareness tenant this portal serves: the Settings value,
    else the PA_TENANT_ID boot default, else None (not claimed yet)."""
    return (s.pa_tenant_id or settings.PA_TENANT_ID or "").strip() or None


REFUSED = "incorrect email, password or code"
SET_UP_FIRST = ("This account has not set up two-step sign-in yet. Sign in to the "
                "PhishAwareness console once to set it up, then sign in here.")
# a sign-in that may have used the typed code at PhishAwareness: typed again,
# an app's code would be a replay, counted as a wrong one (review FX21)
UNAVAILABLE = "PhishAwareness is unavailable - try again shortly, with a new code."
BUSY_NEW_CODE = ("The server is busy - try again in a moment, with a new code: the one you typed has "
                 "been used.")
# the same for the reset of an employee's two-step sign-in: PhishAwareness may
# have used the admin's code before its answer was lost (no answer, busy), or
# did use it and the database here was busy - typed again it is a replay,
# counted as a wrong code on the admin's own account (review S2 / FX4)
RESET_UNAVAILABLE = ("PhishAwareness did not answer, so nothing was reset. Try again in a moment with a new "
                     "code - the one you typed may have been used.")
RESET_BUSY = ("The server is busy, so nothing was reset. Try again in a moment with a new code - the one "
              "you typed has been used.")
# changing the PhishAwareness connection in Settings (P10)
CONNECTION_CODE = ("Changing the PhishAwareness connection needs your own code - type the code from your "
                   "authenticator app.")
CONNECTION_UNAVAILABLE = ("PhishAwareness did not answer, so nothing was changed. Try again in a moment with "
                          "a new code - the one you typed may have been used.")
# P14 (6c Gate 2): another organisation's tenant binds the portal there - and
# signs every administrator of this one out
NOT_YOUR_ORGANISATION = ("An organisation administrator can set only their own organisation's tenant ID "
                         "({tenant}) - another one would sign this organisation's administrators out of the "
                         "portal.")
_REFUSED = {"role": "this PhishAwareness account is not an admin/operator",
            "no_organisation": "this PhishAwareness account has no organisation",
            "other_organisation": "this PhishAwareness account belongs to a different "
                                  "organisation"}


def _refusal(why: str, email: str, tenant_id, bound) -> HTTPException:
    """The 403 for an account that may not administer this portal."""
    if why == "other_organisation":
        # %r: the email is caller-supplied - never let it forge log lines
        log.warning("admin login refused: %r belongs to tenant %r, "
                    "this portal serves %r", email, tenant_id, bound)
    return HTTPException(403, _REFUSED[why])


def _tell_phishawareness(base: str, token: str | None, why: str) -> None:
    """End the admin's PhishAwareness session behind a portal session that is
    not (or no longer) wanted. Best effort: when it cannot be told, that
    session ends on its own (30 minutes idle)."""
    if not token or not base:
        return
    try:
        pa.portal_logout(base, token, settings.PA_VERIFY_TLS)
    except pa.PAError as exc:
        log.warning("admin %s: PhishAwareness could not be told (%s) - its session ends "
                    "on its own", why, pa.describe(exc))


# --- admin auth (delegated to PhishAwareness) ---------------------------
@router.post("/auth/login")
def admin_login(body: AdminLoginIn, request: Request, response: Response,
                db: Session = Depends(get_db)):
    """PhishAwareness checks the password and the code (/auth/verify) and
    starts a portal admin session there; its token stays on this server, the browser gets
    this portal's own session cookie (Gate 1 Q5 A)."""
    s = rem.ensure_setting(db)
    # Server-side configuration only - the Settings screen or PA_BASE_URL.
    # Signing in never changes it.
    base = (s.pa_base_url or settings.PA_BASE_URL).rstrip("/")
    email = body.email.strip()
    service = pa.resolve_conn(db)
    # nothing written yet: the connection goes back to the pool while
    # PhishAwareness checks the password (re-review RR-4, as _recheck does)
    db.rollback()
    try:
        info = pa.login_verify(base, email, body.password, settings.PA_VERIFY_TLS,
                               client_ip=client_ip(request),
                               user_agent=request.headers.get("user-agent"),
                               service=service, code=body.code, device=device_value(request))
    # `from None`: the internal cause is logged in pa_client, never chained here
    except pa.PAUnavailable:
        raise HTTPException(503, UNAVAILABLE) from None
    except pa.PASetUpFirst:
        raise HTTPException(403, SET_UP_FIRST) from None
    except pa.PANotForThePortal as refused:     # said before the code was looked at (review FX21)
        log.info("admin login refused by PhishAwareness: %r (%s)", email, refused.why)
        raise HTTPException(403, _REFUSED[refused.why]) from None
    except pa.PAError:
        raise HTTPException(401, REFUSED) from None
    backend_token = info["session_token"]
    # the admin's latest "This wasn't me" (said at PhishAwareness), by this portal's clock: the
    # new session sets aside the networks of earlier sign-ins from its first request (N129)
    reported = pa.reported_at(info, sessions._now())

    # The portal serves exactly one PhishAwareness tenant. A super_admin is
    # platform-wide and may always sign in; anyone else must belong to the
    # bound tenant. On a fresh portal the first admin to sign in claims it.
    role, tenant_id = info.get("role"), info.get("tenant_id")
    try:
        with short_wait(db):
            # decided under the write lock: another organisation's first
            # sign-in may have claimed an unbound portal meanwhile (SEC-L4).
            # `s` was expired by the rollback above, so its first read - here,
            # after the lock - comes fresh from the database.
            sessions.lock_subject(db, sessions.ADMIN, info["user_id"])
            bound = _bound_tenant(s)
            refused = admin_access(role, tenant_id, bound)
            if refused:
                raise _refusal(refused, email, tenant_id, bound)
            if role != "super_admin" and bound is None:
                s.pa_tenant_id = tenant_id
                s.updated_at = datetime.now(timezone.utc)
            token, session = sessions.issue(
                db, sessions.ADMIN, info["user_id"], ip=client_ip(request),
                ua=request.headers.get("user-agent"), email=info.get("email") or email,
                role=role, tenant_id=tenant_id, backend_token=backend_token,
                pa_base_url=base, reported_at=reported)
        db.commit()
    except Exception as exc:
        # no sign-in here (refused, busy, or not saved): the session
        # PhishAwareness just started for it must not live on (D51, CR-L3)
        db.rollback()
        _tell_phishawareness(base, backend_token, "sign-in not completed")
        if isinstance(exc, HTTPException) and exc.status_code == 503:
            raise HTTPException(503, BUSY_NEW_CODE, headers=exc.headers) from None
        raise
    set_session_cookies(response, sessions.ADMIN, token, session)
    # the device cookie PhishAwareness keeps for this admin (Phase 7a, N23) -
    # only for a sign-in completed here: a refused one leaves the browser's as it was
    set_device_cookie(response, info.get("device"))
    # who, exactly as /auth/session says it (review CR-L6: a super admin's
    # organisation is theirs - none - not the portal's)
    return {"admin": admin_view(session),
            "signed_in_until": as_utc(session.expires_at).isoformat()}


@router.post("/auth/logout")
def admin_logout(request: Request, response: Response, ended: bool = False,
                 db: Session = Depends(get_db)):
    """Ends this browser's admin session here - and its PhishAwareness
    session (best effort, after this one has ended). By cookie it needs the
    session's CSRF value. Busy: 503, the session and its cookies stay. No
    usable session / `ended=1`: as the employee sign-out (review SEC-L1,
    CR-L5)."""
    token, by_cookie = presented_token(request, sessions.ADMIN)
    try:
        session = sessions.find(db, token, sessions.ADMIN)
    except sessions.Ended:
        session = None
    if session is not None:
        require_same_browser(request, db, session)      # a copied cookie's sign-out is told too (N6 i)
    if (session is None and not from_this_page(request)) or (session is not None and ended):
        return Response(status_code=204)
    backend = came_from = None
    if session is not None:
        check_tab(request, session)        # not another account's tab (review CR-L2)
        if by_cookie:
            verify_csrf(request, csrf_value(session.id))
        try:
            backend = session.backend_token
        except CryptoError:
            backend = None
        came_from = session.pa_base_url    # told there only - never a new address (SEC-L2)
        with short_wait(db):
            sessions.revoke(db, session.id, sessions.SIGNED_OUT)
        db.commit()
    clear_session_cookies(response, sessions.ADMIN)
    _tell_phishawareness(came_from, backend, "sign-out")
    return {"status": "signed_out"}


def _session_answer(session: m.PortalSession, who: dict | None = None) -> dict:
    return {**(who or admin_view(session)),
            "signed_in_until": as_utc(session.expires_at).isoformat(),
            "idle_until": (as_utc(session.last_seen_at) + sessions.IDLE).isoformat(),
            "now": sessions._now().isoformat()}


@router.get("/auth/session")
def current_admin_session(session=Depends(admin_session)):
    """Who is signed in and until when - this portal's own answer: not
    activity, and PhishAwareness is not asked."""
    return _session_answer(session)


@router.post("/auth/session/keepalive")
def admin_keepalive(signed=Depends(staying_admin)):
    """"Still there?" - yes: PhishAwareness is asked at once and the idle half
    hour starts again; 503 when that could not be written. Who the admin is:
    as that check said."""
    session, who = signed
    if sessions.touch_due(session):
        raise HTTPException(503, BUSY, headers={"Retry-After": "5"})
    return _session_answer(session, who)


class NetworkCodeIn(BaseModel):
    # an empty code is no try: 422, nothing asked (as the employees' confirm)
    code: str = Field(min_length=1, max_length=64)


NETWORK_UNAVAILABLE = "PhishAwareness cannot check your code right now - try again in a moment."


@router.post("/auth/session/confirm")
def confirm_admin_network(body: NetworkCodeIn, request: Request, row=Depends(confirming_admin),
                          db: Session = Depends(get_db)):
    """The administrator's OWN code for the network this request comes from,
    which the session has not used (Phase 7a, N19 - its requests from there
    are paused: 401 `confirm_again`). PhishAwareness checks it on the admin's
    account (its portal step-up, `at` "network" - the portal keeps no copy of
    an admin's key: P2), at the PhishAwareness this session came from;
    right: the session may be used from that network. A network already
    known goes on at once - no code is asked for. A wrong one is counted for
    that network (PhishAwareness counts it on the admin's account and puts it
    on its record); the networks.TRIES-th from one network ends the session
    (`network_code_failed`) and PhishAwareness is told why - it ends its
    session too and tells the admin and their administrators. A lock, an
    unreachable PhishAwareness, a session it ended: passed on as they came,
    nothing counted here."""
    network = sessions.ip_prefix(client_ip(request))
    # the country check first (Phase 7b, N193): from outside under Block, refused before any code is sent
    require_inside_country(request, db, row, None, network, ask=False)
    if networks.known(db, row, network):
        return {"status": "ok"}
    try:
        backend = row.backend_token          # deferred: read only when asked
    except CryptoError:                      # another PORTAL_ENCRYPTION_KEY
        backend = None
    session_id, subject, family, came_from = row.id, row.subject, row.ua_family, row.pa_base_url
    if not backend or not came_from:         # nothing PhishAwareness could check it with
        raise admin_session_ended(db, row, sessions.SIGNED_OUT)
    verify_tls = pa.resolve_conn(db).verify_tls
    db.rollback()             # the connection goes back to the pool while PhishAwareness answers (S4)
    try:
        pa.portal_step_up(came_from, backend, body.code, None, verify_tls, at="network")
    except pa.PAStepRefused as refused:
        if refused.code != "wrong_code":     # locked: no code was counted for this network
            extra = {"until": refused.until} if refused.until else {}
            raise StepRefused(refused.status, refused.detail or "The code was refused.", refused.code,
                              headers={"Retry-After": refused.retry_after} if refused.retry_after
                              else None, **extra) from None
        _network_code_refused(db, session_id, subject, family, network, came_from, backend, refused.detail)
    except pa.PASessionEnded as ended:
        raise admin_session_ended(db, row, ended.code, ended.where) from None
    except pa.PAUnavailable:
        raise HTTPException(503, NETWORK_UNAVAILABLE, headers={"Retry-After": "30"}) from None
    with short_wait(db):
        networks.confirmed(db, session_id, network)
    db.commit()
    return {"status": "ok"}


def _network_code_refused(db: Session, session_id: str, subject: str, family: str | None, network: str,
                          came_from: str, backend: str, detail: str | None) -> NoReturn:
    """A wrong code from `network`: counted for it (one at a time - the
    admin's lock); the networks.TRIES-th ends the session, and - only when
    THIS request ended it - PhishAwareness is told why, after the commit.
    When it cannot be told, its session ends on its own and nobody is told
    (logged) - as for a different browser (N77)."""
    with short_wait(db):
        sessions.lock_subject(db, sessions.ADMIN, subject)
        misses = networks.missed(db, session_id, network)
        ended = misses >= networks.TRIES and sessions.revoke(db, session_id, sessions.NETWORK_CODE_FAILED)
    db.commit()                              # a counted miss stays counted
    if not ended:
        raise StepRefused(403, detail or two_step.WRONG_CODE, "wrong_code") from None
    try:
        pa.portal_logout(came_from, backend, settings.PA_VERIFY_TLS, why=sessions.NETWORK_CODE_FAILED,
                         browser=family, network=network)
    except pa.PAError as exc:
        log.warning("admin session %s ended after wrong codes from a new network - PhishAwareness could "
                    "not be told (%s), so nobody was told; its session there ends on its own",
                    session_id, pa.describe(exc))
    raise SessionEnded(sessions.NETWORK_CODE_FAILED, admin=True) from None


# --- overview -----------------------------------------------------------
@router.get("/overview")
def overview(admin=Depends(current_admin), db: Session = Depends(get_db)):
    users = db.query(m.PortalUser).all()
    by_status: dict[str, int] = {}
    for u in users:
        by_status[u.status] = by_status.get(u.status, 0) + 1
    flagged = [{"id": u.id, "email": u.email, "full_name": u.full_name,
                "band": u.last_band, "hrs": u.last_hrs,
                "elevated_since": u.elevated_since.isoformat() if u.elevated_since else None}
               for u in users if u.inperson_escalated]
    pending = [{"id": u.id, "email": u.email, "full_name": u.full_name,
                "since": u.escalation_attempted_at.isoformat()}
               for u in users if u.escalation_attempted_at and not u.inperson_escalated]
    tickets = (db.query(m.TicketLog).order_by(m.TicketLog.created_at.desc())
               .limit(5).all())
    last_sync = max((u.last_synced_at for u in users if u.last_synced_at),
                    default=None)
    return {
        "employees": len(users),
        "by_status": by_status,
        "flagged": flagged,
        "pending_escalations": pending,
        "modules": db.query(m.Module).filter_by(active=True).count(),
        "policies": db.query(m.Policy).filter_by(active=True).count(),
        "recent_tickets": [{"event": t.event, "user_email": t.user_email,
                            "ok": t.ok, "status_code": t.status_code,
                            "created_at": t.created_at.isoformat() if t.created_at else None}
                           for t in tickets],
        "last_sync_at": last_sync.isoformat() if last_sync else None,
    }


# --- employees ----------------------------------------------------------
def _user_row(db, u, has_two_step: bool | None = None) -> dict:
    """An employee as the admin pages show them. `has_two_step`: whether they
    have an authenticator (6c) - a list asks once for all (mfa.set_up_ids),
    one employee is asked here. (Not `two_step`: that is this module's
    two_step module - review C7.)"""
    outstanding = rem.outstanding_assignments(db, u)
    return {
        "id": u.id, "email": u.email, "full_name": u.full_name,
        "department": u.department, "job_title": u.job_title,
        "status": u.status, "hrs": u.last_hrs, "band": u.last_band,
        "campaigns_scored": u.last_campaigns_scored,
        "pa_employee_id": u.pa_employee_id,
        "elevated_since": u.elevated_since.isoformat() if u.elevated_since else None,
        "needs_inperson": u.inperson_escalated,
        "outstanding": len(outstanding),
        "onboarded": u.onboarded_at is not None,
        "last_synced_at": u.last_synced_at.isoformat() if u.last_synced_at else None,
        "two_step": mfa.is_set_up(db, u.id) if has_two_step is None else has_two_step,
    }


@router.get("/employees")
def list_employees(admin=Depends(current_admin), db: Session = Depends(get_db)):
    users = db.query(m.PortalUser).order_by(m.PortalUser.created_at.desc()).all()
    set_up = mfa.set_up_ids(db, [u.id for u in users])
    return [_user_row(db, u, has_two_step=u.id in set_up) for u in users]


@router.get("/employees/{user_id}")
def employee_detail(user_id: str, admin=Depends(current_admin),
                    db: Session = Depends(get_db)):
    u = db.query(m.PortalUser).filter_by(id=user_id).first()
    if not u:
        raise HTTPException(404, "user not found")
    mods = {mo.id: mo for mo in db.query(m.Module).all()}
    assignments = [{
        "id": a.id, "module": mods[a.module_id].title if a.module_id in mods else "?",
        "kind": mods[a.module_id].kind if a.module_id in mods else None,
        "reason": a.reason, "status": a.status,
        "watched_seconds": a.watched_seconds, "attempts": a.attempts,
        "best_score": round(a.best_score, 2),
    } for a in db.query(m.Assignment).filter_by(user_id=user_id).all()]
    acks = [a.policy_id for a in db.query(m.PolicyAck).filter_by(user_id=user_id).all()]
    row = _user_row(db, u)
    row.update(assignments=assignments, acknowledged_policies=acks)
    return row


class AssignIn(BaseModel):
    module_key: str
    # a fixed list: the SPA prints it, and free text let an operator store
    # HTML there (Phase 3b security review)
    reason: Literal[m.REASONS] = m.REASON_MANUAL


@router.post("/employees/{user_id}/assign")
def assign_module(user_id: str, body: AssignIn, admin=Depends(current_admin),
                  db: Session = Depends(get_db)):
    u = db.query(m.PortalUser).filter_by(id=user_id).first()
    if not u:
        raise HTTPException(404, "user not found")
    if u.status == m.STATUS_DEPARTED:
        raise HTTPException(409, "this person has left the organisation")
    mod = db.query(m.Module).filter_by(key=body.module_key, active=True).first()
    if not mod:
        raise HTTPException(404, "module not found")
    rem.assign(db, u, mod, body.reason)
    if u.status == m.STATUS_ACTIVE and body.reason != m.REASON_ONBOARDING:
        u.status = m.STATUS_REMEDIATION
    db.commit()
    return _user_row(db, u)


# --- an employee's two-step sign-in (6c step 5; Phase 6 Gate 1 Q6, 6c Gate 1 Q2) ---
NOT_YOURSELF = ("This is your own address - your two-step sign-in is reset by another "
                "administrator, never by yourself.")
ACTIVITY_LIMIT = 200


class TwoStepResetIn(BaseModel):
    code: str = Field(min_length=1, max_length=64)


def _own_code(db: Session, row: m.PortalSession, code: str, *, at: str, employee: str | None,
              unavailable: str) -> None:
    """The acting administrator's OWN code, before a change PhishAwareness
    must vouch for (`at`: what for - an employee's reset, the connection):
    checked by PhishAwareness on the admin's account (P2: the portal keeps no
    copy of an admin's key), refused as it came. Asked of the PhishAwareness
    this session came from - never one configured since (acting_org_admin's
    check just ended the session if they differ; S1). No answer: 503
    `unavailable`."""
    base, token = row.pa_base_url, row.backend_token
    verify_tls = pa.resolve_conn(db).verify_tls
    db.rollback()             # the connection goes back to the pool while PhishAwareness answers (S4)
    try:
        pa.portal_step_up(base, token, code, employee, verify_tls, at=at)
    except pa.PAStepRefused as refused:
        extra = {"until": refused.until} if refused.until else {}
        raise StepRefused(refused.status, refused.detail or "The code was refused.", refused.code,
                          headers={"Retry-After": refused.retry_after} if refused.retry_after
                          else None, **extra) from None
    except pa.PASessionEnded as ended:
        raise admin_session_ended(db, row, ended.code, ended.where) from None
    except pa.PAUnavailable:
        raise HTTPException(503, unavailable, headers={"Retry-After": "30"}) from None


@router.post("/employees/{user_id}/reset-two-step")
def reset_two_step(user_id: str, body: TwoStepResetIn, request: Request,
                   acting=Depends(acting_org_admin), db: Session = Depends(get_db)):
    """An organisation administrator resets an employee's two-step sign-in:
    the authenticator and every recovery code go, every sign-in of the
    employee ends, and they set it up again at their next sign-in. First the
    administrator's OWN code - checked by PhishAwareness on the admin's account
    (P2: the portal keeps no copy of an admin's key). An operator may not, and
    nobody resets an account with their own address (P3). On the record, the
    administrator as the actor, and told to the employee."""
    row, who = acting
    u = db.get(m.PortalUser, user_id)
    if u is None:
        raise HTTPException(404, "user not found")
    if u.email.strip().lower() == (who.get("email") or "").strip().lower():
        raise HTTPException(403, NOT_YOURSELF)
    _own_code(db, row, body.code, at="reset_two_step", employee=u.email,
              unavailable=RESET_UNAVAILABLE)
    try:
        with short_wait(db):
            u = db.get(m.PortalUser, user_id)           # read again: the answer took a while
            if u is None:
                raise HTTPException(404, "user not found")
            had = mfa.reset(db, u.id)
            ended = sessions.revoke_all(db, sessions.EMPLOYEE, u.id, sessions.ACCESS_CHANGED)
            two_step.record(db, u, "reset_two_step", actor_id=who.get("id"),
                            actor_email=who.get("email"), ip=client_ip(request), session_id=row.id,
                            had_two_step=had, sessions_ended=ended)
    except HTTPException as exc:
        if exc.status_code == 503:                  # busy: the code was used at PhishAwareness (FX4)
            raise HTTPException(503, RESET_BUSY, headers=exc.headers) from None
        raise
    db.commit()
    two_step.notify(two_step.reset_notice(u, who.get("email") or "an administrator"))
    return {"id": u.id, "email": u.email, "two_step": False}


@router.get("/activity")
def activity(admin=Depends(current_org_admin), db: Session = Depends(get_db)):
    """What happened to employees' accounts - read-only, for organisation
    administrators: the newest ACTIVITY_LIMIT entries of portal_audit_log
    (resets, locks, recovery codes used, new authenticators)."""
    rows = (db.query(m.PortalAuditLog)
            .order_by(m.PortalAuditLog.at.desc(), m.PortalAuditLog.id.desc())
            .limit(ACTIVITY_LIMIT).all())
    return [{"at": as_utc(r.at).isoformat(), "action": r.action, "actor_email": r.actor_email,
             "subject_email": r.subject_email, "detail": r.detail} for r in rows]


# --- the review state on the Activity list (Phase 7a, N20 / N43-N45) ----------------
REVIEW_MAX = 100
NOT_TO_REVIEW = "No such entry waits for your review."


class ReviewIn(BaseModel):
    note: str | None = Field(default=None, max_length=500)


def _at(value) -> str | None:
    return as_utc(value).isoformat() if value is not None else None


@router.get("/activity/review")
def activity_review(state: Literal["open", "reviewed"] = "open", admin=Depends(current_org_admin),
                    db: Session = Depends(get_db)):
    """What the sign-in watch put on the administrators' list (listed_at)
    about this portal's employees - the open entries, or (state=reviewed)
    the reviewed ones - of the last 90 days, newest first. `high`: Q2's
    kinds (PhishAwareness tells the administrators of those at once)."""
    e, u = m.PortalSignInEvent, m.PortalUser
    rows = db.execute(select(e, u.email).join(u, u.id == e.user_id).where(
        e.listed_at.is_not(None), e.created_at >= sessions._now() - sign_in_watch.LOOK_BACK,
        e.reviewed_at.is_(None) if state == "open" else e.reviewed_at.is_not(None))
        .order_by(e.created_at.desc()).limit(REVIEW_MAX)).all()
    return {"entries": [
        {"id": row.id, "account": email, "kind": row.kind, "high": row.kind in sign_in_watch.HIGH_RISK,
         "browser": row.ua_family, "network": row.ip_prefix, "at": _at(row.created_at), "count": row.count,
         "reviewed_at": _at(row.reviewed_at), "reviewed_by": row.reviewed_by, "note": row.review_note}
        for row, email in rows]}


@router.post("/activity/review/{entry_id}/reviewed")
def activity_reviewed(entry_id: str, body: ReviewIn, admin=Depends(current_org_admin),
                      db: Session = Depends(get_db)):
    """An administrator looked at the entry (and may say what they found):
    off the open list, by whom and when - once (one atomic UPDATE: of two
    administrators at once, one wins). On the portal's audit log - the note's
    text stays on the entry. Anything else: the same 404."""
    e = m.PortalSignInEvent
    note = (body.note or "").strip() or None
    with short_wait(db):
        found = db.execute(select(e.kind, e.user_id)
                           .where(e.id == entry_id, e.listed_at.is_not(None))).first()
        done = found is not None and db.execute(
            update(e).where(e.id == entry_id, e.listed_at.is_not(None), e.reviewed_at.is_(None))
            .values(reviewed_at=sessions._now(), reviewed_by=admin.get("email"), review_note=note)
            .execution_options(synchronize_session=False)).rowcount == 1
        if not done:
            raise HTTPException(404, NOT_TO_REVIEW)
        kind, user_id = found
        employee = db.get(m.PortalUser, user_id)
        two_step.record(db, employee, "sign_in_reviewed", actor_id=admin.get("id"),
                        actor_email=admin.get("email"), kind=kind, note=note is not None)
    db.commit()
    return {"status": "reviewed"}


@router.post("/sync")
def run_sync(admin=Depends(current_admin), db: Session = Depends(get_db)):
    """Pull each employee's PhishAwareness signal and apply the escalation
    policy (assign remediation, flag stuck users, raise tickets)."""
    try:
        return rem.sync_all(db)
    except rem.SyncBusy:
        raise HTTPException(409, "a sync is already running - try again shortly") from None


# --- policies -----------------------------------------------------------
def _policy_row(db, p) -> dict:
    acks = db.query(m.PolicyAck).filter_by(policy_id=p.id).count()
    users = db.query(m.PortalUser).count()
    return {"id": p.id, "title": p.title, "version": p.version,
            "requires_ack": p.requires_ack,
            "triggers_remediation": p.triggers_remediation,
            "remediation_module_key": p.remediation_module_key,
            "file_name": p.file_name, "active": p.active,
            "acks": acks, "of_users": users,
            "created_at": p.created_at.isoformat() if p.created_at else None}


@router.get("/policies")
def admin_list_policies(admin=Depends(current_admin), db: Session = Depends(get_db)):
    return [_policy_row(db, p) for p in
            db.query(m.Policy).order_by(m.Policy.created_at.desc()).all()]


class PolicyIn(BaseModel):
    title: str
    version: str = "1.0"
    body_html: str = ""
    requires_ack: bool = True
    triggers_remediation: bool = True
    remediation_module_key: str | None = None


@router.post("/policies")
def create_policy(body: PolicyIn, admin=Depends(current_org_admin),
                  db: Session = Depends(get_db)):
    p = m.Policy(title=body.title, version=body.version,
                 body_html=sanitize_html(body.body_html),
                 requires_ack=body.requires_ack,
                 triggers_remediation=body.triggers_remediation,
                 remediation_module_key=body.remediation_module_key,
                 created_by=admin.get("email"))
    db.add(p)
    db.commit()
    assigned = rem.on_policy_created(db, p)
    row = _policy_row(db, p)
    row["assigned_remediation_to"] = assigned
    return row


@router.post("/policies/upload")
def upload_policy(file: UploadFile = File(...), title: str = Form(...),
                  version: str = Form("1.0"),
                  triggers_remediation: bool = Form(True),
                  remediation_module_key: str | None = Form(None),
                  admin=Depends(current_org_admin), db: Session = Depends(get_db)):
    os.makedirs(_POLICY_DIR, exist_ok=True)
    import re as _re
    import uuid as _uuid
    orig = os.path.basename((file.filename or "policy.bin").replace("\\", "/"))
    ext = os.path.splitext(orig)[1].lower()
    if ext not in _ALLOWED_POLICY_EXT:
        raise HTTPException(
            400, f"file type '{ext or '?'}' not allowed; use one of "
                 f"{sorted(_ALLOWED_POLICY_EXT)}")
    safe = _re.sub(r"[^A-Za-z0-9._-]", "_", orig)[:120] or "policy"
    raw = file.file.read(_MAX_POLICY_BYTES + 1)
    if len(raw) > _MAX_POLICY_BYTES:
        raise HTTPException(
            413, f"file too large (max {_MAX_POLICY_BYTES // (1024 * 1024)} MB)")
    dest = os.path.join(_POLICY_DIR, f"{_uuid.uuid4().hex}_{safe}")
    with open(dest, "wb") as f:
        f.write(raw)
    p = m.Policy(title=title, version=version, file_name=safe, file_path=dest,
                 triggers_remediation=triggers_remediation,
                 remediation_module_key=remediation_module_key,
                 body_html=f"<p>Uploaded document: <b>{safe}</b></p>",
                 created_by=admin.get("email"))
    db.add(p)
    db.commit()
    assigned = rem.on_policy_created(db, p)
    row = _policy_row(db, p)
    row["assigned_remediation_to"] = assigned
    return row


@router.delete("/policies/{policy_id}")
def deactivate_policy(policy_id: str, admin=Depends(current_org_admin),
                      db: Session = Depends(get_db)):
    p = db.query(m.Policy).filter_by(id=policy_id).first()
    if not p:
        raise HTTPException(404, "policy not found")
    p.active = False
    db.commit()
    return {"id": policy_id, "active": False}


# --- modules ------------------------------------------------------------
def _module_row(db, mod) -> dict:
    return {"id": mod.id, "key": mod.key, "title": mod.title, "kind": mod.kind,
            "level": mod.level, "min_seconds": mod.min_seconds,
            "pass_threshold": mod.pass_threshold, "active": mod.active,
            "questions": db.query(m.Question).filter_by(module_id=mod.id).count(),
            "resource_url": mod.resource_url,
            "video_embed_url": mod.video_embed_url}


@router.get("/modules")
def admin_list_modules(admin=Depends(current_admin), db: Session = Depends(get_db)):
    return [_module_row(db, mod) for mod in
            db.query(m.Module).order_by(m.Module.kind, m.Module.level).all()]


class QuestionIn(BaseModel):
    text: str
    choices: list[str]
    correct_index: int
    explanation: str | None = None

    @model_validator(mode="after")
    def _answer_is_one_of_the_choices(self):
        # An out-of-range answer can never be picked, and grading has to map
        # it through each employee's shuffled choice order - reject it here.
        if len(self.choices) < 2:
            raise ValueError("a question needs at least two choices")
        if not 0 <= self.correct_index < len(self.choices):
            raise ValueError("correct_index must point at one of the choices")
        return self


class ModuleIn(BaseModel):
    key: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,79}$")
    title: str
    kind: Literal[m.KINDS] = m.KIND_REMEDIATION
    level: int = 1
    description: str = ""
    lesson_html: str = ""
    resource_url: str | None = None
    video_embed_url: str | None = None
    min_seconds: int = 60
    pass_threshold: float = 0.7
    questions: list[QuestionIn] = []


@router.post("/modules")
def create_module(body: ModuleIn, admin=Depends(current_org_admin),
                  db: Session = Depends(get_db)):
    if db.query(m.Module).filter_by(key=body.key).first():
        raise HTTPException(409, "a module with this key already exists")
    video = safe_video_embed(body.video_embed_url)
    if body.video_embed_url and not video:
        raise HTTPException(422, "video_embed_url must be an https embed on YouTube, Vimeo "
                                 "or a host listed in PORTAL_VIDEO_EMBED_HOSTS")
    mod = m.Module(key=body.key, title=body.title, kind=body.kind,
                   level=body.level, description=body.description,
                   lesson_html=sanitize_html(body.lesson_html),
                   resource_url=_http_url_or_none(body.resource_url),
                   video_embed_url=video,
                   min_seconds=body.min_seconds,
                   pass_threshold=body.pass_threshold)
    db.add(mod)
    db.flush()
    for i, q in enumerate(body.questions):
        db.add(m.Question(module_id=mod.id, order=i, text=q.text,
                          choices=q.choices, correct_index=q.correct_index,
                          explanation=q.explanation))
    db.commit()
    return _module_row(db, mod)


@router.delete("/modules/{module_id}")
def deactivate_module(module_id: str, admin=Depends(current_org_admin),
                      db: Session = Depends(get_db)):
    mod = db.query(m.Module).filter_by(id=module_id).first()
    if not mod:
        raise HTTPException(404, "module not found")
    mod.active = False
    db.commit()
    return {"id": module_id, "active": False}


# --- ticketing integration ---------------------------------------------
class TicketConfigIn(BaseModel):
    enabled: bool = False
    webhook_url: str | None = None
    auth_header_name: str | None = None
    auth_header_value: str | None = None
    system_label: str = "Jira"


@router.get("/ticket-config")
def get_ticket_config(admin=Depends(current_org_admin), db: Session = Depends(get_db)):
    c = db.query(m.TicketConfig).filter_by(id="singleton").first()
    if not c:
        c = m.TicketConfig(id="singleton")
        db.add(c)
        db.commit()
    return {"enabled": c.enabled, "webhook_url": c.webhook_url,
            "auth_header_name": c.auth_header_name,
            "auth_header_set": bool(c.auth_header_value),
            "system_label": c.system_label}


@router.put("/ticket-config")
def set_ticket_config(body: TicketConfigIn, admin=Depends(current_org_admin),
                      db: Session = Depends(get_db)):
    c = db.query(m.TicketConfig).filter_by(id="singleton").first() or m.TicketConfig(id="singleton")
    url = (body.webhook_url or "").strip()
    if url and not url.lower().startswith(("http://", "https://")):
        raise HTTPException(400, "webhook_url must be an http(s) URL")
    c.enabled = body.enabled
    if url:
        try:
            check_webhook_url(url)          # not into the portal's own network (H8)
        except HostNotAllowed as e:
            raise HTTPException(400, str(e)) from e
    c.webhook_url = url or None
    c.auth_header_name = (body.auth_header_name or "").strip() or None
    if body.auth_header_value is not None:
        c.auth_header_value = body.auth_header_value.strip() or None
    c.system_label = body.system_label or "Jira"
    c.updated_at = datetime.now(timezone.utc)
    db.add(c)
    db.commit()
    return get_ticket_config(admin, db)


@router.post("/ticket-config/test")
def test_ticket(admin=Depends(current_org_admin), db: Session = Depends(get_db)):
    return ticket.send_test(db)


@router.get("/tickets")
def list_tickets(admin=Depends(current_admin), db: Session = Depends(get_db)):
    rows = (db.query(m.TicketLog).order_by(m.TicketLog.created_at.desc())
            .limit(100).all())
    return [{"id": t.id, "event": t.event, "user_email": t.user_email,
             "ok": t.ok, "status_code": t.status_code,
             "response_snippet": t.response_snippet, "payload": t.payload,
             "created_at": t.created_at.isoformat() if t.created_at else None}
            for t in rows]


# --- settings (PhishAwareness connection + escalation policy) -----------
class SettingsIn(BaseModel):
    pa_base_url: str | None = None
    pa_tenant_id: str | None = None
    pa_service_token: str | None = None
    onboarding_floor: float | None = None
    inperson_after_days: int | None = None
    # the administrator's own code - asked only when the connection changes (P10)
    code: str | None = Field(default=None, max_length=64)


def _connection_after(s, body: SettingsIn) -> dict:
    """The connection's stored values as `body` leaves them (a field not
    sent stays as it is)."""
    out = {"pa_base_url": s.pa_base_url, "pa_tenant_id": s.pa_tenant_id,
           "pa_service_token": s.pa_service_token}
    if body.pa_base_url is not None:
        u = body.pa_base_url.strip().rstrip("/")
        if u and not u.lower().startswith(("http://", "https://")):
            raise HTTPException(400, "pa_base_url must be an http(s) URL")
        out["pa_base_url"] = u or None
    if body.pa_tenant_id is not None:
        out["pa_tenant_id"] = body.pa_tenant_id.strip() or None
    if body.pa_service_token is not None:
        out["pa_service_token"] = body.pa_service_token.strip() or None
    return out


def _same_connection(a: pa.PAConn, b: pa.PAConn) -> bool:
    return (a.base_url, a.tenant_id, a.token) == (b.base_url, b.tenant_id, b.token)


@router.get("/settings")
def get_settings(admin=Depends(current_org_admin), db: Session = Depends(get_db)):
    rem.ensure_setting(db)
    conn = pa.resolve_conn(db)
    return {
        "pa_base_url": conn.base_url,
        "pa_tenant_id": conn.tenant_id,
        "pa_service_token_set": bool(conn.token),
        "onboarding_floor": rem.onboarding_floor(db),
        "inperson_after_days": rem.inperson_days(db),
    }


@router.put("/settings")
def update_settings(body: SettingsIn, request: Request, admin=Depends(current_org_admin),
                    db: Session = Depends(get_db)):
    """The PhishAwareness connection and the escalation policy. A change of
    the connection - its URL, organisation or service token, as the portal
    would then use it - needs the administrator's OWN code first, checked by
    the PhishAwareness the session came from (P10): admin sign-in goes where
    the connection points, so a session left open or stolen must not repoint
    it (6c review S1). An organisation administrator keeps the tenant their
    own organisation - another one, or none, would hand the portal to another
    organisation and sign theirs out (P14); a super administrator may set any."""
    s = rem.ensure_setting(db)
    new = _connection_after(s, body)
    after = pa.connection(new["pa_base_url"], new["pa_tenant_id"], new["pa_service_token"])
    if not _same_connection(after, pa.resolve_conn(db)):
        row, who = acting_org_admin(request, db)        # role and organisation as they are now
        own = who.get("tenant_id") or ""
        if who.get("role") != "super_admin" and after.tenant_id != own:
            raise HTTPException(403, NOT_YOUR_ORGANISATION.format(tenant=own))
        code = (body.code or "").strip()
        if not code:
            raise StepRefused(403, CONNECTION_CODE, "code_needed")
        _own_code(db, row, code, at="connection", employee=None, unavailable=CONNECTION_UNAVAILABLE)
        s = rem.ensure_setting(db)                      # read again: the answer took a while
    for field, value in new.items():
        if getattr(body, field) is not None:
            setattr(s, field, value)
    if body.onboarding_floor is not None:
        s.onboarding_floor = body.onboarding_floor
    if body.inperson_after_days is not None:
        s.inperson_after_days = body.inperson_after_days
    s.updated_at = datetime.now(timezone.utc)
    db.commit()
    return get_settings(admin, db)


@router.post("/settings/test")
def test_settings(admin=Depends(current_org_admin), db: Session = Depends(get_db)):
    return pa.test_connection(db)
