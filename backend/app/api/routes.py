"""API routes: ingestion + recompute. The scores are read through routes_dashboard.py.

Endpoints
---------
POST /api/v1/seed/synthetic                     sample data (development, super admin)
POST /api/v1/tenants/{tid}/events               ingest a batch of events (JSON)
POST /api/v1/tenants/{tid}/events/csv           ingest events from a CSV upload
POST /api/v1/tenants/{tid}/recompute            recompute + cache all scores
POST /api/v1/tenants/{tid}/campaigns/{cid}/link  link a campaign to its GoPhish number
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api import schemas as s
from app.api.schemas import _FORBIDDEN_KEYS, EVENT_TYPES
from app.api.security import CurrentUser, enforce_tenant, require_roles, require_roles_or_scope
from app.api.sim_guards import not_a_local_run, refuse_link
from app.api.uploads import column_names, csv_rows
from app.config import settings
from app.db import models as m
from app.db.base import get_db
from app.integrations.recipients import MIXED_GOPHISH_ERROR, forget_rids, is_mixed
from app.scoring.persist import NEWER_STORED, persist_scores
from app.scoring.service import score_tenant_from_db
from app.synthetic import generate_dataset
from app.tenancy import lock_roster
from app.timeutil import as_utc

router = APIRouter(prefix="/api/v1")

# what scripts may do with a service token of the organisation (Phase 6a-1)
_EVENTS = require_roles_or_scope("events:write", "org_admin", "operator")
_RECOMPUTE = require_roles_or_scope("scores:recompute", "org_admin", "operator")
_LINK = require_roles_or_scope("campaigns:link", "org_admin", "operator")

# the columns of an events CSV
_EVENT_COLUMNS = ("campaign_id", "employee_id", "event_type", "value", "breached", "occurred_at")

def _audit(db: Session, tenant_id, actor, action, detail=None):
    db.add(m.AuditLog(tenant_id=tenant_id, actor=actor, action=action, detail=detail))


# --- seeding -------------------------------------------------------------
def _development_only() -> None:
    """Checked BEFORE authentication: outside development (an ALLOW-list:
    staging and anything else count as production) the route does not exist."""
    if not settings.is_development():
        raise HTTPException(404, "Not Found")


@router.post("/seed/synthetic", response_model=s.SeedResult)
def seed_synthetic(req: s.SeedRequest, _dev: None = Depends(_development_only),
                   user: CurrentUser = Depends(require_roles()),
                   db: Session = Depends(get_db)):
    """"Load sample data": a synthetic organisation (employees, campaigns,
    targets, events) - event metadata only, nothing is sent, cloned or
    captured - and NO logins (audit L8, decision F; the console's accounts
    come from setup and invitations). Development only, super administrator
    only (Gate 1 Q2)."""
    ds = generate_dataset(n_employees=req.n_employees,
                          n_campaigns=req.n_campaigns, seed=req.seed,
                          tenant_name=req.tenant_name)

    tenant = m.Tenant(name=ds.tenant_name)
    db.add(tenant)
    db.flush()

    id_map: dict[str, str] = {}
    for e in ds.employees:
        row = m.Employee(
            tenant_id=tenant.id, full_name=e.full_name, email=e.email,
            department=e.department, job_title=e.job_title,
            manager_email=e.manager_email, seniority_level=e.seniority_level,
        )
        db.add(row)
        db.flush()
        id_map[e.employee_id] = row.id

    camp_map: dict[str, str] = {}
    for c in ds.campaigns:
        row = m.Campaign(
            tenant_id=tenant.id, name=c.name, tier=c.tier,
            attack_vector=c.vector, status=m.CampaignStatus.completed,
            created_at=c.campaign_date,
        )
        db.add(row)
        db.flush()
        camp_map[c.campaign_id] = row.id
        # targets
        for eid in c.target_ids:
            vector, eff_tier = ds.assigned[(c.campaign_id, eid)]
            db.add(m.CampaignTarget(
                tenant_id=tenant.id, campaign_id=row.id,
                employee_id=id_map[eid], assigned_vector=vector,
                effective_tier=eff_tier))

    for ev in ds.events:
        db.add(m.InteractionEvent(
            tenant_id=tenant.id, campaign_id=camp_map[ev.campaign_id],
            employee_id=id_map[ev.employee_id], event_type=ev.event_type,
            value=ev.value, breached=ev.breached, occurred_at=ev.occurred_at))

    _audit(db, tenant.id, user.email, "seed_synthetic",
           {"employees": len(ds.employees), "campaigns": len(ds.campaigns)})
    db.commit()
    return s.SeedResult(tenant_id=tenant.id, tenant_name=ds.tenant_name,
                        employees=len(ds.employees),
                        campaigns=len(ds.campaigns), events=len(ds.events))


# --- ingestion -----------------------------------------------------------
def _takes_events(db: Session, tenant_id: str) -> set[str]:
    """The campaigns the events API and its CSV may add events to: the
    organisation's own, but no local run's - an event for one counts as
    rejected (Phase 9c, R7; N3124): a local run's events come only from the
    landing route, the beacon, the inbox's open and report, and the send."""
    return {r.id for r in db.query(m.Campaign.id).filter(m.Campaign.tenant_id == tenant_id,
                                                         not_a_local_run())}


