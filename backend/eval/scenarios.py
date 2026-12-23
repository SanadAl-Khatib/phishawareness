"""
Score-sanity evaluation.

A scripted battery of scenarios with a known expected outcome, asserting
the engine behaves sensibly and consistently with the chosen SEVERITY
weighting. This is the automatable half of the spec's evaluation plan;
it doubles as a regression guard whenever constants are re-tuned.

Run:  python -m eval.scenarios      (or via scripts/run_eval.py)
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

from app.scoring import CampaignContext, Event, score_campaign, score_employee
from app.scoring.engine import band_for, ignored_campaign

NOW = datetime(2027, 1, 15, tzinfo=timezone.utc)


def _ctx(tier, vector, days_ago=0, cid="c"):
    return CampaignContext(campaign_id=cid, tier=tier, vector=vector,
                           campaign_date=NOW - timedelta(days=days_ago))


def _emp(campaign_scores, seniority="Staff", ignored=()):
    return score_employee(campaign_scores, seniority_level=seniority, as_of=NOW, ignored=ignored)


@dataclass
class Scenario:
    name: str
    check: Callable[[], tuple[bool, str]]


def _s_depth_monotonic():
    shallow = _emp([score_campaign([Event("opened"), Event("clicked")],
                                   _ctx(2, "credential_harvest"))])
    deep = _emp([score_campaign(
        [Event("opened"), Event("clicked"), Event("dwell", value=20),
         Event("field_focus"), Event("submitted")],
        _ctx(2, "credential_harvest"))])
    ok = deep.hrs > shallow.hrs
    return ok, f"deep HRS {deep.hrs} > shallow HRS {shallow.hrs}"


def _s_tier_severity_ordering():
    ev = [Event("clicked"), Event("submitted")]
    h1 = _emp([score_campaign(ev, _ctx(1, "credential_harvest"))]).hrs
    h2 = _emp([score_campaign(ev, _ctx(2, "credential_harvest"))]).hrs
    h3 = _emp([score_campaign(ev, _ctx(3, "credential_harvest"))]).hrs
    ok = h1 < h2 < h3
    return ok, f"HRS by tier 1/2/3 = {h1}/{h2}/{h3} (increasing)"


def _s_susceptibility_inverts():
    ev = [Event("clicked"), Event("submitted")]
    s1 = _emp([score_campaign(ev, _ctx(1, "credential_harvest"))]).susceptibility_index
    s3 = _emp([score_campaign(ev, _ctx(3, "credential_harvest"))]).susceptibility_index
    ok = s1 > s3
    return ok, f"susceptibility T1 {s1} > T3 {s3} (easy lure => more susceptible)"


def _s_submitted_low_beats_clicked_high():
    sub_t1 = _emp([score_campaign(
        [Event("opened"), Event("clicked"), Event("dwell", value=20),
         Event("field_focus"), Event("submitted")],
        _ctx(1, "credential_harvest"))])
    click_t3 = _emp([score_campaign([Event("opened"), Event("clicked")],
                                    _ctx(3, "credential_harvest"))])
    ok = sub_t1.hrs > click_t3.hrs
    return ok, f"submit-T1 HRS {sub_t1.hrs} > click-only-T3 HRS {click_t3.hrs}"


def _s_reporting_protective():
    reporter = _emp([score_campaign([Event("reported")],
                                    _ctx(3, "credential_harvest"))])
    clicker = _emp([score_campaign([Event("clicked")],
                                   _ctx(1, "credential_harvest"))])
    ok = reporter.hrs <= clicker.hrs and reporter.hrs == 0
    return ok, f"reporter HRS {reporter.hrs} <= clicker HRS {clicker.hrs}"


def _s_recency_decay():
    # Decay reweights campaigns RELATIVE to each other: sum(r*w) / max(sumw, 1)
    # where, here, the two weights (0.99 and 0.31 at the 180-day half-life) sum
    # to more than 1, so the evidence floor plays no part. A lone campaign
    # would fade instead, in absolute terms: the floor takes the total weight
    # as at least 1, so a person's only campaign scores its risk times its
    # weight, which halves every 180 days - this scenario does not test that.
    # So we give each persona the SAME two events - one severe failure, one
    # click-only - and vary only WHICH is recent. The persona whose severe
    # failure is recent must score higher.
    severe = [Event("clicked"), Event("dwell", value=20),
              Event("field_focus"), Event("submitted")]
    mild = [Event("opened"), Event("clicked")]

    recent_fail = _emp([
        score_campaign(severe, _ctx(1, "credential_harvest", days_ago=2, cid="a")),
        score_campaign(mild, _ctx(1, "credential_harvest", days_ago=300, cid="b")),
    ])
    old_fail = _emp([
        score_campaign(severe, _ctx(1, "credential_harvest", days_ago=300, cid="a")),
        score_campaign(mild, _ctx(1, "credential_harvest", days_ago=2, cid="b")),
    ])
    ok = recent_fail.hrs > old_fail.hrs
    return ok, (f"recent-failure HRS {recent_fail.hrs} > old-failure HRS "
                f"{old_fail.hrs} (same events, decay reweights by recency)")


def _s_penetration_fairness():
    link = score_campaign([Event("opened"), Event("clicked")],
                          _ctx(1, "link_only"))
    cred = score_campaign([Event("opened"), Event("clicked")],
                          _ctx(1, "credential_harvest"))
    ok = link.penetration_ratio == 1.0 and cred.penetration_ratio < 0.5
    return ok, (f"click-only penetration: link_only {link.penetration_ratio} "
                f"vs credential {cred.penetration_ratio}")


def _s_org_overlay_separation():
    cs = [score_campaign([Event("clicked"), Event("submitted")],
                         _ctx(2, "credential_harvest"))]
    staff = _emp(cs, "Staff")
    execu = _emp(cs, "Exec")
    ok = staff.hrs == execu.hrs and execu.org_risk > staff.org_risk
    return ok, (f"equal HRS {staff.hrs}; org_risk exec {execu.org_risk} "
                f"> staff {staff.org_risk}")


def _s_ignored_lowers_only_the_susceptibility():
    # (d) for the Susceptibility Index (Phase 9c, D1): a campaign the person was
    # sent and did nothing with is no part of the HRS or its count, and counts
    # as 0 in the Susceptibility Index once IGNORED_AFTER_DAYS (7) have passed
    # since its send - one sent two days ago is not ignored yet. The same click
    # 30 days ago; the ignored campaign sent 2 days ago, or 10.
    clicked = [score_campaign([Event("opened"), Event("clicked")],
                              _ctx(1, "credential_harvest", days_ago=30, cid="a"))]

    def ignored(days_ago):
        return [ignored_campaign([Event("sent", occurred_at=NOW - timedelta(days=days_ago))],
                                 _ctx(1, "credential_harvest", days_ago=days_ago, cid="b"))]

    alone = _emp(clicked)
    waiting, counted = _emp(clicked, ignored=ignored(2)), _emp(clicked, ignored=ignored(10))
    ok = (alone.hrs == waiting.hrs == counted.hrs
          and alone.campaigns_scored == waiting.campaigns_scored == counted.campaigns_scored == 1
          and alone.susceptibility_index == waiting.susceptibility_index > counted.susceptibility_index)
    sis = (alone.susceptibility_index, waiting.susceptibility_index, counted.susceptibility_index)
    return ok, (f"HRS {alone.hrs}, {waiting.hrs}, {counted.hrs} and susceptibility "
                f"{sis[0]}, {sis[1]}, {sis[2]} (no send; sent 2 days ago; 10 days ago)")


def _s_band_boundaries():
    # Fractional points matter: scores are floats, and with closed integer
    # ranges 24.5 / 49.5 / 74.9 fell between bands (audit C3). This gate
    # used to probe whole numbers only, which is how the gap went unnoticed.
    checks = []
    for val, expected in [(0, "Low"), (24, "Low"), (24.5, "Low"),
                          (24.96, "Moderate"), (25, "Moderate"),
                          (49.5, "Moderate"), (50, "High"), (74.9, "High"),
                          (75, "Critical"), (100, "Critical")]:
        checks.append(band_for(val) == expected)
    ok = all(checks)
    return ok, f"{sum(checks)}/{len(checks)} band-boundary points correct"


SCENARIOS = [
    Scenario("depth monotonicity", _s_depth_monotonic),
    Scenario("tier severity ordering", _s_tier_severity_ordering),
    Scenario("susceptibility inversion", _s_susceptibility_inverts),
    Scenario("submitted-T1 outranks clicked-T3 (HRS)", _s_submitted_low_beats_clicked_high),
    Scenario("reporting is protective", _s_reporting_protective),
    Scenario("recency decay", _s_recency_decay),
    Scenario("penetration cross-vector fairness", _s_penetration_fairness),
    Scenario("org overlay separates role", _s_org_overlay_separation),
    Scenario("an ignored campaign lowers only the susceptibility, after 7 days",
             _s_ignored_lowers_only_the_susceptibility),
    Scenario("band boundaries", _s_band_boundaries),
]


def run_scenarios():
    results = []
    for sc in SCENARIOS:
        try:
            ok, detail = sc.check()
        except Exception as e:  # a broken scenario is a failure, not a crash
            ok, detail = False, f"raised {type(e).__name__}: {e}"
        results.append((sc.name, ok, detail))
    return results


def main():
    results = run_scenarios()
    print("\nScore-sanity evaluation")
    print("=" * 66)
    passed = 0
    for name, ok, detail in results:
        flag = "PASS" if ok else "FAIL"
        passed += ok
        print(f"  [{flag}] {name}")
        print(f"         {detail}")
    print("-" * 66)
    print(f"  {passed}/{len(results)} scenarios passed\n")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    import sys
    sys.exit(main())
