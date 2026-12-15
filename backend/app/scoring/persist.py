"""Persist computed scores into the cache tables (idempotent per tenant)."""

from __future__ import annotations

from sqlalchemy import select

from app.db.models import CampaignScoreRow, EmployeeScoreRow, Tenant


def persist_scores(session, tenant_id: str, employee_scores, campaign_scores):
    """Replace the tenant's cached scores in one transaction.

    Overlapping recomputes are serialised on the tenant row (Postgres; SQLite
    already allows one writer at a time): otherwise each deletes only the
    rows it can see and both insert (audit H14). FOR NO KEY UPDATE, not FOR
    UPDATE: every insert that checks a foreign key to the tenant (webhooks,
    beacons, syncs) takes a KEY SHARE lock on that row and must not wait.
    The row is locked by its id alone, never loaded (F1, as FX60's
    upkeep._lock_organisation): loading it decrypts its secret columns, and
    one this server cannot read (another ENCRYPTION_KEY) kept the
    organisation's scores from being stored at all. No such tenant: raises
    (NoResultFound), as before. Any failure rolls the whole replacement back,
    so the previous scores stay in place (L7)."""
    try:
        session.execute(select(Tenant.id).where(Tenant.id == tenant_id)
                        .with_for_update(key_share=True)).scalar_one()
        session.query(CampaignScoreRow).filter_by(tenant_id=tenant_id).delete()
        session.query(EmployeeScoreRow).filter_by(tenant_id=tenant_id).delete()

        for emp_id, cs in campaign_scores:
            session.add(CampaignScoreRow(
                tenant_id=tenant_id, campaign_id=str(cs.campaign_id),
                employee_id=emp_id, compromise_depth=cs.compromise_depth,
                campaign_risk_severity=cs.campaign_risk_severity,
                campaign_risk_susceptibility=cs.campaign_risk_susceptibility,
                penetration_ratio=cs.penetration_ratio,
                reported=cs.reported, breached=cs.breached, reasons=cs.reasons,
            ))

        for emp_id, es in employee_scores.items():
            session.add(EmployeeScoreRow(
                tenant_id=tenant_id, employee_id=emp_id, hrs=es.hrs,
                hrs_band=es.hrs_band, susceptibility_index=es.susceptibility_index,
                org_risk=es.org_risk, campaigns_scored=es.campaigns_scored,
                campaigns_engaged=es.campaigns_engaged,      # of the same moment (N2926)
                summary=es.summary,
            ))
        session.commit()
    except Exception:
        session.rollback()
        raise
