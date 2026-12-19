"""Local runs - small simulations sent to the demo inbox (Phase 9c, area R: R1-R3 and R7-R9's run, draft,
approval, send, halt, complete, messages, open, report and trace - PLAN_PHASE9C_BUILD.md section 7).

An organisation's: `/api/v1/tenants/{tenant_id}/sim/...`, with enforce_tenant; the managers only (super admin,
org admin, operator), department viewers refused (decision 42). The trace and the run's explanation are
polled: they authenticate with security.require_roles_quiet, so a poll never keeps a session alive (SR-02).

R1 - the run and its audience (decisions 5, 20, 39, 42, 47; SR-05): POST /sim/runs makes a run only for an
organisation the super admin ticked on the AI provider screen (`ai_provider_tenants`) that has a company
profile, of `credential_harvest` or `link_only`, for one department's active people or for picked people -
each the organisation's own (one query by organisation), active and on a reserved domain - 1 to min(the
saved per-run cap, MAX_PEOPLE) of them. It makes the campaign (no GoPhish link, status draft), its sim_runs
row, one target a person carrying our own rid, and an audit row. A refusal makes nothing. GET /sim/runs
lists the organisation's runs, GET /sim/runs/{id} answers one - found by its id and the organisation
together (find_run) - and GET /sim/context answers what the run's form needs: the tick, the newest company
profile and the events. No answer carries a rid.

R3's link (N3110): a message's only link is message_link(rid) - `<base>/sim/l?rid=<rid>`, our own landing
page on this PC. The base, landing_base(), is SIM_LANDING_BASE when it is http://127.0.0.1:<port> or
http://[::1]:<port>, else http://127.0.0.1:8000 - never localhost (the console's cookies' host, SR-06) and
never PUBLIC_BASE_URL; a value not taken is said once, never quoted (design call N3200).
"""
from __future__ import annotations

import re
import secrets
import threading
from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api import schemas as s
from app.api import sim_schemas as ss
from app.api.manage.common import _audit, _require_tenant
from app.api.security import CurrentUser, enforce_tenant, require_roles
from app.config import settings
from app.db import models as m
from app.db.base import get_db
from app.integrations.recipients import effective_tier
from app.logging_config import get_logger

log = get_logger(__name__)

router = APIRouter(prefix="/api/v1/tenants/{tenant_id}/sim", tags=["simulations"])

# decision 42 (1): the roles that may launch a GoPhish campaign today - organisation administrators and
# operators, and the super administrator (require_roles' own); a department viewer gets 403 on every /sim/
# route
_MANAGERS = require_roles("org_admin", "operator")

MAX_PEOPLE = 10            # people in a run at most, whatever cap is saved (decisions 5, 7; N3106's ceiling)
RESERVED_DOMAINS = (".example", ".test", ".invalid", ".localhost")    # RFC 2606 / 6761: no real mailbox
RID_BYTES = 16             # secrets.token_urlsafe(16): 22 characters, about 128 bits (decision 20 (1))
# the traced link's base (N3110): this PC's own address and a port 1-65535, as written - nothing after it
LANDING_DEFAULT = "http://127.0.0.1:8000"
LANDING_FORM = re.compile(r"http://(?:127\.0\.0\.1|\[::1\]):[1-9][0-9]{0,4}")
LANDING_NOT_TAKEN = ("SIM_LANDING_BASE is not http://127.0.0.1:<port> or http://[::1]:<port>, so it is not "
                     "used: a local run's links point at http://127.0.0.1:8000, this PC's own API")

NOT_TICKED = ("The super administrator has not allowed this organisation to draft with Claude (the AI "
              "provider screen), so it cannot have a local run. Nothing was made.")
NO_PROFILE = ("This organisation has no company profile, so there is nothing to write a draft from (the "
              "demo seed writes one). Nothing was made.")
NOT_OURS = "Someone picked is not on this organisation's roster. Nothing was made."
LEFT = "A run takes active people only, and these have left: {names}. Nothing was made."
OFF_THE_RESERVED_DOMAINS = ("A local run reaches made-up people only - every address must be on a reserved "
                            "domain (.example, .test, .invalid or .localhost), and these are not: {names}. "
                            "Nothing was made.")
