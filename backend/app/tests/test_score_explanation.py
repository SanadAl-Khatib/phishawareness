"""Phase 9c, C1 (PLAN_PHASE9C_BUILD.md section 8; GATE1_PHASE9C.md 3.7 (1) and (5), decision 29
(1)): the engine's explanation of one person's score - per campaign the effective tier, both tier weights,
the steps, the caps, the report rule, r, the age, w, r x w and its share of the average; per person the sum
of w and the evidence floor, the average, the peak and its campaign, the mode and alpha, the blend, the risk
floor when it lifts the score, the band and its bounds and the organisation risk - worked out by the engine's
own functions.

Every figure is worked out by hand from constants.py at 7f2c4d8 (the points, the tier weights 1.0 / 1.3 /
1.6 for the HRS and 1.4 / 1.2 / 1.0 for the Susceptibility Index, the half-life of 180 days, the evidence
floor 1, r at most 100, the bands at 25 / 50 / 75, the role sensitivities Staff 1.0, Manager 1.3, Director
1.6, Exec 2.0); the floor's rule is the service's at 7f2c4d8 (service.py, written out below).
"""
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import pytest

from app.scoring import CampaignContext, Event, engine, score_campaign, score_employee
from app.scoring.engine import band_for
from app.scoring.explanation import explain
from app.synthetic import generate_dataset

NOW = datetime(2027, 1, 15, tzinfo=timezone.utc)
BLEND = {"aggregation": "blend", "blend_alpha": 0.5}


def ctx(tier, days_ago=0, cid="c", vector="credential_harvest"):
    return CampaignContext(campaign_id=cid, tier=tier, vector=vector,
                           campaign_date=NOW - timedelta(days=days_ago))


def kinds(*names, dwell=30.0):
    return [Event(n, value=dwell if n == "dwell" else None) for n in names]


THE_EXAMPLE = ("clicked", "dwell", "field_focus", "submitted")     # 15 + 5 + 5 + 30 = CD 55 (3.7 (5))


# --- the gate's worked example (3.7 (5)) ----------------------------------------------------------------
def test_the_gates_worked_example_after_180_days():
    """CD 55 on Tier 2: r 71.5 (SI 66.0); after 180 days w 0.5 and the residual 35.75; alone it gives an
    average of 35.75 / max(0.5, 1) = 35.75 and a peak of 35.75, so the blend too - shown 35.8, Moderate."""
    ex = explain([score_campaign(kinds(*THE_EXAMPLE), ctx(2, days_ago=180))], "Staff", as_of=NOW, **BLEND)
    (c,) = ex.campaigns
    assert [(s.stage, s.points) for s in c.steps] == [("clicked", 15), ("dwell_over_threshold", 5),
                                                      ("field_focus", 5), ("submitted", 30)]
    assert (c.cd, c.effective_tier, c.tier_weight_hrs, c.tier_weight_si, c.r, c.r_si) == (55, 2, 1.3, 1.2,
                                                                                          71.5, 66.0)
    assert (c.caps, c.cap, c.report_rule, c.engaged) == ((), None, None, True)
    assert (c.age_days, c.w, c.rw, c.rw_si, c.share, c.share_si) == (180.0, 0.5, 35.75, 33.0, 35.75, 33.0)
    assert (ex.sum_w, ex.evidence_floor, ex.denominator) == (0.5, 1.0, 1.0)       # the floor holds
    assert (ex.average, ex.peak, ex.peak_campaign_id, ex.mode, ex.alpha, ex.blend) == (35.75, 35.75, "c",
                                                                                       "blend", 0.5, 35.75)
    assert (ex.hrs_before_floor, ex.risk_floor, ex.hrs, ex.band, ex.band_low, ex.band_high) == (
        35.8, None, 35.8, "Moderate", 25, 50)
    assert (ex.si, ex.role_sensitivity, ex.org_risk, ex.as_of) == (33.0, 1.0, 35.8, NOW)


@pytest.mark.parametrize("tier, r, hrs, band, bounds", [
    (3, 91.2, 91.2, "Critical", (75, 100)),     # a manager on file: 57 x 1.6
    (2, 74.1, 74.1, "High", (50, 75)),          # none - weighed as Tier 2: 57 x 1.3
])
def test_the_gates_worked_example_with_an_open_on_the_day(tier, r, hrs, band, bounds):
    ex = explain([score_campaign(kinds("opened", *THE_EXAMPLE), ctx(tier))], "Staff", as_of=NOW, **BLEND)
    (c,) = ex.campaigns
    assert (c.cd, c.effective_tier, c.r, c.age_days, c.w, c.rw) == (57, tier, r, 0.0, 1.0, r)
    assert (ex.hrs, ex.band, (ex.band_low, ex.band_high)) == (hrs, band, bounds)



