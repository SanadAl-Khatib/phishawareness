"""Local runs - small simulations sent to the demo inbox (Phase 9c, area R: R1-R3 and R7-R9's run, draft,
approval, send, halt, complete, messages, open, report and trace - PLAN_PHASE9C_BUILD.md section 7).

An organisation's: `/api/v1/tenants/{tenant_id}/sim/...`, with enforce_tenant; the managers only (super admin,
org admin, operator), department viewers refused (decision 42). The trace and the run's explanation are
polled: they authenticate with security.require_roles_quiet, so a poll never keeps a session alive (SR-02).
Mounted by the shell (S4) with no route yet: R's batches add them here.
"""
from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/api/v1/tenants/{tenant_id}/sim", tags=["simulations"])
