"""Area R's test helpers (Phase 9c - PLAN_PHASE9C_BUILD.md section 7): an organisation as a local run needs it
(ticked by the super admin on the AI provider screen, with a company profile), its made-up people, a signed-in
console account of a role, and the counts of what a create leaves behind; a run made, its drafts written as R2
stores them (R2's endpoint is a later batch), its send and its messages (R3); and what a read costs
(`reads`). R's own module (2.3: accounts.py is nobody's to edit); every database is the test's own fresh_db
file."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from itertools import count

from fastapi.testclient import TestClient
from sqlalchemy import event, func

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


# --- a run's drafts and its send (R3; R2's draft endpoint is a later batch, so a test writes the row) ------
T_DRAFTS = datetime(2026, 12, 19, 9, 0, tzinfo=timezone.utc)
APPROVED_BY = "approver@accounts.test"

# a draft's content as K5's output gate stores it - the gated fields of 5.4's schema (red_flags optional)
CONTENT = {"subject": "Your December payslip is ready", "sender_role": "Payroll Team", "greeting": "Hello,",
           "paragraphs": ["Your payslip for December is ready to view.",
                          "Please check your details before Friday."],
           "button_label": "View payslip", "sign_off": "Kind regards,",
           "red_flags": ["A request to sign in from an email", "A deadline that rushes you"]}


# drafts approved under an earlier output gate (F-b, item 4; the eighth check's probes): today's strips the
# addresses of the first, and refuses the second, whose subject it empties
EARLIER = {**CONTENT, "paragraphs": ["Write to it-desk (at) acme-payroll . net before Friday.",
                                     "Or visit https://evil.example.com/login today.", "Thank you."]}
EMPTIED = {**CONTENT, "subject": "https://evil.example.com/login"}


def make_run(client, tenant_id: str, auth: dict, people: list[str], *, tier: int = 2,
             vector: str = "credential_harvest", name: str = "Spring check") -> dict:
    """A new local run of picked people through R1's route: its `Run`."""
    r = client.post(runs_path(tenant_id), headers=auth,
                    json={"name": name, "tier": tier, "vector": vector, "employee_ids": people})
    assert r.status_code == 201, r.text
    return r.json()


def draft(run_id: str, kind: str = "main", *, status: str = "approved", provider: str = "simulated",
          tier: int | None = None, vector: str | None = None, content: dict | None = CONTENT,
          at: datetime | None = None, **kw) -> str:
    """A draft of the run as R2 stores one (an ai_drafts row): of `kind`, for the run's own tier - 2 for the
    Tier 2 draft - and its vector unless told otherwise, made `at` (by default each later than the one
    before), approved unless told otherwise. Its id."""
    n = next(_n)
    with base.SessionLocal() as s:
        campaign = s.get(m.Campaign, run_id)
        made_at = at or T_DRAFTS + timedelta(minutes=n)
        approved = status == "approved"
        row = m.AIDraft(
            tenant_id=campaign.tenant_id, campaign_id=run_id, kind=m.DraftKind(kind),
            tier=tier if tier is not None else 2 if kind == "tier2_fallback" else campaign.tier,
            vector=m.AttackVector(vector) if vector else campaign.attack_vector,
            provider=m.DraftProvider(provider), status=m.DraftStatus(status),
            content=None if content is None else dict(content), created_at=made_at, created_by=TICKED_BY,
            approved_at=made_at + timedelta(seconds=30) if approved else None,
            approved_by=APPROVED_BY if approved else None, **kw)
        s.add(row)
        s.commit()
        return row.id


def send(client, tenant_id: str, run_id: str, auth: dict, *, authorized=True, **body):
    """POST .../sim/runs/{id}/send with the authorised tick (or the value given) - and `drafts`, when given:
    the approved drafts the sender's page showed (F-b)."""
    return client.post(runs_path(tenant_id, f"/{run_id}/send"), headers=auth,
                       json={"authorized": authorized, **body})


def sent_run(client, tenant_id: str, auth: dict, people: list[str], **kw) -> dict:
    """A run made, its draft of each kind approved (the Tier 2 one only in a Tier 3 run) and sent: its
    `Run`."""
    run = make_run(client, tenant_id, auth, people, **kw)
    draft(run["id"])
    if run["tier"] == 3:
        draft(run["id"], "tier2_fallback")
    r = send(client, tenant_id, run["id"], auth)
    assert r.status_code == 200, r.text
    return r.json()


def messages(run_id: str) -> dict[str, dict]:
    """The run's sim_messages rows, by person: each row's columns."""
    with base.SessionLocal() as s:
        return {row.employee_id: {c.name: getattr(row, c.name) for c in m.SimMessage.__table__.columns}
                for row in s.query(m.SimMessage).filter_by(campaign_id=run_id)}


# --- what a read costs (chat 72: the fourteenth check's backend-2) ------------------------------------------
def reads(act) -> list[tuple[str, int]]:
    """Every statement that `act` - one GET, answered 200 - sends, in order, each with how many rows it
    returns (asked again after it, as the driver was given it; a write returns none and is not asked again).
    Its first call is made and thrown away: a session's activity may be written once."""
    assert act().status_code == 200
    seen = []

    def before(conn, cursor, statement, parameters, context, executemany):
        seen.append((statement, parameters))

    event.listen(base.engine, "before_cursor_execute", before)
    try:
        assert act().status_code == 200
    finally:
        event.remove(base.engine, "before_cursor_execute", before)
    with base.engine.connect() as c:
        return [(q, len(c.exec_driver_sql(q, values).fetchall()) if q.startswith("SELECT") else 0)
                for q, values in seen]
