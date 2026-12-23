"""Phase 9c, R-c - the adversarial check's findings on R-b's send, ends and messages read (sim_runs.py at
cd6ee35; the manager's message of chat 69), each first seen as a probe on a scratch copy, here a test:

1. A run with nobody left in it - a roster delete removes the person's targets after the create, and R1
   refuses an empty audience only at the create - was sent with no approved draft: status running, no
   message, an audit row naming nobody. The send now refuses a run with no people, before anything is
   written (409, its own sentence).
2. A run ended before it was sent - Manage's status edit (open until R7) puts a draft's campaign to running,
   and the end's write asked only that it had not ended - could be sent after, and then the kill switch
   refused it ("ended already"): running, messages out, unstoppable. The end's write now asks that the run
   was sent; the send's asks that it has not ended - each refused with a sentence that says which.
3. The messages read answered 500 when a person's target had no rid (Manage's edit with an empty GoPhish
   link blanks a campaign's rids through forget_rids - R7 will refuse it for a local run): message_link(None).
   A message whose target has no rid now has no link - `link` null (design call N3214: the plan's `Message`
   shape changes, `link: text?`); the others keep theirs.
"""
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, update

import app.db.base as base
from app.api import sim_runs
from app.db import models as m
from app.main import app
from app.tests.local_runs import (
    draft,
    make_run,
    messages,
    organisation,
    person,
    runs_path,
    send,
    sent_run,
    signed_in,
)

T = datetime(2026, 12, 19, 18, 0, tzinfo=timezone.utc)


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


@pytest.fixture
def acme(fresh_db):
    return organisation("Acme")


@pytest.fixture
def operator(acme):
    return signed_in(acme, "operator")[0]


def _state(run_id):
    """The campaign's status, the run's own row's four moments and their who, its messages, its audit rows."""
    with base.SessionLocal() as s:
        row = s.get(m.SimRun, run_id)
        actions = ("send_sim_run", "halt_sim_run", "complete_sim_run")
        audits = s.query(func.count(m.AuditLog.id)).filter(m.AuditLog.action.in_(actions)).scalar()
        return (s.get(m.Campaign, run_id).status.value, row.sent_at, row.sent_by, row.halted_at,
                row.halted_by, row.completed_at, row.completed_by, len(messages(run_id)), audits)


def _status(run_id, status):
    """The campaign's status set as Manage's edit can (until R7)."""
    with base.SessionLocal() as s:
        s.get(m.Campaign, run_id).status = m.CampaignStatus(status)
        s.commit()


def _row(run_id, **values):
    with base.SessionLocal() as s:
        s.execute(update(m.SimRun).where(m.SimRun.campaign_id == run_id).values(**values))
        s.commit()


def _end(client, tid, run_id, auth, how):
    return client.post(runs_path(tid, f"/{run_id}/{how}"), headers=auth)


# --- 1. a run with nobody in it is never sent --------------------------------------------------------------
def test_a_run_whose_people_were_all_deleted_is_not_sent(client, acme, operator):
    ann = person(acme, "Ann Lee")
    run = make_run(client, acme, operator, [ann])
    draft(run["id"])
    gone = client.delete(f"/api/v1/tenants/{acme}/manage/employees/{ann}", headers=operator)
    assert gone.status_code == 200, gone.text
    before = _state(run["id"])
    r = send(client, acme, run["id"], operator)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.NOBODY_TO_SEND})
    assert _state(run["id"]) == before == ("draft", None, None, None, None, None, None, 0, 0)


def test_a_run_with_one_person_left_is_sent_to_that_person(client, acme, operator):
    ann, bob = person(acme, "Ann Lee"), person(acme, "Bob Ray")
    run = make_run(client, acme, operator, [ann, bob])
    draft(run["id"])
    gone = client.delete(f"/api/v1/tenants/{acme}/manage/employees/{ann}", headers=operator)
    assert gone.status_code == 200, gone.text
    assert send(client, acme, run["id"], operator).status_code == 200
    assert list(messages(run["id"])) == [bob]


# --- 2. an end needs a send; a send never follows an end ---------------------------------------------------
@pytest.mark.parametrize("how", ["halt", "complete"])
def test_a_run_never_sent_is_not_ended_whatever_its_status_says(client, acme, operator, how):
    run = make_run(client, acme, operator, [person(acme)])
    _status(run["id"], "running")
    before = _state(run["id"])
    r = _end(client, acme, run["id"], operator, how)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.NEVER_SENT})
    assert _state(run["id"]) == before


@pytest.mark.parametrize("ended", [{"halted_at": T, "halted_by": "op@acme.example"},
                                   {"completed_at": T, "completed_by": "op@acme.example"}])
def test_a_run_ended_before_it_was_sent_is_never_sent(client, acme, operator, ended):
    """The row an earlier end left on a run never sent (before this fix; or written by hand): its campaign a
    draft again, its draft approved - the send's write asks that the run has not ended."""
    run = make_run(client, acme, operator, [person(acme)])
    draft(run["id"])
    _row(run["id"], **ended)
    before = _state(run["id"])
    r = send(client, acme, run["id"], operator)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.ENDED_BEFORE_SENT})
    assert _state(run["id"]) == before


def test_the_probe_whole_a_completed_draft_put_back_is_neither_sent_nor_left_unstoppable(client, acme,
                                                                                          operator):
    """The check's probe through the routes: created; its status set running by hand; complete refused (never
    sent); its status back to draft, a draft approved, sent - and then the kill switch works."""
    run = make_run(client, acme, operator, [person(acme)])
    _status(run["id"], "running")
    assert _end(client, acme, run["id"], operator, "complete").status_code == 409
    _status(run["id"], "draft")
    draft(run["id"])
    assert send(client, acme, run["id"], operator).status_code == 200
    r = _end(client, acme, run["id"], operator, "halt")
    assert r.status_code == 200, r.text
    assert _state(run["id"])[0] == "halted"


def test_an_ended_run_still_says_it_ended_already(client, acme, operator):
    """The sentence of an end refused for a run sent and ended (R-b's), unchanged."""
    run = sent_run(client, acme, operator, [person(acme)])
    assert _end(client, acme, run["id"], operator, "halt").status_code == 200
    _status(run["id"], "running")
    r = _end(client, acme, run["id"], operator, "complete")
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.ENDED_ALREADY})


def test_a_sent_run_still_says_it_was_sent_already(client, acme, operator):
    run = sent_run(client, acme, operator, [person(acme)])
    _status(run["id"], "draft")
    r = send(client, acme, run["id"], operator)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.SENT_ALREADY})


# --- 3. a message whose target has no rid has no link ------------------------------------------------------
def test_a_message_whose_rid_is_gone_has_no_link_and_the_read_answers(client, acme, operator):
    ann, bob = person(acme, "Ann Lee"), person(acme, "Bob Ray")
    run = sent_run(client, acme, operator, [ann, bob])
    with base.SessionLocal() as s:          # as forget_rids leaves it, for Ann alone
        t = m.CampaignTarget
        s.execute(update(t).where(t.campaign_id == run["id"], t.employee_id == ann).values(gophish_rid=None))
        s.commit()
    r = client.get(runs_path(acme, f"/{run['id']}/messages"), headers=operator)
    assert r.status_code == 200, r.text
    links = {msg["full_name"]: msg["link"] for msg in r.json()}
    assert links["Ann Lee"] is None
    assert links["Bob Ray"].startswith("http://127.0.0.1:8000/sim/l?rid=")
