"""
Central, tunable scoring parameters.

Every number the scoring engine uses lives here so the model can be
re-calibrated without touching logic. Values match the locked Capstone 2
specification (severity tier weighting; 180-day decay half-life - 90 days
until Phase 9b tuned it on the team's weight study, docs/Evaluation.md).

NOTE ON SAFETY SCOPE
--------------------
The scoring package only *measures*: it turns interaction-event metadata
(clicked / dwelled / submitted / reported, as booleans and scalars) into
risk figures. It writes no email and sends nothing. Elsewhere the platform
drafts an email for its local runs (Phase 9c: app/ai, api/sim_runs.py), for
made-up people in a demo inbox; simulations to real mailboxes are GoPhish's.
No page is cloned. What a target types on a landing page is never accepted
or stored anywhere in this system (see the credential-handling policy: only
the booleans `submitted` and `breached` are ever recorded).
"""

from __future__ import annotations

# --- Layer 1: Compromise Depth (CD) point values -------------------------
# Cumulative points for each stage a target reaches within one campaign.
CD_POINTS = {
    "opened": 2,                 # email open - unreliable over real inboxes, low weight
    "clicked": 15,               # clicked the link
    "dwell_over_threshold": 5,   # landed and dwelled beyond DWELL_THRESHOLD_SECONDS
    "field_focus": 5,            # focused a credential field
    "typed_no_submit": 10,       # typed into a field without submitting
    "submitted": 30,             # submitted the fake form
    "download": 15,              # opened / "downloaded" a lure attachment or secondary link
    "chatbot_turn": 8,           # per meaningful chatbot turn (capped, see below)
    "chatbot_disclosure": 15,    # disclosed a secret / OTP in the chatbot
}

# Kinds that exclude each other: the first scores only where the second did not
# happen, so one person's depth never has the points of both - typing without
# sending the form, and sending it. The rule is stated here alone: the engine
# (score_campaign) and vector_max_depth, the deepest a person can reach, both
# read it (Phase 9c, H-d).
SCORES_ONLY_WITHOUT = {"typed_no_submit": "submitted"}

DWELL_THRESHOLD_SECONDS = 10     # dwell must exceed this to score
CHATBOT_TURN_CAP = 30            # max total points from chatbot turns
CD_CAP = 100                     # a single campaign cannot exceed this depth

# --- Protective (reporting) behaviour ------------------------------------
# Reporting a simulation is good behaviour and must move the score the
# right way. Reporting without having engaged with the lure zeroes the
# compromise and applies a small negative "protective credit" that pulls
# the decayed aggregate down. Reporting after (or around) any engagement
# dampens the accumulated depth instead.
REPORTED_AFTER_CLICK_MULTIPLIER = 0.4
PROTECTIVE_CREDIT_R = -10.0      # applied as the campaign's severity risk when reported without engaging

# Events that count as ENGAGING with a lure - anything past merely opening
# the email. Not just "clicked": an attachment or chatbot lure compromises
# without a click, so a report only earns the protective credit when none
# of these happened (audit H2).
ENGAGEMENT_EVENTS = frozenset({
    "clicked", "dwell", "field_focus", "typed_no_submit", "submitted",
    "download", "chatbot_turn", "chatbot_disclosure",
})

# --- Layer 2: tier difficulty coefficients -------------------------------
# SEVERITY view (chosen): falling for the hardest, most realistic attack
# is the most dangerous, so Tier 3 carries the highest coefficient. This
# drives the headline HRS.
TIER_SEVERITY = {1: 1.0, 2: 1.3, 3: 1.6}

# INVERTED view: being fooled by an *easy* lure signals higher
# susceptibility, so Tier 1 carries the highest coefficient. This drives
# the secondary Susceptibility Index over the same events.
TIER_SUSCEPTIBILITY = {1: 1.4, 2: 1.2, 3: 1.0}

# --- Layer 3: decay + normalisation --------------------------------------
# 180 days since Phase 9b (the user's answer 1 at its Gate 1, on the team's
# weight study - GATE1_PHASE9B.md 4.1): a score rests on more evidence than at
# 90 days, and it still follows a change in a person sooner than the study's
# proposal of 365. One half-life serves the HRS and the Susceptibility Index.
DECAY_HALF_LIFE_DAYS = 180       # w = 0.5 ** (age_days / half_life)

