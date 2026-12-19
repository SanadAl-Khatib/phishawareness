"""Phase 9c, C2 - a local run's explanation (PLAN_PHASE9C_BUILD.md section 8; GATE1_PHASE9C.md 3.7 (2)):
`GET /api/v1/tenants/{tid}/sim/runs/{id}/explanation` - for each person of the run, the HRS before the run (as
of its send, the events until then, the run's own campaign left out), now, and now without the run's campaign,
with the run's share (now less without); each as the service scores them - the portal's floor included - and
none before the send. The managers only (decision 42; department viewers 403); the run found by its id and the
organisation together (another organisation's run, or a campaign that is not a local run, 404 - SR-05);
polled by the run's view (C6), so it authenticates quietly: a poll leaves auth_sessions.last_seen_at as it
was (SR-02), while the person's explanation - not polled - counts as activity.

By hand (scoring/constants.py; the organisation's own mode, the average). The run - Tier 2, a credential
harvest - is made and sent at T1; "now" is NOW, 180 days later. "Autumn", a Tier 1 credential harvest, was
made 180 days before T1: at T1 its weight is 0.5, at NOW 0.25; the run's own at NOW 0.5. Each person's weights
add to at most 0.75, under the evidence floor: the denominator is 1.
* Ann - Autumn: clicked, focused, sent (CD 50, r 50.0); the run: opened at the send's own moment, then clicked
  and focused (CD 2 + 15 + 5 = 22, r 22 x 1.3 = 28.6). Before: 50 x 0.5 = 25.0, Moderate - the open stamped at
  the send is the run's, never "before" it. Now: 50 x 0.25 + 28.6 x 0.5 = 12.5 + 14.3 = 26.8, Moderate.
  Without the run: 12.5, Low. The run's share 26.8 - 12.5 = 14.3.
* Bo - Autumn: clicked before T1 (CD 15); focused after it (CD 20); nothing in the run. Before: 15 x 0.5 =
  7.5, Low (the later focus is not counted). Now, and without the run: 20 x 0.25 = 5.0, Low. Share 0.0.
* Cy - the portal's floor of 35; only the run: clicked (CD 15, r 19.5). Before: nothing, 0.0, held at 35.0.
  Now: 19.5 x 0.5 = 9.75 -> 9.8, held at 35.0. Without: 35.0. Moderate throughout; share 0.0.
* Di clicked the run's link and left since: no one's score - not listed (the scoring's rule, N3113).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.db.base as base
from app.accounts import sessions
from app.api import routes_explain, sim_runs
from app.db import models as m
from app.main import app
from app.tests.local_runs import draft, make_run, organisation, person, runs_path, send, signed_in

T1 = datetime(2026, 6, 22, 9, 0, tzinfo=timezone.utc)     # the run made and sent
NOW = T1 + timedelta(days=180)
AUTUMN = T1 - timedelta(days=180)
HOUR = timedelta(hours=1)


@pytest.fixture
def client(fresh_db, monkeypatch):
    monkeypatch.setattr(sim_runs, "_now", lambda: T1)
    monkeypatch.setattr(routes_explain, "_now", lambda: NOW)
    return TestClient(app)


def _path(tid, run_id):
    return runs_path(tid, f"/{run_id}/explanation")


def _events(tid, campaign_id, who, *kinds, at):
    with base.SessionLocal() as s:
        for kind in kinds:
            s.add(m.InteractionEvent(tenant_id=tid, campaign_id=campaign_id, employee_id=who,
                                     event_type=m.EventType(kind), occurred_at=at))
        s.commit()


def _the_run(client):
    """The module's organisation and its sent run: (tid, the operator's header, {name: id}, the run's id, the
    Autumn campaign's id)."""
    tid = organisation()
    with base.SessionLocal() as s:
        s.execute(text("UPDATE tenants SET hrs_aggregation = 'average' WHERE id = :t"), {"t": tid})
        autumn = m.Campaign(tenant_id=tid, name="Autumn", tier=1,
                            attack_vector=m.AttackVector.credential_harvest,
                            status=m.CampaignStatus.completed, created_at=AUTUMN)
        s.add(autumn)
        s.commit()
        autumn_id = autumn.id
    people = {name: person(tid, name) for name in ("Ann", "Bo", "Cy", "Di")}
    with base.SessionLocal() as s:
        s.get(m.Employee, people["Cy"]).risk_floor = 35.0
        s.commit()
    _events(tid, autumn_id, people["Ann"], "clicked", "field_focus", "submitted", at=AUTUMN + HOUR)
    _events(tid, autumn_id, people["Bo"], "clicked", at=AUTUMN + HOUR)
    auth, _ = signed_in(tid, "operator")
    run = make_run(client, tid, auth, list(people.values()), tier=2)
    draft(run["id"])
    assert send(client, tid, run["id"], auth).status_code == 200
    _events(tid, run["id"], people["Ann"], "opened", at=T1)
    _events(tid, run["id"], people["Ann"], "clicked", "field_focus", at=T1 + HOUR)
    _events(tid, run["id"], people["Cy"], "clicked", at=T1 + HOUR)
    _events(tid, run["id"], people["Di"], "clicked", at=T1 + HOUR)
    _events(tid, autumn_id, people["Bo"], "field_focus", at=T1 + 2 * HOUR)
    with base.SessionLocal() as s:
        s.get(m.Employee, people["Di"]).active = False
        s.commit()
    return tid, auth, people, run["id"], autumn_id


