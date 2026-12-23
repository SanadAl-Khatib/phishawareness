"""
Campaign recipients: who a real campaign targeted, and under which GoPhish
rid (audit findings C2, H11, M4).

Real GoPhish campaigns used to leave no CampaignTarget rows - only the demo
seeder wrote them - and nothing tied a landing-page beacon to a recipient
except a plain email anyone could type. Every trusted source now records the
recipient here: the launch result, the sync, and the signed webhook.

The rid is GoPhish's random per-recipient id (it appears in the landing-page
URL as ?rid=). It is the ONLY key the public beacon may use: knowing a
colleague's email is no longer enough to put events on their record. For a
local run (Phase 9c) the rid is OUR random per-recipient id, made when the run
is created (api/sim_runs.create_run - decision 20), the `?rid=` of the run's
traced link; a local run's events are recorded only while it runs
(local_run_recording - R4, R5).

The vector and tier stored on a target are a record of the send; scoring
reads the campaign's CURRENT vector and tier (scoring.service), so an edit in
Manage - or a manager added to the roster - still reaches the score.
"""
from __future__ import annotations

import logging
import uuid
from collections.abc import Collection
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, case, func, literal, select, update

from app.db import models as m
from app.scoring.constants import DWELL_THRESHOLD_SECONDS

log = logging.getLogger(__name__)

# How long beacon events may wait for GoPhish to report their rid.
PENDING_TTL = timedelta(hours=24)

# Landing-page signals that are facts, not measurements: the beacon stores
# each at most once per recipient and campaign.
_FLAG_EVENTS = {"clicked", "field_focus", "typed_no_submit"}

# What the landing page's script alone can tell. A link_only local run's link
# opens the teaching page, which has no script and no form (landing_events).
_SCRIPT_SIGNALS = {"dwell", "field_focus", "typed_no_submit"}

MIXED_GOPHISH_ERROR = ("a GoPhish campaign sends one template and one landing page - "
                       "choose its real attack vector instead of 'mixed'")
MIXED_GOPHISH_NOTICE = ("Linked to GoPhish but set to 'mixed': scored as credential "
                        "harvest until you choose its real attack vector.")

_CHUNK = 500   # rows / bound parameters per statement, well under every engine's limit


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


def linked_campaign(db, tenant_id: str, ref: str) -> m.Campaign | None:
    """The organisation's campaign linked to GoPhish campaign `ref`. Nothing stops two of them from having one
    number (Phase 10 is to): then the one that has its recipients' rids, always the same one - an unordered
    first row changes on Postgres whenever one of the two is written, and the number's events would be stored
    once more, on the other (N3776)."""
    has_rids = select(m.CampaignTarget.id).where(m.CampaignTarget.campaign_id == m.Campaign.id,
                                                 m.CampaignTarget.gophish_rid.is_not(None)).exists()
    return (db.query(m.Campaign).filter_by(tenant_id=tenant_id, external_ref=ref)
            .order_by(has_rids.desc(), m.Campaign.id).first())


def _chunks(items: list, size: int = _CHUNK):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def _find_target(db, campaign_id: str, employee_id: str):
    return db.query(m.CampaignTarget).filter_by(
        campaign_id=campaign_id, employee_id=employee_id).first()


def _target_row(campaign: m.Campaign, employee: m.Employee, rid: str | None) -> dict:
    return {"id": str(uuid.uuid4()), "tenant_id": campaign.tenant_id,
            "campaign_id": campaign.id, "employee_id": employee.id,
            "assigned_vector": concrete_vector(campaign.attack_vector),
            "effective_tier": effective_tier(campaign.tier, employee),
            "gophish_rid": rid}


def _insert_targets(db, rows: list[dict]) -> None:
    """INSERT ... ON CONFLICT DO NOTHING on both supported engines: when a
    concurrent request (another webhook, a sync) records the same recipient
    first, keep its row instead of failing on the uniqueness rule."""
    if db.get_bind().dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    for chunk in _chunks(rows):
        db.execute(insert(m.CampaignTarget.__table__).values(chunk).on_conflict_do_nothing())


