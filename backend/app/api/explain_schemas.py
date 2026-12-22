"""How a score is calculated - the answers of C2's three reads (Phase 9c, area C - PLAN_PHASE9C_BUILD.md
section 8; BD-03).

Area C's own module (2.3: no new model goes into schemas.py). Each answer is written as the plan writes it,
so the console's shape checks (explainApi.js, CC-a) code against the plan: a person's explanation
(PersonExplanationOut, each campaign's CampaignExplanationOut with its steps), a run's (RunExplanationOut)
and the scoring model (ScoringModelOut, Saad's learned values in LearnedOut). Where the plan's shape could
not hold what is served, the difference is a design call: a campaign's `caps` beside the plan's `cap`
(N3253), the learned values by column (N3351), and the Susceptibility Index's side (N3562). A refusal is
ErrorOut ({detail: a sentence}).
"""
from __future__ import annotations

import datetime as dt
from typing import Optional, Union

from pydantic import BaseModel

# a number, or a table of numbers by key (constants.py's CD_POINTS, TIER_SEVERITY by tier, ...)
Number = Union[float, dict[str, float]]


class StepOut(BaseModel):
    """One step of a campaign's depth (engine.Step): its stage - a CD_POINTS key, or "breached" (0 points) -,
    the points it added (the chatbot's turns after their cap) and its words, the engine's reason word for
    word."""
    stage: str
    points: float
    words: str


class CapOut(BaseModel):
    """A cap that held a figure back (engine.Cap; N3253): what it capped - "chatbot_turn" (the turns' points
    together), "depth" (the steps' sum), "risk" (r as it is added into the HRS) or "risk_si" (into the
    Susceptibility Index) -, its limit and the figure before it, in the order applied."""
    what: str
    limit: float
    before: float


class CampaignExplanationOut(BaseModel):
    """One campaign of a person's score, layers 1 to 3 (explanation.CampaignExplanation): the tier and the
    concrete vector it was scored on, its steps, the depth's cap (`cap`: its limit when the steps' sum went
    over it) and every cap (`caps`), the report rule ("protective", "partial_credit" or none), the depth,
    both tier weights, r, its age in days, its decay weight w, its residual today r x w (r as added up: at
    most 100) and its share of the average (rw over the person's denominator); and the Susceptibility Index's
    r and residual (`r_si`, `rw_si` - N3562)."""
    campaign_id: str
    campaign_name: str
    effective_tier: int
    vector: str
    steps: list[StepOut]
    cap: Optional[float]
    caps: list[CapOut]
    report_rule: Optional[str]
    cd: float
    tier_weight_hrs: float
    tier_weight_si: float
    r: float
    age_days: float
    w: float
    rw: float
    share: float
    r_si: float
    rw_si: float


class IgnoredOut(BaseModel):
    """A campaign the person was only sent (explanation.IgnoredExplanation; Phase 9c, D1; N3562): no part of
    the HRS. Once `ignored_after_days` have passed since its last send (`sent_at`) it `counts`: a 0 of weight
    `w` - its age's, as any campaign's - in the Susceptibility Index's own total; before that in neither."""
    campaign_id: str
    campaign_name: str
    sent_at: dt.datetime
    days_since_sent: float
    counts: bool
    age_days: float
    w: float


class PersonExplanationOut(BaseModel):
    """A person's score, live (GET .../dashboard/employees/{id}/explanation): when it was worked out
    (`live_at`), as of how many days ahead of that (`as_of_days` - 0: as of then; more: with no new event -
    C7, N3563), when their stored scores' events were read (`scores_as_of`, as the Overview's "Scores as of";
    none before a first Recompute), their campaigns, and layer 3: the sum of the weights and the evidence
    floor, the average, the peak and its campaign, the organisation's mode and alpha, the blend, the portal's
    baseline floor when it lifts the score, the HRS, its band and the band's bounds, the Susceptibility Index
    and the organisation risk - the figures a Recompute at `live_at` (`as_of_days` later) would store. The
    index's side (N3562): the campaigns they were only sent (`ignored`, the latest sent first - none that
    ended before those days had passed: a local run halted or completed early counts at no later day, N3691),
    the days after its send from which one counts, and the index's own sum of weights (`sum_w_si`: `sum_w`
    and each that counts) - the index is the sum of the campaigns' `rw_si` over it, the evidence floor at
    least."""
    employee_id: str
    live_at: dt.datetime
    as_of_days: int
    scores_as_of: Optional[dt.datetime]
    campaigns: list[CampaignExplanationOut]
    sum_w: float
    evidence_floor: float
    average: float
    peak: float
    peak_campaign_id: Optional[str]
    mode: str
    alpha: float
    blend: float
    risk_floor: Optional[float]
    hrs: float
    band: str
    band_low: float
    band_high: float
    si: float
    org_risk: float
    ignored: list[IgnoredOut]
    ignored_after_days: int
    sum_w_si: float


class RunPersonScoreOut(BaseModel):
    """One person of a local run, as the service scores them (the portal's floor included): the HRS and band
    before the run - as of its send, its events until then, the run's own campaign left out (none before the
    send) -, now, and now without the run's campaign; the run's share is the HRS now less the HRS without
    it. And the run's own score of them, the one a Recompute stores (the manager's N3332): the tier it is
    weighed by now - never the send's -, the depth (`cd`), `r` = the depth x the tier's weight, or the
    protective credit, and the report rule. `cd` and `r` 0 while nothing of it is scored (only sent, or not
    yet). `risk_floor`: the portal's baseline floor when it lifted the HRS now, else none - as
    PersonExplanationOut's (N3643): that HRS is the floor, not the blend of the campaigns."""
    employee_id: str
    hrs_before: Optional[float]
    band_before: Optional[str]
    hrs_now: float
    band_now: str
    hrs_without_run: float
    run_share: float
    tier: int
    cd: float
    r: float
    report_rule: Optional[str]
    risk_floor: Optional[float]


class RunExplanationOut(BaseModel):
    """A local run's explanation (GET .../sim/runs/{id}/explanation): when it started (its send; none before)
    and each of its people who has not left."""
    run_id: str
    started_at: Optional[dt.datetime]
    people: list[RunPersonScoreOut]


class LearnedOut(BaseModel):
    """Saad's study of the weights, frozen (scoring/learned.py): its source, date, units and caveats, and its
    values by column - "engages" and "gives_secret" (his logistic regression's, in points) and "searched" (his
    searched formula) - each a mapping of the weights it has (N3351)."""
    source: str
    date: dt.date
    units: str
    caveats: list[str]
    values: dict[str, dict[str, Number]]


class ScoringModelOut(BaseModel):
    """The scoring model (GET .../scoring/model): today's constants, each by its name in constants.py and read
    live; the organisation's mode and alpha as its scores use them; and Saad's learned values."""
    constants: dict[str, Number]
    mode: str
    alpha: float
    learned: LearnedOut
