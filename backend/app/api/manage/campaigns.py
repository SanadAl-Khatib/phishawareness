"""Manage -> Campaigns: campaign records (metadata that may link to a
GoPhish campaign via `external_ref`)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import case, distinct, func, select
from sqlalchemy.orm import Session

from app.api import schemas as s
from app.api.manage.common import (
    _ANY,
    _MANAGE,
    _audit,
    _require_tenant,
    _vec,
    hold_for_delete,
    written_or_gone,
)
from app.api.manage.gophish import check_gophish_link
from app.api.security import (
    CurrentUser,
    dept_filter_for,
    enforce_tenant,
    visible_campaign_filter,
    visible_employee_ids,
)
from app.api.sim_guards import is_local_run, not_a_local_run, refuse_edit
from app.db import models as m
from app.db.base import get_db
from app.db.narrowed import of_tenant
from app.integrations.gophish_sync import predates
from app.integrations.recipients import (
    MIXED_GOPHISH_ERROR,
    MIXED_GOPHISH_NOTICE,
    forget_rids,
    is_mixed,
)
from app.tenancy import lock_roster

router = APIRouter()


def _targets_by_campaign(db, tenant_id: str, *, people=None) -> dict[str, int]:
    """The organisation's targets per campaign: {campaign id: how many} - of `people` only when given."""
    t = m.CampaignTarget
    q = db.query(t.campaign_id, func.count()).filter(t.tenant_id == tenant_id)
    if people is not None:
        q = q.filter(t.employee_id.in_(people))
    return dict(q.group_by(t.campaign_id))


def _event_figures(db, tenant_id: str, *, people=None, campaign_id: str | None = None) -> dict[str, tuple]:
    """What each campaign's events say, in one query: {campaign id: (events, sent)} - of `people` only when
    given, of the one campaign when named, and of the kinds this version knows (M3, N3010: another kind's row
    counts nowhere). A campaign with none is not in it.

    * sent (Phase 9c, D3 - decision 27): how many people were sent it - a figure of its own, never among the
      events; people, as the targets beside it are, however often each was sent it (N3523).
    * events: every other row, except that a person's dwell rows count once (N3328): the landing beacon may
      store two - the first stay, and the first above 10 s (recipients.record_landing_events; N3690) - and
      stored one for each longer stay before that."""
    e, kind = m.InteractionEvent, m.InteractionEvent.event_type
    counted_by_person = (m.EventType.sent, m.EventType.dwell)
    q = (db.query(e.campaign_id,
                  func.count(case((kind.not_in(counted_by_person), e.id)))
                  + func.count(distinct(case((kind == m.EventType.dwell, e.employee_id)))),
                  func.count(distinct(case((kind == m.EventType.sent, e.employee_id)))))
         .filter(e.tenant_id == tenant_id, m.known_event_kinds()))
    if people is not None:
        q = q.filter(e.employee_id.in_(people))
    if campaign_id is not None:
        q = q.filter(e.campaign_id == campaign_id)
    return {cid: (events, sent) for cid, events, sent in q.group_by(e.campaign_id)}


def _campaign_out(db, c, targets: int | None = None, figures: tuple | None = None,
                  local_run: bool | None = None) -> s.CampaignOut:
    if targets is None:
        targets = db.query(m.CampaignTarget).filter_by(campaign_id=c.id).count()
    if figures is None:                 # one campaign's, as the list counts them
        figures = _event_figures(db, c.tenant_id, campaign_id=c.id).get(c.id, (0, 0))
    if local_run is None:
        local_run = is_local_run(db, c.id)
    events, sent = figures
    if not sent and (targets or events) and not local_run:
        # people it reached and no send on record - a campaign from before the sends were kept and not synced
        # since, a webhook's without them, imported or sample data: not known, never "nobody" (N3608). A local
        # run's own send writes its own, so its 0 is known
        sent = None
    return s.CampaignOut(
        id=c.id, name=c.name, tier=c.tier, attack_vector=_vec(c.attack_vector),
        status=_vec(c.status), scheduled_at=c.scheduled_at,
        external_ref=c.external_ref, created_at=c.created_at,
        targets=targets, events=events, sent=sent, local_run=local_run,
        # linked to GoPhish before "mixed" was refused for real campaigns
        notice=MIXED_GOPHISH_NOTICE if c.external_ref and is_mixed(c.attack_vector) else None,
    )


