"""Phase 9c, R3 (PLAN_PHASE9C_BUILD.md section 7; 4.5, 4.7, decision 43; CP-08, TR-01; N3201): POST
/api/v1/tenants/{tid}/sim/runs/{id}/halt and .../complete - a sent run ended.

* Halt is the kill switch: running -> halted. Complete: running -> completed. Each answers `Run`, writes the
  run's halted_at / halted_by or completed_at / completed_by and one audit row (who, when, the run - CP-08).
* Only a running run ends, once: a draft, halted or completed run is refused (409, nothing changed) - and a
  run whose own row says it ended is not ended again whatever its campaign's status says (as Manage's edit
  could set it until R7). A halted or completed run is never sent again.
* The kill switch works whatever the super administrator's tick says (N3201: the tick is asked at the send,
  never to stop a run).
* An end is dated once it holds the run's row, not when it was asked: what was let in before it is dated
  before it (F-b, the ninth adversarial check's W3; design call N3576).
* The messages stay (the demo inbox still shows them). That the run's links then record nothing is R4-R5's
  (batch R-c).
* The managers only (decision 42 (1)); department viewers 403; another organisation's run 404; by cookie,
  the session's CSRF value.
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

import app.db.base as base
from app.api import sim_runs
from app.db import models as m
from app.main import app
from app.tests.accounts import make_user, sign_in
from app.tests.local_runs import (
    make_run,
    messages,
    organisation,
    person,
    runs_path,
    send,
    sent_run,
    signed_in,
)

HALT, COMPLETE = "halt", "complete"
ACTIONS = {HALT: "halt_sim_run", COMPLETE: "complete_sim_run"}
ENDED = {HALT: "halted", COMPLETE: "completed"}
REFUSAL = {HALT: sim_runs.HALTS_WHEN_RUNNING, COMPLETE: sim_runs.COMPLETES_WHEN_RUNNING}


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


@pytest.fixture
def acme(fresh_db):
    return organisation("Acme")


@pytest.fixture
def operator(acme):
    return signed_in(acme, "operator")


@pytest.fixture
def running(client, acme, operator):
    """A run of two people, sent: its `Run`."""
    return sent_run(client, acme, operator[0], [person(acme, "Ann Lee"), person(acme, "Bob Ray")])


def _end(client, tenant_id, run_id, auth, how):
    return client.post(runs_path(tenant_id, f"/{run_id}/{how}"), headers=auth)


def _audits(how):
    with base.SessionLocal() as s:
        return [(r.tenant_id, r.actor, r.detail) for r in
                s.query(m.AuditLog).filter_by(action=ACTIONS[how]).order_by(m.AuditLog.created_at)]


def _state(run_id):
    """The campaign's status, the run's halted and completed who and when, its messages, the end audits."""
    with base.SessionLocal() as s:
        row = s.get(m.SimRun, run_id)
        return (s.get(m.Campaign, run_id).status.value, row.halted_at, row.halted_by, row.completed_at,
                row.completed_by, len(messages(run_id)), len(_audits(HALT)) + len(_audits(COMPLETE)))


def _set_status(run_id, status):
    with base.SessionLocal() as s:
        s.get(m.Campaign, run_id).status = m.CampaignStatus(status)
        s.commit()


# --- a running run ended -----------------------------------------------------------------------------------
@pytest.mark.parametrize("how", [HALT, COMPLETE])
def test_a_running_run_ends_with_its_who_and_when_and_one_audit_row(client, acme, operator, running, how):
    auth, account = operator
    r = _end(client, acme, running["id"], auth, how)
    assert r.status_code == 200, r.text
    ended = r.json()
    assert ended["status"] == ENDED[how]
    at, by = f"{ENDED[how]}_at", f"{ENDED[how]}_by"
    other = "completed" if how == HALT else "halted"
    assert ended[by] == account["email"] and ended[at] is not None
    assert (ended[f"{other}_at"], ended[f"{other}_by"]) == (None, None)
    assert (ended["sent_at"], ended["sent_by"]) == (running["sent_at"], running["sent_by"])
    with base.SessionLocal() as s:
        row = s.get(m.SimRun, running["id"])
        assert s.get(m.Campaign, running["id"]).status == m.CampaignStatus(ENDED[how])
        assert (getattr(row, by), getattr(row, at)) == (account["email"], datetime.fromisoformat(ended[at]))
    assert _audits(how) == [(acme, account["email"], {"run": running["id"]})]
    assert len(messages(running["id"])) == 2                      # the inbox still shows them


@pytest.mark.parametrize("how", [HALT, COMPLETE])
def test_an_end_is_dated_after_what_was_recorded_before_it(client, fresh_db, acme, operator, running, how,
                                                           monkeypatch):
    """W3: the end asked at 9:00:00 waits for the run's row (SQLite: for the database's write lock) while an
    Open asked at 9:00:05 is let in first; it holds the row at 9:00:06 - its time, after the Open's."""
    auth, _ = operator
    asked = datetime(2026, 12, 22, 9, 0, tzinfo=timezone.utc)
    clock, opened = [asked], []
    monkeypatch.setattr(sim_runs, "_now", lambda: clock[0])
    message = next(iter(messages(running["id"]).values()))["id"]

    def an_open_first(conn, cursor, statement, parameters, context, executemany):
        if not opened and statement.lstrip().startswith("UPDATE sim_runs"):
            clock[0] = asked + timedelta(seconds=5)
            opened.append(client.post(runs_path(acme, f"/{running['id']}/messages/{message}/open"),
                                      headers=auth).json()["opened_at"])
            clock[0] = asked + timedelta(seconds=6)
    event.listen(fresh_db, "before_cursor_execute", an_open_first)
    try:
        r = _end(client, acme, running["id"], auth, how)
    finally:
        event.remove(fresh_db, "before_cursor_execute", an_open_first)
    assert r.status_code == 200, r.text
    assert (datetime.fromisoformat(opened[0]), datetime.fromisoformat(r.json()[f"{ENDED[how]}_at"])) == (
        asked + timedelta(seconds=5), asked + timedelta(seconds=6))


