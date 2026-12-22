"""
Dashboard read API - the five views, role-scoped - and Campaign alerts'
one change: the campaigns an account has seen there (Phase 8, N1404).

Access model:
  * super_admin / org_admin / operator : whole tenant
  * dept_viewer                        : restricted to their department

All aggregates are computed over the *visible* employee set so a
departmental viewer's summary, heatmap, and campaign stats only reflect
their own department - and the campaigns listed and counted are only
those that reached their department's people (N1139).
"""

from __future__ import annotations

from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from app.accounts import sessions
from app.api import schemas as s
from app.api import two_step
from app.api.security import (
    CurrentUser,
    dept_filter_for,
    enforce_tenant,
    require_roles,
    visible_campaign_filter,
    visible_employee_filter,
    visible_employee_ids,
)
from app.db import models as m
from app.db.base import get_db
from app.db.narrowed import of_tenant
from app.scoring import constants as C
from app.scoring.engine import band_for
from app.scoring.service import scored_as

router = APIRouter(prefix="/api/v1/tenants/{tenant_id}/dashboard", tags=["dashboard"])

_ANY_ROLE = require_roles("org_admin", "operator", "dept_viewer")


def _visible_employees(db: Session, tenant_id: str, user: CurrentUser):
    return db.query(m.Employee).filter(*visible_employee_filter(tenant_id, user)).all()


def _sl(e) -> str | None:
    return e.seniority_level.value if e.seniority_level and hasattr(
        e.seniority_level, "value") else e.seniority_level


# --- View 4: org summary -------------------------------------------------
@router.get("/summary")
def summary(tenant_id: str, db: Session = Depends(get_db),
            user: CurrentUser = Depends(_ANY_ROLE)):
    enforce_tenant(user, tenant_id)
    emps = _visible_employees(db, tenant_id, user)
    ids = {e.id for e in emps}
    scores = [r for r in db.query(m.EmployeeScoreRow).filter_by(tenant_id=tenant_id).all()
              if r.employee_id in ids]

    bands = {label: 0 for _, _, label in C.BANDS}
    hrs_vals, sus_vals = [], []
    for r in scores:
        bands[r.hrs_band] = bands.get(r.hrs_band, 0) + 1
        hrs_vals.append(r.hrs)
        sus_vals.append(r.susceptibility_index)

    # the people this viewer may see - the same as `employees` - with a breached submission among the saved
    # campaign scores, each once (N1126, review S-1): never a row each, never another department's people or
    # people who left
    cs = m.CampaignScoreRow
    breached = (db.query(func.count(distinct(cs.employee_id)))
                .filter(cs.tenant_id == tenant_id, cs.breached.is_(True),
                        cs.employee_id.in_(visible_employee_ids(tenant_id, user)))
                .scalar())
    # the campaigns this viewer is served, as `campaigns` lists them (N1139)
    n_campaigns = db.query(m.Campaign).filter(*visible_campaign_filter(tenant_id, user)).count()
    # when the events of the scores this answer counts were read (N1007; each store stamps its rows with its
    # read's moment, N3080): the newest of the same rows as `scored`, so a department viewer is told their
    # own department's; none counted, None
    newest = max((r.computed_at for r in scores), default=None)

    return {
        "employees": len(emps),
        "scored": len(scores),
        "scores_as_of": newest.isoformat() if newest else None,
        "campaigns": n_campaigns,
        "band_distribution": bands,
        "mean_hrs": round(sum(hrs_vals) / len(hrs_vals), 1) if hrs_vals else 0,
        "max_hrs": round(max(hrs_vals), 1) if hrs_vals else 0,
        "mean_susceptibility": round(sum(sus_vals) / len(sus_vals), 1) if sus_vals else 0,
        "employees_with_breached_submission": breached,
        "scope": {"department": dept_filter_for(user)},
    }


