"""The team's study of the weights, frozen - Saad Thibian's learned and searched values (Phase 9c, C2;
GATE1_PHASE9C.md decision 30 (1)).

What his study learned and searched, with its source, date, units and caveats, as the scoring model read
(`GET /api/v1/tenants/{tid}/scoring/model`) serves it beside today's constants - which it reads live from
constants.py, never from here: no value of this module is one the formula uses, and nothing else reads it.
Frozen: the study is done, so these change only with a new study (docs/Evaluation.md's table with them - the
document's test is Doc6's, BD-15). Read-only mappings and tuples: no caller can change them at run time.

The values are his result files' own (results_extra.json: his logistic regression's coefficients turned into
points; searched_weights.json: his searched formula), as GATE1_PHASE9B.md section 7 tabled them - except its
"Today" column, written before Phase 9b moved the half-life from 90 to 180 days: today's figures are
constants.py's alone.

Three columns (VALUES), each a mapping of the weights it has. The names follow constants.py where today's
formula has the weight: the nine CD_POINTS stages by their keys; "reported_without_engaging" (today
PROTECTIVE_CREDIT_R); "reported_after_engaging" (today REPORTED_AFTER_CLICK_MULTIPLIER, a multiplier - and his
searched formula's) and "reported_after_engaging_points" (his model's, in points: not the same unit);
"tier_severity" (TIER_SEVERITY, by tier); "peak_share" (the blend's alpha); his searched formula's
"chatbot_turn_cap" (CHATBOT_TURN_CAP) and "half_life_days" (DECAY_HALF_LIFE_DAYS). "feature_half_life_days" is
the fixed half-life of his regression's features - set, not learned.
"""
from __future__ import annotations

from datetime import date
from types import MappingProxyType

SOURCE = ("The team's study of the weights by Saad Thibian - his report and result files of 28 November "
          "2026: his logistic regression's learned weights (results_extra.json) and his searched formula "
          "(searched_weights.json); his scripts re-run in Phase 9b, which matched them (15 December 2026). "
          "docs/Evaluation.md records the study and what was kept.")
DATE = date(2026, 11, 28)
UNITS = ("Points of a campaign's depth, as today's CD_POINTS. The two learned columns - engages (did the "
         "person engage, a click or deeper, in the next campaign) and gives_secret (did they give a secret: "
         "submit the form or tell the chatbot) - are his logistic regression's coefficients turned into "
         "points, each column scaled so that one step equals today's value (engages: clicked = 15; "
         "gives_secret: submitted = 30); their tier weights are relative to Tier 1, peak_share is the "
         "blend's alpha, and reported_after_engaging_points is in points, not a multiplier. His searched "
         "formula (searched) is in today's own units: points, a multiplier for a report after engaging, the "
         "HRS's tier weights, the blend's alpha and a half-life in days.")
CAVEATS = (
    "Synthetic data: one simulated company of 12,000 people from our own simulator, not real staff - how "
    "real staff forget, improve or decline is unknown, and the half-life is the most exposed to it.",
    "His regression's features use a fixed 730-day half-life, so it learns no half-life.",
    "A negative learned value means the step made that outcome less likely in the next campaign - "
    "protective, not a penalty.",
    "A report after engaging is a multiplier today (x0.4 of the depth) and in his searched formula (x0.7), "
    "but a number of points in his model: the units differ.",
    "His searched formula was chosen on validation (the campaigns of January to April 2026) and counts a "
    "campaign the person ignored as zero risk; equally good weight sets put 0.1 % to 4.4 % of the test rows "
    "in High or Critical - a choice about the bands, not about accuracy.",
    "Not adopted as they are: at Phase 9b's Gate 1 (15 December 2026) the half-life moved from 90 to 180 "
    "days, the blend and the -10 credit for a report were kept, and every other weight stayed as it was.",
)


def _frozen(values: dict) -> MappingProxyType:
    return MappingProxyType({k: _frozen(v) if isinstance(v, dict) else v for k, v in values.items()})


VALUES = _frozen({
    # his logistic regression, "who engages next" (results_extra.json learned.engaged; anchor: clicked)
    "engages": {
        "opened": 3.4, "clicked": 15.0, "dwell_over_threshold": -0.1, "field_focus": 3.3,
        "typed_no_submit": -1.5, "submitted": 10.6, "download": 9.9, "chatbot_turn": 1.5,
        "chatbot_disclosure": 1.3, "reported_without_engaging": -16.8,
        "reported_after_engaging_points": -13.2, "tier_severity": {1: 1.0, 2: 1.37, 3: 1.48},
        "peak_share": -0.48, "feature_half_life_days": 730,
    },
    # his logistic regression, "who gives a secret" (results_extra.json learned.gave_secret; anchor:
    # submitted)
    "gives_secret": {
        "opened": 34.0, "clicked": 56.5, "dwell_over_threshold": 8.9, "field_focus": 2.5,
        "typed_no_submit": -7.0, "submitted": 30.0, "download": 35.1, "chatbot_turn": 6.8,
        "chatbot_disclosure": -7.6, "reported_without_engaging": -48.0,
        "reported_after_engaging_points": -58.2, "tier_severity": {1: 1.0, 2: 1.28, 3: 1.27},
        "peak_share": -0.24, "feature_half_life_days": 730,
    },
    # his searched formula, chosen on validation (searched_weights.json)
    "searched": {
        "opened": 10, "clicked": 15, "dwell_over_threshold": 10, "field_focus": 5, "typed_no_submit": 0,
        "submitted": 30, "download": 25, "chatbot_turn": 4, "chatbot_turn_cap": 30, "chatbot_disclosure": 15,
        "reported_without_engaging": 0, "reported_after_engaging": 0.7,
        "tier_severity": {1: 1.4, 2: 1.3, 3: 1.0}, "peak_share": 0, "half_life_days": 2000,
    },
})
