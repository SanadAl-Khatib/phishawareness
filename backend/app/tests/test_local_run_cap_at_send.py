"""Phase 9c, R7 (PLAN_PHASE9C_BUILD.md section 7) - what the earlier batches left for it on the send:

1. The people per run asked again at the send (K-f's found item; decision 7): a run made under a higher cap
   and sent after the super administrator lowered it is refused - 409 with a sentence, nothing sent, the run
   still a draft (design call N3422). The cap is asked after the tick, with the other refusals before the
   send's claim; a run of exactly the cap is sent.
2. A run that a roster delete emptied (R-b's found item; R-c's NOBODY_TO_SEND refuses its send): its halt,
   its complete and every read of it still answer - no 500 - and its people's old links record nothing.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func

import app.db.base as base
from app.api import sim_runs
from app.db import models as m
from app.main import app
from app.tests.local_runs import (
    draft,
    make_run,
    messages,
    organisation,
    per_run_cap,
    person,
    runs_path,
    send,
    sent_run,
    signed_in,
)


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
    """The campaign's status, the run's own row's send, its messages, its "sent" events, the send's audit
    rows."""
    with base.SessionLocal() as s:
        run = s.get(m.SimRun, run_id)
        sent = s.query(func.count(m.InteractionEvent.id)).filter_by(
            campaign_id=run_id, event_type=m.EventType.sent).scalar()
        audits = s.query(func.count(m.AuditLog.id)).filter_by(action="send_sim_run").scalar()
        return (s.get(m.Campaign, run_id).status.value, run.sent_at, run.sent_by, len(messages(run_id)),
                sent, audits)


def _people(tid, n):
    return [person(tid) for _ in range(n)]


def _untick(tid):
    with base.SessionLocal() as s:
        s.query(m.AIProviderTenant).filter_by(tenant_id=tid).delete()
        s.commit()


# --- 1. the people per run, asked again at the send ---------------------------------------------------------
@pytest.mark.parametrize(("made", "now"), [(3, 2), (10, 9), (2, 1)])
def test_a_run_over_the_cap_saved_now_is_not_sent(client, acme, operator, made, now):
    per_run_cap(made)
    run = make_run(client, acme, operator, _people(acme, made))
    draft(run["id"])
    per_run_cap(now)
    before = _state(run["id"])
    r = send(client, acme, run["id"], operator)
    assert (r.status_code, r.json()) == (
        409, {"detail": sim_runs.OVER_THE_CAP_TO_SEND.format(cap=now, n=made)})
    assert _state(run["id"]) == before == ("draft", None, None, 0, 0, 0)


@pytest.mark.parametrize("made", [1, 3, 10])
def test_a_run_of_exactly_the_cap_saved_now_is_sent(client, acme, operator, made):
    per_run_cap(10)
    run = make_run(client, acme, operator, _people(acme, made))
    draft(run["id"])
    per_run_cap(made)
    r = send(client, acme, run["id"], operator)
    assert (r.status_code, r.json()["status"]) == (200, "running")
    assert len(messages(run["id"])) == made


def test_the_cap_raised_again_lets_the_run_go(client, acme, operator):
    per_run_cap(3)
    run = make_run(client, acme, operator, _people(acme, 3))
    draft(run["id"])
    per_run_cap(2)
    assert send(client, acme, run["id"], operator).status_code == 409
    per_run_cap(3)
    assert send(client, acme, run["id"], operator).status_code == 200


def test_the_ceiling_holds_whatever_cap_is_saved(client, acme, operator):
    """people_cap: never more than MAX_PEOPLE (10), whatever the row says - at the send as at the create."""
    run = make_run(client, acme, operator, _people(acme, 10))
    draft(run["id"])
    with base.SessionLocal() as s:            # one more person in the run, as no route can do
        s.add(m.CampaignTarget(tenant_id=acme, campaign_id=run["id"], employee_id=person(acme),
                               assigned_vector=m.AttackVector.credential_harvest, effective_tier=2,
                               gophish_rid="R" * 22))
        s.commit()
    per_run_cap(50)
    r = send(client, acme, run["id"], operator)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.OVER_THE_CAP_TO_SEND.format(cap=10, n=11)})


def test_the_cap_is_asked_after_the_tick(client, acme, operator):
    per_run_cap(3)
    run = make_run(client, acme, operator, _people(acme, 3))
    draft(run["id"])
    per_run_cap(2)
    _untick(acme)
    r = send(client, acme, run["id"], operator)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.NOT_TICKED_TO_SEND})


def test_the_cap_is_asked_before_the_drafts(client, acme, operator):
    """With the other refusals before the send's claim: a run over the cap with no approved draft hears of the
    cap."""
    per_run_cap(3)
    run = make_run(client, acme, operator, _people(acme, 3))
    per_run_cap(2)
    r = send(client, acme, run["id"], operator)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.OVER_THE_CAP_TO_SEND.format(cap=2, n=3)})


def test_the_people_left_count_against_the_cap_not_those_deleted(client, acme, operator):
    """The cap counts the run's people now: one deleted from the roster brings a run back under it."""
    per_run_cap(3)
    people = _people(acme, 3)
    run = make_run(client, acme, operator, people)
    draft(run["id"])
    per_run_cap(2)
    gone = client.delete(f"/api/v1/tenants/{acme}/manage/employees/{people[0]}", headers=operator)
    assert gone.status_code == 200, gone.text
    r = send(client, acme, run["id"], operator)
    assert (r.status_code, r.json()["status"]) == (200, "running")
    assert sorted(messages(run["id"])) == sorted(people[1:])