# --- View 2: department heatmap -----------------------------------------
@router.get("/departments")
def departments(tenant_id: str, db: Session = Depends(get_db),
                user: CurrentUser = Depends(_ANY_ROLE)):
    enforce_tenant(user, tenant_id)
    emps = _visible_employees(db, tenant_id, user)
    by_id = {e.id: e for e in emps}
    scores = [r for r in db.query(m.EmployeeScoreRow).filter_by(tenant_id=tenant_id).all()
              if r.employee_id in by_id]

    agg = defaultdict(lambda: {"count": 0, "hrs_sum": 0.0, "sus_sum": 0.0,
                               "worst_hrs": 0.0})
    for r in scores:
        dept = by_id[r.employee_id].department
        a = agg[dept]
        a["count"] += 1
        a["hrs_sum"] += r.hrs
        a["sus_sum"] += r.susceptibility_index
        a["worst_hrs"] = max(a["worst_hrs"], r.hrs)


    out = []
    for dept, a in sorted(agg.items()):
        mean_hrs = a["hrs_sum"] / a["count"] if a["count"] else 0
        out.append({
            "department": dept, "employees": a["count"],
            "mean_hrs": round(mean_hrs, 1), "band": band_for(mean_hrs),
            "mean_susceptibility": round(a["sus_sum"] / a["count"], 1) if a["count"] else 0,
            "worst_hrs": round(a["worst_hrs"], 1),
        })
    return out


# --- View 3: per-campaign aggregates ------------------------------------
def visible_figures(db: Session, tenant_id: str, user: CurrentUser,
                    campaign_ids: list[str] | None = None) -> dict[str, dict[str, int]]:
    """camp -> event type -> how many of the people the caller may see have
    such an event in it: the campaigns read's figures, and the figure a mark
    of Campaign alerts is held to - one count, one place (N1503). Counted in
    the database, one query however many campaigns and events there are
    (audit M7); `campaign_ids`: only those campaigns. Only the kinds this
    version knows (M3, N3010): another kind's row counts nowhere."""
    ev = m.InteractionEvent
    query = (db.query(ev.campaign_id, ev.event_type, func.count(distinct(ev.employee_id)))
             .filter(ev.tenant_id == tenant_id, m.known_event_kinds(),
                     ev.employee_id.in_(visible_employee_ids(tenant_id, user))))
    if campaign_ids is not None:
        query = query.filter(ev.campaign_id.in_(campaign_ids))
    people = defaultdict(dict)
    for cid, etype, n in query.group_by(ev.campaign_id, ev.event_type):
        people[cid][etype.value if hasattr(etype, "value") else etype] = n
    return people


@router.get("/campaigns")
def campaigns(tenant_id: str, db: Session = Depends(get_db),
              user: CurrentUser = Depends(_ANY_ROLE)):
    """Each campaign the caller is served, with its figures for the people
    they may see - and `seen`: how many of its submissions THIS account was
    shown in Campaign alerts (N1404), 0 when never; as stored, so it may be
    above `submitted` once people have left - and `department`: whose people
    its figures count, None for the whole organisation (N1511; a mark says
    it back)."""
    enforce_tenant(user, tenant_id)
    department = dept_filter_for(user)
    visible = visible_employee_ids(tenant_id, user)
    camps = db.query(m.Campaign).filter(*visible_campaign_filter(tenant_id, user)).all()

    # counted in the database, a fixed number of queries however many
    # campaigns and events there are (audit M7)
    people = visible_figures(db, tenant_id, user)    # camp -> etype -> distinct visible people
    sn = m.CampaignAlertsSeen
    seen = dict(db.query(sn.campaign_id, sn.seen).filter(sn.user_id == user.id, sn.tenant_id == tenant_id))

    cs = m.CampaignScoreRow
    depth_by_camp = defaultdict(list)
    for cid, depth in (db.query(cs.campaign_id, cs.compromise_depth)
                       .filter(cs.tenant_id == tenant_id, cs.employee_id.in_(visible))):
        depth_by_camp[cid].append(depth)

    ct = m.CampaignTarget
    targeted = dict(db.query(ct.campaign_id, func.count())
                    .filter(ct.tenant_id == tenant_id, ct.employee_id.in_(visible))
                    .group_by(ct.campaign_id))

    out = []
    for c in camps:
        stats = people.get(c.id, {})
        depths = depth_by_camp.get(c.id, [])
        vec = c.attack_vector.value if hasattr(c.attack_vector, "value") else c.attack_vector
        out.append({
            "campaign_id": c.id, "name": c.name, "tier": c.tier, "vector": vec,
            "created_at": c.created_at.isoformat() if c.created_at else None,
            "targets": targeted.get(c.id, 0),
            "opened": stats.get("opened", 0),
            "clicked": stats.get("clicked", 0),
            "submitted": stats.get("submitted", 0),
            "downloaded": stats.get("download", 0),
            "reported": stats.get("reported", 0),
            "mean_depth": round(sum(depths) / len(depths), 1) if depths else 0,
            "seen": seen.get(c.id, 0),
            "department": department,
        })
    out.sort(key=lambda x: x["created_at"] or "", reverse=True)
    return out


