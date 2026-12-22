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
from app.tests.local_runs import make_run, organisation, person, sent_run, signed_in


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


def test_a_local_run_not_sent_yet_was_sent_to_nobody_and_says_so(fresh_db):
    """Its own send writes who was sent it, so its 0 is known - never "not on record", as a campaign of
    GoPhish's with recipients and no send is."""
    client, tid = TestClient(app), organisation()
    auth, _ = signed_in(tid, "operator")
    run = make_run(client, tid, auth, [person(tid, "Ann")], name="Not sent")
    assert cases.figures(client, tid, auth) == {"Not sent": (0, 0)}
    r = client.patch(f"/api/v1/tenants/{tid}/manage/campaigns/{run['id']}", json={"name": "Not sent"},
                     headers=auth)
    assert (r.status_code, r.json()["targets"], r.json()["sent"]) == (200, 1, 0), r.text


def test_the_campaigns_that_could_be_linked_leave_the_local_runs_out(fresh_db):
    """Connection status says "N of M campaigns linked to a GoPhish id" and, when none is, to link one: a
    local run never can be (sim_guards)."""
    client, tid = TestClient(app), organisation()
    auth, _ = signed_in(tid, "operator")
    make_run(client, tid, auth, [person(tid, "Ann")], name="The run")

    def linked():
        r = client.get(f"/api/v1/tenants/{tid}/manage/integration/status", headers=auth)
        return r.json()["linked_campaigns"], r.json()["total_campaigns"]
    assert linked() == (0, 0)
    with base.SessionLocal() as s:
        s.add_all(m.Campaign(tenant_id=tid, name=f"GoPhish's {ref}", tier=1, external_ref=ref,
                             attack_vector=m.AttackVector.link_only) for ref in ("41", None))
        s.commit()
    assert linked() == (1, 2)


# --- a local run's mark -------------------------------------------------------------------------------------
def _marks(client, tid: str, headers: dict) -> dict:
    """Manage's list: {campaign: is it a local run} - each a JSON true or false."""
    r = client.get(f"/api/v1/tenants/{tid}/manage/campaigns", headers=headers)
    assert r.status_code == 200, r.text
    return {c["name"]: c["local_run"] for c in r.json()}


def test_manages_list_says_which_campaigns_are_local_runs(fresh_db):
    """What its screen needs to offer no status, tier, vector or GoPhish link for one (sim_guards refuses
    each)."""
    client, tid = TestClient(app), organisation()
    ann = person(tid, "Ann")
    auth, _ = signed_in(tid, "operator")
    path = f"/api/v1/tenants/{tid}/manage/campaigns"
    run = make_run(client, tid, auth, [ann], name="The run")
    sent_run(client, tid, auth, [ann], name="Sent run")
    plain = client.post(path, headers=auth,
                        json={"name": "GoPhish's", "tier": 1, "attack_vector": "link_only"})
    assert (plain.status_code, plain.json()["local_run"]) == (201, False), plain.text
    assert _marks(client, tid, auth) == {"The run": True, "Sent run": True, "GoPhish's": False}
    # an edit's answer says it too
    for cid, name, local in ((run["id"], "The run, renamed", True), (plain.json()["id"], "Renamed", False)):
        r = client.patch(f"{path}/{cid}", json={"name": name}, headers=auth)
        assert (r.status_code, r.json()["name"], r.json()["local_run"]) == (200, name, local), r.text
    # a department viewer's list as well: the runs that reached their people - "The run" was never sent (N3646)
    viewer, _ = signed_in(tid, "dept_viewer", department_scope="Finance")
    assert _marks(client, tid, viewer) == {"Sent run": True}


def test_the_marks_cost_no_query_of_their_own(fresh_db):
    """One query for the whole list, never one a campaign: a list of two runs and one of nine cost the
    same."""
    from sqlalchemy import event
    client = TestClient(app)
    asked = []
    for runs in (2, 9):
        tid = organisation(f"Org{runs}")
        ann = person(tid, "Ann")
        auth, _ = signed_in(tid, "operator")
        for n in range(runs):
            make_run(client, tid, auth, [ann], name=f"Run {n}")
        said = []

        def _one(_conn, _cur, statement, *_a, _said=said, **_k):
            if "campaign" in statement or "sim_runs" in statement:
                _said.append(statement)
        event.listen(base.engine, "before_cursor_execute", _one)
        try:
            assert _marks(client, tid, auth) == {f"Run {n}": True for n in range(runs)}
        finally:
            event.remove(base.engine, "before_cursor_execute", _one)
        asked.append(len(said))
    assert asked == [3, 3]                 # the campaigns with their marks, the targets, the events
