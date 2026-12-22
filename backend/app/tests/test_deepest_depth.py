"""Phase 9c, H-d - the deepest depth a campaign can reach (constants.vector_max_depth): what a person's share
("reached 61%" in their details, penetration_ratio) is of.

The user's answer of 22 December 2026 ("Correct it"). Typing without sending the form and sending it are
alternatives: one person's depth never counts both. The sum of every step of a sign-in page - 2 + 15 + 5 + 5 +
10 + 30 = 67 - counted both, so nobody could reach 100 %: a person who did all there is to do has 57 and read
"reached 85%" beside the run's own "57 of at most 57 points". The two count once, the larger: 57 of 57.

Which kinds exclude each other is stated once, constants.SCORES_ONLY_WITHOUT, beside the points; the engine
and vector_max_depth both read it there. Only the share moves: no depth, risk, HRS, Susceptibility Index,
band, summary or organisation risk (below, on the generator's organisations). A stored share is of the
Recompute that wrote it: it follows at the next one.

By hand from constants.py's points: opened 2, clicked 15, a stay above 10 s 5, a credential field focused 5,
typed without sending 10, the form sent 30, a download 15, the chatbot's turns 8 each and 30 at most, a
disclosure 15; the depth at most 100.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import asdict
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

import pytest

from app.scoring import CampaignContext, Event, score_campaign, score_employee
from app.scoring import constants as C
from app.synthetic import generate_dataset

NOW = datetime(2027, 1, 15, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parents[3]
TRACE_JS = ROOT / "frontend/src/components/simulations/trace.js"
TIERS_DOC = ROOT / "docs/lure_tier_definitions.md"
DEEPEST = {"link_only": 17,                 # 2 + 15
           "credential_harvest": 57,        # 2 + 15 + 5 + 5 + 30: typing's 10 or the form's 30, never both
           "attachment_download": 32,       # 2 + 15 + 15
           "chatbot": 62}                   # 2 + 15 + 30 (4 turns are 32, over their cap) + 15


def _happened(steps):
    """The events of these steps of the depth, as they are stored: a stay of 11 s, four chatbot turns."""
    stored = {"dwell_over_threshold": [Event("dwell", value=11.0)],
              "chatbot_turn": [Event("chatbot_turn")] * 4}
    return [event for step in steps for event in stored.get(step, [Event(step)])]


def _scored(steps, vector, tier=1):
    return score_campaign(_happened(steps), CampaignContext("c", tier, vector, NOW))


# --- the deepest of each vector -----------------------------------------------------------------------------
def test_the_deepest_depth_of_each_vector():
    assert {vector: C.vector_max_depth(vector) for vector in C.VECTOR_REACHABLE_EVENTS} == DEEPEST


@pytest.mark.parametrize("vector", ["mixed", "a vector it does not know"])
def test_a_vector_not_resolved_to_a_concrete_one_is_of_the_whole_scale(vector):
    """"mixed" is resolved before scoring, so no person's campaign should have it. Every step there is comes
    to 2 + 15 + 5 + 5 + 30 + 15 + 30 + 15 = 117, over the 100 a depth may have."""
    assert C.vector_max_depth(vector) == 100


@pytest.mark.parametrize("vector, deepest", DEEPEST.items())
def test_the_deepest_is_what_a_person_can_reach_and_no_more(vector, deepest):
    """Everything a person can do in a campaign of each vector - every set of its steps - through the engine:
    the deepest of them is the vector's, its share is 1, and only it has 1."""
    steps = C.VECTOR_REACHABLE_EVENTS[vector]
    reached = [_scored(did, vector) for n in range(len(steps) + 1) for did in combinations(steps, n)]
    assert max(cs.compromise_depth for cs in reached) == deepest
    for cs in reached:
        assert (cs.penetration_ratio == 1) == (cs.compromise_depth == deepest), cs.reasons
        assert cs.penetration_ratio == round(cs.compromise_depth / deepest, 3), cs.reasons


# --- the shares, by hand ------------------------------------------------------------------------------------
@pytest.mark.parametrize("did, depth, share", [
    (("opened", "clicked", "dwell_over_threshold", "field_focus", "typed_no_submit", "submitted"),
     57, 1),                                                          # 2 + 15 + 5 + 5 + 30: all there is
    (("opened", "clicked", "dwell_over_threshold", "field_focus", "submitted"), 57, 1),
    (("opened", "clicked", "dwell_over_threshold", "field_focus", "typed_no_submit"),
     37, 0.649),                                                      # 2 + 15 + 5 + 5 + 10; 37 / 57 = 0.6491
    (("clicked", "field_focus", "typed_no_submit", "dwell_over_threshold"),
     35, 0.614),                                                      # 15 + 5 + 10 + 5; 35 / 57 = 0.6140
    (("opened", "clicked"), 17, 0.298),                               # 17 / 57 = 0.2982
    ((), 0, 0),
])
def test_a_share_on_a_sign_in_page(did, depth, share):
    cs = _scored(did, "credential_harvest")
    assert (cs.compromise_depth, cs.penetration_ratio) == (depth, share)