def _store_seen(db: Session, rows: list[dict]) -> None:
    """Insert or update, in one statement that never fails on the key - two
    tabs of one account at once included (the dialect switch of
    integrations/recipients._insert_targets, N1404's point 4)."""
    if db.get_bind().dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    new = insert(m.CampaignAlertsSeen.__table__).values(rows)
    db.execute(new.on_conflict_do_update(index_elements=["user_id", "campaign_id"],
                                         set_={"seen": new.excluded.seen}))


@router.post("/campaigns/seen", response_model=s.CampaignsSeen, responses=s.refusals(401, 403, 409, 503))
def campaigns_seen(tenant_id: str, body: s.CampaignsSeenIn, db: Session = Depends(get_db),
                   user: CurrentUser = Depends(_ANY_ROLE)):
    """Campaign alerts showed these campaigns, each with the `submitted`
    figure it showed: they are seen by this account (the user's answer
    N1404). For each, the smaller of the campaigns read's own figure for
    this account now (N1503) and the larger of what is stored and the figure
    shown is stored (`_seen_now`, N1513) - a submission that came after the
    alerts' read stays new, a mark from an older read lowers nothing, and
    nothing is stored above what is counted. A campaign named twice: the
    smaller of its figures. Only the campaigns this account is served
    (N1502): any other id is passed over in silence, and the answer is the
    same. The account's row first, then those campaigns FOR KEY SHARE (the
    house's order, N1655): two tabs of one account are stored one after the
    other, and a campaign deleted meanwhile is either waited for or found
    gone - never a foreign key error. Under that row the account is read
    again: gone - nothing; and only when what it is served NOW is the
    `department` the read gave (N1511) is anything stored, counted for what
    it is served now - a tab that read before a department change marks
    nothing after it (S-1, N1504). A busy database: 503, nothing stored. No
    audit row: an account's own reading state, as its last-seen time (N1658)."""
    enforce_tenant(user, tenant_id)
    shown: dict[str, int] = {}
    for one in body.campaigns:
        shown[one.campaign_id] = min(one.submitted, shown.get(one.campaign_id, one.submitted))
    if shown:
        with two_step.short_wait(db):
            sessions.lock_person(db, user.id)
            now_as = _as_served_now(db, user)
            if now_as is not None and dept_filter_for(now_as) == body.department:
                theirs = select(m.Campaign.id).where(*visible_campaign_filter(tenant_id, now_as),
                                                     m.Campaign.id.in_(list(shown)))
                served = db.execute(theirs.with_for_update(read=True, key_share=True)).scalars().all()
                if served:
                    now = visible_figures(db, tenant_id, now_as, list(served))
                    sn = m.CampaignAlertsSeen
                    had = dict(db.execute(select(sn.campaign_id, sn.seen).where(
                        sn.user_id == user.id, sn.campaign_id.in_(list(served)))).all())
                    _store_seen(db, [{"user_id": user.id, "campaign_id": cid, "tenant_id": tenant_id,
                                      "seen": _seen_now(now.get(cid, {}).get("submitted", 0),
                                                        had.get(cid, 0), shown[cid])}
                                     for cid in sorted(served)])
        db.commit()
    return {"status": "seen"}


def _seen_now(now: int, had: int, shown: int) -> int:
    """What a mark stores (N1513, replacing N1657 - review R-2): the smaller of the server's own figure now
    and the larger of what was stored and what the alerts showed. A mark from an older read lowers nothing a
    newer one marked; a submission that came after the alerts' read stays new; a figure that fell (people
    left) is brought down."""
    return min(now, max(had, shown))


def _as_served_now(db: Session, user: CurrentUser) -> CurrentUser | None:
    """Under the account's row: the account as the database holds it now - its role and department
    decide what it is served (N1511) - or None when it is gone. A change of its role or department
    (manage/users.update_user, N1504) holds that row first."""
    now = db.execute(select(m.User.role, m.User.department_scope).where(m.User.id == user.id)).first()
    if now is None:
        return None
    return CurrentUser({"sub": user.id, "email": user.email, "role": now.role.value,
                        "tenant_id": user.tenant_id, "dept": now.department_scope})


