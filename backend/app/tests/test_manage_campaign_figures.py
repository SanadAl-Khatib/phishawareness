"""Phase 9c, D3 - who was sent a campaign is a figure of its own (PLAN_PHASE9C_BUILD.md section 9; decision 27
(1)): Manage -> Campaigns' events leave the sends out and `sent` says how many people were sent it; and in
the events a person's repeated dwell rows in one campaign count once (the manager's call N3328, the fifth
adversarial check's rd-3) - the landing beacon stores a longer stay as one row more. The cases and their
figures by hand: manage_figures_cases (test_postgres.py runs them on Postgres).

Integration status goes on counting the events received, row by row: GoPhish's sends show under its own
source, and a local run's own sends - source "simulation", no integration's traffic - under `other_events`
(TR-27)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.db import models as m
from app.main import app
from app.tests import manage_figures_cases as cases
from app.tests.local_runs import organisation, person, sent_run, signed_in


@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_manages_campaign_figures(fresh_db, case):
    case()


def _status(client, tid: str, headers: dict) -> dict:
    r = client.get(f"/api/v1/tenants/{tid}/manage/integration/status", headers=headers)
    assert r.status_code == 200, r.text
    return {"other": r.json()["other_events"],
            **{x["source"]: (x["total_events"], x["event_types"]) for x in r.json()["sources"]}}


def test_integration_status_counts_the_sends_and_every_dwell_row_received(fresh_db):
    """By hand (manage_figures_cases): GoPhish's 3 + 1 sends, 1 open and 2 clicks = 7; the beacon's 4 + 2
    dwell rows."""
    client, org = TestClient(app), cases.organisation()
    auth, _ = signed_in(org["tid"], "operator")
    assert _status(client, org["tid"], auth) == {
        "other": 0, "gophish": (7, {"sent": 4, "opened": 1, "clicked": 2}), "beacon": (6, {"dwell": 6})}


def test_a_local_runs_sends_are_its_sent_figure_and_no_integrations_traffic(fresh_db):
    client, tid = TestClient(app), organisation()
    ann, bo = person(tid, "Ann"), person(tid, "Bo")
    auth, _ = signed_in(tid, "operator")
    run = sent_run(client, tid, auth, [ann, bo], name="The run")
    with base.SessionLocal() as s:          # Ann clicked its link and stayed, twice longer
        s.add_all(m.InteractionEvent(tenant_id=tid, campaign_id=run["id"], employee_id=ann,
                                     event_type=m.EventType(kind), event_metadata={"source": source})
                  for kind, source in (("clicked", "landing"), ("dwell", "beacon"), ("dwell", "beacon")))
        s.commit()
    assert cases.figures(client, tid, auth) == {"The run": (2, 2)}
    assert _status(client, tid, auth) == {"other": 3, "gophish": (0, {}), "beacon": (2, {"dwell": 2})}
