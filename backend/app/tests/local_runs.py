"""Area R's test helpers (Phase 9c - PLAN_PHASE9C_BUILD.md section 7): an organisation as a local run needs it
(ticked by the super admin on the AI provider screen, with a company profile), its made-up people, a signed-in
console account of a role, and the counts of what a create leaves behind. R's own module (2.3: accounts.py is
nobody's to edit); every database is the test's own fresh_db file."""
from __future__ import annotations

from itertools import count

from fastapi.testclient import TestClient
from sqlalchemy import func

import app.db.base as base
from app.db import models as m
from app.main import app
from app.tests.accounts import login, make_user

TICKED_BY = "super.admin@accounts.test"
_n = count(1)


def runs_path(tenant_id: str, rest: str = "") -> str:
    return f"/api/v1/tenants/{tenant_id}/sim/runs{rest}"


def organisation(name: str = "Acme", *, ticked: bool = True, profile: bool = True) -> str:
    """A new organisation - ticked and with a company profile unless told otherwise. Its id."""
    with base.SessionLocal() as s:
        tenant = m.Tenant(name=name)
        s.add(tenant)
        s.flush()
        if ticked:
            s.add(m.AIProviderTenant(tenant_id=tenant.id, ticked_by=TICKED_BY))
        if profile:
            s.add(m.CompanyProfile(tenant_id=tenant.id, org_name=f"{name} Trading", industry="Retail",
                                   sending_domain=f"{name.lower()}.example", locale="en"))
        s.commit()
        return tenant.id


def person(tenant_id: str, full_name: str | None = None, *, department: str = "Finance",
           email: str | None = None, active: bool = True, manager_email: str | None = None) -> str:
    """A person of the organisation's roster - on a reserved domain unless `email` says otherwise. Their
    id."""
    n = next(_n)
    with base.SessionLocal() as s:
        employee = m.Employee(tenant_id=tenant_id, full_name=full_name or f"Person {n}",
                              email=email or f"person{n}@acme.example", department=department,
                              job_title="Clerk", active=active, manager_email=manager_email)
        s.add(employee)
        s.commit()
        return employee.id


def per_run_cap(cap: int) -> None:
    """The AI provider's saved cap of people per run (its one row, as K's save writes it)."""
    with base.SessionLocal() as s:
        row = s.get(m.AIProvider, m.AI_PROVIDER_ROW)
        if row is None:
            s.add(m.AIProvider(id=m.AI_PROVIDER_ROW, per_run_cap=cap))
        else:
            row.per_run_cap = cap
        s.commit()


def signed_in(tenant_id: str | None, role: str = "operator", **kw) -> tuple[dict, dict]:
    """A console account of `role` (in `tenant_id`; None for the super admin), signed in through the real
    routes with its two steps: (its Authorization header, the account)."""
    account = make_user(tenant_id, role, **kw)
    return {"Authorization": f"Bearer {login(TestClient(app), account)}"}, account


def made() -> dict:
    """What creates leave behind, in the whole database: campaigns, local runs, targets, create audit rows."""
    with base.SessionLocal() as s:
        return {"campaigns": s.query(func.count(m.Campaign.id)).scalar(),
                "runs": s.query(func.count(m.SimRun.campaign_id)).scalar(),
                "targets": s.query(func.count(m.CampaignTarget.id)).scalar(),
                "audit": s.query(func.count(m.AuditLog.id)).filter_by(action="create_sim_run").scalar()}


NOTHING = {"campaigns": 0, "runs": 0, "targets": 0, "audit": 0}
