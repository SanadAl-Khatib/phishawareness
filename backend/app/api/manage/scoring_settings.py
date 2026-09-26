"""Manage -> Settings: the tenant's scoring model override."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api import schemas as s
from app.api.manage.common import _ADMIN, _MANAGE, _audit
from app.api.security import CurrentUser, enforce_tenant
from app.config import settings
from app.db import models as m
from app.db.base import get_db
from app.scoring.service import resolve_scoring_settings

router = APIRouter()


# --- Scoring settings (Manage -> Settings) --------------------------------
# Lets an org tune the aggregation model (average / peak / blend) from the
# console instead of a redeploy. Stored on the tenant; NULL inherits the
# server default. Changing it does not rescore automatically - the console
# prompts a recompute so the effect is explicit and auditable.
@router.get("/settings", response_model=s.ScoringSettingsOut)
def get_scoring_settings(tenant_id: str, db: Session = Depends(get_db),
                         user: CurrentUser = Depends(_MANAGE)):
    """Effective scoring config + the server defaults it inherits. Operators
    and admins."""
    enforce_tenant(user, tenant_id)
    t = db.query(m.Tenant).filter_by(id=tenant_id).first()
    if t is None:
        raise HTTPException(404, "tenant not found")
    agg, alpha = resolve_scoring_settings(t)
    return s.ScoringSettingsOut(
        tenant_id=tenant_id,
        aggregation=agg,
        blend_alpha=alpha,
        aggregation_source="tenant" if t.hrs_aggregation else "default",
        alpha_source="tenant" if t.hrs_blend_alpha is not None else "default",
        default_aggregation=settings.HRS_AGGREGATION,
        default_blend_alpha=settings.HRS_BLEND_ALPHA,
    )


@router.patch("/settings", response_model=s.ScoringSettingsOut)
def update_scoring_settings(tenant_id: str, body: s.ScoringSettingsUpdate,
                            db: Session = Depends(get_db),
                            user: CurrentUser = Depends(_ADMIN)):
    """Set or clear the tenant's scoring override. Admins only. Fields left
    out are unchanged; passing null reverts a field to the server default.
    Recompute afterwards to apply the change to stored scores."""
    enforce_tenant(user, tenant_id)
    t = db.query(m.Tenant).filter_by(id=tenant_id).first()
    if t is None:
        raise HTTPException(404, "tenant not found")
    fields = body.model_dump(exclude_unset=True)
    if "aggregation" in fields:
        t.hrs_aggregation = fields["aggregation"]   # may be None -> inherit
    if "blend_alpha" in fields:
        t.hrs_blend_alpha = fields["blend_alpha"]
    _audit(db, tenant_id, user.email, "update_scoring_settings",
           {k: fields[k] for k in fields})
    db.commit()
    db.refresh(t)
    agg, alpha = resolve_scoring_settings(t)
    return s.ScoringSettingsOut(
        tenant_id=tenant_id,
        aggregation=agg,
        blend_alpha=alpha,
        aggregation_source="tenant" if t.hrs_aggregation else "default",
        alpha_source="tenant" if t.hrs_blend_alpha is not None else "default",
        default_aggregation=settings.HRS_AGGREGATION,
        default_blend_alpha=settings.HRS_BLEND_ALPHA,
    )