def test_a_share_after_a_report_is_of_the_dampened_depth():
    """All of it, then reported: 57 x 0.4 = 22.8 of 57 = 0.4."""
    did = [*C.VECTOR_REACHABLE_EVENTS["credential_harvest"], "reported"]
    cs = _scored(did, "credential_harvest")
    assert (cs.compromise_depth, cs.penetration_ratio) == (22.8, 0.4)


@pytest.mark.parametrize("vector", [*DEEPEST, "mixed"])
def test_a_share_is_at_most_1_whatever_is_stored(vector):
    """An event a campaign's vector does not have (a webhook may bring one) can take the depth past the
    vector's deepest: the share stays 1. Every kind there is: 117, at most 100."""
    cs = _scored(C.CD_POINTS, vector)
    assert (cs.compromise_depth, cs.penetration_ratio) == (100, 1)


# --- the rule, stated once ----------------------------------------------------------------------------------
def test_the_kinds_that_exclude_each_other():
    assert C.SCORES_ONLY_WITHOUT == {"typed_no_submit": "submitted"}


@pytest.mark.parametrize("kind, other", C.SCORES_ONLY_WITHOUT.items())
def test_the_engine_counts_one_of_the_two(kind, other):
    """Of every pair in the table - so that one added there and forgotten in the engine is told."""
    assert [step.stage for step in _scored([kind, other], "credential_harvest").steps] == [other]
    assert [step.stage for step in _scored([kind], "credential_harvest").steps] == [kind]


def test_the_engine_and_the_deepest_read_the_one_rule(monkeypatch):
    """Without it both count both: 2 + 15 + 5 + 5 + 10 + 30 = 67, and all of it is still a share of 1. So
    neither holds a copy of its own."""
    monkeypatch.setattr(C, "SCORES_ONLY_WITHOUT", {})
    assert C.vector_max_depth("credential_harvest") == 67
    cs = _scored(C.VECTOR_REACHABLE_EVENTS["credential_harvest"], "credential_harvest")
    assert (cs.compromise_depth, cs.penetration_ratio) == (67, 1)


@pytest.mark.parametrize("typed, sent, deepest", [(10, 30, 57), (40, 30, 67), (30, 30, 57), (10, 90, 100)])
def test_the_larger_of_the_two_counts(monkeypatch, typed, sent, deepest):
    """2 + 15 + 5 + 5 = 27, and the larger: were typing worth 40, a person who typed and did not send would be
    the deepest, 27 + 40 = 67. And were the form worth 90, 117: over the 100 a depth may have."""
    monkeypatch.setitem(C.CD_POINTS, "typed_no_submit", typed)
    monkeypatch.setitem(C.CD_POINTS, "submitted", sent)
    assert C.vector_max_depth("credential_harvest") == deepest


@pytest.mark.parametrize("the_one, deepest", [("typed_no_submit", 27), ("submitted", 47)])
def test_a_vector_with_one_of_the_two_counts_it(monkeypatch, the_one, deepest):
    """A page that asks and cannot send, or sends with nothing to type: 2 + 15 = 17, and its 10 or its 30."""
    monkeypatch.setitem(C.VECTOR_REACHABLE_EVENTS, "link_only", ["opened", "clicked", the_one])
    assert C.vector_max_depth("link_only") == deepest


# --- the run's page says the same figure --------------------------------------------------------------------
def test_the_live_traces_most_is_the_deepest_depth():
    """trace.js's own copy ("57 of at most 57 points") is held here to the function itself, so that the run's
    page and a person's details cannot part again; the console's test holds it to the table
    (LiveTrace.test.jsx)."""
    [(form, link)] = re.findall(r"\nconst MOST = \{ form: (\d+), link: (\d+) \};\n",
                                TRACE_JS.read_text(encoding="utf-8"))
    assert int(form) == C.vector_max_depth("credential_harvest")
    assert int(link) == C.vector_max_depth("link_only")


