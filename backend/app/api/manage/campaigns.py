"""Manage -> Campaigns: campaign records (metadata that may link to a
GoPhish campaign via `external_ref`)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import case, distinct, func, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.api import schemas as s
from app.api.manage.common import _ANY, _MANAGE, _audit, _require_tenant, _vec
from app.api.manage.gophish import check_gophish_link
from app.api.security import (
    CurrentUser,
    dept_filter_for,
    enforce_tenant,
    visible_campaign_filter,
    visible_employee_ids,
)
from app.api.sim_guards import is_local_run, not_a_local_run, refuse_edit
from app.api.two_step import BUSY
from app.db import models as m
from app.db.base import get_db
from app.integrations.recipients import (
    MIXED_GOPHISH_ERROR,
    MIXED_GOPHISH_NOTICE,
    forget_rids,
    is_mixed,
)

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
    * events: every other row, except that a person's dwell rows count once (N3328): the landing beacon
      stores a stay longer than the last as one row more (recipients.record_landing_events)."""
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
    check_gophish_link(db, tenant_id, body.external_ref)
    c = m.Campaign(
        tenant_id=tenant_id, name=body.name, tier=body.tier,
        attack_vector=m.AttackVector(body.attack_vector),
        status=m.CampaignStatus(body.status),
        scheduled_at=body.scheduled_at, external_ref=body.external_ref,
    )
    db.add(c)
    _audit(db, tenant_id, user.email, "create_campaign", {"name": body.name})
    db.commit()
    db.refresh(c)
    return _campaign_out(db, c)


def write_or_gone(db: Session, campaign_id: str) -> None:
    """An edit of the campaign written, and its row held until the commit - or the campaign's 404, nothing
    kept, when a delete of it ended since the edit read it (Phase 9c, D-b; N3529). The row is asked for
    whether or not the edit changed one of its values: one that changes none writes no row that could be
    missed (N3607). Manage's edit and the link route (routes.link_gophish_campaign) end with it."""
    try:
        db.flush()
        there = db.execute(select(m.Campaign.id).where(m.Campaign.id == campaign_id)
                           .with_for_update(key_share=True)).first() is not None
    except StaleDataError:
        there = False
    if not there:
        db.rollback()
        raise HTTPException(404, "campaign not found")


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
    linked = body.external_ref if body.external_ref is not None else c.external_ref
    vector = body.attack_vector if body.attack_vector is not None else c.attack_vector
    if linked and is_mixed(vector):
        raise HTTPException(422, MIXED_GOPHISH_ERROR)
    if body.external_ref is not None and body.external_ref != c.external_ref:
        check_gophish_link(db, tenant_id, body.external_ref)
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
    if body.external_ref is not None and body.external_ref != c.external_ref:
        c.external_ref = body.external_ref
        forget_rids(db, c.id)     # they belonged to the previously linked campaign
    _audit(db, tenant_id, user.email, "update_campaign", {"id": campaign_id})
    write_or_gone(db, campaign_id)
    # the answer is read before the commit, while the campaign's row is held: a delete waits for it
    db.refresh(c)
    out = _campaign_out(db, c)
    db.commit()
    return out


HOLD_TRIES = 5      # a delete's tries for a campaign other requests hold; then 503 "busy"


def _hold_for_delete(db: Session, tenant_id: str, campaign_id: str) -> None:
    """Every row a delete of the campaign takes, held before its first DELETE (Phase 9c, D-b) - 404 when the
    campaign is gone. Postgres: without it the delete deadlocked with a local run's send, halt or complete
    (one of the two a 500), and an event stored between its statements failed the campaign's DELETE (a 500).

    The order is the run's own writes' (N3527): the organisation's row, as every roster writer, the send, the
    sync and the recompute take it first (tenancy.lock_roster - the id selected, never the row, N2984); the
    run's row, as the send's claim and the halt take it before the campaign's; its targets', as a landing hit
    (recipients.record_landing_events), a webhook and an edit of the link take theirs before the campaign's;
    then the campaign's - from there on nothing new can refer to it. Then the targets once more: one recorded
    after the first look at them was not held, and its person's next event could be holding it while it waits
    for the campaign's row (N3605). Any not to be had at once: all is let go, as below.

    But a draft's store or approval takes the campaign's row before the run's (sim_runs._hold_unsent, N3492),
    so this never WAITS for that row while it holds another: held by another request, everything is let go,
    the campaign's row waited for alone, and the whole asked again - HOLD_TRIES times, then 503 (N3528).
    SQLite: the organisation's lock is the database's write lock, held from the first statement: the rest are
    reads, and a second delete finds the campaign gone (N3606)."""
    from app.api.sim_runs import lock_people  # here: sim_runs imports this package (N3421)

    run, t = m.SimRun.campaign_id, m.CampaignTarget
    campaign = select(m.Campaign.id).where(m.Campaign.id == campaign_id)
    targets = select(t.id).where(t.campaign_id == campaign_id)
    for _ in range(HOLD_TRIES):
        lock_people(db, tenant_id)
        db.execute(select(run).where(run == campaign_id).with_for_update()).all()
        db.execute(targets.with_for_update()).all()
        if db.execute(campaign.with_for_update(skip_locked=True)).first() is not None:
            held = db.execute(targets.with_for_update(skip_locked=True)).all()
            if len(held) == len(db.execute(targets).all()):
                return
        db.rollback()
        there = db.execute(campaign.with_for_update()).first() is not None       # held by nothing of ours
        db.rollback()
        if not there:
            raise HTTPException(404, "campaign not found")
    raise HTTPException(503, BUSY, headers={"Retry-After": "5"})


@router.delete("/campaigns/{campaign_id}")
def delete_campaign(tenant_id: str, campaign_id: str,
                    db: Session = Depends(get_db), user: CurrentUser = Depends(_MANAGE)):
    enforce_tenant(user, tenant_id)
    c = db.query(m.Campaign).filter_by(tenant_id=tenant_id, id=campaign_id).first()
    if not c:
        raise HTTPException(404, "campaign not found")
    _hold_for_delete(db, tenant_id, campaign_id)
    # remove dependent rows, then the campaign - a local run's row, drafts and messages go with it in this
    # same step, by the database's cascades (Phase 9c, R7; decision 43 (1))
    db.query(m.InteractionEvent).filter_by(tenant_id=tenant_id, campaign_id=campaign_id).delete()
    db.query(m.CampaignTarget).filter_by(tenant_id=tenant_id, campaign_id=campaign_id).delete()
    db.query(m.CampaignScoreRow).filter_by(tenant_id=tenant_id, campaign_id=campaign_id).delete()
    db.delete(c)
    _audit(db, tenant_id, user.email, "delete_campaign", {"id": campaign_id})
    db.commit()
    return {"deleted": campaign_id, "note": "run recompute to refresh employee scores"}
