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
  sent - and its call stays counted, with an audit row of its own (re-5).

And a draft or a kept copy as Manage deletes a run (manage.campaigns.delete_campaign, another console user's
request - the eighth adversarial check's re-1 and re-2; design calls N3490-N3492):

- the run deleted between the store's read of it and its INSERT (the INSERT fails its foreign key): the run's
  404, never a 500, nothing stored - for the simulated draft and for Claude's (its call counted and
  audited);
- the kept copy's SOURCE - another run's approved Claude draft - deleted with its run as the copy holds this
  run's row: read again under the hold, it is gone - 422 "not on offer", nothing stored;
- the source's run deleted just after that read: the source is held by it (FOR KEY SHARE on Postgres; SQLite's
  one writer), so the delete waits for the copy's commit - the copy stored, its source gone after it (the
  copy's kept_from_id emptied, its date kept);
- the run ITSELF deleted while its kept copy is made: the copy holds the run's campaign row before the run's
  own (the order Manage's delete takes them - the campaign, then the run's row by the cascade), so the delete
  waits its turn - no deadlock on Postgres, no 500; and a delete that comes as the copy asks for the
  campaign's row ends first - the run's 404.

And two drafts of one kind at once, the clock put back between them: the one kept last is the newest (H-b, the
final review's rundata-2; design call N3693).

Each case makes its own organisation, people and run (the Postgres database is shared and outlives a run),
and puts the install's AI provider row back as it found it. Claude is the tests' mock HTTP client
(client.new_http_client - K2's guard); the key is a made-up value; the caps' clock is on a day of its own,
whose counts are removed after.
"""
from __future__ import annotations

import sys
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from unittest import mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, event, select, text

import app.db.base as base
from app.ai import caps, client, drafting
from app.api import sim_runs
from app.api.manage import campaigns as manage_campaigns
from app.api.security import CurrentUser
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
    assert _audits(tid, "draft_sim_run_not_kept") == 1      # the call made has its own audit row (re-5)


# --- a draft or a kept copy as Manage deletes a run (re-1, re-2; N3490-N3492) ------------------------------
def _manage_deletes(tid: str, run_id: str, out: dict) -> threading.Thread:
    """Manage's own delete of the run (manage.campaigns.delete_campaign: its campaign - the run's row, drafts
    and messages by the cascades), as another console user's request: in a thread of its own, started; its
    answer, or what it raised, in `out`."""
    user = CurrentUser({"sub": "deleter", "email": "deleter@race.example", "role": "operator",
                        "tenant_id": tid})

    def go():
        try:
            with base.SessionLocal() as s:
                out["answer"] = manage_campaigns.delete_campaign(tid, run_id, db=s, user=user)
        except BaseException as exc:  # noqa: BLE001 - the case says what it was
            out["error"] = repr(exc)
    t = threading.Thread(target=go)
    t.start()
    return t


@contextmanager
def _before(prefix: str, act):
    """`act()` once, right before the first statement that starts with `prefix` - the request's (the delete
    runs none such): another request's write between two statements of this one. Yields whether it ran."""
    done: list = []

    def hook(conn, cursor, statement, parameters, context, executemany):
        if not done and statement.lstrip().startswith(prefix):
            done.append(True)
            act()
    event.listen(base.engine, "before_cursor_execute", hook)
    try:
        yield done
    finally:
        event.remove(base.engine, "before_cursor_execute", hook)


def _stands_at_a_write() -> tuple | None:
    """The write another thread is in now, as SQLite has not taken it yet: its thread and its words."""
    here = threading.get_ident()
    for ident, frame in sys._current_frames().items():
        while ident != here and frame is not None:
            if frame.f_code.co_name in ("do_execute", "do_executemany"):
                said = str(frame.f_locals.get("statement", "")).lstrip()
                if said.startswith(("INSERT", "UPDATE", "DELETE")):
                    return ident, id(frame), said
            frame = frame.f_back
    return None


def _waits_or_ends(thread: threading.Thread) -> None:
    """Until the other request waits at a lock this one holds, or has ended: Postgres says so
    (pg_stat_activity). SQLite's busy wait shows nothing, but a request that waits there stands in one write
    for a second. Until it does it gets the time it needs, to come there or to end: a second in all was too
    short on GitHub's machine, and the paused request went on before it (23 December)."""
    deadline = time.monotonic() + 3 * WAIT
    if base.engine.dialect.name != "postgresql":
        write = since = None
        while thread.is_alive() and time.monotonic() < deadline:
            thread.join(0.05)
            if (now := _stands_at_a_write()) != write or now is None:
                write, since = now, time.monotonic()
            elif time.monotonic() - since >= 1.0:
                return
        return
    while thread.is_alive() and time.monotonic() < deadline:
        with base.engine.connect() as c:
            if c.execute(text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                              "AND wait_event_type = 'Lock'")).scalar():
                return
        time.sleep(0.05)