def _rid_owners(db, tenant_id: str, rids: set[str]) -> dict[str, m.CampaignTarget]:
    owners: dict[str, m.CampaignTarget] = {}
    for chunk in _chunks(sorted(rids)):
        for t in db.query(m.CampaignTarget).filter(
                m.CampaignTarget.tenant_id == tenant_id,
                m.CampaignTarget.gophish_rid.in_(chunk)):
            owners[t.gophish_rid] = t
    return owners


def record_recipients(db, campaign: m.Campaign,
                      recipients: list[tuple[m.Employee, str | None]]) -> None:
    """Record many recipients of one campaign with a fixed handful of
    statements (sync, launch). Row-by-row flushes held SQLite's single write
    lock for the whole loop, so concurrent webhooks failed; this writes once
    and lets the caller commit."""
    existing = {t.employee_id: t for t in
                db.query(m.CampaignTarget).filter_by(campaign_id=campaign.id)}
    owners = _rid_owners(db, campaign.tenant_id, {rid for _, rid in recipients if rid})
    new_rows, bound, named = [], set(), {}      # named: the rid each new row carries, by person
    for employee, rid in recipients:
        target = existing.get(employee.id)
        owner = owners.get(rid) if rid else None
        if owner is not None and owner is not target:
            # GoPhish never reuses a rid; if it seems to, keep the first owner
            log.warning("gophish rid %r already belongs to another recipient; ignored", rid)
            rid = None
        if target is None:
            new_rows.append(_target_row(campaign, employee, rid))
            if rid:
                named.setdefault(employee.id, rid)
        elif rid and target.gophish_rid != rid:
            _replace_rid(target, rid)
        if rid:
            bound.add(rid)
    if new_rows:
        _insert_targets(db, new_rows)
    db.flush()
    if bound:
        on_record = db.query(m.CampaignTarget).filter_by(campaign_id=campaign.id).all()
        for t in on_record:     # a webhook that names no rid made this row meanwhile (N3603)
            if named.get(t.employee_id, t.gophish_rid) != t.gophish_rid:
                _replace_rid(t, named[t.employee_id])
        db.flush()
        _apply_pending_for(db, campaign.tenant_id, [t for t in on_record if t.gophish_rid in bound])


def _replace_rid(target: m.CampaignTarget, rid: str) -> None:
    if target.gophish_rid:
        # only after the campaign was re-linked to another GoPhish campaign
        log.warning("recipient %s in campaign %s: gophish rid %r replaced by %r",
                    target.employee_id, target.campaign_id, target.gophish_rid, rid)
    target.gophish_rid = rid


def upsert_recipient(db, campaign: m.Campaign, employee: m.Employee,
                     rid: str | None = None) -> m.CampaignTarget:
    """Record that `employee` is a recipient of `campaign` (idempotent, and
    safe against a concurrent request doing the same), with their GoPhish rid
    when known, then apply any beacon events that were waiting for it."""
    target = _find_target(db, campaign.id, employee.id)
    if rid:
        owner = db.query(m.CampaignTarget).filter_by(
            tenant_id=campaign.tenant_id, gophish_rid=rid).first()
        if owner is not None and (owner.campaign_id, owner.employee_id) != (campaign.id, employee.id):
            log.warning("gophish rid %r already belongs to another recipient; ignored", rid)
            rid = None
    if target is None:
        _insert_targets(db, [_target_row(campaign, employee, rid)])
        target = (db.query(m.CampaignTarget).populate_existing()
                  .filter_by(campaign_id=campaign.id, employee_id=employee.id).first())
        if target is None:      # lost a race for the rid itself: record without it
            rid = None
            _insert_targets(db, [_target_row(campaign, employee, None)])
            target = (db.query(m.CampaignTarget)
                      .filter_by(campaign_id=campaign.id, employee_id=employee.id).first())
    # on the insert's path too: the row found may be another request's, made at the same moment without a
    # rid - GoPhish's "Email Sent" names none, the first click beside it does (N3603)
    if rid and target.gophish_rid != rid:
        _replace_rid(target, rid)
    db.flush()
    if target.gophish_rid:
        _apply_pending_for(db, target.tenant_id, [target])
    return target


