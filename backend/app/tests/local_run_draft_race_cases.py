"""A local run's draft and its approval at the same moment as another request of the same run (Phase 9c, R2 -
PLAN_PHASE9C_BUILD.md section 7 R2; K6's in-flight slot, N3128; SR-04; design call N3465), shared by the
SQLite tests (test_local_run_draft_races.py) and test_postgres.py:

- two approvals of one draft at once - both past the run's read before either holds its row: one approves
  it, the other is told it is approved already - one approval, one audit row;
- two Claude drafts of one run at once: the second, asked while the first is being written, is refused - the
  run's slot (sim_runs.drafting_since, taken by the caps' conditional UPDATE) - 409 "A draft is being written
  for this run.", nothing sent for it; the first is stored;
- a Claude draft and the run's send at once: the send, made while the draft is being written, sends the
  approved draft; the draft, landing after it, is not kept (409) - its store holds the run's row and finds it
  sent - and its call stays counted.

Each case makes its own organisation, people and run (the Postgres database is shared and outlives a run),
and puts the install's AI provider row back as it found it. Claude is the tests' mock HTTP client
(client.new_http_client - K2's guard); the key is a made-up value; the caps' clock is on a day of its own,
whose counts are removed after.
"""
from __future__ import annotations

import threading
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, event, select, text

import app.db.base as base
from app.ai import caps, client
from app.api import sim_runs
from app.config import settings
from app.db import models as m
from app.main import app
from app.tests.ai_provider_cases import made_up_key
from app.tests.ai_smoke_cases import Answers
from app.tests.local_runs import draft, runs_path, signed_in

WAIT = 10.0                                         # a step's wait for the other request (a safety net)
DAY, WHEN = date(2033, 5, 6), datetime(2033, 5, 6, 12, 0, tzinfo=timezone.utc)     # the caps' own day
_PROVIDER = ("api_key", "model", "per_run_cap", "daily_draft_cap", "daily_cost_cap_cents", "call_slot_a_at",
             "call_slot_b_at")


def _organisation() -> tuple[str, list[str]]:
    """A ticked organisation with a profile and two made-up people of its own: (its id, their ids)."""
    tag = uuid.uuid4().hex[:8]
    with base.SessionLocal() as s:
        tenant = m.Tenant(name=f"R2 race {tag}")
        s.add(tenant)
        s.flush()
        s.add(m.AIProviderTenant(tenant_id=tenant.id, ticked_by="race@accounts.test"))
        s.add(m.CompanyProfile(tenant_id=tenant.id, org_name="Race Trading", industry="Retail",
                               sending_domain="race.example", locale="en"))
        people = [m.Employee(tenant_id=tenant.id, full_name=name, email=f"{name.lower()}.{tag}@race.example",
                             department="Finance", job_title="Clerk") for name in ("Ann", "Bob")]
        s.add_all(people)
        s.commit()
        return tenant.id, [p.id for p in people]


def _run(tid: str, people: list[str], auth: dict) -> str:
    r = TestClient(app).post(runs_path(tid), headers=auth, json={
        "name": "Race", "tier": 2, "vector": "credential_harvest", "employee_ids": people})
    assert r.status_code == 201, r.text
    return r.json()["id"]


@contextmanager
def _claude(answers: Answers):
    """The install's AI provider row with a made-up key (put back as it was after - its columns as stored),
    AI_DRAFTS on, Claude the mock, the caps on a day of their own (its counts removed after)."""
    p = m.AIProvider
    with base.SessionLocal() as s:
        before = s.execute(text(f"SELECT {', '.join(_PROVIDER)} FROM ai_provider WHERE id = :id"),
                           {"id": m.AI_PROVIDER_ROW}).first()
        if before is None:
            s.add(m.AIProvider(id=m.AI_PROVIDER_ROW))
            s.flush()
        row = s.get(p, m.AI_PROVIDER_ROW)
        row.api_key, row.model, row.per_run_cap = made_up_key(), "claude-sonnet-5-5", 10
        row.daily_draft_cap, row.daily_cost_cap_cents = 50, 500
        row.call_slot_a_at = row.call_slot_b_at = None
        s.execute(delete(m.AIDay).where(m.AIDay.day == DAY))
        s.commit()
    try:
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(settings, "AI_DRAFTS", True)
            mp.setattr(settings, "AI_DRAFTS_NOT_KNOWN", None)
            mp.setattr(client, "new_http_client", answers.http)
            mp.setattr(caps, "_now", lambda: WHEN)
            yield
    finally:
        with base.SessionLocal() as s:
            s.execute(delete(m.AIDay).where(m.AIDay.day == DAY))
            if before is None:
                s.execute(delete(p).where(p.id == m.AI_PROVIDER_ROW))
            else:
                s.execute(text(f"UPDATE ai_provider SET {', '.join(f'{c} = :{c}' for c in _PROVIDER)} "
                               "WHERE id = :id"), {**before._mapping, "id": m.AI_PROVIDER_ROW})
            s.commit()


