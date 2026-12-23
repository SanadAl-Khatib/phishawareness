"""Phase 9c, C1 - the property test (PLAN_PHASE9C_BUILD.md section 8 and its section 12 row "The
explanation equals the engine"; CP-18, TR-07): the explanation equals the stored scores.

On the generator's data ("Load sample data"), with a baseline floor set on some people (the generator sets
none) and a few people with no campaign: after a Recompute at a fixed as_of - its own two calls,
score_tenant_from_db and persist_scores, at an as_of the route does not take -, the explanation computed at
that same as_of on the trend's path (load_tenant_inputs(...).explain) equals the stored figures -
employee_scores and campaign_scores - for every person, to their rounding, the floor included. And its own
parts, put together by the formula written here by hand (constants.py and service.py at 7f2c4d8), give
those figures: each campaign's steps with the cap and the report rule its depth (TR-07), the depth and the
tier weight its risk, its age its weight, r x w its residual and its share; the person's sum of weights,
average, peak and its campaign, blend, floor, band and organisation risk. One person's own load - the path
of C2's person explanation - explains them alike.
"""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

import app.db.base as base
from app.db import models as m
from app.main import app
from app.scoring.persist import persist_scores
from app.scoring.service import load_tenant_inputs, resolve_scoring_settings, score_tenant_from_db
from app.tests.accounts import seed_headers

UTC = timezone.utc
T_HRS = {1: 1.0, 2: 1.3, 3: 1.6}
T_SI = {1: 1.4, 2: 1.2, 3: 1.0}
ROLE = {"Staff": 1.0, "Manager": 1.3, "Director": 1.6, "Exec": 2.0}
POINTS = {"opened": 2, "clicked": 15, "dwell_over_threshold": 5, "field_focus": 5, "typed_no_submit": 10,
          "submitted": 30, "download": 15, "chatbot_disclosure": 15}
PROTECTIVE = "reported the simulation without engaging with it (protective)"
PARTIAL = "reported the simulation, but had also engaged with it (partial credit)"
BANDS = ((0, 25, "Low"), (25, 50, "Moderate"), (50, 75, "High"), (75, 100, "Critical"))


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


def _added(figures):
    """The figures added up one by one, in order, as the engine adds them (Python's sum() of floats is
    compensated since 3.12, and can differ from that in the last digit)."""
    total = 0.0
    for figure in figures:
        total += figure
    return total


def _floors(first):
    """A floor for each person, by kind in turn: none; the portal's Moderate; just above the score as shown
    (it lifts it to its own shown figure); the score itself (no lift); 0 (no floor); the top of the scale; and
    below the score."""
    def floor(i, hrs):
        return (None, 35.0, min(hrs + 0.04, 100.0), hrs, 0.0, 99.99, max(hrs - 5.0, 1.0))[i % 7]
    return {eid: floor(i, first[eid].hrs) for i, eid in enumerate(sorted(first))}


def _band(hrs):
    return next((lo, hi, name) for lo, hi, name in reversed(BANDS) if hrs >= lo)


def _words(c):
    """The reasons a campaign's steps and report rule give, as score_campaign writes them."""
    if c.report_rule == "protective":
        return [PROTECTIVE]
    words = [s.words for s in c.steps] + ([PARTIAL] if c.report_rule == "partial_credit" else [])
    return words or ["no interaction recorded"]