# --- View 1: employee list ----------------------------------------------
_EMP_SORT_KEYS = {
    "hrs": lambda r: r["hrs"],
    "org_risk": lambda r: r["org_risk"],
    "susceptibility": lambda r: r["susceptibility_index"],
    "campaigns": lambda r: r["campaigns_scored"],
    "name": lambda r: (r["full_name"] or "").lower(),
    "department": lambda r: ((r["department"] or "").lower(),
                             -r["hrs"]),
}


@router.get("/employees")
def employees(tenant_id: str, department: str | None = Query(None),
              band: str | None = Query(None),
              seniority: str | None = Query(None),
              q: str | None = Query(None, description="name/title search"),
              sort: str = Query("hrs"),
              order: str = Query("desc"),
              db: Session = Depends(get_db),
              user: CurrentUser = Depends(_ANY_ROLE)):
    enforce_tenant(user, tenant_id)
    if sort not in _EMP_SORT_KEYS:
        raise HTTPException(422, f"sort must be one of {sorted(_EMP_SORT_KEYS)}")
    if order not in ("asc", "desc"):
        raise HTTPException(422, "order must be 'asc' or 'desc'")
    emps = {e.id: e for e in _visible_employees(db, tenant_id, user)}
    rows = db.query(m.EmployeeScoreRow).filter_by(tenant_id=tenant_id).all()
    needle = (q or "").strip().lower()
    out = []
    for r in rows:
        e = emps.get(r.employee_id)
        if not e:
            continue
        if department and e.department != department:
            continue
        if band and r.hrs_band != band:
            continue
        if seniority and _sl(e) != seniority:
            continue
        if needle and needle not in (e.full_name or "").lower() \
                and needle not in (e.job_title or "").lower():
            continue
        out.append({
            "employee_id": r.employee_id, "full_name": e.full_name,
            "department": e.department, "job_title": e.job_title,
            "seniority_level": _sl(e), "hrs": r.hrs, "hrs_band": r.hrs_band,
            "susceptibility_index": r.susceptibility_index,
            "org_risk": r.org_risk, "campaigns_scored": r.campaigns_scored,
            "needs_inperson_awareness": bool(getattr(e, "needs_inperson_awareness", False)),
            "risk_floor": getattr(e, "risk_floor", None),
        })
    out.sort(key=_EMP_SORT_KEYS[sort], reverse=(order == "desc"))
    return out


# --- View 5: drill-down --------------------------------------------------
@router.get("/employees/{employee_id}")
def employee_detail(tenant_id: str, employee_id: str,
                    db: Session = Depends(get_db),
                    user: CurrentUser = Depends(_ANY_ROLE)):
    enforce_tenant(user, tenant_id)
    # a person who left answers as one who does not exist, as their trend does (N1137; audit M6)
    e = db.query(m.Employee).filter_by(tenant_id=tenant_id, id=employee_id, active=True).first()
    if not e:
        raise HTTPException(404, "employee not found")
    dept = dept_filter_for(user)
    if dept and e.department != dept:
        raise HTTPException(403, "outside your department scope")

    head = db.query(m.EmployeeScoreRow).filter_by(
        tenant_id=tenant_id, employee_id=employee_id).first()
    # this person's rows: the organisation a condition alone, never what SQLite searches by (N3661)
    cs, t = m.CampaignScoreRow, m.CampaignTarget
    camps = db.query(cs).filter(of_tenant(cs.tenant_id, tenant_id), cs.employee_id == employee_id).all()
    campaigns = {c.id: c for c in db.query(m.Campaign).filter_by(tenant_id=tenant_id).all()}
    targets = {row.campaign_id: row for row in db.query(t).filter(of_tenant(t.tenant_id, tenant_id),
                                                                  t.employee_id == employee_id)}

    def cv(c):
        camp = campaigns.get(c.campaign_id)
        # the tier and the vector the person is scored on - the effective tier, the concrete vector - by the
        # service's own rule (Phase 9c, C3: 9b served the campaign's, so a Tier 3 for someone with no manager
        # on file showed T3 weighed x1.3, and a synthetic "mixed" campaign showed "mixed")
        tier, vec = scored_as(camp, targets.get(c.campaign_id), e) if camp else (None, "")
        return {"campaign_id": c.campaign_id, "campaign_name": camp.name if camp else "",
                "tier": tier, "vector": vec,
                "compromise_depth": c.compromise_depth,
                "campaign_risk_severity": c.campaign_risk_severity,
                "campaign_risk_susceptibility": c.campaign_risk_susceptibility,
                "penetration_ratio": c.penetration_ratio, "reported": c.reported,
                "breached": c.breached, "reasons": c.reasons or []}

    campaign_rows = sorted([cv(c) for c in camps],
                           key=lambda x: x["campaign_risk_severity"], reverse=True)
    return {
        "employee_id": e.id, "full_name": e.full_name, "email": e.email,
        "department": e.department, "job_title": e.job_title,
        "seniority_level": _sl(e),
        "hrs": head.hrs if head else 0, "hrs_band": head.hrs_band if head else "Low",
        "susceptibility_index": head.susceptibility_index if head else 0,
        "org_risk": head.org_risk if head else 0,
        "summary": head.summary if head else "",
        "needs_inperson_awareness": bool(getattr(e, "needs_inperson_awareness", False)),
        "inperson_reason": getattr(e, "inperson_reason", None),
        "inperson_since": e.inperson_since.isoformat() if getattr(e, "inperson_since", None) else None,
        "risk_floor": getattr(e, "risk_floor", None),
        "campaigns": campaign_rows,
    }


