"""A campaign's tier and attack vector corrected in Manage > Campaigns (the user's answer at the gate of 23
December 2026; design calls N3940, N3941 and N3943). A sync gives a campaign it does not know Tier 2 and
credential harvest, and the tier moves people's scores. So the edit is on the record with what it went from
and to, no later sync undoes it, and what the form says of the scores is held to them here. Two requests at
the same moment: relink_race_cases.py."""
import pytest

import app.db.base as base
from app.db import models as m
from app.tests.gophish_date_cases import NOW, Org, headers_for, listed

TOLD = (("Email Sent", NOW), ("Email Opened", NOW), ("Clicked Link", NOW), ("Submitted Data", NOW))
DEPTH = 2 + 15 + 30         # opened, clicked, submitted


@pytest.fixture(autouse=True)
def _own_database(fresh_db):
    pass


def _edit(org: Org, cid: str, **change) -> dict:
    return org.ask("PATCH", f"/manage/campaigns/{cid}", change)


def _told(org: Org) -> list[dict]:
    """What the audit log keeps of each edit."""
    with base.SessionLocal() as s:
        return [row.detail for row in s.query(m.AuditLog).filter_by(tenant_id=org.tid,
                                                                    action="update_campaign")]


@pytest.mark.parametrize(("change", "told"), [
    ({"tier": 3}, {"tier": [2, 3]}),
    ({"attack_vector": "link_only"}, {"attack_vector": ["credential_harvest", "link_only"]}),
    ({"tier": 1, "attack_vector": "chatbot", "name": "Renamed"},
     {"tier": [2, 1], "attack_vector": ["credential_harvest", "chatbot"]}),
    ({"tier": 2, "attack_vector": "credential_harvest"}, {}),               # as it is: no change
    ({"status": "completed"}, {}), ({"name": "Renamed"}, {})])
def test_the_record_names_what_a_change_went_from_and_to(change, told):
    org = Org()
    cid = org.campaign(None)
    _edit(org, cid, **change)
    assert _told(org) == [{"id": cid, **told}]


def _synced() -> tuple[Org, str]:
    """An organisation whose sync brought a campaign in that nobody had made here."""
    org = Org(listed(1, NOW, NOW, events=TOLD))
    org.sync()
    [campaign] = org.ask("GET", "/manage/campaigns")
    assert (campaign["tier"], campaign["attack_vector"]) == (2, "credential_harvest")
    return org, campaign["id"]


def test_a_later_sync_keeps_the_tier_and_the_vector():
    org, cid = _synced()
    _edit(org, cid, tier=3, attack_vector="attachment_download")
    for _ in range(2):
        org.sync()
        [now] = org.ask("GET", "/manage/campaigns")
        assert (now["id"], now["tier"], now["attack_vector"]) == (cid, 3, "attachment_download")


def _saved(org: Org, *, recompute: bool = False) -> tuple[tuple, float]:
    """The one person's saved scores (HRS, Susceptibility Index), and the share of the vector they reached."""
    if recompute:
        org.auth = headers_for(org.client, org.tid)
        org.ask("POST", "/recompute")
    with base.SessionLocal() as s:
        row = s.query(m.EmployeeScoreRow).filter_by(tenant_id=org.tid).one()
        reached = s.query(m.CampaignScoreRow.penetration_ratio).filter_by(tenant_id=org.tid).scalar()
        return (round(row.hrs, 1), round(row.susceptibility_index, 1)), reached


def test_the_tier_moves_the_scores_at_the_next_recompute_and_the_vector_only_the_share_reached():
    """The dialog says so (frontend/src/components/EditCampaign.jsx), and docs/lure_tier_definitions.md."""
    org, cid = _synced()
    with base.SessionLocal() as s:          # a manager on file: without one a Tier 3 is scored as a Tier 2
        s.query(m.Employee).filter_by(tenant_id=org.tid).update({"manager_email": "mia@acme.test"})
        s.commit()
    (hrs, index), of_the_form = _saved(org, recompute=True)
    assert (hrs, index) == (round(DEPTH * 1.3, 1), round(DEPTH * 1.2, 1))
    _edit(org, cid, attack_vector="chatbot")
    assert _saved(org) == ((hrs, index), of_the_form)
    scores, of_the_chat = _saved(org, recompute=True)
    assert scores == (hrs, index) and of_the_chat < of_the_form
    _edit(org, cid, tier=3)
    assert _saved(org) == ((hrs, index), of_the_chat)
    assert _saved(org, recompute=True) == ((round(DEPTH * 1.6, 1), round(DEPTH * 1.0, 1)), of_the_chat)