def local_run_recording():
    """The rule of a local run whose links record (Phase 9c, R4-R5; 4.5, 4.7,
    decision 43): its campaign running AND its own sim_runs row sent and
    neither halted nor completed. The run's own row as well as the campaign's
    status: the kill switch must hold whatever the status says - Manage's edit
    could put a campaign's status back before R7 (api/sim_guards refuses it
    for a local run since), and a status written by hand still can: a draft
    set running, or a halted or completed run put back, records nothing
    (design call N3210). A SQL clause over Campaign and SimRun - the landing
    route's lookup and the beacon's check (landing_events) use this one."""
    c, r = m.Campaign, m.SimRun
    return and_(c.status == m.CampaignStatus.running, r.sent_at.is_not(None),
                r.halted_at.is_(None), r.completed_at.is_(None))


def landing_events(db, campaign_id: str, events: list[dict]) -> list[dict] | None:
    """Of `events`, those recorded for this campaign's recipients: for a
    campaign that is not a local run (no sim_runs row - a GoPhish
    campaign's), all of them, always, as before; for a local run None unless
    local_run_recording() holds (R5), and of a link_only one's only what its
    page can send (the final review's s5-sec-2; design call N3692): the page
    with our script and form is a credential_harvest run's alone
    (sim_landing), so a stay, a field focus or typing told for any other is
    forged and would lift the person past the most the run can reach - its
    form's POST has the same rule (N3218). One query."""
    c, r = m.Campaign, m.SimRun
    row = db.execute(select(local_run_recording().label("recording"), c.attack_vector).select_from(r)
                     .join(c, c.id == r.campaign_id).where(r.campaign_id == campaign_id)).first()
    if row is None:
        return events
    if not row.recording:
        return None
    if row.attack_vector == m.AttackVector.credential_harvest:
        return events
    return [ev for ev in events if ev["type"] not in _SCRIPT_SIGNALS]


def records_landing(db, campaign_id: str) -> bool:
    """Whether landing-page events for this campaign's recipients are
    recorded at all (landing_events)."""
    return landing_events(db, campaign_id, []) is not None


def hold_target(db, target: m.CampaignTarget) -> bool:
    """The recipient's target row held until the transaction ends, before
    record_landing_events asks again what is stored for them (the second
    adversarial check's R-c-1; audit M4): a no-op UPDATE of the row. On
    SQLite it takes the database's write lock - as the transaction's first
    write: the driver opens the transaction there, so the reads before it do
    not count; on Postgres the row's lock, of FOR NO KEY UPDATE's strength
    (no key column changes), so an insert checking a foreign key to the row
    never waits. A second request for the same person waits here until the
    first commits, then reads what it stored. False: the row is gone - its
    campaign or person deleted since it was looked up - and nothing may be
    stored for it (design calls N3390, N3391)."""
    t = m.CampaignTarget
    held = db.execute(update(t).where(t.id == target.id).values(effective_tier=t.effective_tier)
                      .execution_options(synchronize_session=False))
    return held.rowcount == 1


def compact_events(events: list[dict]) -> list[dict]:
    """One entry per event type - dwell keeps the longest: what a post is reduced to before anything is asked
    or stored, however many it brings (N3690), and what waits for a rid (beacon._queue_pending)."""
    kept: dict[str, dict] = {}
    for ev in events:
        kind = ev["type"]
        if kind not in kept or (kind == "dwell" and
                                (ev.get("seconds") or 0) > (kept[kind].get("seconds") or 0)):
            kept[kind] = ev
    return list(kept.values())