@pytest.mark.parametrize("how", [HALT, COMPLETE])
def test_a_draft_run_does_not_end(client, acme, operator, how):
    auth, _ = operator
    run = make_run(client, acme, auth, [person(acme)])
    r = _end(client, acme, run["id"], auth, how)
    assert (r.status_code, r.json()) == (409, {"detail": REFUSAL[how].format(status="draft")})
    assert _state(run["id"]) == ("draft", None, None, None, None, 0, 0)


@pytest.mark.parametrize("first", [HALT, COMPLETE])
@pytest.mark.parametrize("then", [HALT, COMPLETE])
def test_an_ended_run_does_not_end_again(client, acme, operator, running, first, then):
    auth, _ = operator
    assert _end(client, acme, running["id"], auth, first).status_code == 200
    before = _state(running["id"])
    r = _end(client, acme, running["id"], auth, then)
    assert (r.status_code, r.json()) == (409, {"detail": REFUSAL[then].format(status=ENDED[first])})
    assert _state(running["id"]) == before


@pytest.mark.parametrize("how", [HALT, COMPLETE])
def test_an_ended_run_is_never_sent_again(client, acme, operator, running, how):
    auth, _ = operator
    assert _end(client, acme, running["id"], auth, how).status_code == 200
    before = _state(running["id"])
    r = send(client, acme, running["id"], auth)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.SENT_ONCE.format(status=ENDED[how])})
    assert _state(running["id"]) == before


