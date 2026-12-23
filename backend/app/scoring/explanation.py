"""One person's score, step by step - the engine's explanation (Phase 9c, C1; GATE1_PHASE9C.md 3.7 (1),
decision 29 (1)).

Pure, like the engine, and worked out by the engine's own functions alone - each campaign's steps, caps and
report rule as score_campaign recorded them, the person's layer 3 from weigh() - their ignored campaigns on
the Susceptibility Index's side too (Phase 9c, D1) -, their score from score_of() and the portal's floor from
lift_to_floor() - never a second copy of the formula, so the explanation and the score cannot disagree; a
property test holds it to the stored scores (app/tests/test_explanation_equals_the_stored_scores.py, and
with sends test_explanation_with_sends_equals_the_stored_scores.py). Live and in memory: nothing of it is
stored, so the way back to 9b is untouched. The service explains one person of an organisation's loaded inputs
(TenantScoringInputs.explain), on the trend's path.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from . import constants as C
from .engine import (
    CampaignScore,
    Cap,
    Ignored,
    IgnoredTerm,
    Step,
    Term,
    band_bounds,
    lift_to_floor,
    score_of,
    weigh,
)


@dataclass(frozen=True)
class CampaignExplanation:
    """One campaign of a person's score, layers 1 to 3 as the engine worked them out."""
    campaign_id: object
    effective_tier: int          # the tier it was scored on (a Tier 3 for someone with no manager on file: 2)
    vector: str                  # the concrete vector it was scored on (never "mixed")
    campaign_date: datetime      # what its age is counted from
    engaged: bool                # a step past opening the email - what decides the report rule
    steps: tuple[Step, ...]      # each step's stage, points and words, in the engine's order
    caps: tuple[Cap, ...]        # every cap that held a figure back, in the order applied: the chatbot's
                                 # turns, the depth, then r as added up ("risk", "risk_si")
    cap: Optional[float]         # the depth's cap when the steps' sum went over it, else None
    report_rule: Optional[str]   # engine.PROTECTIVE, engine.PARTIAL_CREDIT or None
    cd: float                    # the compromise depth (as stored: two decimals)
    tier_weight_hrs: float
    tier_weight_si: float
    r: float                     # the HRS's campaign risk (as stored: two decimals)
    r_si: float                  # the Susceptibility Index's
    age_days: float
    w: float                     # its decay weight
    rw: float                    # r as added up x w: its residual today
    rw_si: float
    share: float                 # rw / the person's denominator: its part of the average
    share_si: float              # rw_si / the SI's own denominator: its part of the Susceptibility Index


@dataclass(frozen=True)
class IgnoredExplanation:
    """A campaign the person was sent and did nothing with (Phase 9c, D1): no part of the HRS; on the
    Susceptibility Index's side a 0 of weight w in its own total once IGNORED_AFTER_DAYS have passed since its
    last send (`counts`), before that in neither."""
    campaign_id: object
    campaign_date: datetime      # what its age is counted from
    sent_at: datetime            # its last send: what the wait is counted from
    days_since_sent: float
    counts: bool
    age_days: float
    w: float                     # its decay weight - in the SI's own total when it counts


@dataclass(frozen=True)
class Explanation:
    """A person's score as of `as_of`, step by step: their campaigns, then layer 3's sums - and, on the
    Susceptibility Index's side, their ignored campaigns (Phase 9c, D1)."""
    as_of: datetime
    campaigns: tuple[CampaignExplanation, ...]    # in the order they were scored
    ignored: tuple[IgnoredExplanation, ...]       # in the order given; none of the HRS's figures below
    sum_w: float
    evidence_floor: float        # a sum of weights below it counts as it
    denominator: float           # max(sum_w, evidence_floor)
    average: float               # the residuals' sum / denominator, held to 0..100
    peak: float                  # the worst residual, held to 0..100
    peak_campaign_id: Optional[object]    # its campaign - the summary's "most damaging"; None with none
    mode: str                    # the organisation's aggregation: "average", "peak" or "blend"
    alpha: float
    blend: float                 # alpha x peak + (1 - alpha) x average
    hrs_before_floor: float      # the mode's figure, one decimal: the engine's HRS before the portal's floor
    risk_floor: Optional[float]  # the portal's baseline floor when it lifted the score, else None
    hrs: float                   # as stored: one decimal, the floor applied
    band: str
    band_low: float              # the band runs from band_low up to band_high (engine.band_bounds)
    band_high: float
    sum_w_si: float              # the SI's own total weight: sum_w and each ignored campaign's that counts
    denominator_si: float        # max(sum_w_si, evidence_floor)
    si: float                    # as stored: the residuals' r_si x w added up over denominator_si
    role_sensitivity: float
    org_risk: float              # as stored