def _on_record(db, target: m.CampaignTarget, events: list[dict]) -> dict[str, float]:
    """What is stored for the recipient of the kinds of `events`: {each kind there is: its longest stay - 0
    for any kind but dwell, and for a stay without its seconds, as the engine reads it}. One query, which
    loads no event, however many there are."""
    e = m.InteractionEvent
    rows = db.execute(select(e.event_type, func.max(func.coalesce(e.value, 0)))
                      .where(e.campaign_id == target.campaign_id, e.employee_id == target.employee_id,
                             e.event_type.in_([m.EventType(ev["type"]) for ev in events]))
                      .group_by(e.event_type))
    return {kind.value: longest for kind, longest in rows}


def _new(ev: dict, on_record: dict[str, float], once: Collection[str]) -> bool:
    """Would this event change what is `on_record`? A flag (or a kind in `once`) not yet there, a stay
    longer than the longest so far - and than 0 s: a script's may be below it, and a stay told without its
    seconds is none, which _raise_longest cannot store (N3738) -, any other kind always."""
    kind = ev["type"]
    if kind not in on_record:
        return True
    if kind == "dwell":
        return (ev.get("seconds") or 0) > max(on_record[kind], 0)
    return kind not in _FLAG_EVENTS and kind not in once


def _raise_longest(db, target: m.CampaignTarget, source: str, seconds: float, at: datetime) -> bool:
    """The recipient's longest stay stored by `source` itself, on the same side of the engine's
    DWELL_THRESHOLD_SECONDS, is `seconds` now - no row is added (N3690). False: there is none such, and
    nothing was changed. A row of another source - a script's, sent through the events API - or of none
    named - a script's that said none, a CSV file's: ours always name theirs - is never touched (the last
    check's sec-3; design call N3720). Its date stays the earliest it was told: `at` is earlier only for a
    stay that waited for its rid (_apply_pending_for)."""
    e = m.InteractionEvent
    stay = func.coalesce(e.value, 0)
    same_side = (stay > DWELL_THRESHOLD_SECONDS if seconds > DWELL_THRESHOLD_SECONDS
                 else stay <= DWELL_THRESHOLD_SECONDS)
    longest = (select(e.id).where(e.campaign_id == target.campaign_id, e.employee_id == target.employee_id,
                                  e.event_type == m.EventType.dwell, same_side,
                                  e.event_metadata["source"].as_string() == source)
               .order_by(stay.desc(), e.occurred_at).limit(1).scalar_subquery())
    told = literal(at, e.occurred_at.type)
    raised = db.execute(update(e).where(e.id == longest)
                        .values(value=seconds,
                                occurred_at=case((e.occurred_at > told, told), else_=e.occurred_at))
                        .execution_options(synchronize_session=False))
    return raised.rowcount == 1


