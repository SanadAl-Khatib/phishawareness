"""Phase 9c, C3 - the first of the two 9b faults (PLAN_PHASE9C_BUILD.md section 8; GATE1_PHASE9C.md 3.7, "Two
faults found on the way"): the person API (`GET /api/v1/tenants/{tid}/dashboard/employees/{id}`) served each
campaign with the CAMPAIGN's tier and vector (routes_dashboard.py's cv(), at cd6ee35) while the engine scored
the person on the EFFECTIVE tier and the CONCRETE vector (scoring/service.py load_tenant_inputs): a Tier 3
for someone with no manager on file showed T3 but was weighed x1.3, and a synthetic "mixed" campaign showed
"mixed" (the drawer then lit all nine rungs) while the person was scored on their own draw. Now each
campaign row's `tier` and `vector` are the ones the person is scored on - one rule, service.scored_as, which
the service scores by too: the field names and their types are 9b's, so 9b's drawer shows the right ones at
once.

By hand (scoring/constants.py; recipients.effective_tier and concrete_vector): every campaign made now, so
Recompute's weights are 1 and the stored risks are r = CD x the tier's HRS weight (1.0 / 1.3 / 1.6). Each
person clicked each campaign they have events in - CD 15 (CD_POINTS["clicked"]):
* "Board pack", a Tier 3 credential harvest: Ann has a manager on file - Tier 3, r 15 x 1.6 = 24.0; Bo has
  none - Tier 2, r 15 x 1.3 = 19.5.
* "Sample mix", a synthetic Tier 1 "mixed" campaign (no GoPhish link): each target carries the person's own
  draw - Ann's a chatbot, Bo's an attachment; Cy has events but no target row (the events API records events
  without one) - "mixed" made concrete: credential harvest. r 15 x 1.0 = 15.0 each.
* "Linked mix", a Tier 2 "mixed" campaign linked to GoPhish (external_ref set, linked before that was
  refused): a real campaign is never scored on a person's draw - credential harvest, whatever Ann's target
  says; r 19.5.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.db import models as m
from app.main import app
from app.tests.accounts import headers_for

HRS_TIER = {1: 1.0, 2: 1.3, 3: 1.6}
# the person's campaigns as the person API must serve them: {campaign name: (tier, vector, stored r)}
ANN = {"Board pack": (3, "credential_harvest", 24.0), "Sample mix": (1, "chatbot", 15.0),
       "Linked mix": (2, "credential_harvest", 19.5)}
BO = {"Board pack": (2, "credential_harvest", 19.5), "Sample mix": (1, "attachment_download", 15.0)}
CY = {"Sample mix": (1, "credential_harvest", 15.0)}


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


def _organisation() -> tuple[str, dict[str, str]]:
    """The organisation of the module's derivation: its id and {name: person id}."""
    v = m.AttackVector
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Acme")
        s.add(tenant)
        s.flush()
        people = {name: m.Employee(tenant_id=tenant.id, full_name=name, email=f"{name.lower()}@acme.example",
                                   department="Finance", job_title="Clerk",
                                   manager_email="meg@acme.example" if name == "Ann" else None)
                  for name in ("Ann", "Bo", "Cy")}
        board = m.Campaign(tenant_id=tenant.id, name="Board pack", tier=3, attack_vector=v.credential_harvest)
        mix = m.Campaign(tenant_id=tenant.id, name="Sample mix", tier=1, attack_vector=v.mixed)
        linked = m.Campaign(tenant_id=tenant.id, name="Linked mix", tier=2, attack_vector=v.mixed,
                            external_ref="gp-7")
        s.add_all([*people.values(), board, mix, linked])
        s.flush()
        ann, bo, cy = people["Ann"], people["Bo"], people["Cy"]
        # each target as the send recorded it: its own vector (the draw of a synthetic "mixed") and tier
        for campaign, person, drawn, tier in ((board, ann, v.credential_harvest, 3),
                                              (board, bo, v.credential_harvest, 2),
                                              (mix, ann, v.chatbot, 1), (mix, bo, v.attachment_download, 1),
                                              (linked, ann, v.chatbot, 2)):
            s.add(m.CampaignTarget(tenant_id=tenant.id, campaign_id=campaign.id, employee_id=person.id,
                                   assigned_vector=drawn, effective_tier=tier))
        for campaign, person in ((board, ann), (board, bo), (mix, ann), (mix, bo), (mix, cy), (linked, ann)):
            s.add(m.InteractionEvent(tenant_id=tenant.id, campaign_id=campaign.id, employee_id=person.id,
                                     event_type=m.EventType.clicked))
        s.commit()
        return tenant.id, {name: p.id for name, p in people.items()}


def _shown(client, tid, auth, eid) -> dict:
    r = client.get(f"/api/v1/tenants/{tid}/dashboard/employees/{eid}", headers=auth)
    assert r.status_code == 200, r.text
    return {c["campaign_name"]: (c["tier"], c["vector"], c["campaign_risk_severity"], c["compromise_depth"])
            for c in r.json()["campaigns"]}


@pytest.mark.parametrize("name, expected", [("Ann", ANN), ("Bo", BO), ("Cy", CY)])
def test_each_campaign_is_served_on_the_tier_and_vector_the_person_is_scored_on(client, name, expected):
    tid, people = _organisation()
    auth = headers_for(client, tid, "org_admin")
    assert client.post(f"/api/v1/tenants/{tid}/recompute", headers=auth).status_code == 200
    shown = _shown(client, tid, auth, people[name])
    assert {c: (tier, vector, r) for c, (tier, vector, r, _) in shown.items()} == expected
    # the stored risk is the depth on the tier served: the person's own weight, not the campaign's
    for campaign, (tier, _vector, r, depth) in shown.items():
        assert r == round(depth * HRS_TIER[tier], 2), campaign


def test_a_manager_added_to_the_roster_reaches_the_tier_served_as_it_reaches_the_score(client):
    """The campaign as it is now (the service's rule): Bo's manager added, the next Recompute scores Board
    pack on Tier 3 - r 15 x 1.6 = 24.0 - and the person API serves Tier 3 with it."""
    tid, people = _organisation()
    auth = headers_for(client, tid, "org_admin")
    with base.SessionLocal() as s:
        s.get(m.Employee, people["Bo"]).manager_email = "meg@acme.example"
        s.commit()
    assert client.post(f"/api/v1/tenants/{tid}/recompute", headers=auth).status_code == 200
    tier, vector, r, _ = _shown(client, tid, auth, people["Bo"])["Board pack"]
    assert (tier, vector, r) == (3, "credential_harvest", 24.0)