# (d) for the Susceptibility Index (Phase 9c, D1 - the user's answer 4 at Phase 9b's Gate 1, "SI only";
# GATE1_PHASE9C.md section 5): a campaign the person was sent and did nothing with - its only events of
# theirs "sent" - is ignored. It is never part of the HRS or of its counts, and it counts as 0 in the
# Susceptibility Index's own total, its weight added to the SI's denominator alone, once this many days
# have passed since its last send, as of the moment scored: a campaign sent yesterday is not ignored yet
# (in the team's study every event came within 4.35 days of its launch - GATE1_PHASE9B.md 4.4). A local run
# that ended before these days had passed is not counted at all (engine.cut_short; N3691).
IGNORED_AFTER_DAYS = 7

# Normalisation: campaign risk r = CD * tier lands directly on the 0-100
# band scale, capped at the scale itself. The tier coefficient accelerates
# mid-range failures toward the cap (click on T3 27.2 vs T1 17). Everything
# done on a sign-in page is depth 57, so r is 57.0 on Tier 1 and 74.1 on
# Tier 2, both High, and 91.2 on Tier 3, Critical. (The previous model
# divided by the theoretical ceiling CD_CAPx1.6=160, which compressed a
# Tier-3 credential submit to 57 and a Tier-1 submit to 36 - bands stopped
# meaning what they said. See docs/Administration.md "Calibration".)
CAMPAIGN_RISK_CAP = 100.0

# Aggregation evidence floor: when the decayed weight mass sumw is below this,
# the denominator is floored here, so a lone stale failure fades toward 0
# instead of holding its full value forever (a weighted MEAN cancels the
# weight for a single campaign; the floor restores absolute decay).
EVIDENCE_FLOOR = 1.0

# Score bands over the normalised 0-100 HRS.
BANDS = [
    (0, 24, "Low"),
    (25, 49, "Moderate"),
    (50, 74, "High"),
    (75, 100, "Critical"),
]

# --- Org-risk overlay ----------------------------------------------------
# Priority multiplier by seniority. Kept SEPARATE from the individual HRS:
# it helps an admin prioritise (an exec who fails is a bigger org problem
# than an intern who fails) without penalising a person for their title.
ROLE_SENSITIVITY = {
    "Exec": 2.0,
    "Director": 1.6,
    "Manager": 1.3,
    "Staff": 1.0,
}
DEFAULT_ROLE_SENSITIVITY = 1.0

# --- Attack vectors ------------------------------------------------------
VECTORS = ("link_only", "credential_harvest", "attachment_download", "chatbot", "mixed")

# Which event types each vector can actually produce. Used to compute the
# penetration ratio (how far a target went relative to how far this vector
# could take them). "mixed" is resolved per-target to a concrete vector
# before scoring, so it is not scored directly.
VECTOR_REACHABLE_EVENTS = {
    "link_only": ["opened", "clicked"],
    "credential_harvest": [
        "opened", "clicked", "dwell_over_threshold",
        "field_focus", "typed_no_submit", "submitted",
    ],
    "attachment_download": ["opened", "clicked", "download"],
    "chatbot": ["opened", "clicked", "chatbot_turn", "chatbot_disclosure"],
}


def vector_max_depth(vector: str) -> float:
    """Deepest compromise depth one person can reach in a campaign of a given
    (concrete) vector: of two kinds that exclude each other, the larger."""
    events = VECTOR_REACHABLE_EVENTS.get(vector)
    if not events:
        # Fallback: treat unknown/mixed as full reachable depth.
        return float(CD_CAP)
    # the chatbot's turns: their cap, not a single turn's value
    points = {ev: CHATBOT_TURN_CAP if ev == "chatbot_turn" else CD_POINTS[ev] for ev in events}
    for kind, other in SCORES_ONLY_WITHOUT.items():
        if kind in points and other in points:
            del points[min(kind, other, key=points.get)]
    return float(min(sum(points.values()), CD_CAP))