def record_landing_events(db, target: m.CampaignTarget, events: list[dict],
                          occurred_at: datetime, *, source: str = "beacon",
                          once: Collection[str] = ()) -> int | None:
    """Store landing-page events for a recipient - each only once (audit M4):
    a flag already recorded (by the beacon, the landing route or GoPhish) is
    skipped, and a dwell time counts only when it beats the longest one so
    far. A person's stays never grow into a row each (the final review's
    s5-sec-1; design call N3690) - whoever holds one link can post ever longer
    ones without end: they are two rows at most, the first stay and the first
    one above the engine's DWELL_THRESHOLD_SECONDS, each dated when it came; a
    longer stay on the same side of it raises the longest one there of the
    same `source` (_raise_longest), and is a row of its own when `source` has
    none there: another writer's row keeps what it says. So the engine's step,
    at every date, and the longest stay are what they were when each longer
    stay was a row.
    The events are reduced to one a kind first (compact_events), and what is
    stored is asked in one query a time.

    It asks first; only when something would be stored does it hold
    the recipient's row (hold_target) and ask again under the hold, where it
    decides - so two requests at once never both find a flag "not stored
    yet" (R-c-1), and a request that stores nothing - a repeat click, flag or
    form, a shorter stay - takes no lock and never waits for another writer
    (the fifth adversarial check's rd-2; design call N3440). Under the hold it
    asks first which of the events are still recorded for the campaign
    (landing_events), whatever the caller asked before: a local run halted or
    completed while this waited for the row stores nothing, and the answer is
    None (the ninth adversarial check's W1; design call N3575). On SQLite the
    hold is the database's write lock, so nothing is stored once an end has
    committed; on Postgres it is the person's row alone, which an end does not
    wait for: an event past that question when the end commits is stored a
    moment after it, and counts. `source` - where
    they came from, kept in each row's metadata: the beacon (its events, and
    those that waited for their rid), "landing", the local runs' landing
    route (N3112, TR-01), or "inbox", a manager's Open or Report in the demo
    inbox (R8). `once` - kinds also stored at most once, beside the flags: the
    landing route's "submitted" (TR-01), the inbox's "opened" and "reported" -
    each otherwise added at every call. Returns how many rows were added - 0
    when nothing is new, when a stay was only raised (which moves no score) or
    when the recipient's row is gone, None when the run has ended."""
    events = compact_events(events)
    stored = _on_record(db, target, events)
    if not any(_new(ev, stored, once) for ev in events):
        return 0
    if not hold_target(db, target):
        return 0
    events = landing_events(db, target.campaign_id, events)
    if events is None:
        return None
    stored = _on_record(db, target, events)
    added = 0
    for ev in events:
        if not _new(ev, stored, once):
            continue
        kind, seconds = ev["type"], ev.get("seconds")
        if kind == "dwell" and kind in stored and _raise_longest(db, target, source, seconds, occurred_at):
            continue
        db.add(m.InteractionEvent(
            tenant_id=target.tenant_id, campaign_id=target.campaign_id,
            employee_id=target.employee_id, event_type=m.EventType(kind),
            value=seconds if kind == "dwell" else None, breached=None,
            occurred_at=occurred_at,
            event_metadata={"source": source}))      # provenance only
        added += 1
    db.flush()       # a caller's next question must see them
    return added


def _apply_pending_for(db, tenant_id: str, targets: list[m.CampaignTarget]) -> int:
    """Apply (then drop) beacon events that arrived before GoPhish reported
    these recipients' rids - one query for all of them. Anything older than
    PENDING_TTL is discarded."""
    by_rid = {t.gophish_rid: t for t in targets if t.gophish_rid}
    if not by_rid:
        return 0
    cutoff = datetime.now(timezone.utc) - PENDING_TTL
    stored, found = 0, False
    for chunk in _chunks(sorted(by_rid)):
        rows = (db.query(m.BeaconPending)
                .filter(m.BeaconPending.tenant_id == tenant_id,
                        m.BeaconPending.gophish_rid.in_(chunk))
                .order_by(m.BeaconPending.received_at).all())
        for p in rows:
            found = True
            received = p.received_at
            if received >= cutoff:
                stored += record_landing_events(db, by_rid[p.gophish_rid], p.events, received) or 0
            db.delete(p)
    if found:
        db.flush()
    return stored


def forget_rids(db, campaign_id: str) -> None:
    """A campaign re-linked to another GoPhish campaign: its recipients' rids
    belonged to the old one, so beacons from the old landing links must stop
    landing here. The new rids arrive with the next webhook, sync or launch."""
    db.query(m.CampaignTarget).filter_by(campaign_id=campaign_id).update(
        {"gophish_rid": None}, synchronize_session="fetch")


def apply_pending(db, target: m.CampaignTarget) -> int:
    """Apply the beacon events waiting for one recipient's rid."""
    return _apply_pending_for(db, target.tenant_id, [target])