def _campaign_holds(c, as_of, camp, person, target, stored):
    """One campaign's explanation: its figures are the stored ones, and its parts give them."""
    # the campaign as the service scores it: the effective tier (a Tier 3 for someone with no manager on file
    # is Tier 2), the concrete vector (a synthetic "mixed" campaign: the person's own draw), its date
    tier = 2 if camp.tier == 3 and not (person.manager_email or "").strip() else camp.tier
    vector = target.assigned_vector.value if camp.attack_vector.value == "mixed" else camp.attack_vector.value
    assert (c.effective_tier, c.vector, c.campaign_date) == (tier, vector, camp.created_at)
    assert (c.tier_weight_hrs, c.tier_weight_si) == (T_HRS[tier], T_SI[tier])
    # the stored figures
    assert (c.cd, c.r, c.r_si) == (stored.compromise_depth, stored.campaign_risk_severity,
                                   stored.campaign_risk_susceptibility)
    assert stored.reasons == _words(c)
    # the steps, with the cap and the report rule, give the depth (TR-07)
    for step in c.steps:
        if step.stage == "chatbot_turn":    # "engaged the chatbot for N turn(s)": 8 a turn, all at most 30
            n = int(step.words.split(" for ")[1].split(" ")[0])
            assert step.points == min(8 * n, 30)
            assert [cap for cap in c.caps if cap.what == "chatbot_turn"] == (
                [("chatbot_turn", 30, 8 * n)] if 8 * n > 30 else [])
        else:
            assert step.points == (0 if step.stage == "breached" else POINTS[step.stage])
    total = sum(step.points for step in c.steps)
    assert c.cap == (100 if total > 100 else None)
    depth = min(total, 100)
    if c.report_rule == "protective":
        assert (c.engaged, c.cd, c.r, c.r_si) == (False, 0, -10, 0)
    else:
        depth = depth * 0.4 if c.report_rule == "partial_credit" else depth
        assert c.cd == round(depth, 2)
        assert (c.r, c.r_si) == (round(depth * T_HRS[tier], 2), round(depth * T_SI[tier], 2))
    # its age, its weight, its residual and its share
    age = max((as_of - c.campaign_date).total_seconds() / 86400, 0.0)
    assert c.age_days == pytest.approx(age, abs=1e-6)
    assert c.w == pytest.approx(0.5 ** (age / 180), rel=1e-9)
    assert (c.rw, c.rw_si) == (min(c.r, 100) * c.w, min(c.r_si, 100) * c.w)


def _person_holds(ex, row, floor, seniority, mode, alpha):
    """A person's explanation: the stored figures, and its sums give them."""
    assert (ex.hrs, ex.band, ex.si, ex.org_risk) == (row.hrs, row.hrs_band, row.susceptibility_index,
                                                     row.org_risk)
    assert (len(ex.campaigns), sum(c.engaged for c in ex.campaigns)) == (row.campaigns_scored,
                                                                         row.campaigns_engaged)
    rws = [c.rw for c in ex.campaigns]
    assert ex.sum_w == _added(c.w for c in ex.campaigns)
    assert (ex.evidence_floor, ex.denominator) == (1.0, max(ex.sum_w, 1.0))
    assert [c.share for c in ex.campaigns] == [rw / ex.denominator for rw in rws]
    assert ex.average == max(0.0, min(_added(rws) / ex.denominator, 100.0))
    assert ex.peak == (max(0.0, min(max(rws), 100.0)) if rws else 0.0)
    assert ex.peak_campaign_id == (ex.campaigns[rws.index(max(rws))].campaign_id if rws else None)
    assert (ex.mode, ex.alpha) == (mode, alpha)
    assert ex.blend == alpha * ex.peak + (1 - alpha) * ex.average
    figure = {"average": ex.average, "peak": ex.peak, "blend": ex.blend}[mode]
    assert ex.hrs_before_floor == round(figure, 1)
    lifted = bool(floor) and ex.hrs_before_floor < floor
    assert ex.risk_floor == (floor if lifted else None)
    assert ex.hrs == (round(floor, 1) if lifted else ex.hrs_before_floor)
    low, high, band = _band(ex.hrs)
    assert (ex.band, ex.band_low, ex.band_high) == (band, low, high)
    # the Susceptibility Index's own total (Phase 9c, D1): the scored campaigns' weights, then those of the
    # ignored campaigns that count - a 0 each; none on the generator's data, which writes no send
    assert ex.sum_w_si == _added([*(c.w for c in ex.campaigns), *(i.w for i in ex.ignored if i.counts)])
    assert ex.denominator_si == max(ex.sum_w_si, 1.0)
    assert [c.share_si for c in ex.campaigns] == [c.rw_si / ex.denominator_si for c in ex.campaigns]
    assert ex.si == round(max(0.0, min(_added(c.rw_si for c in ex.campaigns) / ex.denominator_si, 100.0)), 1)
    assert ex.role_sensitivity == ROLE[seniority]
    assert ex.org_risk == round((ex.hrs if lifted else figure) * ex.role_sensitivity, 1)
    if ex.campaigns:   # the summary's "most damaging" is the peak's campaign
        top = ex.campaigns[rws.index(max(rws))]
        assert f"Most damaging: Tier-{top.effective_tier} {top.vector} (depth {top.cd:.0f})." in row.summary
    return lifted


