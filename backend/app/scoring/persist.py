"""Persist computed scores into the cache tables (idempotent per tenant) - never older scores over newer ones
(the read-moment rule, N3080)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from sqlalchemy import func, select, update

from app.db import models as m
from app.db.models import Campaign, CampaignScoreRow, Employee, EmployeeScoreRow, Tenant
from app.logging_config import get_logger
from app.timeutil import as_utc

log = get_logger(__name__)

# what a writer that left the stored scores says of them: the nightly step's row of the night,
# Recompute's answer
NEWER_STORED = "newer scores were stored after its read"


def _lock(session, tenant_id: str) -> None:
    """The organisation's lock until the transaction ends, as tenancy.lock_roster takes it. Postgres: its row
    FOR NO KEY UPDATE, not FOR UPDATE - every insert that checks a foreign key to the tenant (webhooks,
    beacons, syncs) takes a KEY SHARE lock on that row and must not wait. SQLite has no row locks and a SELECT
    takes none - a FOR UPDATE is not even written there: a no-op UPDATE of its name takes the database's write
    lock now, before the look at the stored scores (N3080), as the nightly step's lock does
    (upkeep._lock_organisation). By its id alone, never loaded (F1, as FX60's): loading the row decrypts its
    secret columns, and one this server cannot read (another ENCRYPTION_KEY) kept the organisation's scores
    from being stored at all. No such tenant: NoResultFound."""
    if session.get_bind().dialect.name == "sqlite":
        session.execute(update(Tenant).where(Tenant.id == tenant_id).values(name=Tenant.name)
                        .execution_options(synchronize_session=False))
    session.execute(select(Tenant.id).where(Tenant.id == tenant_id)
                    .with_for_update(key_share=True)).scalar_one()


def _newer(session, tenant_id: str, read_at: datetime) -> datetime | None:
    """When the organisation's stored scores were read - their newest stamp - if that is later than
    `read_at`: they are newer than the scores of that read. None: none stored, or older (or of the same
    moment of the clock: two reads it cannot tell apart - the later store replaces the other's, as before the
    rule). Under the organisation's lock.
    Bounded by the present (the second review's T2): a stamp later than now is no newer read but a clock
    that was moved forward and back - or another host's clock ahead -, and would keep every store out until
    the clock caught up with it (the nightly step's every night, Recompute's, the floor write's). It counts
    as older: they are replaced as usual, and said - a WARNING naming the organisation, the stamp and the
    present, never a secret; the new rows carry the new read's moment, so it is said once."""
    e = EmployeeScoreRow
    newest = session.execute(select(func.max(e.computed_at)).where(e.tenant_id == tenant_id)).scalar()
    if newest is None:
        return None
    now = m._now()
    if newest > now:
        log.warning("scoring: the stored scores of organisation %s are stamped %s, later than the present "
                    "(%s) - has the clock moved back? They count as older: replaced as usual", tenant_id,
                    newest.isoformat(), now.isoformat())
        return None
    return newest if newest > read_at else None


def _ids(session, model, tenant_id: str) -> set[str]:
    """The ids of the organisation's rows of `model` (Campaign, Employee) that are there now."""
    return set(session.scalars(select(model.id).where(model.tenant_id == tenant_id)))


def persist_scores(session, tenant_id: str, employee_scores, campaign_scores, *, read_at: datetime,
                   record: Callable[[datetime | None], object] | None = None) -> datetime | None:
    """Replace the tenant's cached scores in one transaction - unless newer ones are stored.

    `read_at`: when the writer began to read the events these scores were worked out from - models._now()
    just before its read (the read-moment rule, N3080 - the second review's S1, T3): every stored row's
    computed_at is stamped with it, so the Overview's "Scores as of" says when the events were read. Under
    the organisation's lock (_lock), the stored scores are LEFT as they are when they were read later than
    `read_at` (_newer): another writer - a Recompute, the portal's floor write, the nightly step - read after
    this one, and what it stored stays whichever of the two came to store last. Their stamp is answered;
    None when these scores were stored. Either way the transaction ends with a commit - never a rollback,
    which would expire what the caller has loaded (the floor write's organisation row, its secrets deferred:
    a read of it after a rollback loads it whole - the second review's R3).

    `record(newer)`: the caller's row of the store (the nightly step's row of the night), made under the
    lock from the outcome - None, or the newer scores' stamp - and added in the same transaction: there only
    if what it says was done.

    A campaign, or a person, deleted since the read has no row to refer to: its scores are left out, and
    everyone else's stored (Phase 9c, F-c; before it the store failed their foreign key). What stands then is
    what a store that ended just before the delete would have left - the others' HRS as read (N3587). Asked
    under the lock, which both deletes take first, so none can go before this commit.

    Overlapping recomputes are serialised on the tenant row: otherwise each deletes only the rows it can see
    and both insert (audit H14). Any failure rolls the whole replacement back, so the previous scores stay in
    place (L7)."""
    read_at = as_utc(read_at)
    try:
        _lock(session, tenant_id)
        newer = _newer(session, tenant_id, read_at)
        if record is not None:
            session.add(record(newer))
        if newer is None:
            session.query(CampaignScoreRow).filter_by(tenant_id=tenant_id).delete()
            session.query(EmployeeScoreRow).filter_by(tenant_id=tenant_id).delete()

            campaigns = _ids(session, Campaign, tenant_id)
            people = _ids(session, Employee, tenant_id)
            for emp_id, cs in campaign_scores:
                if str(cs.campaign_id) not in campaigns or emp_id not in people:
                    continue
                session.add(CampaignScoreRow(
                    tenant_id=tenant_id, campaign_id=str(cs.campaign_id),
                    employee_id=emp_id, compromise_depth=cs.compromise_depth,
                    campaign_risk_severity=cs.campaign_risk_severity,
                    campaign_risk_susceptibility=cs.campaign_risk_susceptibility,
                    penetration_ratio=cs.penetration_ratio,
                    reported=cs.reported, breached=cs.breached, reasons=cs.reasons,
                    computed_at=read_at,
                ))

            for emp_id, es in employee_scores.items():
                if emp_id not in people:
                    continue
                session.add(EmployeeScoreRow(
                    tenant_id=tenant_id, employee_id=emp_id, hrs=es.hrs,
                    hrs_band=es.hrs_band, susceptibility_index=es.susceptibility_index,
                    org_risk=es.org_risk, campaigns_scored=es.campaigns_scored,
                    campaigns_engaged=es.campaigns_engaged,      # of the same moment (N2926)
                    summary=es.summary, computed_at=read_at,
                ))
        session.commit()
    except Exception:
        session.rollback()
        raise
    return newer
