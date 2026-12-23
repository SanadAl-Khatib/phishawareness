"""What the other paths may do to a local run (Phase 9c, R7 - PLAN_PHASE9C_BUILD.md section 7; decisions
43 (1), 44 (1); SR-01, TR-04).

A local run is a campaign with a sim_runs row - made with it by sim_runs.create_run, in the same
transaction, and gone with it - so the rule asks for that row alone (is_local_run, not_a_local_run). Its
status moves only through its own Send, Halt and Complete (api/sim_runs.py) - a halted or completed run
never runs again -, its tier and attack vector are the ones its drafts were written for, and it is never
linked to GoPhish: a link calls recipients.forget_rids, which blanks the run's own rids - its people's
traced links (decision 20) - and a link of any value does, the empty string too (an empty one skips
manage/gophish.check_gophish_link). So:

* Manage > Campaigns' edit (manage/campaigns.update_campaign) refuses, for a local run, any GoPhish link and
  a change of its status, tier or attack vector (refuse_edit) - 409, nothing changed, GoPhish never asked;
  its name and its scheduled time stay editable, and a status, tier or vector equal to the one stored is no
  change (design call N3420).
* The other link path, POST /api/v1/tenants/{tid}/campaigns/{cid}/link (routes.link_gophish_campaign),
  refuses a local run whatever the ref (refuse_link) - 409, nothing changed, forget_rids never called.
* The events API and its CSV (routes.py) count an event for a local run's campaign as rejected
  (not_a_local_run): a local run's events come only from the landing route, the beacon, the inbox's open
  and report, and the send (N3124).
* The GoPhish sync, webhook, launch, complete and delete reach a campaign only by its (organisation,
  external_ref), which a local run never has: it is made with none, and both paths that could give it one
  refuse. The webhook also by a recipient's rid, and leaves a local run's out there.

A module of its own, not sim_runs.py: Manage's campaigns module imports it, and sim_runs imports Manage's
common module - whose package imports the campaigns module (design call N3421).
"""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import ColumnElement, select
from sqlalchemy.orm import Session

from app.db import models as m

LOCAL_RUN_NOT_LINKED = ("This campaign is a local run (Simulations), and a local run is never linked to "
                        "GoPhish: a link would end its people's own traced links. Nothing was changed.")
LOCAL_RUN_STATUS = ("This campaign is a local run (Simulations): its status moves only by its own Send, "
                    "Halt and Complete there, and a halted or completed run never runs again. Nothing was "
                    "changed.")
LOCAL_RUN_DRAFTED_FOR = ("This campaign is a local run (Simulations): its tier and attack vector are the "
                         "ones its drafts were written for, so they cannot be changed. Nothing was changed.")


def is_local_run(db: Session, campaign_id: str) -> bool:
    """Whether the campaign is a local run: it has a sim_runs row."""
    run = m.SimRun.campaign_id
    return db.execute(select(run).where(run == campaign_id)).first() is not None


def not_a_local_run() -> ColumnElement[bool]:
    """A SQL clause over Campaign: the campaign has no sim_runs row - it is not a local run."""
    return ~select(m.SimRun.campaign_id).where(m.SimRun.campaign_id == m.Campaign.id).exists()


def refuse_edit(db: Session, campaign: m.Campaign, *, status: str | None, tier: int | None,
                vector: str | None, external_ref: str | None) -> None:
    """Manage's edit of a local run (decision 43 (1)): 409 for any GoPhish link - every value, the empty
    string included -, then for a status, tier or vector other than the one stored. Nothing for a campaign
    that is not a local run, and nothing for what was not given (None) or is given as it is."""
    if not is_local_run(db, campaign.id):
        return
    if external_ref is not None:
        raise HTTPException(409, LOCAL_RUN_NOT_LINKED)
    if status is not None and m.CampaignStatus(status) != campaign.status:
        raise HTTPException(409, LOCAL_RUN_STATUS)
    if (tier is not None and tier != campaign.tier) or (
            vector is not None and m.AttackVector(vector) != campaign.attack_vector):
        raise HTTPException(409, LOCAL_RUN_DRAFTED_FOR)


def refuse_link(db: Session, campaign: m.Campaign) -> None:
    """The link route and a local run: 409, whatever the ref - before anything is changed or asked."""
    if is_local_run(db, campaign.id):
        raise HTTPException(409, LOCAL_RUN_NOT_LINKED)
