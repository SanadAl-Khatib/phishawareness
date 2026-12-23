"""What both guides say the upgrade to Phase 9c does to the Susceptibility Index (H-c - the final review's
s5-scores-3), worked out by the engine: the first sync records the sends of past campaigns, so an ignored one
counts as a 0. "Everybody's index goes down" was not so: it can go down; it stays as it is for somebody whose
index is 0, or whose campaigns are few and old."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.scoring.engine import CampaignContext, Event, ignored_campaign, score_campaign, score_employee

ROOT = Path(__file__).resolve().parents[3]
NOW = datetime(2026, 12, 22, 12, tzinfo=timezone.utc)


def _campaign(cid: str, kind: str, days: int):
    """One campaign at Tier 2, `days` old, with the one event `kind` - only sent: ignored."""
    at = NOW - timedelta(days=days)
    context = CampaignContext(campaign_id=cid, tier=2, vector="credential_harvest", campaign_date=at)
    return (ignored_campaign if kind == "sent" else score_campaign)([Event(kind, occurred_at=at)], context)


def _index(campaigns, ignored=()) -> float:
    return score_employee(campaigns, "Staff", as_of=NOW, ignored=list(ignored)).susceptibility_index


def test_it_goes_down_for_who_has_campaigns_enough():
    """A click 20 days ago, an email ignored 60 days ago: weights 0.926 + 0.794, above the evidence floor."""
    clicked, ignored = _campaign("a", "clicked", 20), _campaign("b", "sent", 60)
    assert _index([clicked], [ignored]) < _index([clicked])


def test_it_stays_where_the_campaigns_are_few_and_old():
    """A click 120 days ago, an email ignored 300 days ago: weights 0.630 + 0.315, which is still under the
    evidence floor of 1 - the total that divides is 1 with it and without."""
    clicked, ignored = _campaign("a", "clicked", 120), _campaign("b", "sent", 300)
    assert _index([clicked], [ignored]) == _index([clicked]) > 0


def test_it_stays_where_it_is_0():
    """Nobody can go below 0: who never did anything, and who only reported."""
    ignored = _campaign("b", "sent", 60)
    for theirs in ([], [_campaign("a", "reported", 20)]):
        assert _index(theirs, [ignored]) == _index(theirs) == 0


@pytest.mark.parametrize("guide", ["GoPhish_Integration.md", "Administration.md"])
def test_both_guides_say_the_three(guide):
    said = " ".join((ROOT / "docs" / guide).read_text(encoding="utf-8").split())
    for part in ("can go down, once",
                 "It stays as it is for somebody whose index is 0, or whose campaigns are few and old."):
        assert part in said.replace("can therefore go down", "can go down"), part
