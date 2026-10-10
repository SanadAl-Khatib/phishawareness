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

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import models as m
from app import remediation as rem
from app import sessions
from app.accounts import signup
from app.accounts.passwords import normalise
from app.config import settings
from app.db import get_db
from app.sanitize import safe_video_embed
from app.security import (
    BUSY,
    check_tab,
    clear_session_cookies,
    client_ip,
    csrf_value,
    current_employee,
    employee_session,
    from_this_page,
    hash_password,
    presented_token,
    quiet_employee,
    set_session_cookies,
    short_wait,
    staying_employee,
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
    """The session of a checked sign-in: the person's lock first, then the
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
        token, session = sessions.issue(db, sessions.EMPLOYEE, now.id, ip=client_ip(request),
                                        ua=request.headers.get("user-agent"))
    db.commit()                   # the lock is held: no wait (and the connection's back)
    return now, token, session


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response,
          db: Session = Depends(get_db)):
    """Signs an employee in: the session's token goes into the httpOnly
    cookie, never into the answer (app/security.py)."""
    email = body.email.strip().lower()
    user = (db.query(m.PortalUser)
            .filter(func.lower(m.PortalUser.email) == email).one_or_none())
    # an unknown email costs a password hash too, so timing doesn't reveal
    # who has an account (audit M14). Passwords set since Phase 5c are kept
    # in NFKC form (as in the backend); an account made before it still has
    # the password its creator typed.
    old = user is not None and user.confirmed_at is None
    stored = user.password_hash if user else _UNKNOWN_USER_HASH
    given = body.password if old else normalise(body.password)
    if not verify_password(given, stored) or not user:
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
    set_session_cookies(response, sessions.EMPLOYEE, token, session)
    return {"user": _me(db, user), "signed_in_until": as_utc(session.expires_at).isoformat()}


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
    except sessions.Ended:
        session = None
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


@router.post("/assignments/{assignment_id}/exam")
def submit_exam(assignment_id: str, body: ExamIn,
                user=Depends(current_employee), db: Session = Depends(get_db)):
    a = db.query(m.Assignment).filter_by(id=assignment_id, user_id=user.id).first()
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
            "requires_ack": p.requires_ack,
            "acknowledged": p.id in acked,
            "acknowledged_at": acked[p.id].isoformat() if p.id in acked else None,
        })
    return out


@router.post("/policies/{policy_id}/ack")
def ack_policy(policy_id: str, user=Depends(current_employee),
               db: Session = Depends(get_db)):
    p = db.query(m.Policy).filter_by(id=policy_id, active=True).first()
    if not p:
        raise HTTPException(404, "policy not found")
    existing = db.query(m.PolicyAck).filter_by(
        policy_id=policy_id, user_id=user.id).first()
    if not existing:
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