@pytest.mark.parametrize("seed, people, campaigns, mode, alpha, days", [
    (23, 60, 10, None, None, 30),           # the server's default: the blend, alpha 0.5
    (6, 50, 12, "average", None, 400),      # long after: the weights add to about 1 - the evidence floor
    (77, 50, 8, "peak", None, 0),
    (11, 50, 15, "blend", 0.3, 200),
])
def test_the_explanation_equals_the_stored_scores(client, seed, people, campaigns, mode, alpha, days):
    tid = client.post("/api/v1/seed/synthetic", headers=seed_headers(),
                      json={"n_employees": people, "n_campaigns": campaigns, "seed": seed}
                      ).json()["tenant_id"]
    as_of = datetime.now(UTC) + timedelta(days=days)      # one moment, for the Recompute and the explanation
    with base.SessionLocal() as s:
        s.execute(update(m.Tenant).where(m.Tenant.id == tid)
                  .values(hrs_aggregation=mode, hrs_blend_alpha=alpha))
        for n in range(3):          # three people with no campaign
            s.add(m.Employee(tenant_id=tid, full_name=f"New {n}", email=f"new{n}@northwind.example",
                             department="HR", job_title="HR Associate", seniority_level="Staff"))
        left = m.Employee(tenant_id=tid, full_name="Gone", email="gone@northwind.example", department="HR",
                          job_title="HR Associate", seniority_level="Staff", active=False)
        s.add(left)
        s.commit()
        left_id = left.id
        floors = _floors(score_tenant_from_db(s, tid, as_of=as_of)[0])
        for e in s.query(m.Employee).filter_by(tenant_id=tid, active=True):
            e.risk_floor = floors[e.id]
        s.commit()
    with base.SessionLocal() as s:          # the Recompute, at as_of (routes.recompute's two calls)
        read_at = m._now()
        employee_scores, campaign_scores = score_tenant_from_db(s, tid, as_of=as_of)
        assert persist_scores(s, tid, employee_scores, campaign_scores, read_at=read_at) is None

    with base.SessionLocal() as s:
        rows = {r.employee_id: r for r in s.query(m.EmployeeScoreRow).filter_by(tenant_id=tid)}
        stored = defaultdict(dict)
        for r in s.query(m.CampaignScoreRow).filter_by(tenant_id=tid):
            stored[r.employee_id][r.campaign_id] = r
        people_by_id = {e.id: e for e in s.query(m.Employee).filter_by(tenant_id=tid)}
        camps = {c.id: c for c in s.query(m.Campaign).filter_by(tenant_id=tid)}
        targets = {(t.campaign_id, t.employee_id): t
                   for t in s.query(m.CampaignTarget).filter_by(tenant_id=tid)}
        inputs = load_tenant_inputs(s, tid)
        # the organisation's mode and alpha as the service resolves them (none set: the server's)
        used_mode, used_alpha = resolve_scoring_settings(s.get(m.Tenant, tid))
        seen = Counter()
        assert set(rows) == {eid for eid, e in people_by_id.items() if e.active}       # every person, once
        for eid, row in rows.items():
            person = people_by_id[eid]
            ex = inputs.explain(eid, as_of=as_of)
            assert {c.campaign_id for c in ex.campaigns} == set(stored[eid])
            for c in ex.campaigns:
                _campaign_holds(c, as_of, camps[c.campaign_id], person, targets[(c.campaign_id, eid)],
                                stored[eid][c.campaign_id])
                seen[c.report_rule] += 1
                seen["capped turns"] += any(cap.what == "chatbot_turn" for cap in c.caps)
                seen["effective tier 2 of a Tier 3"] += (camps[c.campaign_id].tier == 3
                                                         and c.effective_tier == 2)
            lifted = _person_holds(ex, row, person.risk_floor, person.seniority_level.value, used_mode,
                                   used_alpha)
            seen["lifted"] += lifted
            seen["lifted, the same figure shown"] += lifted and ex.hrs == ex.hrs_before_floor
            seen["not lifted under a floor"] += bool(person.risk_floor) and not lifted
            seen["no campaign"] += not ex.campaigns
            seen["the evidence floor"] += 0 < ex.sum_w < 1
            # one person's own load - C2's path - explains them alike
            own = load_tenant_inputs(s, tid, [eid]).explain(eid, as_of=as_of)
            assert (own.hrs, own.band, own.si, own.org_risk, own.risk_floor, own.peak) == (
                ex.hrs, ex.band, ex.si, ex.org_risk, ex.risk_floor, pytest.approx(ex.peak))
            assert sorted((c.campaign_id, c.cd, c.r, c.r_si, c.w) for c in own.campaigns) == sorted(
                (c.campaign_id, c.cd, c.r, c.r_si, c.w) for c in ex.campaigns)
        # a person who left is no one the loaded inputs explain
        assert inputs.explain(left_id, as_of=as_of) is None
    # the data reached what this test reads (a seed that did not would test less)
    for key in ("partial_credit", "protective", None, "capped turns", "lifted",
                "lifted, the same figure shown", "not lifted under a floor", "no campaign"):
        assert seen[key], (key, dict(seen))
    if any(c.tier == 3 for c in camps.values()):
        assert seen["effective tier 2 of a Tier 3"], dict(seen)
    if days >= 400:
        assert seen["the evidence floor"], dict(seen)