def test_the_tier_document_has_these_figures():
    """docs/lure_tier_definitions.md: both tables of the vectors (sections 4 and 7), the worked shares
    (section 8) - each its stages' sum of its vector's deepest - and Example B, a whole submit by tier."""
    text = TIERS_DOC.read_text(encoding="utf-8")
    for vector, deepest in DEEPEST.items():
        reference, breakdown = re.findall(rf"^\| `{vector}` \| .*$", text, re.M)
        assert f" | {deepest} | " in reference and breakdown.endswith(f" | {deepest} |"), vector
    examples = re.findall(r"^\| ([^|]+) \| ([\d+]+) \| (\d+) \| (\d+) \| (\d\.\d\d) \|$", text,
                          re.M)
    lures = {"Credential": "credential_harvest", "Link-only": "link_only",
             "Attachment": "attachment_download"}
    assert [(lures[what.split()[0]], int(depth), share) for what, _, depth, _, share in examples] == [
        ("credential_harvest", 27, "0.47"), ("credential_harvest", 57, "1.00"),   # 27 / 57 = 0.474
        ("link_only", 17, "1.00"), ("attachment_download", 17, "0.53")]           # 17 / 32 = 0.531
    for what, stages, depth, deepest, share in examples:
        assert sum(int(points) for points in stages.split("+")) == int(depth), what
        assert int(deepest) == DEEPEST[lures[what.split()[0]]], what
        assert f"{int(depth) / int(deepest):.2f}" == share, what
    assert "(CD = 2+15+5+5+30 = 57;" in text
    by_tier = [[(float(risk), band) for risk, band in re.findall(r"([\d.]+) \((\w+)\)", row)]
               for row in re.findall(r"^\| (?:Severity|Susceptibility) `r = 57 x t` \|.*$", text, re.M)]
    assert by_tier == [[(57.0, "High"), (74.1, "High"), (91.2, "Critical")],      # x 1.0, x 1.3, x 1.6
                       [(79.8, "Critical"), (68.4, "High"), (57.0, "High")]]      # x 1.4, x 1.2, x 1.0
    assert "`r = 57 x tier`" in text and "67 x t" not in text
    # the shares saved before are said to follow
    assert ("Percentages saved before 22 December 2026 still counted both the typing and the sent form for a "
            "credential lure (67); the next recompute corrects them.") in " ".join(text.split())


# --- and nothing else moves ---------------------------------------------------------------------------------
def _former(vector):
    """vector_max_depth as it was: every step the vector can reach, the typing and the form both."""
    steps = C.VECTOR_REACHABLE_EVENTS.get(vector)
    if not steps:
        return 100.0
    return float(min(sum(30 if step == "chatbot_turn" else C.CD_POINTS[step] for step in steps), 100))


def _organisation(seed, n_employees, n_campaigns, mode):
    """Everybody of one generated organisation, scored: {person: their EmployeeScore, as a dict}."""
    made = generate_dataset(n_employees=n_employees, n_campaigns=n_campaigns, seed=seed, now=NOW)
    events, dates = defaultdict(list), {c.campaign_id: c.campaign_date for c in made.campaigns}
    for ev in made.events:
        events[ev.employee_id, ev.campaign_id].append(
            Event(ev.event_type, value=ev.value, breached=ev.breached, occurred_at=ev.occurred_at))
    scores = defaultdict(list)
    for (who, campaign), did in events.items():
        vector, tier = made.assigned[campaign, who]
        scores[who].append(score_campaign(did, CampaignContext(campaign, tier, vector, dates[campaign])))
    return {who.employee_id: asdict(score_employee(scores[who.employee_id], who.seniority_level, NOW, mode))
            for who in made.employees}


def _to_3_digits(share):
    """A share as it is stored: to 3 digits - either neighbour of a tie, as 6.8 / 32 = 0.2125 is."""
    return pytest.approx(share, abs=0.000501)


def _shares_taken_out(people):
    """The shares, taken out of the scores: [(vector, depth, share)] in one fixed order."""
    return [(cs["vector"], cs["compromise_depth"], cs.pop("penetration_ratio"))
            for score in people.values() for cs in score["campaign_scores"]]


@pytest.mark.parametrize("mode", ["blend", "average", "peak"])
@pytest.mark.parametrize("seed, n_employees, n_campaigns", [(42, 60, 8), (7, 120, 15), (2027, 80, 25)])
def test_on_generated_organisations_only_the_share_moves(monkeypatch, seed, n_employees, n_campaigns, mode):
    now = _organisation(seed, n_employees, n_campaigns, mode)
    with monkeypatch.context() as as_it_was:
        as_it_was.setattr(C, "vector_max_depth", _former)
        before = _organisation(seed, n_employees, n_campaigns, mode)
    shares_now, shares_before = _shares_taken_out(now), _shares_taken_out(before)
    assert now == before                      # depth, r, HRS, band, index, organisation risk, words: all
    moved = 0
    for (vector, depth, share), (_, _, was) in zip(shares_now, shares_before, strict=True):
        assert share == _to_3_digits(depth / DEEPEST[vector]) and share <= 1
        if vector == "credential_harvest" and depth:
            assert was == _to_3_digits(depth / 67) and was < share
            moved += 1
        else:
            assert was == share
    assert moved and any(share == 1 for vector, _, share in shares_now if vector == "credential_harvest")
