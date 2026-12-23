"""Phase 9c, C3 - the second of the two 9b faults (PLAN_PHASE9C_BUILD.md section 8; GATE1_PHASE9C.md 3.7,
"Two faults found on the way"): under the remediation portal's baseline floor (Employee.risk_floor) the stored
summary kept the HRS from before the floor - the service lifted the score after the summary was written
(engine.lift_to_floor, the rule since C1; persist.py stores es.summary) - so the drawer's line read "HRS
15.0/100 (Low); ..." under a 35.0 Moderate. Now the floor's rule rewrites the summary with the score it
lifts: the summary states the floored HRS and its band, that the floor holds it there and what the campaigns
alone give; a person with no campaign scored yet gets the same first words. A floor that does not lift the
score leaves the summary as 9b wrote it.

By hand (scoring/constants.py): Ann clicked one Tier 1 credential harvest made now - depth 15, r 15 x 1.0 =
15.0 and the Susceptibility Index's 15 x 1.4 = 21.0, a weight of 1: HRS 15.0 (Low), SI 21. Under the portal's
onboarding floor of 35: HRS 35.0, Moderate; her organisation risk 35.0 x 1.0 (Staff). Bo has no campaign: HRS
0.0 - 35.0 under the floor. Cy has no floor: 9b's summary.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.db import models as m
from app.main import app
from app.scoring import CampaignContext, Event, engine, score_campaign, score_employee
from app.scoring.explanation import explain
from app.tests.accounts import headers_for

NOW = datetime(2026, 12, 19, 9, 0, tzinfo=timezone.utc)
CLICKED_ONCE = ("susceptibility 21/100 across 1 campaign(s). Most damaging: Tier-1 credential_harvest "
                "(depth 15).")
NINE_B = f"HRS 15.0/100 (Low); {CLICKED_ONCE}"                   # 9b's summary of her click
FLOORED = ("HRS 35.0/100 (Moderate), held at the remediation portal's baseline floor - 15.0 from their "
           f"campaigns; {CLICKED_ONCE}")
NONE_YET = "No campaigns scored yet."                             # 9b's summary of no campaign
FLOORED_NONE = ("HRS 35.0/100 (Moderate), held at the remediation portal's baseline floor; no campaigns "
                "scored yet.")


def _clicked_once():
    ctx = CampaignContext(campaign_id="c", tier=1, vector="credential_harvest", campaign_date=NOW)
    return score_employee([score_campaign([Event("clicked")], ctx)], "Staff", as_of=NOW)


def test_a_floor_that_lifts_the_score_rewrites_the_summary_with_it():
    es = _clicked_once()
    assert es.summary == NINE_B
    assert engine.lift_to_floor(es, 35.0) is True
    assert (es.hrs, es.hrs_band, es.org_risk, es.summary) == (35.0, "Moderate", 35.0, FLOORED)


def test_a_floor_on_a_person_with_no_campaign_says_the_score_it_holds():
    es = score_employee([], "Staff", as_of=NOW)
    assert es.summary == NONE_YET
    assert engine.lift_to_floor(es, 35.0) is True
    assert (es.hrs, es.hrs_band, es.summary) == (35.0, "Moderate", FLOORED_NONE)


@pytest.mark.parametrize("floor", [None, 0, 0.0, 10.0, 15.0])
def test_a_floor_that_does_not_lift_the_score_leaves_the_summary_as_it_was(floor):
    """None and 0 are no floor; 10 is below the score and 15 the score itself: neither lifts it."""
    es = _clicked_once()
    assert engine.lift_to_floor(es, floor) is False
    assert (es.hrs, es.hrs_band, es.summary) == (15.0, "Low", NINE_B)


@pytest.mark.parametrize("floor", [None, 0, 0.0])
def test_no_floor_leaves_a_person_with_no_campaign_as_9b_said_it(floor):
    es = score_employee([], "Staff", as_of=NOW)
    assert engine.lift_to_floor(es, floor) is False
    assert (es.hrs, es.hrs_band, es.summary) == (0.0, "Low", NONE_YET)


def test_the_figures_said_are_the_score_as_shown():
    """A floor of 25.04 lifts 15.0 to 25.0 as shown (one decimal) - Moderate from 25 (engine.band_for); the
    figure before it is the score as shown, as the explanation's hrs_before_floor."""
    es = _clicked_once()
    assert engine.lift_to_floor(es, 25.04) is True
    assert es.summary == ("HRS 25.0/100 (Moderate), held at the remediation portal's baseline floor - 15.0 "
                          f"from their campaigns; {CLICKED_ONCE}")
    ctx = CampaignContext(campaign_id="c", tier=1, vector="credential_harvest", campaign_date=NOW)
    ex = explain([score_campaign([Event("clicked")], ctx)], "Staff", as_of=NOW, risk_floor=25.04)
    assert (ex.hrs, ex.hrs_before_floor, ex.risk_floor) == (es.hrs, 15.0, 25.04)


