"""Phase 9c, C1 (PLAN_PHASE9C_BUILD.md section 8; GATE1_PHASE9C.md 3.7 (1), decision 29 (1); TR-07):
the engine records each step of a campaign's depth - its stage, its points and its words - beside the
word reasons, which stay exactly as 9b wrote them (9b's drawer lights its ladder by their words,
frontend/src/components/shared.jsx RUNGS).

Every place that adds to the depth records its step: add() (engine.py), the chatbot's turns (their
points after CHATBOT_TURN_CAP) and its disclosure, and the breached password (a step of 0 points). The
caps that held a figure back and the report rule the depth went through are recorded beside the steps,
so that the steps, with the cap and the report rule, give the engine's depth - checked on every campaign
of the generator's data (TR-07).

The figures are written by hand from constants.py at 7f2c4d8: the points opened 2, clicked 15, a stay
over 10 s 5, a focused credential field 5, typed without sending 10, the form sent 30, a download 15, a
chatbot turn 8 (all turns at most 30), a disclosure 15; the depth at most 100; a report after engaging
x0.4; a report alone r -10.
"""
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import pytest

from app.scoring import CampaignContext, Event, engine, score_campaign
from app.synthetic import generate_dataset

NOW = datetime(2027, 1, 15, tzinfo=timezone.utc)

# 9b's words, by hand from engine.py at 7f2c4d8 (score_campaign)
OPENED = "opened the email"
CLICKED = "clicked the link"
DWELLED = "dwelled >10s on the landing page"
FOCUSED = "focused a credential field"
TYPED = "typed credentials without submitting"
SUBMITTED = "submitted the fake form"
BREACHED = "submitted password was found in a breach corpus"
DOWNLOADED = "opened/downloaded the lure attachment"
DISCLOSED = "disclosed a secret/OTP to the chatbot"
PROTECTIVE = "reported the simulation without engaging with it (protective)"
PARTIAL = "reported the simulation, but had also engaged with it (partial credit)"
NOTHING = "no interaction recorded"


def turns(n):
    return f"engaged the chatbot for {n} turn(s)"


def ctx(tier=1, vector="credential_harvest", days_ago=0, cid="c"):
    return CampaignContext(campaign_id=cid, tier=tier, vector=vector,
                           campaign_date=NOW - timedelta(days=days_ago))


def events(*kinds, dwell=30.0, breached=None):
    """The events of `kinds` - a stay of `dwell` seconds, a sent form `breached` or not; "turn3" is three
    chatbot turns."""
    out = []
    for kind in kinds:
        if kind.startswith("turn"):
            out += [Event("chatbot_turn") for _ in range(int(kind[4:]))]
        else:
            out.append(Event(kind, value=dwell if kind == "dwell" else None,
                             breached=breached if kind == "submitted" else None))
    return out


EVERY_STAGE = ("opened", "clicked", "dwell", "field_focus", "typed_no_submit", "submitted", "download",
               "turn5", "chatbot_disclosure")


# --- the word reasons stay as 9b wrote them ---------------------------------------------------------------
@pytest.mark.parametrize("kinds, kw, reasons", [
    ((), {}, [NOTHING]),
    (("opened",), {}, [OPENED]),
    (("opened", "clicked"), {}, [OPENED, CLICKED]),
    (("clicked", "dwell", "field_focus", "typed_no_submit"), {}, [CLICKED, DWELLED, FOCUSED, TYPED]),
    (("clicked", "typed_no_submit", "submitted"), {"breached": True}, [CLICKED, SUBMITTED, BREACHED]),
    (("clicked", "submitted"), {"breached": False}, [CLICKED, SUBMITTED]),
    (("clicked", "dwell"), {"dwell": 10.0}, [CLICKED]),                 # 10 s is not over 10 s
    (("download",), {}, [DOWNLOADED]),
    (("turn3", "chatbot_disclosure"), {}, [turns(3), DISCLOSED]),
    (("reported",), {}, [PROTECTIVE]),
    (("opened", "reported"), {}, [PROTECTIVE]),                         # an open is no engagement
    (("clicked", "reported"), {}, [CLICKED, PARTIAL]),
    (("dwell",), {"dwell": 4.0}, [NOTHING]),                            # engaged, yet no step
    (("dwell", "reported"), {"dwell": 4.0}, [PARTIAL]),
    (EVERY_STAGE + ("reported",), {"breached": True},
     [OPENED, CLICKED, DWELLED, FOCUSED, SUBMITTED, BREACHED, DOWNLOADED, turns(5), DISCLOSED, PARTIAL]),
])
def test_the_word_reasons_stay_as_9b_wrote_them(kinds, kw, reasons):
    """A pin: it passed on 9b's engine before the steps came, and must still - word for word, in its order."""
    assert score_campaign(events(*kinds, **kw), ctx()).reasons == reasons


