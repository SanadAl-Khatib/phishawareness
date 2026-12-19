"""The AI provider - the super administrator's screen for the install's Claude key (Phase 9c, area K: K3-K4's
status and save, K7's Test and Sample draft - PLAN_PHASE9C_BUILD.md sections 5.3, 5.6).

Install-wide, as Organisations is (routes_organisations.py): `/api/v1/ai-provider`, super admin only - never
in api/manage/, whose one router is an organisation's (`/api/v1/tenants/{tenant_id}/manage`, TR-21, N3117).
Its audit rows are install-wide (tenant_id NULL) and go through api/manage/common.py's `_audit`. Every
request is the console's: a session past its second step, a state change by cookie with the session's CSRF
value (security._authenticate).

The status (GET) never decrypts the key: whether it is set is read from what its column stores
(`type_coerce`, as Manage -> Integration's secrets - integration._secrets_set, N3050), every other field
from the row's own columns - so the screen opens while the key cannot be read with this server's
ENCRYPTION_KEY - and the organisations ticked by their id and name alone (loading a Tenant row decrypts its
six secrets, N2984).
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import String, and_, func, select, type_coerce
from sqlalchemy.orm import Session

from app.ai import breaker, provider
from app.api import ai_schemas as a
from app.api.security import CurrentUser, require_roles
from app.db import models as m
from app.db.base import get_db

router = APIRouter(prefix="/api/v1/ai-provider", tags=["ai-provider"])

_SUPER_ADMIN = require_roles()        # super_admin only


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _status(db: Session) -> a.AIProviderOut:
    """The install's AI provider as its screen shows it, read now (N3108's UTC day for today's counts).
    No row yet: no key, the defaults, nobody."""
    p = m.AIProvider
    stored = type_coerce(p.api_key, String())                  # what the column holds - never decrypted
    row = db.execute(select(
        and_(stored.is_not(None), stored != "").label("key_set"), p.provider, p.key_set_at, p.key_set_by,
        p.model, p.per_run_cap, p.daily_draft_cap, p.daily_cost_cap_cents, p.last_test_at, p.last_test_ok,
        p.last_test_ms, p.last_test_model, p.last_test_detail, p.updated_at, p.updated_by,
    ).where(p.id == m.AI_PROVIDER_ROW)).first()
    t = m.Tenant
    ticked = db.execute(select(t.id, t.name).join(m.AIProviderTenant, m.AIProviderTenant.tenant_id == t.id)
                        .order_by(func.lower(t.name), t.id)).all()
    now = _now()
    day = provider.utc_day(now)
    counts = db.execute(select(m.AIDay.drafts, m.AIDay.cost_micro_usd, m.AIDay.reserved_micro_usd)
                        .where(m.AIDay.day == day)).first()
    form = (dict(provider.DEFAULTS) if row is None else
            {"model": row.model, **{name: getattr(row, name) for name in provider.CAPS}})
    tested = None if row is None else (row.last_test_at, row.last_test_ok, row.last_test_ms,
                                       row.last_test_model, row.last_test_detail)
    return a.AIProviderOut(
        provider=m.AIProviderKind.anthropic.value if row is None else m.AIProviderKind(row.provider).value,
        key_set=row is not None and bool(row.key_set),
        key_set_at=None if row is None else row.key_set_at,
        key_set_by=None if row is None else row.key_set_by,
        models=[a.AIModelOut(id=model, name=name) for model, name in provider.MODELS], **form,
        ticked=[a.TickedOut(id=tid, name=name) for tid, name in ticked],
        # K7 records the five together; one missing (a hand edit) is no Test rather than a failed screen
        last_test=None if tested is None or None in tested else a.LastTestOut(
            at=tested[0], ok=tested[1], ms=tested[2], model=tested[3], status=tested[4]),
        today=a.TodayOut(day=day, drafts=counts.drafts if counts else 0,
                         cost_micro_usd=counts.cost_micro_usd if counts else 0,
                         reserved_micro_usd=counts.reserved_micro_usd if counts else 0),
        drafts_off=not provider.drafts_on(), breaker_open=breaker.is_open(now),
        updated_at=None if row is None else row.updated_at,
        updated_by=None if row is None else row.updated_by)


@router.get("", response_model=a.AIProviderOut, responses=a.refusals(401, 403))
def get_ai_provider(db: Session = Depends(get_db), user: CurrentUser = Depends(_SUPER_ADMIN)):
    """The install's AI provider: whether a key is set (never the key, nor any part of it), when and by whom;
    the model and the models offered; the caps; the organisations allowed; the last Test; today's (UTC)
    drafts, settled cost and reserved worst cases; whether AI_DRAFTS is off and the breaker open; who saved
    it last. Opens while the key cannot be read with this server's ENCRYPTION_KEY. The super administrator
    only."""
    return _status(db)
