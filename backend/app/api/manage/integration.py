"""Manage -> Integration: the tenant's webhook/beacon wiring, secret
rotation and inbound-event health."""

from __future__ import annotations

import secrets as _secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import String, and_, case, func, select, type_coerce, update
from sqlalchemy.orm import Session

from app.api import schemas as s
from app.api.manage.common import _ADMIN, _MANAGE, _audit, _require_tenant
from app.api.security import CurrentUser, enforce_tenant
from app.api.sim_guards import not_a_local_run
from app.config import settings
from app.db import models as m
from app.db.base import get_db

router = APIRouter()


def _secrets_set(db, tenant_id: str, *columns) -> tuple[bool, ...]:
    """Whether each of the organisation's secret `columns` holds a value -
    404 when there is no such organisation. Read from what the columns
    store, never decrypted (N3050, the second review's R1): loading the row
    decrypts every secret of it, and one this server cannot read (another
    ENCRYPTION_KEY) failed this screen - the very screen the portal's
    warning of an unreadable token sends the operator to for a new one. A
    secret not set is stored as NULL or "" (crypto.encrypt passes both
    through, and never encrypts an empty value); a set one as its
    ciphertext - one this server cannot read is a value set, which a rotate
    replaces."""
    flags = [and_(stored.is_not(None), stored != "")
             for stored in (type_coerce(column, String()) for column in columns)]
    row = db.execute(select(*flags).where(m.Tenant.id == tenant_id)).first()
    if row is None:
        raise HTTPException(404, "tenant not found")
    return tuple(bool(flag) for flag in row)


# --- Self-service integration config (Integration tab) -------------------
# Surfaces the per-tenant webhook + beacon wiring so an operator can connect
# GoPhish and the landing beacon without hand-editing server config. Secrets
# live on the Tenant row (write-only): status is shown as a boolean, and the
# raw value is returned exactly once, right after a rotate.
def _integration_config(db, tenant_id: str,
                        new_secret: str | None = None,
                        new_token: str | None = None) -> s.IntegrationConfigOut:
    t = m.Tenant
    webhook_set, ingest_set, portal_set = _secrets_set(
        db, tenant_id, t.webhook_secret, t.ingest_token, t.portal_service_token)
    base = settings.PUBLIC_BASE_URL.rstrip("/")
    return s.IntegrationConfigOut(
        tenant_id=tenant_id,
        webhook_url=f"{base}/api/v1/integrations/gophish/webhook?tenant_id={tenant_id}",
        beacon_url=f"{base}/api/v1/integrations/beacon/events?tenant_id={tenant_id}",
        webhook_secret_set=webhook_set,
        ingest_token_set=ingest_set,
        portal_service_token_set=portal_set,
        webhook_secret=new_secret,
        ingest_token=new_token,
    )


@router.get("/integration", response_model=s.IntegrationConfigOut)
def get_integration(tenant_id: str, db: Session = Depends(get_db),
                    user: CurrentUser = Depends(_MANAGE)):
    """Read the tenant's webhook + beacon URLs and secret status (never the
    secret values). Operators and admins."""
    enforce_tenant(user, tenant_id)
    return _integration_config(db, tenant_id)


@router.post("/integration/rotate", response_model=s.SecretRotateResult)
def rotate_integration_secret(tenant_id: str, body: s.SecretRotateRequest,
                              db: Session = Depends(get_db),
                              user: CurrentUser = Depends(_ADMIN)):
    """Generate a new webhook secret, beacon ingest token, or portal service
    token. The value is returned once here and stored write-only; it cannot
    be read back later. Admins only (rotating invalidates the old value
    immediately).

    The organisation is checked by its id and the value written by its id
    (N3050): the column's type encrypts it as it is bound, and nothing of
    the row is loaded or decrypted - so a secret this server cannot read
    (another ENCRYPTION_KEY) can be replaced here, and the rest of the row
    is left as it is."""
    enforce_tenant(user, tenant_id)
    _require_tenant(db, tenant_id)
    field = body.field  # already validated by SecretRotateRequest
    value = _secrets.token_urlsafe(32)
    db.execute(update(m.Tenant).where(m.Tenant.id == tenant_id).values({field: value})
               .execution_options(synchronize_session=False))
    _audit(db, tenant_id, user.email, "rotate_secret", {"field": field})
    db.commit()
    return s.SecretRotateResult(tenant_id=tenant_id, field=field, value=value)