def _stored(db: Session, tenant_id: str, store: Callable[[], s.IngestResult]) -> s.IngestResult:
    """An events batch stored: `store()` looks which campaigns and people are the organisation's, adds the
    events that name them, writes the audit row and commits. One of them deleted between its look and its
    INSERT fails the batch's foreign key (Phase 9c, F-c): all of it is undone, and it is asked again under
    the organisation's lock, which the delete of a campaign and of a person both take first - so whatever
    it finds then stays until its commit, and an event of the deleted one is rejected as one of an id never
    there (N3586). The first try takes no lock: a batch does not wait while scores are stored or a
    directory is synced."""
    try:
        return store()
    except IntegrityError:
        db.rollback()
        lock_roster(db, tenant_id)
        return store()


@router.post("/tenants/{tenant_id}/events", response_model=s.IngestResult)
def ingest_events(tenant_id: str, batch: s.EventBatchIn,
                  db: Session = Depends(get_db),
                  user: CurrentUser = Depends(_EVENTS)):
    enforce_tenant(user, tenant_id)
    # by its id alone, as Recompute checks it (F1; the rest of it: N2984)
    if not db.query(m.Tenant.id).filter_by(id=tenant_id).first():
        raise HTTPException(404, "tenant not found")

    def store() -> s.IngestResult:
        # Only accept references to THIS tenant's own campaigns/employees - never a local run's (Phase 9c, R7)
        valid_campaigns = _takes_events(db, tenant_id)
        valid_employees = {r.id for r in db.query(m.Employee.id).filter_by(tenant_id=tenant_id)}
        n = rejected = 0
        for ev in batch.events:
            if ev.campaign_id not in valid_campaigns or ev.employee_id not in valid_employees:
                rejected += 1
                continue
            db.add(m.InteractionEvent(
                tenant_id=tenant_id, campaign_id=ev.campaign_id,
                employee_id=ev.employee_id, event_type=ev.event_type,
                value=ev.value, breached=ev.breached,
                occurred_at=ev.occurred_at or datetime.now(timezone.utc),
                event_metadata=ev.event_metadata))
            n += 1
        _audit(db, tenant_id, user.email, "ingest_events", {"count": n, "rejected": rejected})
        db.commit()
        return s.IngestResult(ingested=n, rejected=rejected, tenant_id=tenant_id)
    return _stored(db, tenant_id, store)


@router.post("/tenants/{tenant_id}/events/csv", response_model=s.IngestResult)
async def ingest_events_csv(tenant_id: str, file: UploadFile = File(...),
                            db: Session = Depends(get_db),
                            user: CurrentUser = Depends(_EVENTS)):
    """CSV columns: campaign_id,employee_id,event_type,value,breached,occurred_at
    `value`, `breached`, `occurred_at` are optional. A column named exactly like
    a credential (password, pin, otp, token...) refuses the file; any other the
    import does not know, `user_password` too, is left out."""
    enforce_tenant(user, tenant_id)
    from app.api.uploads import read_upload_capped
    raw = (await read_upload_capped(file)).decode("utf-8-sig", errors="replace")
    # the database work runs in a worker thread: on SQLite it can wait for a
    # roster writer's lock, which must never block the event loop
    return await run_in_threadpool(_ingest_csv_rows, db, tenant_id, raw, user)


