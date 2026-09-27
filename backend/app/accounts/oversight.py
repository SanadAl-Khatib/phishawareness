"""The super administrator's visits are on the record (Phase 5b-1, Gate 1 Q1).

The super administrator may open any organisation's data (the console's
organisation picker). Each time they do, that organisation's own audit log
gets a row - at most once per WINDOW per organisation, so browsing does not
flood it. It is written by the server when the request is authenticated
(app/api/security.py get_current_user), so no client can skip it. (Phase 6:
once per session instead.)
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.db import models as m

OPENED = "super_admin_opened_organisation"
WINDOW = timedelta(minutes=30)


def note_opened(db: Session, account: m.User, tenant_id: str,
                now: datetime | None = None) -> bool:
    """Record that `account` (a super administrator) opened `tenant_id`, unless
    it already did within WINDOW; commits its own short transaction (it runs
    before the request's handler). True when a row was written."""
    if db.get(m.Tenant, tenant_id) is None:       # a made-up id: nothing to note
        return False
    now = now or datetime.now(timezone.utc)
    recent = (db.query(m.AuditLog.id)
              .filter(m.AuditLog.tenant_id == tenant_id, m.AuditLog.actor == account.email,
                      m.AuditLog.action == OPENED, m.AuditLog.created_at > now - WINDOW)
              .first())
    if recent is not None:
        return False
    db.add(m.AuditLog(tenant_id=tenant_id, actor=account.email, action=OPENED,
                      detail={"super_admin_id": account.id}, created_at=now))
    db.commit()
    return True