TOO_MANY = "A run takes at most {cap} people, and {n} were picked. Nothing was made."
DEPARTMENT_TOO_BIG = ("The department has {n} active people, and a run takes at most {cap} - pick people "
                      "instead. Nothing was made.")
DEPARTMENT_EMPTY = "The department has no active people on this organisation's roster. Nothing was made."
RUN_NOT_FOUND = "run not found"

_READ_REFUSALS = s.refusals(401, 403, 404)
_CREATE_REFUSALS = {
    **s.refusals(401, 403, 404),
    409: {"model": s.ErrorOut,
          "description": "The organisation cannot have a local run: the super administrator has not ticked "
                         "it on the AI provider screen, or it has no company profile. Nothing was made."},
    422: {"description": "A body of the wrong shape (FastAPI's list - a vector other than "
                         "credential_harvest or link_only among them, or both audiences, or neither) - or a "
                         "sentence (`detail`): someone picked not on the organisation's roster (naming "
                         "nothing of them), someone who left, an address off the reserved domains, more "
                         "people than the cap, or a department with no active people. Nothing was made."},
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _value(v) -> str:
    return v.value if hasattr(v, "value") else v


def landing_base_of(value: str) -> str | None:
    """`value` when it is one of the two bases a local run's link may have - http://127.0.0.1:<port> or
    http://[::1]:<port>, the port 1-65535 as written (no leading zero) and nothing after it - else None."""
    if LANDING_FORM.fullmatch(value) and int(value.rsplit(":", 1)[1]) <= 65535:
        return value
    return None


_landing_lock = threading.Lock()
_landing_said = False         # whether a base not taken has been said in this process


def landing_base() -> str:
    """The base of every local run's link: SIM_LANDING_BASE when landing_base_of() takes it; unset or empty,
    LANDING_DEFAULT; any other value LANDING_DEFAULT too, said once as a WARNING - never its value, which may
    hold a user and a password (N3200)."""
    global _landing_said
    value = settings.SIM_LANDING_BASE
    if not value:
        return LANDING_DEFAULT
    if landing_base_of(value) is not None:
        return value
    with _landing_lock:
        if not _landing_said:
            _landing_said = True
            log.warning(LANDING_NOT_TAKEN)
    return LANDING_DEFAULT


def message_link(rid: str) -> str:
    """A person's traced link - the only link of their message (R3): our landing page with their target's
    rid, one query value whatever it holds."""
    return f"{landing_base()}/sim/l?rid={quote(rid, safe='')}"


def is_reserved_address(address: str) -> bool:
    """A made-up person's address (SR-05): the text after its last "@", lower-cased, ends with one of
    RESERVED_DOMAINS - and there is exactly one "@", with something before it (a second "@" is refused, so
    no reading of the address finds another domain)."""
    local, _, domain = address.rpartition("@")
    if not local or "@" in local:          # no "@" at all leaves `local` empty too
        return False
    return domain.lower().endswith(RESERVED_DOMAINS)


def people_cap(db: Session) -> int:
    """How many people a run may take: the AI provider's saved cap (its one row; the default 10 without
    one), never more than MAX_PEOPLE. Its column alone - the row's key is never read."""
    saved = db.execute(select(m.AIProvider.per_run_cap)
                       .where(m.AIProvider.id == m.AI_PROVIDER_ROW)).scalar_one_or_none()
    return min(MAX_PEOPLE if saved is None else saved, MAX_PEOPLE)


def is_ticked(db: Session, tenant_id: str) -> bool:
    """Did the super administrator allow this organisation to draft with Claude (decision 5)?"""
    return db.execute(select(m.AIProviderTenant.tenant_id)
                      .where(m.AIProviderTenant.tenant_id == tenant_id)).first() is not None


def newest_profile(db: Session, tenant_id: str):
    """The organisation's company profile - its newest row when it has several (`company_profiles.tenant_id`
    is not unique; TR-02, CP-09) - as the four fields a run reads: org_name, industry, locale,
    sending_domain. Never `key_contacts` (K5's never-list). None: no profile."""
    p = m.CompanyProfile
    return db.execute(select(p.org_name, p.industry, p.locale, p.sending_domain)
                      .where(p.tenant_id == tenant_id)
                      .order_by(p.created_at.desc(), p.id.desc()).limit(1)).first()


def find_run(db: Session, tenant_id: str, run_id: str) -> tuple[m.Campaign, m.SimRun]:
    """A local run of the organisation in the path - its campaign and its sim_runs row - by its id AND the
    organisation, in one query: another organisation's run, or a campaign that is not a local run, is 404
    (SR-05)."""
    c, r = m.Campaign, m.SimRun
    found = (db.query(c, r).join(r, r.campaign_id == c.id)
             .filter(r.campaign_id == run_id, r.tenant_id == tenant_id, c.tenant_id == tenant_id).first())
    if found is None:
        raise HTTPException(404, RUN_NOT_FOUND)
    return found[0], found[1]


def _names(people) -> str:
    return ", ".join(e.full_name for e in people)


def _audience(db: Session, tenant_id: str, body: ss.RunCreate) -> list[m.Employee]:
    """The run's people, every guard of R1's audience checked: the organisation's own, active, on a reserved
    domain, 1 to people_cap() of them. Refused (422) with a sentence; a picked id that is not the
    organisation's is named nowhere (SR-05)."""
    cap = people_cap(db)
    e = m.Employee
    if body.employee_ids is not None:
        if len(body.employee_ids) > cap:
            raise HTTPException(422, TOO_MANY.format(cap=cap, n=len(body.employee_ids)))
        found = {p.id: p for p in db.query(e).filter(e.tenant_id == tenant_id, e.id.in_(body.employee_ids))}
        if len(found) != len(body.employee_ids):
            raise HTTPException(422, NOT_OURS)
        people = [found[i] for i in body.employee_ids]
        left = [p for p in people if not p.active]
        if left:
            raise HTTPException(422, LEFT.format(names=_names(left)))
    else:
        mine = (e.tenant_id == tenant_id, e.department == body.department, e.active.is_(True))
        n = db.query(func.count(e.id)).filter(*mine).scalar()
        if n == 0:
            raise HTTPException(422, DEPARTMENT_EMPTY)
        if n > cap:
            raise HTTPException(422, DEPARTMENT_TOO_BIG.format(n=n, cap=cap))
        people = db.query(e).filter(*mine).order_by(e.full_name, e.id).all()
    off = [p for p in people if not is_reserved_address(p.email)]
    if off:
        raise HTTPException(422, OFF_THE_RESERVED_DOMAINS.format(names=_names(off)))
    return people


def _run_out(db: Session, campaign: m.Campaign, run: m.SimRun) -> ss.RunOut:
    """The plan's `Run`: its people by name (each with their department now and their target's tier); its
    drafts and the kept drafts on offer are empty until R2."""
    t, e = m.CampaignTarget, m.Employee
    people = (db.query(t.employee_id, e.full_name, e.department, t.effective_tier)
              .join(e, e.id == t.employee_id)
              .filter(t.tenant_id == campaign.tenant_id, t.campaign_id == campaign.id,
                      e.tenant_id == campaign.tenant_id)
              .order_by(e.full_name, e.id).all())
    return ss.RunOut(
        id=campaign.id, name=campaign.name, tier=campaign.tier, vector=_value(campaign.attack_vector),
        status=_value(campaign.status), department=run.department,
        people=[ss.RunPersonOut(employee_id=p.employee_id, full_name=p.full_name, department=p.department,
                                effective_tier=p.effective_tier) for p in people],
        created_at=run.created_at, created_by=run.created_by, sent_at=run.sent_at, sent_by=run.sent_by,
        halted_at=run.halted_at, halted_by=run.halted_by, completed_at=run.completed_at,
        completed_by=run.completed_by, drafting_since=run.drafting_since, drafts=[], kept=[])


@router.post("/runs", response_model=ss.RunOut, status_code=201, responses=_CREATE_REFUSALS)
def create_run(tenant_id: str, body: ss.RunCreate, db: Session = Depends(get_db),
               user: CurrentUser = Depends(_MANAGERS)):
    """A new local run (R1) - its campaign, its sim_runs row, one target a person and the audit row."""
    enforce_tenant(user, tenant_id)
    _require_tenant(db, tenant_id)
    if not is_ticked(db, tenant_id):
        raise HTTPException(409, NOT_TICKED)
    if newest_profile(db, tenant_id) is None:
        raise HTTPException(409, NO_PROFILE)
    people = _audience(db, tenant_id, body)
    now = _now()
    vector = m.AttackVector(body.vector)
    campaign = m.Campaign(tenant_id=tenant_id, name=body.name, tier=body.tier, attack_vector=vector,
                          status=m.CampaignStatus.draft, external_ref=None, created_at=now)
    db.add(campaign)
    db.flush()
    run = m.SimRun(campaign_id=campaign.id, tenant_id=tenant_id, department=body.department,
                   created_at=now, created_by=user.email)
    db.add(run)
    db.add_all(m.CampaignTarget(tenant_id=tenant_id, campaign_id=campaign.id, employee_id=p.id,
                                assigned_vector=vector, effective_tier=effective_tier(body.tier, p),
                                gophish_rid=secrets.token_urlsafe(RID_BYTES)) for p in people)
    _audit(db, tenant_id, user.email, "create_sim_run",
           {"run": campaign.id, "name": body.name, "tier": body.tier, "vector": body.vector,
            "department": body.department, "people": sorted(p.id for p in people)})
    db.commit()
    return _run_out(db, campaign, run)


@router.get("/runs", response_model=list[ss.RunRowOut], responses=_READ_REFUSALS)
def list_runs(tenant_id: str, db: Session = Depends(get_db), user: CurrentUser = Depends(_MANAGERS)):
    """The organisation's local runs, the newest first - two queries, whatever their number (audit M7)."""
    enforce_tenant(user, tenant_id)
    _require_tenant(db, tenant_id)
    c, r, t = m.Campaign, m.SimRun, m.CampaignTarget
    people = dict(db.query(t.campaign_id, func.count(t.id)).join(r, r.campaign_id == t.campaign_id)
                  .filter(r.tenant_id == tenant_id, t.tenant_id == tenant_id).group_by(t.campaign_id))
    rows = (db.query(c, r).join(r, r.campaign_id == c.id)
            .filter(r.tenant_id == tenant_id, c.tenant_id == tenant_id)
            .order_by(r.created_at.desc(), c.id.desc()).all())
    return [ss.RunRowOut(id=camp.id, name=camp.name, tier=camp.tier, vector=_value(camp.attack_vector),
                         status=_value(camp.status), people=people.get(camp.id, 0),
                         created_at=run.created_at, sent_at=run.sent_at) for camp, run in rows]


@router.get("/runs/{run_id}", response_model=ss.RunOut, responses=_READ_REFUSALS)
def get_run(tenant_id: str, run_id: str, db: Session = Depends(get_db),
            user: CurrentUser = Depends(_MANAGERS)):
    """One local run (`Run`, as the create answered it)."""
    enforce_tenant(user, tenant_id)
    campaign, run = find_run(db, tenant_id, run_id)
    return _run_out(db, campaign, run)


def _newest_first(events) -> list:
    """The events by date, the newest first and the undated last, then by title and id - sorted here, so the
    order is the same on every engine (Postgres sorts NULLs first in a DESC; N3198)."""
    dated = sorted((e for e in events if e.event_date is not None), key=lambda e: (e.title, e.id))
    dated.sort(key=lambda e: e.event_date, reverse=True)
    undated = sorted((e for e in events if e.event_date is None), key=lambda e: (e.title, e.id))
    return dated + undated


@router.get("/context", response_model=ss.ContextOut, responses=_READ_REFUSALS)
def run_context(tenant_id: str, db: Session = Depends(get_db), user: CurrentUser = Depends(_MANAGERS)):
    """What the run's form needs (BD-16, TR-02): whether the super admin ticked the organisation, its newest
    company profile and its events - nothing else of them."""
    enforce_tenant(user, tenant_id)
    _require_tenant(db, tenant_id)
    profile = newest_profile(db, tenant_id)
    ev = m.CompanyEvent
    events = db.execute(select(ev.id, ev.title, ev.event_date).where(ev.tenant_id == tenant_id)).all()
    return ss.ContextOut(
        ticked=is_ticked(db, tenant_id),
        profile=None if profile is None else ss.ContextProfileOut(
            org_name=profile.org_name, industry=profile.industry, locale=profile.locale,
            sending_domain=profile.sending_domain),
        events=[ss.ContextEventOut(id=e.id, title=e.title, event_date=e.event_date)
                for e in _newest_first(events)])