# --- Trends: HRS over time -----------------------------------------------
# The engine is deterministic and takes an `as_of`, so a trend is just the
# same scoring evaluated at several past dates, each counting only the events
# that had happened by then (N4). Decay (180-day half-life) means older
# failures weigh less at each point, which is exactly the "improvement lowers
# the score" behaviour we want to show - no historical snapshot table
# required. The people are today's active roster, with today's baseline
# floors.
from datetime import datetime, timedelta, timezone  # noqa: E402

from app.scoring.service import load_tenant_inputs  # noqa: E402


def _trend_dates(weeks: int, step_days: int) -> list[datetime]:
    now = datetime.now(timezone.utc)
    n = max(2, min(weeks, 52))
    dates = [now - timedelta(days=step_days * i) for i in range(n)]
    return list(reversed(dates))          # oldest -> newest


@router.get("/trend")
def org_trend(tenant_id: str, weeks: int = Query(8, ge=2, le=52),
              step_days: int = Query(7, ge=1, le=30),
              db: Session = Depends(get_db),
              user: CurrentUser = Depends(_ANY_ROLE)):
    """Org-level HRS trend: mean HRS and High/Critical headcount per point.

    Respects the caller's visibility scope (a dept viewer sees only their
    department's trend)."""
    enforce_tenant(user, tenant_id)
    visible = {e.id for e in _visible_employees(db, tenant_id, user)}
    if not visible:
        return {"points": []}
    points = []
    # once, not once per point (H17), and only the people shown
    inputs = load_tenant_inputs(db, tenant_id, visible_employee_ids(tenant_id, user))
    for as_of in _trend_dates(weeks, step_days):
        emp_scores, _ = inputs.score(as_of, until=as_of)
        vals = [s.hrs for eid, s in emp_scores.items() if eid in visible]
        if not vals:
            points.append({"date": as_of.date().isoformat(), "mean_hrs": 0,
                           "high_or_critical": 0, "n": 0})
            continue
        hi = sum(1 for v in vals if v >= 50)
        points.append({
            "date": as_of.date().isoformat(),
            "mean_hrs": round(sum(vals) / len(vals), 1),
            "high_or_critical": hi, "n": len(vals),
        })
    return {"points": points}


@router.get("/employees/{employee_id}/trend")
def employee_trend(tenant_id: str, employee_id: str,
                   weeks: int = Query(8, ge=2, le=52),
                   step_days: int = Query(7, ge=1, le=30),
                   db: Session = Depends(get_db),
                   user: CurrentUser = Depends(_ANY_ROLE)):
    """Per-person HRS trend across the same date grid."""
    enforce_tenant(user, tenant_id)
    visible = {e.id for e in _visible_employees(db, tenant_id, user)}
    if employee_id not in visible:
        raise HTTPException(404, "employee not found in your scope")
    points = []
    # once, not once per point (H17), and only this person
    inputs = load_tenant_inputs(db, tenant_id, [employee_id])
    for as_of in _trend_dates(weeks, step_days):
        emp_scores, _ = inputs.score(as_of, until=as_of)
        s = emp_scores.get(employee_id)
        points.append({
            "date": as_of.date().isoformat(),
            "hrs": s.hrs if s else 0,
            "hrs_band": s.hrs_band if s else "Low",
            "susceptibility_index": s.susceptibility_index if s else 0,
        })
    return {"employee_id": employee_id, "points": points}
