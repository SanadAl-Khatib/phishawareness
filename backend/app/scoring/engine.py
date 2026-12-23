"""
The scoring engine - the analytical heart of the platform.

Pure, dependency-free functions so the logic can be unit-tested in
isolation and reused by the API, the synthetic generator, and the
evaluation harness alike.

Pipeline (per the locked spec):

    Layer 1  Compromise Depth (CD)   cumulative per-campaign points, capped
    Layer 2  Tier coefficient (T)    r = CD * T   (severity for HRS)
    Layer 3  Decayed aggregate       residual r*w, r capped at 100 and
                                     w = 0.5^(age_days / DECAY_HALF_LIFE_DAYS)
             HRS_average = sum(r*w) / max(sumw, 1)    the evidence floor fades
                                                      a lone stale campaign
             HRS_peak    = max(r*w)                   the worst residual today
             HRS = alpha*HRS_peak + (1-alpha)*HRS_average   the blend, the
             service's default (or the average or the peak alone), in 0-100

    + Penetration ratio    (secondary)  depth reached / deepest reachable
    + Susceptibility Index (secondary)  same events, inverted tier weighting
    + Org-risk overlay     (dashboard)  HRS * role_sensitivity, kept separate

Each campaign's steps (stage, points, words) are recorded beside its word reasons, and
explanation.explain shows a person's score step by step through these same functions
(Phase 9c, C1).

A campaign whose only events are sends is ignored (ignored_campaign): no part of the HRS or
its counts, and a 0 in the Susceptibility Index's own total once IGNORED_AFTER_DAYS have
passed since its send - (d), Phase 9c, D1.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import NamedTuple, Optional

from app.timeutil import as_utc

from . import constants as C

# The report rule a campaign's depth went through (CampaignScore.report_rule; Phase 9c, C1)
PROTECTIVE = "protective"           # reported without engaging: CD 0, r PROTECTIVE_CREDIT_R (HRS) and 0 (SI)
PARTIAL_CREDIT = "partial_credit"   # reported after engaging: CD x REPORTED_AFTER_CLICK_MULTIPLIER
BREACHED = "breached"               # the stage of the breached password's step: 0 points, a reason of its own

# The send's kind of event (models.EventType.sent; Phase 9c, D1): who was sent a campaign. It adds nothing to
# a campaign's depth; a campaign whose only events are sends is ignored (ignored_campaign).
SENT = "sent"

# A person's summary (EmployeeScore.summary, stored with the scores and shown by the drawer): with no
# campaign scored, these words; else the HRS and its band first (said_hrs), then the Susceptibility Index, the
# count and the campaign weighing most today. Under the portal's baseline floor its first words say the
# floored HRS (lift_to_floor - Phase 9c, C3: 9b kept the HRS from before the floor there). The ignored
# campaigns that count in the Susceptibility Index are said after the count - "and 2 ignored" - and with no
# campaign scored after these words, "No campaigns scored yet; 2 ignored." (Phase 9c, D1).
NO_CAMPAIGNS = "No campaigns scored yet."
HELD_AT_THE_FLOOR = "held at the remediation portal's baseline floor"
# score_of's no-campaign words, exactly: NO_CAMPAIGNS, or with how many ignored campaigns count (lift_to_floor
# reads them)
_NONE_SCORED = re.compile(re.escape(NO_CAMPAIGNS[:-1]) + r"(; [1-9][0-9]* ignored)?\.")


class Step(NamedTuple):
    """One step of a campaign's depth (Phase 9c, C1): its stage (a CD_POINTS key, or BREACHED), the points it
    added - the chatbot's turns after CHATBOT_TURN_CAP - and its words: the reason the engine gives for it,
    word for word. Recorded where the points are added, beside the reasons, so the two cannot drift."""
    stage: str
    points: float
    words: str


class Cap(NamedTuple):
    """A cap that held a figure back (Phase 9c, C1): what it capped ("chatbot_turn" - all turns' points;
    "depth" - the steps' sum; in an explanation also "risk" and "risk_si" - r as added up), its limit and the
    figure before it."""
    what: str
    limit: float
    before: float


# --------------------------------------------------------------------------
# Inputs
# --------------------------------------------------------------------------
@dataclass
class Event:
    """A single interaction-event record for one target in one campaign.

    `value` carries the scalar for events that need one:
      - dwell            -> seconds on the landing page
      - chatbot_turn     -> (unused; each turn is one Event)
    `breached` is only meaningful on a `submitted` event: whether the
    password is known from a leak, as the script that sent the event says -
    no page of this repository makes that check. The password itself is
    never present here - only this boolean.
    """
    event_type: str
    value: Optional[float] = None
    occurred_at: Optional[datetime] = None
    breached: Optional[bool] = None


@dataclass
class CampaignContext:
    """The facts about the campaign a set of events belongs to."""
    campaign_id: object
    tier: int
    vector: str                      # concrete vector (never "mixed")
    campaign_date: datetime


# --------------------------------------------------------------------------
# Outputs
# --------------------------------------------------------------------------
@dataclass
class CampaignScore:
    campaign_id: object
    tier: int
    vector: str
    compromise_depth: float
    tier_coefficient_severity: float
    campaign_risk_severity: float          # r = CD * T (severity)
    tier_coefficient_susceptibility: float
    campaign_risk_susceptibility: float    # r = CD * T (inverted)
    penetration_ratio: float               # 0..1
    # any step past opening the email (ENGAGEMENT_EVENTS) - the test that decides the protective credit;
    # what the portal counts as a phishing failure (EmployeeScore.campaigns_engaged; Phase 9b, N2926)
    engaged: bool
    reported: bool
    reported_without_engagement: bool      # reported, and engaged with nothing
    breached: bool
    campaign_date: datetime
    reasons: list[str] = field(default_factory=list)
    # Phase 9c, C1 (decision 29 (1)): each step of the depth beside the word reasons, which stay as 9b wrote
    # them (its drawer reads them); the caps that held a figure back, in the order applied; the report rule
    # the depth went through (PROTECTIVE, PARTIAL_CREDIT or None). Kept in memory only - never stored.
    steps: tuple[Step, ...] = ()
    caps: tuple[Cap, ...] = ()
    report_rule: Optional[str] = None


@dataclass
class EmployeeScore:
    hrs: float                             # 0..100 headline danger score
    hrs_band: str
    susceptibility_index: float            # 0..100 "how easily fooled"
    org_risk: float                        # priority weighting (may exceed 100)
    role_sensitivity: float
    campaigns_scored: int
    campaign_scores: list[CampaignScore] = field(default_factory=list)
    summary: str = ""
    # of campaigns_scored, those engaged with (CampaignScore.engaged): stored with the scores at each
    # recompute, so the portal's sync compares counts of one moment - its fresh failure is a rise in this
    # count, never a report or an open alone (Phase 9b, the user's answer 6; the manager's N2926)
    campaigns_engaged: int = 0
    # the ignored campaigns that count in the Susceptibility Index (Phase 9c, D1): none of campaigns_scored,
    # said by the summary - in memory only, never a stored column
    campaigns_ignored: int = 0


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def band_for(score: float) -> str:
    """The band for an HRS as it is displayed (one decimal). Each band runs
    from its lower bound up to the next band's lower bound, so a fractional
    score can never fall between bands - 24.5, 49.5 and 74.9 all used to
    come out as "Low" (audit C3). The single source of truth for bands:
    dashboards and the evaluation gate call this too."""
    shown = round(score, 1)
    label = C.BANDS[0][2]
    for lo, _hi, name in C.BANDS:      # ascending lower bounds
        if shown >= lo:
            label = name
    return label


def said_hrs(hrs: float, band: str) -> str:
    """How a person's summary states their HRS and its band - its first words (Phase 9c, C3)."""
    return f"HRS {hrs:.1f}/100 ({band})"


def band_bounds(band: str) -> tuple[float, float]:
    """A band's bounds by band_for's rule (Phase 9c, C1): from its lower bound up to the next band's - the
    last band up to its own upper bound, the top of the scale. A score as shown is in its band when
    low <= score < high, or score == high at the top."""
    for i, (lo, hi, name) in enumerate(C.BANDS):
        if name == band:
            return lo, (C.BANDS[i + 1][0] if i + 1 < len(C.BANDS) else hi)
    raise ValueError(f"no such band: {band!r}")


_as_utc = as_utc    # naive means UTC (audit M8: one rule, app.timeutil)


# --------------------------------------------------------------------------
# Layer 1 + Layer 2 : per-campaign scoring
# --------------------------------------------------------------------------
def score_campaign(events: list[Event], ctx: CampaignContext) -> CampaignScore:
    """Compute compromise depth and campaign risk for one target/campaign."""
    types = [e.event_type for e in events]
    reasons: list[str] = []

    clicked = "clicked" in types
    reported = "reported" in types
    # Protective only if the report stands alone: an attachment or chatbot
    # lure compromises without any click, and reporting first doesn't
    # excuse a later submission (audit H2).
    engaged = any(t in C.ENGAGEMENT_EVENTS for t in types)
    reported_without_engagement = reported and not engaged

    # --- raw compromise depth (each stage counts once, except chatbot turns)
    cd = 0.0
    steps: list[Step] = []
    caps: list[Cap] = []

    def step(stage: str, points: float, label: str):
        """Every point the depth gets comes through here: to the depth, its words to the reasons, and both as
        one step (C1) - so the steps and the reasons cannot drift."""
        nonlocal cd
        cd += points
        reasons.append(label)
        steps.append(Step(stage, points, label))

    def add(evt_key: str, label: str):
        step(evt_key, C.CD_POINTS[evt_key], label)

    if "opened" in types:
        add("opened", "opened the email")
    if clicked:
        add("clicked", "clicked the link")

    # dwell scores only if any dwell event exceeds the threshold
    if any(e.event_type == "dwell" and (e.value or 0) > C.DWELL_THRESHOLD_SECONDS
           for e in events):
        add("dwell_over_threshold",
            f"dwelled >{C.DWELL_THRESHOLD_SECONDS}s on the landing page")
    if "field_focus" in types:
        add("field_focus", "focused a credential field")
    if "typed_no_submit" in types and C.SCORES_ONLY_WITHOUT.get("typed_no_submit") not in types:
        add("typed_no_submit", "typed credentials without submitting")

    breached = False
    if "submitted" in types:
        add("submitted", "submitted the fake form")
        breached = any(e.event_type == "submitted" and e.breached for e in events)
        if breached:
            step(BREACHED, 0, "submitted password was found in a breach corpus")

    if "download" in types:
        add("download", "opened/downloaded the lure attachment")

    # chatbot: per-turn points capped, plus disclosure bonus
    turns = sum(1 for t in types if t == "chatbot_turn")
    if turns:
        earned = turns * C.CD_POINTS["chatbot_turn"]
        if earned > C.CHATBOT_TURN_CAP:
            caps.append(Cap("chatbot_turn", C.CHATBOT_TURN_CAP, earned))
        step("chatbot_turn", min(earned, C.CHATBOT_TURN_CAP), f"engaged the chatbot for {turns} turn(s)")
    if "chatbot_disclosure" in types:
        add("chatbot_disclosure", "disclosed a secret/OTP to the chatbot")

    # cap raw depth
    if cd > C.CD_CAP:
        caps.append(Cap("depth", C.CD_CAP, cd))
    cd = min(cd, C.CD_CAP)

    # --- protective / reporting adjustments
    report_rule = None
    if reported_without_engagement:
        cd = 0.0
        reasons = ["reported the simulation without engaging with it (protective)"]
        report_rule = PROTECTIVE
    elif reported:  # reported, but also engaged -> dampen
        cd *= C.REPORTED_AFTER_CLICK_MULTIPLIER
        reasons.append("reported the simulation, but had also engaged with it (partial credit)")
        report_rule = PARTIAL_CREDIT

    # --- Layer 2: tier coefficients
    t_sev = C.TIER_SEVERITY.get(ctx.tier, 1.0)
    t_sus = C.TIER_SUSCEPTIBILITY.get(ctx.tier, 1.0)

    if reported_without_engagement:
        r_sev = C.PROTECTIVE_CREDIT_R      # small negative pull on the aggregate
        r_sus = 0.0                        # not susceptible at all
    else:
        r_sev = cd * t_sev
        r_sus = cd * t_sus

    # --- penetration ratio (uses the concrete vector's reachable ceiling)
    ceiling = C.vector_max_depth(ctx.vector)
    penetration = 0.0 if ceiling <= 0 else max(0.0, min(cd / ceiling, 1.0))

    if not reasons:
        reasons = ["no interaction recorded"]

    return CampaignScore(
        campaign_id=ctx.campaign_id,
        tier=ctx.tier,
        vector=ctx.vector,
        compromise_depth=round(cd, 2),
        tier_coefficient_severity=t_sev,
        campaign_risk_severity=round(r_sev, 2),
        tier_coefficient_susceptibility=t_sus,
        campaign_risk_susceptibility=round(r_sus, 2),
        penetration_ratio=round(penetration, 3),
        engaged=engaged,
        reported=reported,
        reported_without_engagement=reported_without_engagement,
        breached=breached,
        campaign_date=_as_utc(ctx.campaign_date),
        reasons=reasons,
        steps=tuple(steps),
        caps=tuple(caps),
        report_rule=report_rule,
    )


# --------------------------------------------------------------------------
# (d) : ignored campaigns (Phase 9c, D1)
# --------------------------------------------------------------------------
class Ignored(NamedTuple):
    """A campaign the person was sent and did nothing with (Phase 9c, D1; GATE1_PHASE9C.md section 5): never a
    campaign score - no part of the HRS (its average, its peak, the evidence floor's denominator), of
    campaigns_scored and campaigns_engaged, of the summary's count or its "most damaging", and no row is
    stored for it - and, once IGNORED_AFTER_DAYS have passed since its last send, a 0 in the Susceptibility
    Index's own total (weigh)."""
    campaign_id: object
    campaign_date: datetime     # what its age - its decay weight - is counted from, as any campaign's
    sent_at: datetime           # its last send: what the wait is counted from


def ignored_campaign(events: list[Event], ctx: CampaignContext) -> Optional[Ignored]:
    """The engine's split (D1): a campaign whose events are all sends is ignored - its Ignored, the wait from
    its last send (an event with no time: its campaign's date); any other is scored by score_campaign, where a
    send adds nothing; None too with no events."""
    if not events or any(e.event_type != SENT for e in events):
        return None
    dated = _as_utc(ctx.campaign_date)
    return Ignored(ctx.campaign_id, dated, max(_as_utc(e.occurred_at) or dated for e in events))


def cut_short(ignored: Ignored, ended_at: datetime) -> bool:
    """Whether the campaign ended before IGNORED_AFTER_DAYS had passed since the person's last send: they
    never had the whole wait to open or report it in, so it is not one they ignored - it counts for them
    nowhere, at no later day (the user, 22 Dec 2026: "Stop counting them"; Phase 9c, H-b; N3691)."""
    return _as_utc(ended_at) - ignored.sent_at < timedelta(days=C.IGNORED_AFTER_DAYS)


# --------------------------------------------------------------------------
# Layer 3 : decayed aggregate across a target's campaigns
# --------------------------------------------------------------------------
class Term(NamedTuple):
    """One campaign's part of a person's score today, as weigh() works it out (Phase 9c, C1)."""
    age_days: float     # days from the campaign's date to as_of, at least 0
    w: float            # its decay weight, 0.5 ** (age_days / DECAY_HALF_LIFE_DAYS)
    r: float            # its HRS risk as added up: at most CAMPAIGN_RISK_CAP
    r_si: float         # its Susceptibility Index risk as added up: at most CAMPAIGN_RISK_CAP
    rw: float           # r x w: its residual today
    rw_si: float        # r_si x w


class IgnoredTerm(NamedTuple):
    """An ignored campaign's part of a person's Susceptibility Index today, as weigh() works it out (Phase 9c,
    D1)."""
    days_since_sent: float   # days from its last send to as_of, at least 0
    counts: bool             # IGNORED_AFTER_DAYS have passed since its send: a 0 of weight w in the SI
    age_days: float          # days from its campaign's date to as_of, at least 0
    w: float                 # its decay weight, as any campaign's


class Weighing(NamedTuple):
    """Layer 3 for one person - how their campaigns weigh as of `as_of` -, the figures before rounding
    (Phase 9c, C1). Worked out by weigh() alone: score_employee and the explanation both read it."""
    as_of: datetime
    sum_w: float
    denominator: float          # max(sum_w, EVIDENCE_FLOOR)
    average: float              # sum(r x w) / denominator, held to 0..100
    peak: float                 # the worst residual, held to 0..100
    peak_index: Optional[int]   # the campaign it is (the first of equal ones); None with no campaign
    mode: str                   # the aggregation used: "average", "peak" or "blend"
    alpha: float                # the blend's alpha, held to 0..1
    blend: float                # alpha x peak + (1 - alpha) x average
    hrs: float                  # the mode's figure, held to 0..100
    sum_w_si: float             # the SI's own total weight: sum_w and each counting ignored campaign's (D1)
    denominator_si: float       # max(sum_w_si, EVIDENCE_FLOOR)
    si: float                   # sum(r_si x w) / denominator_si, held to 0..100
    ignored: int                # the ignored campaigns that count in it (D1)
    role_sensitivity: float
    org_risk: float             # hrs x role_sensitivity
    terms: Optional[list[Term]]  # each campaign's part, in the order given - when asked for
    ignored_terms: Optional[list[IgnoredTerm]]    # each ignored campaign's, in the order given - if asked


def weigh(
    campaign_scores: list[CampaignScore],
    seniority_level: Optional[str] = None,
    as_of: Optional[datetime] = None,
    aggregation: str = "average",
    blend_alpha: float = 0.5,
    terms: Optional[list[Term]] = None,
    ignored: Sequence[Ignored] = (),
    ignored_terms: Optional[list[IgnoredTerm]] = None,
) -> Weighing:
    """Layer 3 for one person, the one place its formula is written (Phase 9c, C1): each campaign's decay
    weight w and residual r*w, r capped at 100 (the band scale); the evidence floor; the average, the peak
    and the blend; the mode's figure as the HRS; the Susceptibility Index; the organisation risk - see
    score_employee. `terms`: a list to fill with each campaign's Term, in the order given (the explanation's);
    None, the default, keeps none. `ignored`: the person's ignored campaigns (Phase 9c, D1) - none of the HRS;
    each adds its weight to the Susceptibility Index's own total, as a 0, once IGNORED_AFTER_DAYS have passed
    since its send, as of `as_of`; `ignored_terms` as `terms`, for them."""
    as_of = _as_utc(as_of or datetime.now(timezone.utc))
    role_sensitivity = C.ROLE_SENSITIVITY.get(
        seniority_level or "", C.DEFAULT_ROLE_SENSITIVITY
    )

    num = num_sus = den = 0.0
    residuals: list[float] = []
    for cs in campaign_scores:
        age_days = max((as_of - _as_utc(cs.campaign_date)).total_seconds() / 86400.0, 0.0)
        w = 0.5 ** (age_days / C.DECAY_HALF_LIFE_DAYS)
        nr = min(cs.campaign_risk_severity, C.CAMPAIGN_RISK_CAP)
        ns = min(cs.campaign_risk_susceptibility, C.CAMPAIGN_RISK_CAP)
        rw, rw_si = nr * w, ns * w
        residuals.append(rw)              # this campaign's risk *today*
        num += rw
        num_sus += rw_si
        den += w
        if terms is not None:
            terms.append(Term(age_days, w, nr, ns, rw, rw_si))

    # (d) for the Susceptibility Index (Phase 9c, D1): an ignored campaign is a 0 in the SI's own total - its
    # weight added to the SI's denominator alone - once IGNORED_AFTER_DAYS have passed since its last send,
    # judged against as_of (the stored scores and each trend point alike); before, it weighs in neither.
    den_si, counted = den, 0
    wait = timedelta(days=C.IGNORED_AFTER_DAYS)
    for ig in ignored:
        since = as_of - _as_utc(ig.sent_at)
        age_days = max((as_of - _as_utc(ig.campaign_date)).total_seconds() / 86400.0, 0.0)
        w = 0.5 ** (age_days / C.DECAY_HALF_LIFE_DAYS)
        counts = since >= wait
        if counts:
            den_si += w
            counted += 1
        if ignored_terms is not None:
            ignored_terms.append(IgnoredTerm(max(since.total_seconds() / 86400.0, 0.0), counts, age_days, w))

    # Evidence floor: sumw below 1 is treated as 1, so sparse/stale history
    # fades in absolute terms instead of a lone old failure scoring as if
    # it happened yesterday (the ratio would otherwise cancel the weight).
    den_f = max(den, C.EVIDENCE_FLOOR)

    hrs_average = max(0.0, min(num / den_f, 100.0))
    # Peak = the worst *decayed residual*, i.e. the single most damaging
    # campaign as it stands today. It fades with age like everything else;
    # when the worst failure is old and sparse it can sit below the average
    # - that is intended (the residue is spread, not spiking).
    if residuals:
        worst = max(residuals)
        peak_index = residuals.index(worst)
        hrs_peak = max(0.0, min(worst, 100.0))
    else:
        peak_index, hrs_peak = None, 0.0

    alpha = min(max(blend_alpha, 0.0), 1.0)
    blend = alpha * hrs_peak + (1 - alpha) * hrs_average
    mode = (aggregation or "average").lower()
    if mode == "peak":
        hrs = hrs_peak
    elif mode == "blend":
        hrs = blend
    else:
        mode, hrs = "average", hrs_average
    hrs = max(0.0, min(hrs, 100.0))

    den_si_f = max(den_si, C.EVIDENCE_FLOOR)
    susceptibility = max(0.0, min(num_sus / den_si_f, 100.0))
    return Weighing(as_of=as_of, sum_w=den, denominator=den_f, average=hrs_average, peak=hrs_peak,
                    peak_index=peak_index, mode=mode, alpha=alpha, blend=blend, hrs=hrs, sum_w_si=den_si,
                    denominator_si=den_si_f, si=susceptibility, ignored=counted,
                    role_sensitivity=role_sensitivity, org_risk=hrs * role_sensitivity, terms=terms,
                    ignored_terms=ignored_terms)


def score_employee(
    campaign_scores: list[CampaignScore],
    seniority_level: Optional[str] = None,
    as_of: Optional[datetime] = None,
    aggregation: str = "average",
    blend_alpha: float = 0.5,
    ignored: Sequence[Ignored] = (),
) -> EmployeeScore:
    """Aggregate per-campaign risk into HRS, susceptibility, and org risk.

    Per-campaign risk r = CD * tier is capped at 100 (the band scale); each
    campaign's *residual* today is r*w after decay.

    `aggregation` selects how the headline HRS combines the residuals:
      - "average": sum(r*w) / max(sumw, 1) - decayed mean with an evidence
        floor, so sparse/stale history fades in absolute terms.
      - "peak": the single worst residual - one bad failure stands out,
        but it too fades with age.
      - "blend" (service default): alpha*peak + (1-alpha)*average - the
        headline reflects the worst recent behaviour without letting one
        event mask (or be masked by) the track record.
    The susceptibility index always uses the floored weighted mean.
    `ignored`: the person's ignored campaigns (ignored_campaign; Phase 9c, D1) - in
    the susceptibility index's own total once they count, never in the HRS.
    The figures are weigh()'s (Phase 9c, C1: the explanation reads the same).
    """
    return score_of(campaign_scores, weigh(campaign_scores, seniority_level, as_of, aggregation, blend_alpha,
                                           ignored=ignored))


def score_of(campaign_scores: list[CampaignScore], weighing: Weighing) -> EmployeeScore:
    """The EmployeeScore of a person's weighing (weigh() of the same campaign scores): its figures rounded as
    they are stored, the band read from the HRS as shown, the summary (Phase 9c, C1) - which says how many
    ignored campaigns count in the Susceptibility Index (D1)."""
    if not campaign_scores:
        return EmployeeScore(
            hrs=0.0, hrs_band=band_for(0.0), susceptibility_index=0.0,
            org_risk=0.0, role_sensitivity=weighing.role_sensitivity,
            campaigns_scored=0, campaign_scores=[],
            summary=f"{NO_CAMPAIGNS[:-1]}; {weighing.ignored} ignored." if weighing.ignored else NO_CAMPAIGNS,
            campaigns_engaged=0, campaigns_ignored=weighing.ignored,
        )

    hrs = weighing.hrs
    band = band_for(hrs)
    # "Most damaging" = the campaign weighing most on the score TODAY (its
    # decayed residual), not the worst raw severity - an old, faded failure
    # must not be named over the recent one actually driving the HRS (M5).
    worst = campaign_scores[weighing.peak_index]
    ignored = f" and {weighing.ignored} ignored" if weighing.ignored else ""
    summary = (
        f"{said_hrs(hrs, band)}; susceptibility {weighing.si:.0f}/100 "
        f"across {len(campaign_scores)} campaign(s){ignored}. "
        f"Most damaging: Tier-{worst.tier} {worst.vector} "
        f"(depth {worst.compromise_depth:.0f})."
    )

    return EmployeeScore(
        hrs=round(hrs, 1),
        hrs_band=band,
        susceptibility_index=round(weighing.si, 1),
        org_risk=round(weighing.org_risk, 1),
        role_sensitivity=weighing.role_sensitivity,
        campaigns_scored=len(campaign_scores),
        campaign_scores=list(campaign_scores),
        summary=summary,
        campaigns_engaged=sum(1 for cs in campaign_scores if cs.engaged),
        campaigns_ignored=weighing.ignored,
    )


def lift_to_floor(es: EmployeeScore, floor) -> bool:
    """The remediation portal's baseline floor (Employee.risk_floor - e.g. a new hire held at Moderate after
    onboarding), applied after scoring, by the service and by the explanation from here alone (Phase 9c, C1).
    It only ever raises a score, never lowers it, and is superseded once real behaviour produces a higher
    HRS: an HRS below it, as shown (one decimal), becomes the floor (one decimal), with its band, its
    organisation risk and its summary - whose first words then state the floored HRS, that the floor holds it
    and what the campaigns alone give (score_of's figure as shown); NO_CAMPAIGNS's words become the floored
    HRS and "no campaigns scored yet" (with how many ignored campaigns count, when score_of said it - Phase
    9c, D1); any other words - not score_of's, or no longer starting with the HRS held - are kept whole, the
    floored HRS before them (Phase 9c, C3; N3252). A floor of None or 0 is none. True when it lifted the
    score."""
    if floor and es.hrs < float(floor):
        was, before = said_hrs(es.hrs, es.hrs_band), es.hrs
        es.hrs = round(float(floor), 1)
        es.hrs_band = band_for(es.hrs)
        es.org_risk = round(es.hrs * es.role_sensitivity, 1)
        held = f"{said_hrs(es.hrs, es.hrs_band)}, {HELD_AT_THE_FLOOR}"
        none_scored = _NONE_SCORED.fullmatch(es.summary)
        if none_scored:                     # score_of's words of no campaign scored
            es.summary = f"{held}; no campaigns scored yet{none_scored.group(1) or ''}."
        elif es.summary.startswith(was):    # score_of's words of a scored person: their HRS first
            es.summary = f"{held} - {before:.1f} from their campaigns{es.summary[len(was):]}"
        else:                               # any other words are kept whole, the floored HRS before them
            es.summary = f"{held}; {es.summary}" if es.summary else f"{held}."
        return True
    return False
