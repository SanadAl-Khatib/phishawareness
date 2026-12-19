"""The AI provider - the super administrator's screen for the install's Claude key (Phase 9c, area K: K3-K4's
status and save, K7's Test and Sample draft - PLAN_PHASE9C_BUILD.md sections 5.3, 5.6).

Install-wide, as Organisations is (routes_organisations.py): `/api/v1/ai-provider`, super admin only - never
in api/manage/, whose one router is an organisation's (`/api/v1/tenants/{tenant_id}/manage`, TR-21, N3117).
Its audit rows are install-wide (tenant_id NULL) and go through api/manage/common.py's `_audit`. Mounted by
the shell (S4) with no route yet: K's batches add them here.
"""
from __future__ import annotations

from fastapi import APIRouter

from app.api.security import require_roles

router = APIRouter(prefix="/api/v1/ai-provider", tags=["ai-provider"])

_SUPER_ADMIN = require_roles()        # super_admin only