# --- 2. a run that a roster delete emptied ------------------------------------------------------------------
def _emptied(client, tid, auth, *, sent: bool):
    """A run of Ann and Bob - sent or not - whose two people were then deleted from the roster: its id and
    their old rids."""
    ann, bob = person(tid, "Ann Lee"), person(tid, "Bob Ray")
    run = sent_run(client, tid, auth, [ann, bob]) if sent else make_run(client, tid, auth, [ann, bob])
    with base.SessionLocal() as s:
        rids = [t.gophish_rid for t in s.query(m.CampaignTarget).filter_by(campaign_id=run["id"])]
    for eid in (ann, bob):
        r = client.delete(f"/api/v1/tenants/{tid}/manage/employees/{eid}", headers=auth)
        assert r.status_code == 200, r.text
    return run["id"], rids


def _reads(client, tid, run_id, auth):
    """Every read of a run: (status, answer) of the run, the list's row, its messages, its explanation."""
    one = client.get(runs_path(tid, f"/{run_id}"), headers=auth)
    listed = client.get(runs_path(tid), headers=auth)
    sent = client.get(runs_path(tid, f"/{run_id}/messages"), headers=auth)
    told = client.get(f"/api/v1/tenants/{tid}/sim/runs/{run_id}/explanation", headers=auth)
    return one, listed, sent, told


@pytest.mark.parametrize("how", ["halt", "complete"])
def test_an_emptied_running_run_is_still_halted_or_completed(client, acme, operator, how):
    run_id, _ = _emptied(client, acme, operator, sent=True)
    r = client.post(runs_path(acme, f"/{run_id}/{how}"), headers=operator)
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["people"]) == ({"halt": "halted", "complete": "completed"}[how], [])
    with base.SessionLocal() as s:
        run = s.get(m.SimRun, run_id)
        assert (run.halted_at is not None, run.completed_at is not None) == (how == "halt", how == "complete")


@pytest.mark.parametrize("sent", [True, False])
def test_every_read_of_an_emptied_run_answers(client, acme, operator, sent):
    run_id, _ = _emptied(client, acme, operator, sent=sent)
    one, listed, msgs, told = _reads(client, acme, run_id, operator)
    assert (one.status_code, one.json()["people"], one.json()["status"]) == (
        200, [], "running" if sent else "draft")
    assert listed.status_code == 200 and [(r["id"], r["people"]) for r in listed.json()] == [(run_id, 0)]
    assert (msgs.status_code, msgs.json()) == (200, [])
    assert (told.status_code, told.json()["people"]) == (200, [])


def test_an_emptied_draft_run_is_neither_sent_nor_halted(client, acme, operator):
    run_id, _ = _emptied(client, acme, operator, sent=False)
    draft(run_id)
    r = send(client, acme, run_id, operator)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.NOBODY_TO_SEND})
    r = client.post(runs_path(acme, f"/{run_id}/halt"), headers=operator)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.HALTS_WHEN_RUNNING.format(status="draft")})


def test_an_emptied_runs_old_links_record_nothing(client, acme, operator):
    run_id, rids = _emptied(client, acme, operator, sent=True)
    landing = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000))
    for rid in rids:
        r = landing.get(f"/sim/l?rid={rid}")
        assert r.status_code == 200, r.text
    with base.SessionLocal() as s:
        assert s.query(func.count(m.InteractionEvent.id)).filter_by(campaign_id=run_id).scalar() == 0
