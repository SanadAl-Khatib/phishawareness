"""How a score is calculated - the explanations (Phase 9c, area C: C2's endpoints, PLAN_PHASE9C_BUILD.md
section 8; decisions 29-32).

An organisation's: `/api/v1/tenants/{tenant_id}/...` - a person's explanation under the dashboard's path
(`/dashboard/employees/{employee_id}/explanation`), a run's (`/sim/runs/{run_id}/explanation`, polled: it
authenticates with security.require_roles_quiet, SR-02) and the scoring model (`/scoring/model`). Mounted by
the shell (S4) with no route yet: C's batches add them here.
"""
from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/api/v1/tenants/{tenant_id}", tags=["explain"])