# --- any other words are kept (the manager's read of 9fdcca4: design call N3252) ---------------------------
HELD = "HRS 35.0/100 (Moderate), held at the remediation portal's baseline floor"


def _made_by_hand(summary, campaigns_scored):
    """An EmployeeScore not made by score_of: HRS 10.0, Low, with the words given."""
    return engine.EmployeeScore(hrs=10.0, hrs_band="Low", susceptibility_index=0.0, org_risk=10.0,
                                role_sensitivity=1.0, campaigns_scored=campaigns_scored, summary=summary)


@pytest.mark.parametrize("campaigns_scored", [0, 2])
def test_words_of_another_kind_are_kept_after_the_floored_hrs(campaigns_scored):
    es = _made_by_hand("Imported from the old system.", campaigns_scored)
    assert engine.lift_to_floor(es, 35.0) is True
    assert es.summary == f"{HELD}; Imported from the old system."


def test_no_words_at_all_get_the_floored_hrs_alone():
    es = _made_by_hand("", 2)
    assert engine.lift_to_floor(es, 35.0) is True
    assert es.summary == f"{HELD}."


def test_a_scored_persons_words_that_do_not_start_with_their_hrs_are_kept_never_called_no_campaigns():
    """A score whose figure and words disagree (15.0 said, 14.9 held - a rounding or band change made after
    score_of wrote them): the words are kept whole, the floored HRS before them."""
    es = _clicked_once()
    es.hrs = 14.9
    assert engine.lift_to_floor(es, 35.0) is True
    assert es.summary == f"{HELD}; {NINE_B}"


# --- stored by a Recompute, served by the person API -----------------------------------------------------
@pytest.fixture
def client(fresh_db):
    return TestClient(app)


def test_a_recompute_stores_the_floored_summary_and_the_person_api_serves_it(client):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Acme")
        s.add(tenant)
        s.flush()
        campaign = m.Campaign(tenant_id=tenant.id, name="Spring drill", tier=1,
                              attack_vector=m.AttackVector.credential_harvest)
        people = {name: m.Employee(tenant_id=tenant.id, full_name=name, email=f"{name.lower()}@acme.example",
                                   department="Finance", job_title="Clerk", seniority_level="Staff",
                                   risk_floor=floor)
                  for name, floor in (("Ann", 35.0), ("Bo", 35.0), ("Cy", None))}
        s.add_all([campaign, *people.values()])
        s.flush()
        for name in ("Ann", "Cy"):
            s.add(m.InteractionEvent(tenant_id=tenant.id, campaign_id=campaign.id,
                                     employee_id=people[name].id, event_type=m.EventType.clicked))
        s.commit()
        tid, ids = tenant.id, {name: p.id for name, p in people.items()}
    auth = headers_for(client, tid, "org_admin")
    assert client.post(f"/api/v1/tenants/{tid}/recompute", headers=auth).status_code == 200
    with base.SessionLocal() as s:
        stored = {r.employee_id: (r.hrs, r.hrs_band, r.summary)
                  for r in s.query(m.EmployeeScoreRow).filter_by(tenant_id=tid)}
    assert stored == {ids["Ann"]: (35.0, "Moderate", FLOORED), ids["Bo"]: (35.0, "Moderate", FLOORED_NONE),
                      ids["Cy"]: (15.0, "Low", NINE_B)}
    for name in ids:
        shown = client.get(f"/api/v1/tenants/{tid}/dashboard/employees/{ids[name]}", headers=auth).json()
        assert (shown["hrs"], shown["hrs_band"], shown["summary"]) == stored[ids[name]], name
