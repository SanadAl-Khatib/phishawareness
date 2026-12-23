"""The deletes of a local run and of its people (Phase 9c, R7 - PLAN_PHASE9C_BUILD.md section 7; decisions
43 (1), 44 (1)), shared by the SQLite tests (test_local_run_deletes.py) and test_postgres.py. Each case makes
its own organisation and looks at its own rows alone, so it also runs on a database other tests share
(Postgres's).

* Manage's delete of a local run (DELETE .../manage/campaigns/{id}) takes, in its one step, the run's row, its
  drafts and its messages - beside the events and targets it always deleted - by the database's cascades
  (migration f0a1b2c3d4e5: sim_messages.target_id and .campaign_id, ai_drafts.campaign_id and
  sim_runs.campaign_id ON DELETE CASCADE); another run of the same people keeps every row of its own.
* A draft kept from the deleted run's approved one (decision 34, N3118 - R2 makes them) stays in its own run:
  its kept_from_id emptied (ON DELETE SET NULL), its kept_from_at kept ("kept from <date>").
* The roster's delete of a person (DELETE .../manage/employees/{id}) removes their messages in every run -
  with their targets (sim_messages.target_id) - and nothing of anyone else's; the runs and their drafts
  stay.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

import app.db.base as base
from app.db import models as m
from app.main import app
from app.tests.local_runs import draft, make_run, organisation, person, sent_run, signed_in

KEPT_AT = datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc)


def _rows(campaign_id: str) -> dict:
    """Everything of one campaign the deletes touch: the campaign and its run's row (there or not), the ids of
    its drafts, messages, targets and events."""
    with base.SessionLocal() as s:
        def ids(model):
            return sorted(s.scalars(select(model.id).where(model.campaign_id == campaign_id)))
        return {"campaign": s.get(m.Campaign, campaign_id) is not None,
                "run": s.get(m.SimRun, campaign_id) is not None,
                "drafts": ids(m.AIDraft), "messages": ids(m.SimMessage),
                "targets": ids(m.CampaignTarget), "events": ids(m.InteractionEvent)}


GONE = {"campaign": False, "run": False, "drafts": [], "messages": [], "targets": [], "events": []}


def _organisation(name: str):
    """An organisation as a local run needs it, an operator signed in, and a client: (its id, the header, the
    client)."""
    tid = organisation(name)
    return tid, signed_in(tid, "operator")[0], TestClient(app)


def manage_deletes_a_run_with_its_drafts_and_messages():
    tid, auth, client = _organisation("Acme (R7: Manage's delete)")
    ann, bob = person(tid, "Ann Lee"), person(tid, "Bob Ray")
    gone = sent_run(client, tid, auth, [ann, bob])["id"]
    draft(gone, status="ready")                       # a later draft of the run, not approved
    kept = sent_run(client, tid, auth, [ann, bob])["id"]
    before, others = _rows(gone), _rows(kept)
    assert len(before["drafts"]) == 2 and len(before["messages"]) == 2 and before["run"]
    r = client.delete(f"/api/v1/tenants/{tid}/manage/campaigns/{gone}", headers=auth)
    assert (r.status_code, r.json()["deleted"]) == (200, gone), r.text
    assert _rows(gone) == GONE
    assert _rows(kept) == others


def a_draft_kept_from_a_deleted_run_stays_in_its_own_run():
    tid, auth, client = _organisation("Acme (R7: a kept draft)")
    ann = person(tid, "Ann Lee")
    gone = sent_run(client, tid, auth, [ann])["id"]
    with base.SessionLocal() as s:
        source = s.scalars(select(m.AIDraft.id).where(m.AIDraft.campaign_id == gone)).one()
    other = make_run(client, tid, auth, [ann])["id"]
    copy = draft(other, kept_from_id=source, kept_from_at=KEPT_AT)
    r = client.delete(f"/api/v1/tenants/{tid}/manage/campaigns/{gone}", headers=auth)
    assert r.status_code == 200, r.text
    assert _rows(gone) == GONE
    with base.SessionLocal() as s:
        row = s.get(m.AIDraft, copy)
        assert (row.campaign_id, row.kept_from_id, row.kept_from_at, row.status) == (
            other, None, KEPT_AT, m.DraftStatus.approved)


def the_roster_delete_removes_the_persons_messages_in_every_run():
    tid, auth, client = _organisation("Acme (R7: the roster's delete)")
    ann, bob = person(tid, "Ann Lee"), person(tid, "Bob Ray")
    both = sent_run(client, tid, auth, [ann, bob])["id"]
    alone = sent_run(client, tid, auth, [ann])["id"]
    with base.SessionLocal() as s:
        bobs = s.scalars(select(m.SimMessage.id).where(m.SimMessage.employee_id == bob)).all()
        anns = s.scalars(select(m.SimMessage.id).where(m.SimMessage.employee_id == ann)).all()
    assert len(anns) == 2 and len(bobs) == 1
    before = {run: _rows(run) for run in (both, alone)}
    r = client.delete(f"/api/v1/tenants/{tid}/manage/employees/{ann}", headers=auth)
    assert (r.status_code, r.json()) == (200, {"deleted": ann}), r.text
    after = {run: _rows(run) for run in (both, alone)}
    for run in (both, alone):                          # the runs and their drafts stay
        assert (after[run]["campaign"], after[run]["run"], after[run]["drafts"]) == (
            True, True, before[run]["drafts"])
    assert after[both]["messages"] == bobs and after[alone]["messages"] == []
    with base.SessionLocal() as s:
        assert s.get(m.Employee, ann) is None
        assert not s.scalars(select(m.SimMessage.id).where(m.SimMessage.employee_id == ann)).all()
        assert not s.scalars(select(m.CampaignTarget.id).where(m.CampaignTarget.employee_id == ann)).all()


CASES = [manage_deletes_a_run_with_its_drafts_and_messages,
         a_draft_kept_from_a_deleted_run_stays_in_its_own_run,
         the_roster_delete_removes_the_persons_messages_in_every_run]