@router.get("/campaigns", response_model=list[s.CampaignOut])
def list_campaigns(tenant_id: str, db: Session = Depends(get_db),
                   user: CurrentUser = Depends(_ANY)):
    enforce_tenant(user, tenant_id)
    _require_tenant(db, tenant_id)
    # a departmental viewer is listed only the campaigns that reached their people (N1139); each with whether
    # it is a local run, asked in the same query (Phase 9c, R7: its status, tier, vector and link are refused
    # here - sim_guards.refuse_edit -, so the screen offers none)
    camps = (db.query(m.Campaign, (~not_a_local_run()).label("local_run"))
             .filter(*visible_campaign_filter(tenant_id, user)).order_by(m.Campaign.created_at.desc()).all())
    # two grouped counts for the whole list, not two per campaign (audit M7);
    # a departmental viewer's cover only the people they may see
    people = visible_employee_ids(tenant_id, user) if dept_filter_for(user) else None
    targets = _targets_by_campaign(db, tenant_id, people=people)
    figures = _event_figures(db, tenant_id, people=people)
    return [_campaign_out(db, c, targets.get(c.id, 0), figures.get(c.id, (0, 0)), local_run)
            for c, local_run in camps]


@router.post("/campaigns", response_model=s.CampaignOut, status_code=201)
def create_campaign(tenant_id: str, body: s.CampaignCreate,
                    db: Session = Depends(get_db), user: CurrentUser = Depends(_MANAGE)):
    enforce_tenant(user, tenant_id)
    _require_tenant(db, tenant_id)
    if body.external_ref and is_mixed(body.attack_vector):
        raise HTTPException(422, MIXED_GOPHISH_ERROR)
    launched = check_gophish_link(db, tenant_id, body.external_ref)
    c = m.Campaign(
        tenant_id=tenant_id, name=body.name, tier=body.tier,
        attack_vector=m.AttackVector(body.attack_vector),
        status=m.CampaignStatus(body.status),
        scheduled_at=body.scheduled_at, external_ref=body.external_ref,
        created_at=launched or m._now(),        # its age counts from GoPhish's launch (N3774)
    )
    db.add(c)
    _audit(db, tenant_id, user.email, "create_campaign", {"name": body.name})
    db.commit()
    db.refresh(c)
    return _campaign_out(db, c)


def hold_to_relink(db: Session, tenant_id: str, campaign_id: str) -> m.Campaign:
    """The campaign read again and held until the commit, for a new GoPhish number; 404 when it is gone. The
    organisation's lock first, which a sync holds while it works on a campaign it found by its number; then
    the campaign's row, before its recipients', as a webhook takes them (gophish_webhook._still_linked).
    Without the two, the old number's rids and events were put back on the campaign once the edit had blanked
    them (py-7; N3783). GoPhish is asked before: nobody waits here for its answer.

    An edit of the tier or the vector holds it too: what they go from is read here, so that the audit row
    names it as it was, whatever other edit has just ended (N3941)."""
    lock_roster(db, tenant_id)
    c = (db.query(m.Campaign).populate_existing().filter_by(tenant_id=tenant_id, id=campaign_id)
         .with_for_update(key_share=True).first())
    if c is None:
        raise HTTPException(404, "campaign not found")
    return c


def _refuse_mixed(c: m.Campaign, body: s.CampaignUpdate) -> None:
    """422 when the edit would leave the campaign "mixed" and with a GoPhish number."""
    linked = body.external_ref if body.external_ref is not None else c.external_ref
    if linked and is_mixed(body.attack_vector or c.attack_vector):
        raise HTTPException(422, MIXED_GOPHISH_ERROR)


def _tier_and_vector(c: m.Campaign) -> dict:
    """What of the campaign the scoring reads and an edit changes."""
    return {"tier": c.tier, "attack_vector": _vec(c.attack_vector)}


def write_or_gone(db: Session, campaign_id: str) -> None:
    """An edit of the campaign written, or its 404 (common.written_or_gone). Manage's edit and the link route
    (routes.link_gophish_campaign) end with it."""
    written_or_gone(db, select(m.Campaign.id).where(m.Campaign.id == campaign_id), "campaign not found")