def test_on_the_trends_path_each_point_explains_the_score_of_its_events(client):
    """The trend's points (routes_dashboard: as of each date, the events that had happened by then - N4): at
    each, every person's explanation gives the figures the service's score() gives them - a campaign begun
    after the date is no part of either."""
    tid = client.post("/api/v1/seed/synthetic", headers=seed_headers(),
                      json={"n_employees": 40, "n_campaigns": 10, "seed": 31}).json()["tenant_id"]
    now = datetime.now(UTC)
    with base.SessionLocal() as s:
        for i, e in enumerate(s.query(m.Employee).filter_by(tenant_id=tid).order_by(m.Employee.id)):
            e.risk_floor = (None, 35.0, 20.0)[i % 3]
        s.commit()
        inputs = load_tenant_inputs(s, tid)
        counts = set()
        for week in range(0, 22, 3):
            point = now - timedelta(days=7 * week)
            scores, _ = inputs.score(point, until=point)
            for eid, es in scores.items():
                ex = inputs.explain(eid, as_of=point, until=point)
                assert (ex.hrs, ex.band, ex.si, ex.org_risk, len(ex.campaigns)) == (
                    es.hrs, es.hrs_band, es.susceptibility_index, es.org_risk, es.campaigns_scored
                ), (week, eid)
                assert all(c.campaign_date <= point for c in ex.campaigns)
                counts.add(len(ex.campaigns))
        assert len(counts) > 3      # the points saw different numbers of campaigns: until counted