def explain(
    campaign_scores: list[CampaignScore],
    seniority_level: Optional[str] = None,
    as_of: Optional[datetime] = None,
    aggregation: str = "average",
    blend_alpha: float = 0.5,
    risk_floor: Optional[float] = None,
    ignored: Sequence[Ignored] = (),
) -> Explanation:
    """The explanation of a person's campaign scores (score_campaign's) and ignored campaigns
    (engine.ignored_campaign's), scored as score_employee scores them with the same arguments and then
    lifted to `risk_floor` as the service lifts a person's score - so its hrs, band, si and org_risk are the
    ones the service gives and stores. Reads the campaign scores only, never changes them."""
    terms: list[Term] = []
    ignored_terms: list[IgnoredTerm] = []
    weighing = weigh(campaign_scores, seniority_level, as_of, aggregation, blend_alpha, terms=terms,
                     ignored=ignored, ignored_terms=ignored_terms)
    es = score_of(campaign_scores, weighing)
    before = es.hrs
    lifted = lift_to_floor(es, risk_floor)
    band_low, band_high = band_bounds(es.hrs_band)
    peak = weighing.peak_index
    return Explanation(
        as_of=weighing.as_of,
        campaigns=tuple(_campaign(cs, t, weighing.denominator, weighing.denominator_si)
                        for cs, t in zip(campaign_scores, terms, strict=True)),
        ignored=tuple(IgnoredExplanation(ig.campaign_id, ig.campaign_date, ig.sent_at, t.days_since_sent,
                                         t.counts, t.age_days, t.w)
                      for ig, t in zip(ignored, ignored_terms, strict=True)),
        sum_w=weighing.sum_w, evidence_floor=C.EVIDENCE_FLOOR, denominator=weighing.denominator,
        average=weighing.average, peak=weighing.peak,
        peak_campaign_id=None if peak is None else campaign_scores[peak].campaign_id,
        mode=weighing.mode, alpha=weighing.alpha, blend=weighing.blend, hrs_before_floor=before,
        risk_floor=float(risk_floor) if lifted else None, hrs=es.hrs, band=es.hrs_band,
        band_low=band_low, band_high=band_high, sum_w_si=weighing.sum_w_si,
        denominator_si=weighing.denominator_si, si=es.susceptibility_index,
        role_sensitivity=es.role_sensitivity, org_risk=es.org_risk,
    )


def _campaign(cs: CampaignScore, term: Term, denominator: float,
              denominator_si: float) -> CampaignExplanation:
    """A campaign's part: its score's own figures, its term of the weighing, and r's caps when it was added up
    (the term's r below the campaign's); its shares over the HRS's denominator and the SI's own."""
    caps = cs.caps
    if term.r < cs.campaign_risk_severity:
        caps += (Cap("risk", term.r, cs.campaign_risk_severity),)
    if term.r_si < cs.campaign_risk_susceptibility:
        caps += (Cap("risk_si", term.r_si, cs.campaign_risk_susceptibility),)
    return CampaignExplanation(
        campaign_id=cs.campaign_id, effective_tier=cs.tier, vector=cs.vector, campaign_date=cs.campaign_date,
        engaged=cs.engaged, steps=cs.steps, caps=caps,
        cap=next((c.limit for c in cs.caps if c.what == "depth"), None), report_rule=cs.report_rule,
        cd=cs.compromise_depth, tier_weight_hrs=cs.tier_coefficient_severity,
        tier_weight_si=cs.tier_coefficient_susceptibility, r=cs.campaign_risk_severity,
        r_si=cs.campaign_risk_susceptibility, age_days=term.age_days, w=term.w, rw=term.rw,
        rw_si=term.rw_si, share=term.rw / denominator, share_si=term.rw_si / denominator_si,
    )