@router.patch("/campaigns/{campaign_id}", response_model=s.CampaignOut)
def update_campaign(tenant_id: str, campaign_id: str, body: s.CampaignUpdate,
                    db: Session = Depends(get_db), user: CurrentUser = Depends(_MANAGE)):
    enforce_tenant(user, tenant_id)
    c = db.query(m.Campaign).filter_by(tenant_id=tenant_id, id=campaign_id).first()
    if not c:
        raise HTTPException(404, "campaign not found")
    # a local run (Phase 9c, R7): no GoPhish link - not even "" - and its status, tier and vector its own
    refuse_edit(db, c, status=body.status, tier=body.tier, vector=body.attack_vector,
                external_ref=body.external_ref)
    _refuse_mixed(c, body)
    launched = None
    relinks = body.external_ref is not None and body.external_ref != c.external_ref
    if relinks:
        launched = check_gophish_link(db, tenant_id, body.external_ref)
    if relinks or body.tier is not None or body.attack_vector is not None:
        c = hold_to_relink(db, tenant_id, campaign_id)
        _refuse_mixed(c, body)          # it may be by now
    was = _tier_and_vector(c)
    if body.name is not None:
        c.name = body.name
    if body.tier is not None:
        c.tier = body.tier
    if body.attack_vector is not None:
        c.attack_vector = m.AttackVector(body.attack_vector)
    if body.status is not None:
        c.status = m.CampaignStatus(body.status)
    if body.scheduled_at is not None:
        c.scheduled_at = body.scheduled_at
    if relinks and body.external_ref != c.external_ref:
        c.external_ref = body.external_ref
        forget_rids(db, c.id)     # they belonged to the previously linked campaign
        if launched and not predates(db, c, launched):
            c.created_at = launched       # its age counts from GoPhish's launch (N3774, N3862)
    # the tier moves people's scores: what it and the vector changed from -> to, as an account's role (N3940)
    changed = {field: [was[field], now] for field, now in _tier_and_vector(c).items() if now != was[field]}
    _audit(db, tenant_id, user.email, "update_campaign", {"id": campaign_id, **changed})
    write_or_gone(db, campaign_id)
    # the answer is read before the commit, while the campaign's row is held: a delete waits for it
    db.refresh(c)
    out = _campaign_out(db, c)
    db.commit()
    return out


def _hold_for_delete(db: Session, tenant_id: str, campaign_id: str) -> None:
    """Every row a delete of the campaign takes, held before its first DELETE (Phase 9c, D-b) - 404 when the
    campaign is gone. The order is the run's own writes' (N3527; common.hold_for_delete says it whole): the
    run's row comes after the organisation's and before the targets', as the send's claim and the halt take it
    before the campaign's. Without it the delete deadlocked on Postgres with a local run's send, halt or
    complete - one of the two a 500."""
    run, t = m.SimRun.campaign_id, m.CampaignTarget
    hold_for_delete(db, tenant_id, select(m.Campaign.id).where(m.Campaign.id == campaign_id),
                    select(t.id).where(t.campaign_id == campaign_id), "campaign not found",
                    first=[select(run).where(run == campaign_id)])


@router.delete("/campaigns/{campaign_id}")
def delete_campaign(tenant_id: str, campaign_id: str,
                    db: Session = Depends(get_db), user: CurrentUser = Depends(_MANAGE)):
    enforce_tenant(user, tenant_id)
    c = db.query(m.Campaign).filter_by(tenant_id=tenant_id, id=campaign_id).first()
    if not c:
        raise HTTPException(404, "campaign not found")
    _hold_for_delete(db, tenant_id, campaign_id)
    # remove dependent rows, then the campaign - a local run's row, drafts and messages go with it in this
    # same step, by the database's cascades (Phase 9c, R7; decision 43 (1)). Searched by the campaign, never
    # by the organisation (N3725; roster.delete_employee)
    for of in (m.InteractionEvent, m.CampaignTarget, m.CampaignScoreRow):
        db.query(of).filter(of_tenant(of.tenant_id, tenant_id),
                            of.campaign_id == campaign_id).delete(synchronize_session=False)
    # a statement, not the ORM's delete of the object: that one took every event and target left that names
    # the campaign, another organisation's too (N3726)
    db.query(m.Campaign).filter_by(tenant_id=tenant_id, id=campaign_id).delete(synchronize_session=False)
    _audit(db, tenant_id, user.email, "delete_campaign", {"id": campaign_id})
    db.commit()
    return {"deleted": campaign_id, "note": "run recompute to refresh employee scores"}