# --- the steps ----------------------------------------------------------------------------------------------
def test_each_step_its_stage_points_and_words_in_the_engines_order():
    cs = score_campaign(events("opened", "clicked", "dwell", "field_focus", "typed_no_submit", "submitted",
                               breached=True), ctx())
    assert cs.steps == (engine.Step("opened", 2, OPENED), engine.Step("clicked", 15, CLICKED),
                        engine.Step("dwell_over_threshold", 5, DWELLED),
                        engine.Step("field_focus", 5, FOCUSED), engine.Step("submitted", 30, SUBMITTED),
                        engine.Step("breached", 0, BREACHED))
    # typed without sending is no step once the form is sent; 2 + 15 + 5 + 5 + 30 + 0 = 57
    assert (cs.compromise_depth, cs.caps, cs.report_rule) == (57, (), None)
    assert [s.words for s in cs.steps] == cs.reasons


def test_a_step_reads_by_its_names():
    step = score_campaign(events("clicked"), ctx()).steps[0]
    assert (step.stage, step.points, step.words) == ("clicked", 15, CLICKED)


def test_typed_without_sending_and_a_short_stay():
    cs = score_campaign(events("clicked", "dwell", "typed_no_submit", dwell=10.0), ctx())
    assert cs.steps == (engine.Step("clicked", 15, CLICKED), engine.Step("typed_no_submit", 10, TYPED))
    assert cs.compromise_depth == 25


def test_a_download_and_the_chatbots_turns_under_their_cap():
    cs = score_campaign(events("download", "turn3", "chatbot_disclosure"), ctx(vector="chatbot"))
    # 15 + 3 x 8 + 15 = 54
    assert cs.steps == (engine.Step("download", 15, DOWNLOADED), engine.Step("chatbot_turn", 24, turns(3)),
                        engine.Step("chatbot_disclosure", 15, DISCLOSED))
    assert (cs.compromise_depth, cs.caps) == (54, ())


@pytest.mark.parametrize("n, earned", [(4, 32), (7, 56)])
def test_the_chatbots_turns_over_their_cap(n, earned):
    """4 turns are 32 points, over the 30 all turns may give: the step gives 30, and the cap says so."""
    cs = score_campaign(events("clicked", f"turn{n}"), ctx(vector="chatbot"))
    assert cs.steps == (engine.Step("clicked", 15, CLICKED), engine.Step("chatbot_turn", 30, turns(n)))
    assert cs.caps == (engine.Cap("chatbot_turn", 30, earned),)
    assert cs.compromise_depth == 45
    cap = cs.caps[0]
    assert (cap.what, cap.limit, cap.before) == ("chatbot_turn", 30, earned)


def test_the_depth_over_its_cap():
    """Every stage in one campaign: 2 + 15 + 5 + 5 + 30 + 0 + 15 + 30 (5 turns, 40 capped) + 15 = 117, at most
    100."""
    cs = score_campaign(events(*EVERY_STAGE, breached=True), ctx(tier=3, vector="mixed"))
    assert [s.points for s in cs.steps] == [2, 15, 5, 5, 30, 0, 15, 30, 15]
    assert cs.caps == (engine.Cap("chatbot_turn", 30, 40), engine.Cap("depth", 100, 117))
    assert (cs.compromise_depth, cs.report_rule) == (100, None)


def test_nothing_recorded_is_no_step():
    cs = score_campaign([], ctx())
    assert (cs.steps, cs.caps, cs.report_rule, cs.reasons) == ((), (), None, [NOTHING])


# --- the report rule ----------------------------------------------------------------------------------------
def test_a_report_alone_is_the_protective_rule():
    cs = score_campaign(events("reported"), ctx(tier=3))
    assert (cs.steps, cs.report_rule, cs.compromise_depth) == ((), "protective", 0)
    assert (cs.campaign_risk_severity, cs.campaign_risk_susceptibility) == (-10, 0)