def _drafts(run_id: str) -> list[tuple]:
    with base.SessionLocal() as s:
        return [(d.kind.value, d.status.value) for d in
                s.query(m.AIDraft).filter_by(campaign_id=run_id).order_by(m.AIDraft.created_at)]


def _audits(tid: str, action: str) -> int:
    with base.SessionLocal() as s:
        return s.query(m.AuditLog).filter_by(tenant_id=tid, action=action).count()


def _day_drafts() -> int | None:
    with base.SessionLocal() as s:
        return s.execute(select(m.AIDay.drafts).where(m.AIDay.day == DAY)).scalar()


def two_approvals_at_once_approve_once():
    tid, people = _organisation()
    auth, _ = signed_in(tid, "operator")
    run_id = _run(tid, people, auth)
    ready = draft(run_id, status="ready")
    at_the_hold = threading.Barrier(2, timeout=WAIT)

    def both_at_the_hold(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().startswith("UPDATE sim_runs SET created_by"):
            at_the_hold.wait()               # both have found the run and read its status: neither holds yet

    def one(out):
        out.append(TestClient(app).post(runs_path(tid, f"/{run_id}/approve"), headers=auth,
                                        json={"draft": ready}))

    results: list[list] = [[], []]
    event.listen(base.engine, "before_cursor_execute", both_at_the_hold)
    try:
        threads = [threading.Thread(target=one, args=(out,)) for out in results]
        for t in threads:
            t.start()
        for t in threads:
            t.join(3 * WAIT)
    finally:
        event.remove(base.engine, "before_cursor_execute", both_at_the_hold)
    answers = sorted((r[0].status_code, r[0].json().get("detail")) for r in results)
    assert answers == [(200, None), (409, sim_runs.APPROVED_ALREADY)], answers
    assert _drafts(run_id) == [("main", "approved")] and _audits(tid, "approve_sim_run_draft") == 1


def two_claude_drafts_of_one_run_at_once_write_one():
    tid, people = _organisation()
    auth, _ = signed_in(tid, "operator")
    run_id = _run(tid, people, auth)
    in_call, second_answered = threading.Event(), threading.Event()

    def during():
        in_call.set()
        second_answered.wait(WAIT)           # the first draft's call goes on until the second is answered

    answers = Answers(during=during)
    with _claude(answers):
        first: list = []
        t = threading.Thread(target=lambda: first.append(TestClient(app).post(
            runs_path(tid, f"/{run_id}/draft"), headers=auth, json={})))
        t.start()
        assert in_call.wait(WAIT), "the first draft never reached its call"
        second = TestClient(app).post(runs_path(tid, f"/{run_id}/draft"), headers=auth, json={})
        second_answered.set()
        t.join(3 * WAIT)
        drafted = _day_drafts()
    assert (second.status_code, second.json()) == (409, {"detail": caps.REFUSALS[caps.RUN_BUSY].sentence})
    assert first[0].status_code == 200, first[0].text
    assert len(answers.requests) == 1 and _drafts(run_id) == [("main", "ready")] and drafted == 1


def a_draft_landing_after_the_runs_send_is_not_kept():
    tid, people = _organisation()
    auth, _ = signed_in(tid, "operator")
    run_id = _run(tid, people, auth)
    draft(run_id)                            # approved: the run can be sent
    in_call, sent = threading.Event(), threading.Event()

    def during():
        in_call.set()
        sent.wait(WAIT)

    answers = Answers(during=during)
    with _claude(answers):
        drafted: list = []
        t = threading.Thread(target=lambda: drafted.append(TestClient(app).post(
            runs_path(tid, f"/{run_id}/draft"), headers=auth, json={})))
        t.start()
        assert in_call.wait(WAIT), "the draft never reached its call"
        r = TestClient(app).post(runs_path(tid, f"/{run_id}/send"), headers=auth, json={"authorized": True})
        sent.set()
        t.join(3 * WAIT)
        counted = _day_drafts()
    assert r.status_code == 200, r.text
    assert (drafted[0].status_code, drafted[0].json()) == (409, {"detail": sim_runs.SENT_WHILE_DRAFTING})
    assert _drafts(run_id) == [("main", "approved")] and counted == 1       # not kept; its call counted
    assert _audits(tid, "draft_sim_run") == 0


CASES = [two_approvals_at_once_approve_once, two_claude_drafts_of_one_run_at_once_write_one,
         a_draft_landing_after_the_runs_send_is_not_kept]