def test_a_campaign_dated_after_as_of_counts_as_of_its_own_day():
    """Its age is held at 0 (never negative): w = 1, not more - 10 days before the campaign's date, CD 55 on
    Tier 2 still weighs 71.5."""
    ex = explain([score_campaign(kinds(*THE_EXAMPLE), ctx(2, days_ago=-10))], as_of=NOW, **BLEND)
    (c,) = ex.campaigns
    assert (c.age_days, c.w, c.rw, ex.hrs) == (0.0, 1.0, 71.5, 71.5)

# --- two campaigns: the shares, the peak's campaign, the modes --------------------------------------------
def _old_and_today():
    """A Tier-3 click and submit one half-life ago - r 72, residual 36; SI r 45, 22.5 - and a Tier-1 click
    today - r 15, residual 15; SI r 21 (15 x 1.4), 21."""
    return [score_campaign(kinds("clicked", "submitted"), ctx(3, days_ago=180, cid="old")),
            score_campaign(kinds("clicked"), ctx(1, cid="today"))]


def test_two_campaigns_their_shares_of_the_average():
    ex = explain(_old_and_today(), "Staff", as_of=NOW, **BLEND)
    old, today = ex.campaigns
    assert [(c.campaign_id, c.r, c.w, c.rw, c.r_si, c.rw_si) for c in ex.campaigns] == [
        ("old", 72.0, 0.5, 36.0, 45.0, 22.5), ("today", 15.0, 1.0, 15.0, 21.0, 21.0)]
    # the weights add to 1.5, above the evidence floor: (36 + 15) / 1.5 = 34.0
    assert (ex.sum_w, ex.denominator, ex.average) == (1.5, 1.5, 34.0)
    assert (old.share, today.share) == (24.0, 10.0)               # 36 / 1.5, 15 / 1.5: they add to 34.0
    assert (old.share_si, today.share_si, ex.si) == (15.0, 14.0, 29.0)
    # the peak is the worst residual today - the old one's 36 - and its campaign
    assert (ex.peak, ex.peak_campaign_id) == (36.0, "old")
    assert (ex.blend, ex.hrs, ex.band) == (35.0, 35.0, "Moderate")      # 0.5 x 36 + 0.5 x 34


@pytest.mark.parametrize("aggregation, alpha, mode, used_alpha, hrs", [
    ("average", 0.5, "average", 0.5, 34.0),
    ("peak", 0.5, "peak", 0.5, 36.0),
    ("blend", 0.3, "blend", 0.3, 34.6),         # 0.3 x 36 + 0.7 x 34 = 10.8 + 23.8
    ("blend", 1.7, "blend", 1.0, 36.0),         # alpha held to 0..1: the peak alone
    ("bogus", 0.5, "average", 0.5, 34.0),       # an aggregation it does not know: the average, and it says so
])
def test_the_mode_and_alpha_as_the_engine_used_them(aggregation, alpha, mode, used_alpha, hrs):
    ex = explain(_old_and_today(), "Staff", as_of=NOW, aggregation=aggregation, blend_alpha=alpha)
    assert (ex.mode, ex.alpha, ex.hrs) == (mode, used_alpha, hrs)
    assert ex.blend == pytest.approx(used_alpha * 36.0 + (1 - used_alpha) * 34.0)
    assert ex.hrs == score_employee(_old_and_today(), "Staff", as_of=NOW, aggregation=aggregation,
                                    blend_alpha=alpha).hrs


def test_the_peaks_campaign_is_the_first_of_equal_residuals_as_the_summary_names_it():
    twins = [score_campaign(kinds("clicked"), ctx(1, days_ago=10, cid=cid)) for cid in ("first", "second")]
    ex = explain(twins, as_of=NOW)
    assert ex.peak_campaign_id == "first"
    assert ex.campaigns[0].rw == ex.campaigns[1].rw == ex.peak


# --- the caps and the report rules ------------------------------------------------------------------------
EVERY_STAGE = ("opened", "clicked", "dwell", "field_focus", "submitted", "download", "chatbot_turn",
               "chatbot_turn", "chatbot_turn", "chatbot_turn", "chatbot_turn", "chatbot_disclosure")


def test_every_cap_on_tier_3():
    """The steps add to 117 (the 5 turns' 40 capped at 30): the depth is capped at 100; r = 100 x 1.6 = 160,
    capped at 100 as it is added up; the SI's 100 x 1.0 = 100 is not over it."""
    (c,) = explain([score_campaign(kinds(*EVERY_STAGE), ctx(3, vector="mixed"))], as_of=NOW).campaigns
    assert c.caps == (engine.Cap("chatbot_turn", 30, 40), engine.Cap("depth", 100, 117),
                      engine.Cap("risk", 100, 160))
    assert (c.cap, c.cd, c.r, c.r_si, c.rw, c.rw_si) == (100, 100, 160, 100, 100, 100)


