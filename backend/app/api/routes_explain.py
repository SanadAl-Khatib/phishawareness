"""How a score is calculated - the explanations (Phase 9c, area C: C2's endpoints, PLAN_PHASE9C_BUILD.md
section 8; decisions 29-32).

An organisation's: `/api/v1/tenants/{tenant_id}/...`, each with enforce_tenant:

- `GET /dashboard/employees/{employee_id}/explanation` - one person's score, live and step by step, on the
  trend's path (service.load_tenant_inputs for that person alone, then TenantScoringInputs.explain): as of
  now, every event counted, as a Recompute now would count and store them (N3253). Scoped like the person API
  (routes_dashboard.employee_detail): everyone who sees People; a person who left, or who is not the
  organisation's, 404; one outside a department viewer's department 403. With "live now" (`live_at`), the
  stored scores' "as of" (`scores_as_of`: when their events were read), and the Susceptibility Index's side:
  the campaigns they were only sent (D1; N3562). With `as_of_days`, one of WHAT_IF_DAYS (anything else 422):
  the same person that many days ahead with no new event - the what-if (C7; decision 32 (3); N3563).
- `GET /sim/runs/{run_id}/explanation` - each person of a local run: the HRS before the run, now, and now
  without it (N3254), the run's own score of them as a Recompute stores it (N3332), and the portal's floor
  when it holds the HRS now (N3643). The managers only, as every local run's route (decision 42); polled by
  the run's view (C6), so it authenticates with security.require_roles_quiet and a poll never keeps a session
  alive (SR-02). The run found by its id and the organisation together (sim_runs.find_run): another
  organisation's run, or a campaign that is not a local run, 404 (SR-05).
- `GET /scoring/model` - today's constants, read live from constants.py, each by its name there (N3350); the
  organisation's mode and alpha, read by their two columns alone - never its row, whose load decrypts its six
  secrets (SR-05); and Saad's learned values from the frozen scoring/learned.py (N3351). Any role of the
  organisation - wider than Settings' managers-only read of the mode and alpha (N3125).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import AfterValidator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api import explain_schemas as xs
from app.api import schemas as s
from app.api.security import CurrentUser, dept_filter_for, enforce_tenant, require_roles, require_roles_quiet
from app.api.sim_runs import find_run
from app.db import models as m
from app.db.base import get_db
from app.db.narrowed import of_tenant
from app.scoring import constants as C
from app.scoring import learned
from app.scoring.service import load_tenant_inputs, resolve_scoring_settings, scored_as

router = APIRouter(prefix="/api/v1/tenants/{tenant_id}", tags=["explain"])

# everyone who sees People - the person API's own roles (routes_dashboard._ANY_ROLE; the super admin always)
_ANY_ROLE = require_roles("org_admin", "operator", "dept_viewer")
# a local run's people: the managers (decision 42), never counting as activity - the run's view polls (SR-02)
_MANAGERS_QUIET = require_roles_quiet("org_admin", "operator")

# how many days ahead a person's score is offered for (C7): 0 is as of now
WHAT_IF_DAYS = (0, 30, 90, 180, 365)


def _offered(days: int) -> int:
    if days not in WHAT_IF_DAYS:
        raise ValueError(f"one of {', '.join(map(str, WHAT_IF_DAYS))}")
    return days


AsOfDays = Annotated[int, AfterValidator(_offered), Query(
    description="Days ahead of now, with no new event", json_schema_extra={"enum": list(WHAT_IF_DAYS)})]

NOT_FOUND = "employee not found"
OUTSIDE = "outside your department scope"


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --- one person ------------------------------------------------------------------------------------------
def _campaign_out(c, names: dict) -> xs.CampaignExplanationOut:
    """A campaign's explanation as the answer serves it - its steps and caps as objects (engine.Step and Cap
    are NamedTuples, which JSON would write as lists)."""
    return xs.CampaignExplanationOut(
        campaign_id=c.campaign_id, campaign_name=names.get(c.campaign_id, ""),
        effective_tier=c.effective_tier, vector=c.vector,
        steps=[xs.StepOut(**step._asdict()) for step in c.steps], cap=c.cap,
        caps=[xs.CapOut(**cap._asdict()) for cap in c.caps], report_rule=c.report_rule, cd=c.cd,
        tier_weight_hrs=c.tier_weight_hrs, tier_weight_si=c.tier_weight_si, r=c.r, age_days=c.age_days, w=c.w,
        rw=c.rw, share=c.share, r_si=c.r_si, rw_si=c.rw_si)


@router.get("/dashboard/employees/{employee_id}/explanation", response_model=xs.PersonExplanationOut,
            responses=s.refusals(401, 403, 404))
def person_explanation(tenant_id: str, employee_id: str, as_of_days: AsOfDays = 0,
                       db: Session = Depends(get_db), user: CurrentUser = Depends(_ANY_ROLE)):
    """One person's score as of now, step by step (C2; decision 29 (1)): the engine's own explanation of it
    (scoring/explanation.py), scoped like the person API. `as_of_days`: as of that many days from now
    instead, on the events there are today (C7) - read-only, as all of it."""
    enforce_tenant(user, tenant_id)
    # a person who left answers as one who does not exist, as the person API and their trend do (N1137)
    e = db.execute(select(m.Employee.id, m.Employee.department)
                   .where(m.Employee.tenant_id == tenant_id, m.Employee.id == employee_id,
                          m.Employee.active.is_(True))).first()
    if e is None:
        raise HTTPException(404, NOT_FOUND)
    dept = dept_filter_for(user)
    if dept and e.department != dept:
        raise HTTPException(403, OUTSIDE)
    live_at = _now()
    ex = load_tenant_inputs(db, tenant_id, [employee_id]).explain(employee_id,
                                                                  as_of=live_at + timedelta(days=as_of_days))
    if ex is None:                       # left between the two reads
        raise HTTPException(404, NOT_FOUND)
    ids = [c.campaign_id for c in (*ex.campaigns, *ex.ignored)]
    names = dict(db.execute(select(m.Campaign.id, m.Campaign.name)
                            .where(m.Campaign.tenant_id == tenant_id, m.Campaign.id.in_(ids))).all())
    stored = db.execute(select(func.max(m.EmployeeScoreRow.computed_at))
                        .where(m.EmployeeScoreRow.tenant_id == tenant_id,
                               m.EmployeeScoreRow.employee_id == employee_id)).scalar()
    # as the person API lists them: the highest risk first, then the newest, then by id (N3253)
    campaigns = sorted(ex.campaigns, key=lambda c: c.campaign_id)
    campaigns.sort(key=lambda c: (c.r, c.campaign_date), reverse=True)
    ignored = sorted(ex.ignored, key=lambda i: i.campaign_id)
    ignored.sort(key=lambda i: i.sent_at, reverse=True)                  # the latest sent first
    return xs.PersonExplanationOut(
        employee_id=employee_id, live_at=live_at, as_of_days=as_of_days, scores_as_of=stored,
        campaigns=[_campaign_out(c, names) for c in campaigns], sum_w=ex.sum_w,
        evidence_floor=ex.evidence_floor, average=ex.average, peak=ex.peak,
        peak_campaign_id=ex.peak_campaign_id, mode=ex.mode, alpha=ex.alpha, blend=ex.blend,
        risk_floor=ex.risk_floor, hrs=ex.hrs, band=ex.band, band_low=ex.band_low, band_high=ex.band_high,
        si=ex.si, org_risk=ex.org_risk,
        ignored=[xs.IgnoredOut(campaign_id=i.campaign_id, campaign_name=names.get(i.campaign_id, ""),
                               sent_at=i.sent_at, days_since_sent=i.days_since_sent, counts=i.counts,
                               age_days=i.age_days, w=i.w) for i in ignored],
        ignored_after_days=C.IGNORED_AFTER_DAYS, sum_w_si=ex.sum_w_si)


# --- a local run's people -----------------------------------------------------------------------------------
@router.get("/sim/runs/{run_id}/explanation", response_model=xs.RunExplanationOut,
            responses=s.refusals(401, 403, 404))
def run_explanation(tenant_id: str, run_id: str, db: Session = Depends(get_db),
                    user: CurrentUser = Depends(_MANAGERS_QUIET)):
    """Each person of a local run (C2, for C6): the HRS before the run, now, and now without it - one load of
    the run's people's inputs, scored three times (N3254) - and the run's own campaign score of them, of those
    same scores now. Someone it scores nothing for has no campaign score: their tier by the scores' own rule
    (scored_as; a local run's vector is its own, so no target is needed), depth and r 0. The floor is the one
    their own explanation names at this moment - the same call on the same load (N3643)."""
    enforce_tenant(user, tenant_id)
    campaign, run = find_run(db, tenant_id, run_id)
    t = m.CampaignTarget
    inputs = load_tenant_inputs(db, tenant_id, select(t.employee_id).where(of_tenant(t.tenant_id, tenant_id),
                                                                           t.campaign_id == campaign.id))
    without = inputs.without(campaign.id)
    now = _now()
    scores_now, campaign_scores = inputs.score(now)
    of_run = {eid: cs for eid, cs in campaign_scores if cs.campaign_id == campaign.id}
    scores_without, _ = without.score(now)
    started = run.sent_at
    # before the run: as of its send, the events until then - and never the run's own campaign
    scores_before = without.score(started, until=started)[0] if started is not None else {}
    people = []
    for e in sorted(inputs.employees, key=lambda e: (e.full_name, e.id)):    # the active only (N3113)
        before, current, apart = scores_before.get(e.id), scores_now[e.id], scores_without[e.id]
        own = of_run.get(e.id)
        people.append(xs.RunPersonScoreOut(
            employee_id=e.id, hrs_before=None if before is None else before.hrs,
            band_before=None if before is None else before.hrs_band, hrs_now=current.hrs,
            band_now=current.hrs_band, hrs_without_run=apart.hrs,
            run_share=round(current.hrs - apart.hrs, 1),
            tier=scored_as(campaign, None, e)[0] if own is None else own.tier,
            cd=0.0 if own is None else own.compromise_depth,
            r=0.0 if own is None else own.campaign_risk_severity,
            report_rule=None if own is None else own.report_rule,
            risk_floor=inputs.explain(e.id, as_of=now).risk_floor))
    return xs.RunExplanationOut(run_id=campaign.id, started_at=started, people=people)


# --- the scoring model -----------------------------------------------------------------------------------
def _a_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def constants_now() -> dict:
    """Today's constants, read from constants.py now - never a copy (N3350): each number and each table of
    numbers by its name there (a table's keys as text: TIER_SEVERITY's tiers "1", "2", "3"); BANDS as each
    band's lower bound by its name - band_for's own rule, which reads no upper bound. The names, the vectors
    and the events each vector reaches are words, not numbers: not served."""
    served: dict = {}
    for name, value in vars(C).items():
        if not name.isupper():
            continue
        if name == "BANDS":
            served[name] = {label: low for low, _high, label in value}
        elif _a_number(value):
            served[name] = value
        elif isinstance(value, dict) and value and all(_a_number(v) for v in value.values()):
            served[name] = {str(k): v for k, v in value.items()}
    return served


def _plain(values) -> dict:
    """A frozen mapping of learned.py as JSON takes it: plain dicts, keys as text."""
    return {str(k): _plain(v) if hasattr(v, "items") else v for k, v in values.items()}


@router.get("/scoring/model", response_model=xs.ScoringModelOut, responses=s.refusals(401, 403, 404))
def scoring_model(tenant_id: str, db: Session = Depends(get_db), user: CurrentUser = Depends(_ANY_ROLE)):
    """The scoring model as the organisation's scores use it (C2; decision 30 (1)): today's constants, its
    mode and alpha, and Saad's learned values."""
    enforce_tenant(user, tenant_id)
    # its two scoring settings by their columns alone (SR-05) - None: no such organisation
    row = db.execute(select(m.Tenant.hrs_aggregation, m.Tenant.hrs_blend_alpha)
                     .where(m.Tenant.id == tenant_id)).first()
    if row is None:
        raise HTTPException(404, "tenant not found")
    mode, alpha = resolve_scoring_settings(row)
    return xs.ScoringModelOut(
        constants=constants_now(), mode=mode, alpha=alpha,
        learned=xs.LearnedOut(source=learned.SOURCE, date=learned.DATE, units=learned.UNITS,
                              caveats=list(learned.CAVEATS), values=_plain(learned.VALUES)))