def _deleted_first(tid: str, run_id: str, out: dict):
    """An act for _before: Manage's delete of the run, run to its end first."""
    return lambda: _manage_deletes(tid, run_id, out).join(WAIT)


def _post(tid: str, run_id: str, auth: dict, body: dict):
    return TestClient(app).post(runs_path(tid, f"/{run_id}/draft"), headers=auth, json=body)


def _kept_rows(run_id: str) -> list[tuple]:
    with base.SessionLocal() as s:
        return [(d.status.value, d.kept_from_id, d.kept_from_at is not None)
                for d in s.query(m.AIDraft).filter_by(campaign_id=run_id)]


def a_draft_stored_as_manage_deletes_its_run_is_not_found():
    """re-1: the run deleted between the store's read of it and its INSERT - the INSERT fails its foreign key
    (on SQLite too when the delete was in flight at the read: the INSERT waits for the write lock, then reads
    the database after it): the run's 404, never a 500, nothing stored; Claude's call stays counted."""
    tid, people = _organisation()
    auth, _ = signed_in(tid, "operator")
    with _claude(Answers()):
        for use in ("simulated", "claude"):
            run_id = _run(tid, people, auth)
            deleted: dict = {}
            with _before("INSERT INTO ai_drafts", _deleted_first(tid, run_id, deleted)) as done:
                r = _post(tid, run_id, auth, {"use": use})
            assert done and "answer" in deleted, (use, deleted)
            assert (r.status_code, r.json()) == (404, {"detail": sim_runs.RUN_NOT_FOUND}), use
            assert _drafts(run_id) == []
        counted = _day_drafts()
    assert _audits(tid, "draft_sim_run") == 0 and counted == 1        # Claude's call made: counted
    with base.SessionLocal() as s:                 # ... and audited (re-5) with what it came to (N3577)
        [row] = s.query(m.AuditLog).filter_by(tenant_id=tid, action="draft_sim_run_not_kept")
        told = {k: row.detail[k] for k in ("status", "model_asked", "rescued", "why")}
        assert told == {"status": "ready", "model_asked": "claude-sonnet-5-5", "rescued": False,
                        "why": "deleted"}, row.detail
        assert row.detail["model_served"] and row.detail["cost_micro_usd"] > 0, row.detail


def a_kept_copy_whose_source_manage_deletes_is_not_on_offer():
    """re-2: the kept draft's source - another run's approved Claude draft - deleted with its run as the copy
    holds this run's row: the source read again under the hold is gone - 422, never a 500, nothing stored."""
    tid, people = _organisation()
    auth, _ = signed_in(tid, "operator")
    old_id = _run(tid, people[:1], auth)
    source = draft(old_id, provider="anthropic")
    run_id = _run(tid, people[1:], auth)
    deleted: dict = {}
    with _before("UPDATE sim_runs SET created_by", _deleted_first(tid, old_id, deleted)) as done:
        r = _post(tid, run_id, auth, {"use": "kept", "draft": source})
    assert done and "answer" in deleted, deleted
    assert (r.status_code, r.json()) == (422, {"detail": sim_runs.KEPT_NOT_ON_OFFER})
    assert _drafts(run_id) == [] and _audits(tid, "draft_sim_run") == 0


def a_kept_copy_holds_its_source_until_it_is_stored():
    """re-2: the source's run deleted just after the copy read the source again under its hold: the source
    is held (FOR KEY SHARE on Postgres; SQLite's one writer), so the delete waits for the copy's commit - the
    copy stored, never a 500; the source gone after it, the copy's kept_from_id emptied (its foreign key's
    SET NULL) and its date kept."""
    tid, people = _organisation()
    auth, _ = signed_in(tid, "operator")
    old_id = _run(tid, people[:1], auth)
    source = draft(old_id, provider="anthropic")
    run_id = _run(tid, people[1:], auth)
    deleted: dict = {}
    threads: list = []

    def delete_meanwhile():
        threads.append(_manage_deletes(tid, old_id, deleted))
        _waits_or_ends(threads[0])
    with _before("INSERT INTO ai_drafts", delete_meanwhile) as done:
        r = _post(tid, run_id, auth, {"use": "kept", "draft": source})
    threads[0].join(3 * WAIT)
    assert done and "answer" in deleted, deleted
    assert r.status_code == 200, r.text
    assert _kept_rows(run_id) == [("ready", None, True)] and _audits(tid, "draft_sim_run") == 1


