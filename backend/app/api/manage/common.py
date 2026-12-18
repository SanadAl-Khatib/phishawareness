"""Shared pieces of the Manage API: role gates, the audit helper and
tenant checks used by every Manage module."""

from __future__ import annotations

from fastapi import HTTPException

from app.api.security import require_roles
from app.db import models as m

_MANAGE = require_roles("org_admin", "operator")
_ADMIN = require_roles("org_admin")
_ANY = require_roles("org_admin", "operator", "dept_viewer")


def _audit(db, tenant_id, actor, action, detail=None):
    db.add(m.AuditLog(tenant_id=tenant_id, actor=actor, action=action, detail=detail))


def _require_tenant(db, tenant_id):
    """404 unless the organisation exists - checked by its id alone (N2984, as
    Recompute's F1 check): loading its row decrypts its secret columns, and
    one this server cannot read (another ENCRYPTION_KEY) failed every Manage
    module for that organisation."""
    if not db.query(m.Tenant.id).filter_by(id=tenant_id).first():
        raise HTTPException(404, "tenant not found")


def _vec(v):
    return v.value if hasattr(v, "value") else v


def _allowed_host(url: str, tenant) -> None:
    """Integration URLs a tenant admin types may only name hosts the operator
    allows - otherwise they probe the operator's network (audit H8)."""
    from app.integrations.outbound import HostNotAllowed, check_url
    try:
        check_url(url, tenant)
    except HostNotAllowed as e:
        raise HTTPException(400, str(e)) from e