def test_each_person_before_the_run_now_and_without_it(client):
    tid, auth, people, run_id, _ = _the_run(client)
    r = client.get(_path(tid, run_id), headers=auth)
    assert r.status_code == 200, r.text
    got = r.json()
    assert (got["run_id"], datetime.fromisoformat(got["started_at"])) == (run_id, T1)
    assert [(p["employee_id"], p["hrs_before"], p["band_before"], p["hrs_now"], p["band_now"],
             p["hrs_without_run"], p["run_share"]) for p in got["people"]] == [
        (people["Ann"], 25.0, "Moderate", 26.8, "Moderate", 12.5, 14.3),
        (people["Bo"], 7.5, "Low", 5.0, "Low", 5.0, 0.0),
        (people["Cy"], 35.0, "Moderate", 35.0, "Moderate", 35.0, 0.0)]


def test_before_its_send_a_run_has_no_before_and_no_share(client):
    tid, auth, people, _, _ = _the_run(client)
    later = make_run(client, tid, auth, [people["Ann"], people["Bo"]], name="Not sent yet")
    got = client.get(_path(tid, later["id"]), headers=auth).json()
    assert got["started_at"] is None
    assert [(p["hrs_before"], p["band_before"], p["hrs_now"], p["hrs_without_run"], p["run_share"])
            for p in got["people"]] == [(None, None, 26.8, 26.8, 0.0), (None, None, 5.0, 5.0, 0.0)]


@pytest.mark.parametrize("role", ["org_admin", "operator"])
def test_the_managers_and_the_super_admin_read_it_and_a_department_viewer_does_not(client, role):
    tid, _, _, run_id, _ = _the_run(client)
    assert client.get(_path(tid, run_id), headers=signed_in(tid, role)[0]).status_code == 200
    assert client.get(_path(tid, run_id), headers=signed_in(None, "super_admin")[0]).status_code == 200
    viewer = client.get(_path(tid, run_id), headers=signed_in(tid, "dept_viewer")[0])
    assert viewer.status_code == 403


def test_another_organisations_run_and_a_campaign_that_is_no_run_are_not_found(client):
    tid, auth, _, run_id, autumn_id = _the_run(client)
    other = organisation("Other")
    theirs = make_run(client, other, signed_in(other, "operator")[0], [person(other, "Oz")])
    for rid in (theirs["id"], autumn_id, "00000000-0000-0000-0000-000000000000"):
        r = client.get(_path(tid, rid), headers=auth)
        assert (r.status_code, r.json()) == (404, {"detail": "run not found"}), rid
    # and their path, by this organisation's operator
    assert client.get(_path(other, theirs["id"]), headers=auth).status_code == 403


def _last_seen(account):
    with base.engine.connect() as c:
        return c.execute(text("SELECT last_seen_at FROM auth_sessions "
                              "WHERE user_id = :u AND stage = 'active'"), {"u": account["id"]}).scalar_one()


def test_a_poll_never_keeps_the_session_alive(client, monkeypatch):
    """The run's explanation leaves last_seen_at as it was; the person's explanation - not polled - counts."""
    tid, _, people, run_id, _ = _the_run(client)
    clock = [datetime(2026, 12, 19, 9, 0, tzinfo=timezone.utc)]
    monkeypatch.setattr(sessions, "_now", lambda: clock[0])
    auth, account = signed_in(tid, "operator")
    before = _last_seen(account)
    clock[0] += timedelta(minutes=5)                # a touch is due (sessions.TOUCH_EVERY)
    assert client.get(_path(tid, run_id), headers=auth).status_code == 200
    assert _last_seen(account) == before
    person_path = f"/api/v1/tenants/{tid}/dashboard/employees/{people['Ann']}/explanation"
    assert client.get(person_path, headers=auth).status_code == 200
    assert _last_seen(account) != before