def a_kept_copy_as_manage_deletes_its_own_run_waits_its_turn():
    """re-2 (the check's reasoning, Postgres): Manage deletes the run ITSELF while its kept copy is made - the
    copy took the run's campaign row first (FOR KEY SHARE, before the run's own row - the order the delete
    takes them), so the delete waits for the copy's commit: no deadlock, no 500. The copy was stored (its
    audit row), then went with its run - the answer is the run's, or its 404 when the delete came first."""
    tid, people = _organisation()
    auth, _ = signed_in(tid, "operator")
    old_id = _run(tid, people[:1], auth)
    source = draft(old_id, provider="anthropic")
    run_id = _run(tid, people[1:], auth)
    deleted: dict = {}
    threads: list = []

    def delete_meanwhile():
        threads.append(_manage_deletes(tid, run_id, deleted))
        _waits_or_ends(threads[0])
    with _before("INSERT INTO ai_drafts", delete_meanwhile) as done:
        r = _post(tid, run_id, auth, {"use": "kept", "draft": source})
    threads[0].join(3 * WAIT)
    assert done and "answer" in deleted, deleted
    assert r.status_code == 200 or (r.status_code, r.json()) == (404, {"detail": sim_runs.RUN_NOT_FOUND}), \
        r.text
    assert _drafts(run_id) == [] and _audits(tid, "draft_sim_run") == 1


def a_kept_copy_whose_run_manage_deletes_before_its_hold_is_not_found():
    """re-2, the hold's order (N3492): Manage's delete of the run comes as the copy asks for the run's
    campaign row - the copy holds nothing yet, so the delete takes the campaign, then the run's row, and ends;
    the hold then finds the run gone - its 404, never a 500. (Were the run's row held before its campaign's,
    the delete, holding the campaign, would wait for the run's row and the copy for the campaign: a
    deadlock.)"""
    tid, people = _organisation()
    auth, _ = signed_in(tid, "operator")
    old_id = _run(tid, people[:1], auth)
    source = draft(old_id, provider="anthropic")
    run_id = _run(tid, people[1:], auth)
    deleted: dict = {}
    threads: list = []

    def delete_meanwhile():
        threads.append(_manage_deletes(tid, run_id, deleted))
        _waits_or_ends(threads[0])
    with _before("SELECT campaigns.id \nFROM campaigns \nWHERE campaigns.id =", delete_meanwhile) as done:
        r = _post(tid, run_id, auth, {"use": "kept", "draft": source})
    threads[0].join(3 * WAIT)
    assert done and "answer" in deleted, deleted
    assert (r.status_code, r.json()) == (404, {"detail": sim_runs.RUN_NOT_FOUND}), r.text
    assert _audits(tid, "draft_sim_run") == 0


# --- the draft kept last is the newest (H-b; N3693) ---------------------------------------------------------
def two_drafts_of_one_kind_at_once_the_one_kept_last_is_the_newest():
    """Two simulated drafts of one run, the clock put back two minutes between them; the second request comes
    as the first is about to hold the run's row. On Postgres it is stored first, on SQLite it waits for the
    first's commit: whichever is kept last is dated after the other, for the date is taken under the hold."""
    tid, people = _organisation()
    auth, _ = signed_in(tid, "operator")
    run_id = _run(tid, people, auth)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    clock, other, threads = [now + timedelta(minutes=2), now], {}, []

    def second():
        other["answer"] = _post(tid, run_id, auth, {"use": "simulated"})

    def comes():
        threads.append(threading.Thread(target=second))
        threads[0].start()
        _waits_or_ends(threads[0])
    with mock.patch.object(drafting, "_now", lambda: clock.pop(0)):
        with _before("UPDATE sim_runs SET created_by", comes):
            r = _post(tid, run_id, auth, {"use": "simulated"})
        threads[0].join(3 * WAIT)
    assert (r.status_code, other["answer"].status_code, clock) == (200, 200, []), (r.text, clock)
    with base.SessionLocal() as s:
        kept = [d.created_at for d in s.query(m.AIDraft).filter_by(campaign_id=run_id)
                .order_by(m.AIDraft.created_at)]
        last = (s.query(m.AuditLog).filter_by(tenant_id=tid, action="draft_sim_run")
                .order_by(m.AuditLog.created_at.desc()).first().detail["draft"])
        newest = (s.query(m.AIDraft).filter_by(campaign_id=run_id)
                  .order_by(m.AIDraft.created_at.desc()).first())
    assert kept == [now + timedelta(minutes=2), now + timedelta(minutes=2, microseconds=1)], kept
    assert newest.id == last, "the draft kept last is not the newest"


CASES = [two_approvals_at_once_approve_once, two_claude_drafts_of_one_run_at_once_write_one,
         two_drafts_of_one_kind_at_once_the_one_kept_last_is_the_newest,
         a_draft_landing_after_the_runs_send_is_not_kept,
         a_draft_stored_as_manage_deletes_its_run_is_not_found,
         a_kept_copy_whose_source_manage_deletes_is_not_on_offer,
         a_kept_copy_holds_its_source_until_it_is_stored,
         a_kept_copy_as_manage_deletes_its_own_run_waits_its_turn,
         a_kept_copy_whose_run_manage_deletes_before_its_hold_is_not_found]