def test_an_open_then_a_report_keeps_its_step_under_the_protective_rule():
    """The reasons are replaced by the protective one (9b); the step of the open stays - what happened - and
    the rule says why the depth is 0."""
    cs = score_campaign(events("opened", "reported"), ctx())
    assert cs.steps == (engine.Step("opened", 2, OPENED),)
    assert (cs.report_rule, cs.compromise_depth, cs.reasons) == ("protective", 0, [PROTECTIVE])


def test_a_report_after_engaging_is_the_partial_credit_rule():
    cs = score_campaign(events("clicked", "reported"), ctx())
    assert cs.steps == (engine.Step("clicked", 15, CLICKED),)
    assert (cs.report_rule, cs.compromise_depth) == ("partial_credit", 6.0)      # 15 x 0.4


def test_the_cap_then_the_report_rule():
    cs = score_campaign(events(*EVERY_STAGE, "reported"), ctx(tier=3, vector="mixed"))
    assert cs.caps[-1] == engine.Cap("depth", 100, 117)
    assert (cs.report_rule, cs.compromise_depth) == ("partial_credit", 40.0)     # 100 x 0.4


def test_no_report_no_rule():
    assert score_campaign(events("clicked", "submitted"), ctx()).report_rule is None


# --- TR-07: on the generator's data, the steps with the cap and the report rule give the engine's depth ---
POINTS = {"opened": 2, "clicked": 15, "dwell_over_threshold": 5, "field_focus": 5, "typed_no_submit": 10,
          "submitted": 30, "download": 15, "chatbot_disclosure": 15}


def _the_generators_campaigns(seed, n_employees, n_campaigns):
    """(its events' kinds, its CampaignScore) for every campaign of every person the generator made."""
    ds = generate_dataset(n_employees=n_employees, n_campaigns=n_campaigns, seed=seed, now=NOW)
    grouped = defaultdict(list)
    for ev in ds.events:
        grouped[(ev.employee_id, ev.campaign_id)].append(
            Event(ev.event_type, value=ev.value, breached=ev.breached, occurred_at=ev.occurred_at))
    dates = {c.campaign_id: c.campaign_date for c in ds.campaigns}
    for (eid, cid), evs in grouped.items():
        vector, tier = ds.assigned[(cid, eid)]
        yield [e.event_type for e in evs], score_campaign(evs, CampaignContext(cid, tier, vector, dates[cid]))


@pytest.mark.parametrize("seed, n_employees, n_campaigns", [(42, 60, 8), (7, 120, 15), (2027, 80, 25)])
def test_on_the_generators_data_the_steps_give_the_engines_depth(seed, n_employees, n_campaigns):
    seen = defaultdict(int)
    for kinds, cs in _the_generators_campaigns(seed, n_employees, n_campaigns):
        n_turns = kinds.count("chatbot_turn")
        for step in cs.steps:
            if step.stage == "chatbot_turn":
                assert step.points == min(8 * n_turns, 30)
            elif step.stage == "breached":
                assert step.points == 0
            else:
                assert step.points == POINTS[step.stage]
        turn_caps = [c for c in cs.caps if c.what == "chatbot_turn"]
        assert turn_caps == ([engine.Cap("chatbot_turn", 30, 8 * n_turns)] if 8 * n_turns > 30 else [])
        total = sum(step.points for step in cs.steps)
        depth_caps = [c for c in cs.caps if c.what == "depth"]
        assert depth_caps == ([engine.Cap("depth", 100, total)] if total > 100 else [])
        capped = min(total, 100)
        engaged = any(k not in ("opened", "reported") for k in kinds)
        if "reported" in kinds and not engaged:
            assert cs.report_rule == "protective"
            depth, words = 0.0, [PROTECTIVE]
        elif "reported" in kinds:
            assert cs.report_rule == "partial_credit"
            depth, words = capped * 0.4, [s.words for s in cs.steps] + [PARTIAL]
        else:
            assert cs.report_rule is None
            depth, words = capped, [s.words for s in cs.steps]
        assert round(depth, 2) == cs.compromise_depth, (kinds, cs.steps)
        assert cs.reasons == (words or [NOTHING]), kinds
        seen[cs.report_rule] += 1
        seen["turn cap"] += bool(turn_caps)
        seen["breached"] += any(s.stage == "breached" for s in cs.steps)
    # the generator's data reaches every rule this test reads (a seed that did not would test less)
    rules = (None, "protective", "partial_credit", "turn cap", "breached")
    assert all(seen[key] for key in rules), dict(seen)
