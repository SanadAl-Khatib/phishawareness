"""
Campaign recipients: who a real campaign targeted, as which vector and tier,
and under which GoPhish rid (audit findings C2, H11, M4).

Real GoPhish campaigns used to leave no CampaignTarget rows - only the demo
seeder wrote them - so a Tier-3 lure sent to someone with no manager on file
was scored as Tier 3, and nothing tied a landing-page beacon to a recipient
except a plain email anyone could type. Every trusted source now records the
recipient here: the launch result, the sync, and the signed webhook.

The rid is GoPhish's random per-recipient id (it appears in the landing-page
URL as ?rid=). It is the ONLY key the public beacon may use: knowing a
colleague's email is no longer enough to put events on their record.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from app.db import models as m

log = logging.getLogger(__name__)

# How long beacon events may wait for GoPhish to report their rid.
PENDING_TTL = timedelta(hours=24)

# Landing-page signals that are facts, not measurements: stored once per
# recipient and campaign, whoever reports them (beacon or GoPhish).
_FLAG_EVENTS = {"clicked", "field_focus", "typed_no_submit"}

MIXED_GOPHISH_ERROR = ("a GoPhish campaign sends one template and one landing page - "
                       "choose its real attack vector instead of 'mixed'")
MIXED_GOPHISH_NOTICE = ("Linked to GoPhish but set to 'mixed': scored as credential "
                        "harvest until you choose its real attack vector.")


def concrete_vector(vector) -> m.AttackVector:
    """The vector to score. 'mixed' is a per-recipient random mix that only
    exists in the synthetic demo; a real campaign still marked 'mixed' (linked
    before that was refused) is scored as GoPhish's standard landing-page
    flow, credential harvest."""
    v = m.AttackVector(vector)
    return m.AttackVector.credential_harvest if v == m.AttackVector.mixed else v


def is_mixed(vector) -> bool:
    return m.AttackVector(vector) == m.AttackVector.mixed


def effective_tier(tier: int, employee: m.Employee) -> int:
    """A Tier-3 lure impersonates the recipient's manager; with no manager on
    file it can only be as convincing as Tier 2 (the synthetic generator
    applies the same fallback)."""
    return 2 if tier == 3 and not employee.manager_email else tier


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def upsert_recipient(db, campaign: m.Campaign, employee: m.Employee,
                     rid: str | None = None) -> m.CampaignTarget:
    """Record that `employee` is a recipient of `campaign` (idempotent), with
    their GoPhish rid when known, then apply any beacon events that were
    waiting for that rid."""
    target = db.query(m.CampaignTarget).filter_by(
        campaign_id=campaign.id, employee_id=employee.id).first()
    if rid:
        owner = db.query(m.CampaignTarget).filter_by(
            tenant_id=campaign.tenant_id, gophish_rid=rid).first()
        if owner is not None and owner is not target:
            # GoPhish never reuses a rid; if it seems to, keep the first owner
            log.warning("gophish rid %r already belongs to another recipient; ignored", rid)
            rid = None
    if target is None:
        target = m.CampaignTarget(
            tenant_id=campaign.tenant_id, campaign_id=campaign.id,
            employee_id=employee.id,
            assigned_vector=concrete_vector(campaign.attack_vector),
            effective_tier=effective_tier(campaign.tier, employee),
            gophish_rid=rid)
        db.add(target)
    elif rid and target.gophish_rid is None:
        target.gophish_rid = rid
    db.flush()
    if target.gophish_rid:
        apply_pending(db, target)
    return target


def record_landing_events(db, target: m.CampaignTarget, events: list[dict],
                          occurred_at: datetime) -> int:
    """Store beacon events for a recipient - each only once (audit M4): a
    flag already recorded (by the beacon or by GoPhish) is skipped, and a
    dwell time is kept only when it beats the longest one so far. Returns how
    many rows were added."""
    stored = 0
    for ev in events:
        kind = ev["type"]
        seconds = ev.get("seconds")
        prior = db.query(m.InteractionEvent).filter_by(
            campaign_id=target.campaign_id, employee_id=target.employee_id,
            event_type=m.EventType(kind))
        if kind == "dwell":
            best = max((e.value or 0 for e in prior), default=None)
            if best is not None and (seconds or 0) <= best:
                continue
        elif kind in _FLAG_EVENTS and prior.first() is not None:
            continue
        db.add(m.InteractionEvent(
            tenant_id=target.tenant_id, campaign_id=target.campaign_id,
            employee_id=target.employee_id, event_type=m.EventType(kind),
            value=seconds if kind == "dwell" else None, breached=None,
            occurred_at=occurred_at,
            event_metadata={"source": "beacon"}))      # provenance only
        db.flush()   # the rest of this batch must see it
        stored += 1
    return stored


def apply_pending(db, target: m.CampaignTarget) -> int:
    """Apply (then drop) beacon events that arrived before GoPhish reported
    this recipient's rid. Anything older than PENDING_TTL is discarded."""
    cutoff = datetime.now(timezone.utc) - PENDING_TTL
    stored = 0
    rows = (db.query(m.BeaconPending)
            .filter_by(tenant_id=target.tenant_id, gophish_rid=target.gophish_rid)
            .order_by(m.BeaconPending.received_at).all())
    for p in rows:
        received = _as_utc(p.received_at)
        if received >= cutoff:
            stored += record_landing_events(db, target, p.events, received)
        db.delete(p)
    if rows:
        db.flush()
    return stored