def test_the_sis_cap_on_tier_1():
    """r = 100 x 1.0 = 100, not over its cap; the SI's 100 x 1.4 = 140 is, and is added up as 100."""
    (c,) = explain([score_campaign(kinds(*EVERY_STAGE), ctx(1, vector="mixed"))], as_of=NOW).campaigns
    assert c.caps[-1] == engine.Cap("risk_si", 100, 140)
    assert [cap.what for cap in c.caps] == ["chatbot_turn", "depth", "risk_si"]
    assert (c.r, c.r_si, c.rw, c.rw_si) == (100, 140, 100, 100)


def test_a_report_alone_pulls_the_average_down_and_shows_as_0():
    """A lone protective report: r -10 for the HRS (0 for the SI), a residual of -10 - the average and the
    peak are held at 0. Beside a click today (r 15): (15 - 10) / 2 = 2.5, the peak the click's 15, the blend
    8.75."""
    alone = explain([score_campaign(kinds("reported"), ctx(3, cid="report"))], as_of=NOW, **BLEND)
    (c,) = alone.campaigns
    assert (c.report_rule, c.engaged, c.steps, c.cd, c.r, c.r_si, c.rw, c.share) == (
        "protective", False, (), 0, -10, 0, -10, -10)
    assert (alone.average, alone.peak, alone.peak_campaign_id, alone.hrs, alone.band) == (0, 0, "report", 0,
                                                                                          "Low")
    both = explain([score_campaign(kinds("reported"), ctx(3, cid="report")),
                    score_campaign(kinds("clicked"), ctx(1, cid="click"))], as_of=NOW, **BLEND)
    assert [c.share for c in both.campaigns] == [-5.0, 7.5]
    assert (both.average, both.peak, both.peak_campaign_id, both.blend, both.hrs) == (2.5, 15, "click", 8.75,
                                                                                      8.8)


def test_a_report_after_engaging_shows_its_rule():
    (c,) = explain([score_campaign(kinds("clicked", "reported"), ctx(2))], as_of=NOW).campaigns
    assert (c.report_rule, c.cd, c.r) == ("partial_credit", 6.0, 7.8)      # 15 x 0.4 = 6; 6 x 1.3


# --- the portal's floor -------------------------------------------------------------------------------------
def _the_example(seniority, floor):
    return explain([score_campaign(kinds(*THE_EXAMPLE), ctx(2, days_ago=180))], seniority, as_of=NOW,
                   risk_floor=floor, **BLEND)


@pytest.mark.parametrize("floor, lifted, hrs, band, org_risk", [
    (None, False, 35.8, "Moderate", 46.5),      # 35.75 x 1.3 = 46.475
    (0.0, False, 35.8, "Moderate", 46.5),       # 0 is no floor
    (30.0, False, 35.8, "Moderate", 46.5),      # below the score
    (35.8, False, 35.8, "Moderate", 46.5),      # the score itself: not below it
    (50.0, True, 50.0, "High", 65.0),           # lifted: 50.0 x 1.3
])
def test_the_floor_when_it_lifts_the_score(floor, lifted, hrs, band, org_risk):
    ex = _the_example("Manager", floor)
    assert (ex.risk_floor, ex.hrs, ex.band, ex.org_risk) == ((floor if lifted else None), hrs, band, org_risk)
    assert (ex.hrs_before_floor, ex.role_sensitivity) == (35.8, 1.3)
    assert (ex.band_low, ex.band_high) == {"Moderate": (25, 50), "High": (50, 75)}[band]


def test_a_floor_that_lifts_the_score_to_its_own_shown_figure_recounts_the_organisation_risk():
    """The floor 35.84 is above the score as shown (35.8), so it lifts it - to 35.84 shown, 35.8 again; the
    organisation risk is then 35.8 x 1.6 = 57.28 -> 57.3, where the score's own 35.75 x 1.6 = 57.2 (the
    service's rule at 7f2c4d8: the floor's organisation risk is counted from the score as shown)."""
    assert _the_example("Director", None).org_risk == 57.2
    ex = _the_example("Director", 35.84)
    assert (ex.risk_floor, ex.hrs_before_floor, ex.hrs, ex.band, ex.org_risk) == (35.84, 35.8, 35.8,
                                                                                   "Moderate", 57.3)


def test_a_floor_on_a_person_with_no_campaign():
    ex = explain([], "Exec", as_of=NOW, risk_floor=35.0, **BLEND)
    assert (ex.campaigns, ex.sum_w, ex.denominator, ex.average, ex.peak, ex.peak_campaign_id, ex.blend) == (
        (), 0.0, 1.0, 0.0, 0.0, None, 0.0)
    assert (ex.hrs_before_floor, ex.risk_floor, ex.hrs, ex.band, ex.si, ex.org_risk) == (
        0.0, 35.0, 35.0, "Moderate", 0.0, 70.0)