# --- Integration health (Manage -> Integration) ---------------------------
# Proves connectivity from the console: how much real GoPhish/beacon traffic
# has landed, by source, and when. Metadata only - same events the scoring
# pipeline reads; nothing here exposes a credential.
@router.get("/integration/status", response_model=s.IntegrationStatusOut)
def integration_status(tenant_id: str, db: Session = Depends(get_db),
                       user: CurrentUser = Depends(_MANAGE)):
    """Live inbound-event health by source (gophish / beacon). Operators and
    admins."""
    enforce_tenant(user, tenant_id)
    webhook_set, ingest_set = _secrets_set(db, tenant_id, m.Tenant.webhook_secret, m.Tenant.ingest_token)

    from datetime import timedelta
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=24)

    # Counted in the database - one row per (source, event type) - instead
    # of loading every event the tenant ever received (audit M7); only the
    # kinds this version knows (M3, N3010): another kind's row counts nowhere.
    ev = m.InteractionEvent
    source = ev.event_metadata["source"].as_string()
    rows = (db.query(source, ev.event_type, func.count(), func.max(ev.occurred_at),
                     func.sum(case((ev.occurred_at >= cutoff, 1), else_=0)))
            .filter(ev.tenant_id == tenant_id, m.known_event_kinds())
            .group_by(source, ev.event_type))

    buckets: dict[str, dict] = {}
    overall_last = None
    for src, etype, total, last, h24 in rows:
        b = buckets.setdefault(src or "unknown",
                               {"total": 0, "h24": 0, "last": None, "types": {}})
        b["total"] += total
        b["h24"] += h24 or 0
        et = etype.value if hasattr(etype, "value") else str(etype)
        b["types"][et] = b["types"].get(et, 0) + total
        if last is not None:
            if b["last"] is None or last > b["last"]:
                b["last"] = last
            if overall_last is None or last > overall_last:
                overall_last = last

    # Always surface the two integration sources, even at zero, so the UI can
    # render a "no traffic yet" state instead of an empty list. Every event
    # received counts, row by row, GoPhish's sends among them (Phase 9c, D2);
    # anything else (the events API's and imported events, seeded/synthetic
    # ones, and a local run's own sends, landing page and inbox) came from
    # neither and is folded into a single "other" count - the panel is about
    # these two connections.
    sources = []
    for src in ("gophish", "beacon"):
        b = buckets.get(src, {"total": 0, "h24": 0, "last": None, "types": {}})
        sources.append(s.SourceHealth(
            source=src, total_events=b["total"], events_24h=b["h24"],
            last_event_at=b["last"], event_types=b["types"]))
    other_events = sum(b["total"] for src, b in buckets.items()
                       if src not in ("gophish", "beacon"))

    # a local run is never linked to GoPhish: not one of the campaigns that could be (N3609)
    total_campaigns = db.query(m.Campaign).filter_by(tenant_id=tenant_id).filter(not_a_local_run()).count()
    linked = db.query(m.Campaign).filter(
        m.Campaign.tenant_id == tenant_id,
        m.Campaign.external_ref.isnot(None),
        m.Campaign.external_ref != "",
    ).count()

    return s.IntegrationStatusOut(
        tenant_id=tenant_id,
        webhook_secret_set=webhook_set,
        ingest_token_set=ingest_set,
        linked_campaigns=linked,
        total_campaigns=total_campaigns,
        sources=sources,
        other_events=other_events,
        last_event_at=overall_last,
    )