def _ingest_csv_rows(db, tenant_id: str, raw: str, user: CurrentUser) -> s.IngestResult:
    if not db.query(m.Tenant.id).filter_by(id=tenant_id).first():     # by its id alone (N2984)
        raise HTTPException(404, "tenant not found")
    header_lower = set(column_names(raw))
    bad = header_lower & _FORBIDDEN_KEYS
    if bad:
        raise HTTPException(400, f"credential-like columns not accepted: {sorted(bad)}")
    required = {"campaign_id", "employee_id", "event_type"}
    if not required <= header_lower:
        raise HTTPException(400, f"CSV missing required columns: {sorted(required - header_lower)}")

    def store() -> s.IngestResult:
        # Only accept references to THIS tenant's own campaigns/employees, so a
        # crafted CSV can't attach events to another tenant's rows - and never a
        # local run's (Phase 9c, R7)
        valid_campaigns = _takes_events(db, tenant_id)
        valid_employees = {r.id for r in db.query(m.Employee.id).filter_by(tenant_id=tenant_id)}

        ingested = rejected = 0
        # read again at each try, never kept: a list of the rows is many times the file's size (N3735)
        for row in csv_rows(raw, _EVENT_COLUMNS):
            try:
                et = (row.get("event_type") or "").strip()
                cid = (row.get("campaign_id") or "").strip()
                eid = (row.get("employee_id") or "").strip()
                if et not in EVENT_TYPES or cid not in valid_campaigns or eid not in valid_employees:
                    rejected += 1
                    continue
                val = row.get("value")
                br = (row.get("breached") or "").strip().lower()
                occ = (row.get("occurred_at") or "").strip()
                db.add(m.InteractionEvent(
                    tenant_id=tenant_id, campaign_id=cid, employee_id=eid, event_type=et,
                    value=float(val) if val not in (None, "") else None,
                    breached=(br in ("1", "true", "yes")) if br else None,
                    # converted here, inside the row's try: one that no UTC time stands for is this row's
                    occurred_at=as_utc(datetime.fromisoformat(occ)) if occ else datetime.now(timezone.utc),
                ))
                ingested += 1
            except (ValueError, KeyError, TypeError, OverflowError):
                rejected += 1
        _audit(db, tenant_id, user.email, "ingest_csv", {"ingested": ingested, "rejected": rejected})
        db.commit()
        return s.IngestResult(ingested=ingested, rejected=rejected, tenant_id=tenant_id)
    return _stored(db, tenant_id, store)


# --- scoring -------------------------------------------------------------
@router.post("/tenants/{tenant_id}/recompute")
def recompute(tenant_id: str, db: Session = Depends(get_db),
              user: CurrentUser = Depends(_RECOMPUTE)):
    enforce_tenant(user, tenant_id)
    # by its id alone (F1)
    if not db.query(m.Tenant.id).filter_by(id=tenant_id).first():
        raise HTTPException(404, "tenant not found")
    read_at = m._now()      # just before the read: its stamp, and what newer scores are judged by (N3080)
    emp_scores, camp_scores = score_tenant_from_db(db, tenant_id)
    newer = persist_scores(db, tenant_id, emp_scores, camp_scores, read_at=read_at)
    answer = {"tenant_id": tenant_id, "employees_scored": len(emp_scores),
              "campaign_scores": len(camp_scores)}
    if newer is not None:   # scores read after its read were stored first: they stay, and it says so
        answer.update(left=NEWER_STORED, newer_scores_at=newer.isoformat())
    return answer


@router.post("/tenants/{tenant_id}/campaigns/{campaign_id}/link")
def link_gophish_campaign(tenant_id: str, campaign_id: str,
                          req: s.LinkGoPhishRequest,
                          db: Session = Depends(get_db),
                          user: CurrentUser = Depends(_LINK)):
    """Associate a GoPhish campaign_id with a local campaign so inbound
    GoPhish webhook events can be mapped to it."""
    enforce_tenant(user, tenant_id)
    camp = db.query(m.Campaign).filter_by(tenant_id=tenant_id, id=campaign_id).first()
    if not camp:
        raise HTTPException(404, "campaign not found")
    refuse_link(db, camp)       # a local run is never linked, whatever the ref (Phase 9c, R7)
    if req.external_ref and is_mixed(camp.attack_vector):
        raise HTTPException(422, MIXED_GOPHISH_ERROR)
    if req.external_ref != camp.external_ref:
        from app.api.manage import check_gophish_link
        from app.api.manage.campaigns import hold_to_relink
        from app.integrations.gophish_sync import predates
        launched = check_gophish_link(db, tenant_id, req.external_ref)
        camp = hold_to_relink(db, tenant_id, campaign_id)
        if req.external_ref and is_mixed(camp.attack_vector):        # it may be by now
            raise HTTPException(422, MIXED_GOPHISH_ERROR)
        if req.external_ref != camp.external_ref:       # nor linked so by another request meanwhile
            forget_rids(db, camp.id)  # they belonged to the previously linked campaign
        if launched and not predates(db, camp, launched):
            camp.created_at = launched      # its age counts from GoPhish's launch (N3774, N3862)
    camp.external_ref = req.external_ref
    _audit(db, tenant_id, user.email, "link_gophish",
           {"campaign": campaign_id, "external_ref": req.external_ref})
    from app.api.manage.campaigns import write_or_gone
    write_or_gone(db, campaign_id)      # deleted meanwhile - GoPhish may just have been asked: its 404
    db.commit()
    return {"campaign_id": campaign_id, "external_ref": req.external_ref}
