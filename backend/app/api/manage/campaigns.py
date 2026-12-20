"""Manage -> Campaigns: campaign records (metadata that may link to a
GoPhish campaign via `external_ref`)."""

from __future__ import annotations

from collections.abc import Sequence

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import ColumnElement, func
from sqlalchemy.orm import Session

from app.api import schemas as s
from app.api.manage.common import _ANY, _MANAGE, _audit, _require_tenant, _vec
from app.api.manage.gophish import check_gophish_link
from app.api.security import (
    CurrentUser,
    dept_filter_for,
    enforce_tenant,
    visible_campaign_filter,
    visible_employee_ids,
)
from app.api.sim_guards import refuse_edit
from app.db import models as m
from app.db.base import get_db
from app.integrations.recipients import (
    MIXED_GOPHISH_ERROR,
    MIXED_GOPHISH_NOTICE,
    forget_rids,
    is_mixed,
)

router = APIRouter()


def _counts_by_campaign(db, model, tenant_id: str, people=None, *,
                        where: Sequence[ColumnElement[bool]] = ()) -> dict[str, int]:
    """The organisation's rows of `model` per campaign: {campaign id: how many} - of `people` only when
    given, and only the rows that meet every condition of `where`. The conditions are keyword-only (the
    second review's R4): after the optional `people`, one given on its own was taken for the people."""
    q = db.query(model.campaign_id, func.count()).filter(model.tenant_id == tenant_id, *where)
    if people is not None:
        q = q.filter(model.employee_id.in_(people))
    return dict(q.group_by(model.campaign_id))


def _campaign_out(db, c, targets: int | None = None, events: int | None = None) -> s.CampaignOut:
    if targets is None:
        targets = db.query(m.CampaignTarget).filter_by(campaign_id=c.id).count()
    if events is None:      # of the kinds this version knows (M3, N3010), as the list counts them
        events = (db.query(m.InteractionEvent).filter_by(campaign_id=c.id)
                  .filter(m.known_event_kinds()).count())
    return s.CampaignOut(
        id=c.id, name=c.name, tier=c.tier, attack_vector=_vec(c.attack_vector),
        status=_vec(c.status), scheduled_at=c.scheduled_at,
        external_ref=c.external_ref, created_at=c.created_at,
        targets=targets, events=events,
        # linked to GoPhish before "mixed" was refused for real campaigns
        notice=MIXED_GOPHISH_NOTICE if c.external_ref and is_mixed(c.attack_vector) else None,
    )


@router.get("/campaigns", response_model=list[s.CampaignOut])
def list_campaigns(tenant_id: str, db: Session = Depends(get_db),
                   user: CurrentUser = Depends(_ANY)):
    enforce_tenant(user, tenant_id)
    _require_tenant(db, tenant_id)
    # a departmental viewer is listed only the campaigns that reached their people (N1139)
    camps = (db.query(m.Campaign).filter(*visible_campaign_filter(tenant_id, user))
             .order_by(m.Campaign.created_at.desc()).all())
    # two grouped counts for the whole list, not two per campaign (audit M7);
    # a departmental viewer's cover only the people they may see
    people = visible_employee_ids(tenant_id, user) if dept_filter_for(user) else None
    targets = _counts_by_campaign(db, m.CampaignTarget, tenant_id, people)
    # the events of the kinds this version knows (M3, N3010): another kind's row counts nowhere
    events = _counts_by_campaign(db, m.InteractionEvent, tenant_id, people, where=(m.known_event_kinds(),))
    return [_campaign_out(db, c, targets.get(c.id, 0), events.get(c.id, 0)) for c in camps]


@router.post("/campaigns", response_model=s.CampaignOut, status_code=201)
def create_campaign(tenant_id: str, body: s.CampaignCreate,
                    db: Session = Depends(get_db), user: CurrentUser = Depends(_MANAGE)):
    enforce_tenant(user, tenant_id)
    _require_tenant(db, tenant_id)
    if body.external_ref and is_mixed(body.attack_vector):
        raise HTTPException(422, MIXED_GOPHISH_ERROR)
    check_gophish_link(db, tenant_id, body.external_ref)
    c = m.Campaign(
        tenant_id=tenant_id, name=body.name, tier=body.tier,
        attack_vector=m.AttackVector(body.attack_vector),
        status=m.CampaignStatus(body.status),
        scheduled_at=body.scheduled_at, external_ref=body.external_ref,
    )
    db.add(c)
    _audit(db, tenant_id, user.email, "create_campaign", {"name": body.name})
    db.commit()
    db.refresh(c)
    return _campaign_out(db, c)


@router.patch("/campaigns/{campaign_id}", response_model=s.CampaignOut)
def update_campaign(tenant_id: str, campaign_id: str, body: s.CampaignUpdate,
                    db: Session = Depends(get_db), user: CurrentUser = Depends(_MANAGE)):
    enforce_tenant(user, tenant_id)
    c = db.query(m.Campaign).filter_by(tenant_id=tenant_id, id=campaign_id).first()
    if not c:
        raise HTTPException(404, "campaign not found")
    # a local run (Phase 9c, R7): no GoPhish link - not even "" - and its status, tier and vector its own
    refuse_edit(db, c, status=body.status, tier=body.tier, vector=body.attack_vector,
                external_ref=body.external_ref)
    linked = body.external_ref if body.external_ref is not None else c.external_ref
    vector = body.attack_vector if body.attack_vector is not None else c.attack_vector
    if linked and is_mixed(vector):
        raise HTTPException(422, MIXED_GOPHISH_ERROR)
    if body.external_ref is not None and body.external_ref != c.external_ref:
        check_gophish_link(db, tenant_id, body.external_ref)
    if body.name is not None:
        c.name = body.name
    if body.tier is not None:
        c.tier = body.tier
    if body.attack_vector is not None:
        c.attack_vector = m.AttackVector(body.attack_vector)
    if body.status is not None:
        c.status = m.CampaignStatus(body.status)
    if body.scheduled_at is not None:
        c.scheduled_at = body.scheduled_at
    if body.external_ref is not None and body.external_ref != c.external_ref:
        c.external_ref = body.external_ref
        forget_rids(db, c.id)     # they belonged to the previously linked campaign
    _audit(db, tenant_id, user.email, "update_campaign", {"id": campaign_id})
    db.commit()
    db.refresh(c)
    return _campaign_out(db, c)


@router.delete("/campaigns/{campaign_id}")
def delete_campaign(tenant_id: str, campaign_id: str,
                    db: Session = Depends(get_db), user: CurrentUser = Depends(_MANAGE)):
    enforce_tenant(user, tenant_id)
    c = db.query(m.Campaign).filter_by(tenant_id=tenant_id, id=campaign_id).first()
    if not c:
        raise HTTPException(404, "campaign not found")
    # remove dependent rows, then the campaign - a local run's row, drafts and messages go with it in this
    # same step, by the database's cascades (Phase 9c, R7; decision 43 (1))
    db.query(m.InteractionEvent).filter_by(tenant_id=tenant_id, campaign_id=campaign_id).delete()
    db.query(m.CampaignTarget).filter_by(tenant_id=tenant_id, campaign_id=campaign_id).delete()
    db.query(m.CampaignScoreRow).filter_by(tenant_id=tenant_id, campaign_id=campaign_id).delete()
    db.delete(c)
    _audit(db, tenant_id, user.email, "delete_campaign", {"id": campaign_id})
    db.commit()
    return {"deleted": campaign_id, "note": "run recompute to refresh employee scores"}