@pytest.mark.parametrize("first", [HALT, COMPLETE])
@pytest.mark.parametrize("then", [HALT, COMPLETE])
def test_a_run_whose_own_row_says_it_ended_is_not_ended_again_whatever_its_status_says(
        client, acme, operator, running, first, then):
    """Until R7, Manage's edit can set an ended run's campaign back to running: the run's own row still
    says it ended, and an end is written only while it does not (the guard of two ends at once, too)."""
    auth, _ = operator
    assert _end(client, acme, running["id"], auth, first).status_code == 200
    _set_status(running["id"], "running")
    before = _state(running["id"])
    r = _end(client, acme, running["id"], auth, then)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.ENDED_ALREADY})
    assert _state(running["id"]) == before


@pytest.mark.parametrize("how", [HALT, COMPLETE])
def test_the_kill_switch_works_in_an_organisation_no_longer_ticked(client, acme, operator, running, how):
    """N3201: the tick is asked at the send - never to stop a run."""
    with base.SessionLocal() as s:
        s.delete(s.get(m.AIProviderTenant, acme))
        s.commit()
    r = _end(client, acme, running["id"], operator[0], how)
    assert (r.status_code, r.json()["status"]) == (200, ENDED[how])


@pytest.mark.parametrize("how", [HALT, COMPLETE])
def test_an_empty_body_is_taken_too(client, acme, operator, running, how):
    r = client.post(runs_path(acme, f"/{running['id']}/{how}"), headers=operator[0], json={})
    assert r.status_code == 200, r.text


# --- who may ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("how", [HALT, COMPLETE])
@pytest.mark.parametrize("role", ["org_admin", "operator", "super_admin"])
def test_the_managers_may_end_a_run(client, acme, running, how, role):
    auth, account = signed_in(None if role == "super_admin" else acme, role)
    r = _end(client, acme, running["id"], auth, how)
    assert r.status_code == 200, r.text
    assert r.json()[f"{ENDED[how]}_by"] == account["email"]


@pytest.mark.parametrize("how", [HALT, COMPLETE])
def test_a_department_viewer_cannot_end_a_run(client, acme, running, how):
    before = _state(running["id"])
    auth, _ = signed_in(acme, "dept_viewer")
    assert _end(client, acme, running["id"], auth, how).status_code == 403
    assert _state(running["id"]) == before


@pytest.mark.parametrize("how", [HALT, COMPLETE])
def test_signed_out_cannot_end_a_run(client, acme, running, how):
    before = _state(running["id"])
    assert client.post(runs_path(acme, f"/{running['id']}/{how}")).status_code == 401
    assert _state(running["id"]) == before


@pytest.mark.parametrize("how", [HALT, COMPLETE])
def test_another_organisations_manager_cannot_end_a_run(client, acme, running, how):
    before = _state(running["id"])
    auth, _ = signed_in(organisation("Bolt"), "org_admin")
    assert _end(client, acme, running["id"], auth, how).status_code == 403
    assert _state(running["id"]) == before


@pytest.mark.parametrize("how", [HALT, COMPLETE])
def test_another_organisations_run_is_not_found(client, acme, running, how):
    before = _state(running["id"])
    bolt = organisation("Bolt")
    auth, _ = signed_in(bolt, "org_admin")
    r = _end(client, bolt, running["id"], auth, how)
    assert (r.status_code, r.json()) == (404, {"detail": sim_runs.RUN_NOT_FOUND})
    assert _state(running["id"]) == before


@pytest.mark.parametrize("how", [HALT, COMPLETE])
def test_by_cookie_an_end_needs_the_sessions_csrf_value(client, acme, running, how):
    before = _state(running["id"])
    account = make_user(acme, "operator")
    browser = TestClient(app)
    sign_in(browser, account["email"], account["password"])
    path = runs_path(acme, f"/{running['id']}/{how}")
    assert browser.post(path).status_code == 403
    assert _state(running["id"]) == before
    r = browser.post(path, headers={"X-CSRF-Token": browser.cookies["pa_csrf"]})
    assert r.status_code == 200, r.text