def test_the_floor_rule_lifts_and_says_so():
    es = score_employee([score_campaign(kinds("clicked"), ctx(1))], "Staff", as_of=NOW)       # 15.0, Low
    assert engine.lift_to_floor(es, 10.0) is False
    assert (es.hrs, es.hrs_band) == (15.0, "Low")
    assert engine.lift_to_floor(es, 25.04) is True
    assert (es.hrs, es.hrs_band, es.org_risk) == (25.0, "Moderate", 25.0)


# --- the bands' bounds ------------------------------------------------------------------------------------
def test_each_bands_bounds_by_band_fors_rule():
    assert [engine.band_bounds(b) for b in ("Low", "Moderate", "High", "Critical")] == [
        (0, 25), (25, 50), (50, 75), (75, 100)]
    for tenth in range(1001):
        shown = tenth / 10
        low, high = engine.band_bounds(band_for(shown))
        assert low <= shown and (shown < high or shown == high == 100), shown
    with pytest.raises(ValueError):
        engine.band_bounds("Severe")


# --- the explanation is the engine's score, on the generator's data -----------------------------------------
def _people(seed, n_employees, n_campaigns):
    ds = generate_dataset(n_employees=n_employees, n_campaigns=n_campaigns, seed=seed, now=NOW)
    grouped = defaultdict(list)
    for ev in ds.events:
        grouped[(ev.employee_id, ev.campaign_id)].append(
            Event(ev.event_type, value=ev.value, breached=ev.breached, occurred_at=ev.occurred_at))
    dates = {c.campaign_id: c.campaign_date for c in ds.campaigns}
    per = defaultdict(list)
    for (eid, cid), evs in grouped.items():
        vector, tier = ds.assigned[(cid, eid)]
        per[eid].append(score_campaign(evs, CampaignContext(cid, tier, vector, dates[cid])))
    return [(e.seniority_level, per.get(e.employee_id, [])) for e in ds.employees]


def _the_services_floor(es, floor):
    """service.py at 7f2c4d8, TenantScoringInputs.score: the floor applied after scoring, as written there."""
    if es is not None and floor and es.hrs < float(floor):
        es.hrs = round(float(floor), 1)
        es.hrs_band = band_for(es.hrs)
        es.org_risk = round(es.hrs * es.role_sensitivity, 1)


@pytest.mark.parametrize("seed, days, aggregation, alpha", [
    (42, 0, "blend", 0.5), (7, 90, "average", 0.5), (2027, 365, "peak", 0.5), (5, 30, "blend", 0.25)])
def test_on_the_generators_data_the_explanation_is_the_engines_score(seed, days, aggregation, alpha):
    as_of = NOW + timedelta(days=days)
    floors = (None, 35.0, 0.0, 60.0, 12.34, 99.99)
    for i, (seniority, scores) in enumerate(_people(seed, 80, 10)):
        floor = floors[i % len(floors)]
        es = score_employee(scores, seniority, as_of=as_of, aggregation=aggregation, blend_alpha=alpha)
        _the_services_floor(es, floor)
        ex = explain(scores, seniority, as_of=as_of, aggregation=aggregation, blend_alpha=alpha,
                     risk_floor=floor)
        assert (ex.hrs, ex.band, ex.si, ex.org_risk, ex.role_sensitivity) == (
            es.hrs, es.hrs_band, es.susceptibility_index, es.org_risk, es.role_sensitivity), (i, floor)
        assert [c.campaign_id for c in ex.campaigns] == [cs.campaign_id for cs in scores]
        assert [(c.cd, c.r, c.r_si) for c in ex.campaigns] == [
            (cs.compromise_depth, cs.campaign_risk_severity, cs.campaign_risk_susceptibility)
            for cs in scores]


# --- pure: it reads the campaign scores and changes nothing ------------------------------------------------
def test_it_changes_nothing_it_reads():
    scores = _old_and_today()
    before = [repr(cs) for cs in scores]
    first = explain(scores, "Manager", as_of=NOW, risk_floor=50.0, **BLEND)
    assert [repr(cs) for cs in scores] == before
    assert explain(scores, "Manager", as_of=NOW, risk_floor=50.0, **BLEND) == first


def test_weigh_keeps_each_campaigns_part_only_when_asked():
    scores = _old_and_today()
    assert engine.weigh(scores, as_of=NOW).terms is None
    terms = []
    assert engine.weigh(scores, as_of=NOW, terms=terms).terms is terms
    assert [(t.age_days, t.w, t.r, t.rw) for t in terms] == [(180.0, 0.5, 72.0, 36.0), (0.0, 1.0, 15.0, 15.0)]
