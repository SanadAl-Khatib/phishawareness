"""Phase 9c, R7 (PLAN_PHASE9C_BUILD.md section 7; decision 43 (1); SR-01, TR-04): what Manage > Campaigns'
edit and the other GoPhish link path may do to a local run - a campaign with a sim_runs row.

* Manage's edit (PATCH .../manage/campaigns/{id}) refuses, for a local run, a change of its status - only the
  run's own Send, Halt and Complete move it, and a halted or completed run never runs again -, of its tier or
  of its attack vector, and ANY GoPhish link (`external_ref`), the empty string included: a link calls
  forget_rids, which blanks the run's own rids - its people's traced links - and an empty one skips
  check_gophish_link but would still blank them. 409 with a sentence, nothing changed, GoPhish never asked.
  Its name and its scheduled time stay editable, and a value equal to the one stored is no change (design call
  N3420).
* The other link path (POST /api/v1/tenants/{tid}/campaigns/{cid}/link - org admins, operators, the super
  admin and service tokens with `campaigns:link`) refuses a local run the same way, whatever the ref: 409,
  nothing changed, forget_rids never called.
* A campaign that is not a local run is edited and linked as before - the guard asks for the run's row alone.
"""
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func

import app.db.base as base
from app.accounts import service_tokens
from app.api import routes, sim_guards, sim_runs
from app.api.manage import campaigns as manage_campaigns
from app.db import models as m
from app.integrations import gophish_admin
from app.main import app
from app.tests.local_runs import (
    draft,
    make_run,
    organisation,
    person,
    runs_path,
    send,
    sent_run,
    signed_in,
)

WHEN = datetime(2027, 1, 4, 9, 0, tzinfo=timezone.utc)
STATUSES = ("draft", "scheduled", "running", "completed", "halted")
VECTORS = ("link_only", "credential_harvest", "attachment_download", "chatbot", "mixed")
EDIT_ACTIONS = ("update_campaign", "link_gophish")


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


@pytest.fixture
def acme(fresh_db):
    return organisation("Acme")


@pytest.fixture
def operator(acme):
    return signed_in(acme, "operator")[0]


@pytest.fixture
def calls(monkeypatch):
    """Every call of forget_rids (from Manage's edit and from the link route) and of GoPhish's link check -
    each still does its work."""
    seen = {"forget_rids": [], "link_check": []}

    def spy(name, real):
        def called(*args, **kw):
            seen[name].append(args[1:])
            return real(*args, **kw)
        return called
    monkeypatch.setattr(manage_campaigns, "forget_rids", spy("forget_rids", manage_campaigns.forget_rids))
    monkeypatch.setattr(routes, "forget_rids", spy("forget_rids", routes.forget_rids))
    monkeypatch.setattr(gophish_admin, "link_check",
                        spy("link_check", lambda tenant, ref: gophish_admin.LinkCheck()))
    return seen


def _run(client, tid, auth, state: str) -> str:
    """A local run of two people in `state`: made (draft), sent (running), sent then halted or completed."""
    people = [person(tid, "Ann Lee"), person(tid, "Bob Ray")]
    if state == "draft":
        return make_run(client, tid, auth, people)["id"]
    run = sent_run(client, tid, auth, people)
    if state in ("halted", "completed"):
        how = "halt" if state == "halted" else "complete"
        r = client.post(runs_path(tid, f"/{run['id']}/{how}"), headers=auth)
        assert r.status_code == 200, r.text
    return run["id"]


def _state(campaign_id: str):
    """All an edit or a link could change: the campaign's columns, the run's own row, the people's rids, the
    messages, and the audit rows of Manage's edit and of the link route."""
    with base.SessionLocal() as s:
        c = s.get(m.Campaign, campaign_id)
        run = s.get(m.SimRun, campaign_id)
        moments = None if run is None else (run.sent_at, run.halted_at, run.completed_at)
        rids = sorted((t.employee_id, t.gophish_rid) for t in s.query(m.CampaignTarget).filter_by(
            campaign_id=campaign_id))
        sent = s.query(func.count(m.SimMessage.id)).filter_by(campaign_id=campaign_id).scalar()
        audits = s.query(func.count(m.AuditLog.id)).filter(m.AuditLog.action.in_(EDIT_ACTIONS)).scalar()
        return (c.name, c.tier, c.attack_vector.value, c.status.value, c.external_ref, c.scheduled_at,
                moments, rids, sent, audits)


def _patch(client, tid, cid, auth, body):
    return client.patch(f"/api/v1/tenants/{tid}/manage/campaigns/{cid}", headers=auth, json=body)


def _link(client, tid, cid, auth, ref):
    return client.post(f"/api/v1/tenants/{tid}/campaigns/{cid}/link", headers=auth,
                       json={"external_ref": ref})


def _refused(r, sentence):
    assert (r.status_code, r.json()) == (409, {"detail": sentence}), r.text


def _token(tid, scopes):
    with base.SessionLocal() as s:
        token, _ = service_tokens.issue(s, tid, "the link script", scopes, created_by="admin@acme.example")
        s.commit()
    return {"Authorization": f"Bearer {token}"}


# --- Manage's edit: the status ------------------------------------------------------------------------------
ENDS = ("draft", "running", "halted", "completed")


@pytest.mark.parametrize(("state", "to"), [(state, to) for state in ENDS for to in STATUSES if to != state])
def test_manage_refuses_a_change_of_a_local_runs_status(client, acme, operator, calls, state, to):
    """Only the run's own Send, Halt and Complete move it - a halted or completed run is never set running
    or back to a draft here. (The same status given again is no change - the test of what stays editable.)"""
    run_id = _run(client, acme, operator, state)
    before = _state(run_id)
    _refused(_patch(client, acme, run_id, operator, {"status": to}), sim_guards.LOCAL_RUN_STATUS)
    assert _state(run_id) == before
    assert calls == {"forget_rids": [], "link_check": []}


def test_a_halted_run_set_running_in_manage_still_records_nothing_and_is_never_sent(client, acme, operator):
    run_id = _run(client, acme, operator, "halted")
    _refused(_patch(client, acme, run_id, operator, {"status": "running"}), sim_guards.LOCAL_RUN_STATUS)
    _refused(_patch(client, acme, run_id, operator, {"status": "draft"}), sim_guards.LOCAL_RUN_STATUS)
    with base.SessionLocal() as s:
        assert s.get(m.Campaign, run_id).status == m.CampaignStatus.halted
    r = client.post(runs_path(acme, f"/{run_id}/send"), headers=operator, json={"authorized": True})
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.SENT_ONCE.format(status="halted")})


# --- Manage's edit: the tier and the vector -----------------------------------------------------------------
@pytest.mark.parametrize("state", ["draft", "running", "halted"])
@pytest.mark.parametrize("tier", [1, 3])
def test_manage_refuses_a_change_of_a_local_runs_tier(client, acme, operator, calls, state, tier):
    run_id = _run(client, acme, operator, state)          # a Tier 2 run
    before = _state(run_id)
    _refused(_patch(client, acme, run_id, operator, {"tier": tier}), sim_guards.LOCAL_RUN_DRAFTED_FOR)
    assert _state(run_id) == before
    assert calls == {"forget_rids": [], "link_check": []}


@pytest.mark.parametrize("state", ["draft", "running", "halted"])
@pytest.mark.parametrize("vector", [v for v in VECTORS if v != "credential_harvest"])
def test_manage_refuses_a_change_of_a_local_runs_vector(client, acme, operator, calls, state, vector):
    run_id = _run(client, acme, operator, state)          # a credential_harvest run
    before = _state(run_id)
    _refused(_patch(client, acme, run_id, operator, {"attack_vector": vector}),
             sim_guards.LOCAL_RUN_DRAFTED_FOR)
    assert _state(run_id) == before
    assert calls == {"forget_rids": [], "link_check": []}


# --- Manage's edit: the GoPhish link - any value, the empty one too -----------------------------------------
@pytest.mark.parametrize("state", ["draft", "running", "halted", "completed"])
@pytest.mark.parametrize("ref", ["42", "", " "])
def test_manage_refuses_any_gophish_link_of_a_local_run(client, acme, operator, calls, state, ref):
    """The empty string skips check_gophish_link and would still blank the run's rids (forget_rids)."""
    run_id = _run(client, acme, operator, state)
    before = _state(run_id)
    _refused(_patch(client, acme, run_id, operator, {"external_ref": ref}), sim_guards.LOCAL_RUN_NOT_LINKED)
    assert _state(run_id) == before
    assert all(rid for _, rid in before[7])               # the rids are still there
    assert calls == {"forget_rids": [], "link_check": []}


def test_a_link_with_a_change_manage_allows_is_refused_whole(client, acme, operator, calls):
    """A body that would rename the run AND link it changes nothing - not even the name."""
    run_id = _run(client, acme, operator, "running")
    before = _state(run_id)
    _refused(_patch(client, acme, run_id, operator, {"name": "Renamed", "external_ref": ""}),
             sim_guards.LOCAL_RUN_NOT_LINKED)
    _refused(_patch(client, acme, run_id, operator, {"name": "Renamed", "status": "completed"}),
             sim_guards.LOCAL_RUN_STATUS)
    assert _state(run_id) == before
    assert calls == {"forget_rids": [], "link_check": []}


def test_after_a_refused_link_every_message_keeps_its_link(client, acme, operator):
    run_id = _run(client, acme, operator, "running")
    _refused(_patch(client, acme, run_id, operator, {"external_ref": ""}), sim_guards.LOCAL_RUN_NOT_LINKED)
    r = client.get(runs_path(acme, f"/{run_id}/messages"), headers=operator)
    assert r.status_code == 200, r.text
    with base.SessionLocal() as s:
        rids = {t.employee_id: t.gophish_rid for t in s.query(m.CampaignTarget).filter_by(campaign_id=run_id)}
    assert {msg["employee_id"]: msg["link"] for msg in r.json()} == {
        eid: sim_runs.message_link(rid) for eid, rid in rids.items()}


# --- Manage's edit: what stays editable ---------------------------------------------------------------------
@pytest.mark.parametrize("state", ["draft", "running", "halted", "completed"])
def test_manage_takes_a_local_runs_name_its_time_and_the_values_it_has(client, acme, operator, calls, state):
    """Decision 43 guards the status, tier, vector and link: the name and the scheduled time are edited as any
    campaign's, and the run's own status, tier and vector given again are no change."""
    run_id = _run(client, acme, operator, state)
    before = _state(run_id)
    r = _patch(client, acme, run_id, operator, {"name": "Renamed", "scheduled_at": WHEN.isoformat(),
                                                "status": state, "tier": 2,
                                                "attack_vector": "credential_harvest"})
    assert r.status_code == 200, r.text
    assert (r.json()["name"], r.json()["status"], r.json()["tier"], r.json()["attack_vector"]) == (
        "Renamed", state, 2, "credential_harvest")
    after = _state(run_id)
    assert (after[0], after[5]) == ("Renamed", WHEN)
    assert after[1:5] == before[1:5] and after[6:9] == before[6:9]    # tier, vector, status, rids, messages
    assert after[9] == before[9] + 1                                  # Manage's own audit row
    assert calls == {"forget_rids": [], "link_check": []}


def test_a_drafts_run_edited_in_manage_is_still_sent(client, acme, operator):
    run_id = _run(client, acme, operator, "draft")
    _refused(_patch(client, acme, run_id, operator, {"status": "running"}), sim_guards.LOCAL_RUN_STATUS)
    assert _patch(client, acme, run_id, operator, {"name": "Renamed"}).status_code == 200
    draft(run_id)
    r = send(client, acme, run_id, operator)
    assert (r.status_code, r.json()["status"], r.json()["name"]) == (200, "running", "Renamed")


# --- the other link path ------------------------------------------------------------------------------------
@pytest.mark.parametrize("who", ["org_admin", "operator", "super_admin", "token"])
@pytest.mark.parametrize("ref", ["42", ""])
@pytest.mark.parametrize("state", ["draft", "running", "halted"])
def test_the_link_route_refuses_a_local_run_whatever_the_ref(client, acme, operator, calls, who, ref, state):
    run_id = _run(client, acme, operator, state)
    auth = (_token(acme, ["campaigns:link"]) if who == "token"
            else signed_in(None if who == "super_admin" else acme, who)[0])
    before = _state(run_id)
    _refused(_link(client, acme, run_id, auth, ref), sim_guards.LOCAL_RUN_NOT_LINKED)
    assert _state(run_id) == before
    assert calls == {"forget_rids": [], "link_check": []}


def test_another_organisations_run_is_not_found_on_either_path(client, acme, operator, calls):
    contoso = organisation("Contoso")
    theirs = _run(client, contoso, signed_in(contoso, "operator")[0], "running")
    before = _state(theirs)
    r = _patch(client, acme, theirs, operator, {"external_ref": ""})
    assert (r.status_code, r.json()) == (404, {"detail": "campaign not found"})
    r = _link(client, acme, theirs, _token(acme, ["campaigns:link"]), "")
    assert (r.status_code, r.json()) == (404, {"detail": "campaign not found"})
    assert _state(theirs) == before
    assert calls == {"forget_rids": [], "link_check": []}


# --- a campaign that is not a local run: as before ----------------------------------------------------------
def _gophish_campaign(client, tid, auth) -> str:
    """A Manage campaign with two recipients carrying GoPhish rids (as the sync records them)."""
    r = client.post(f"/api/v1/tenants/{tid}/manage/campaigns", headers=auth,
                    json={"name": "Autumn", "tier": 2, "attack_vector": "credential_harvest"})
    assert r.status_code == 201, r.text
    cid = r.json()["id"]
    with base.SessionLocal() as s:
        for n, eid in enumerate((person(tid), person(tid))):
            s.add(m.CampaignTarget(tenant_id=tid, campaign_id=cid, employee_id=eid, effective_tier=2,
                                   assigned_vector=m.AttackVector.credential_harvest, gophish_rid=f"gp{n}"))
        s.commit()
    return cid


def test_a_campaign_that_is_not_a_local_run_is_edited_as_before(client, acme, operator, calls):
    cid = _gophish_campaign(client, acme, operator)
    r = _patch(client, acme, cid, operator, {"status": "running", "tier": 3, "attack_vector": "link_only"})
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["tier"], r.json()["attack_vector"]) == ("running", 3, "link_only")
    r = _patch(client, acme, cid, operator, {"external_ref": "42"})
    assert (r.status_code, r.json()["external_ref"]) == (200, "42")
    assert calls["link_check"] and calls["forget_rids"] == [(cid,)]
    assert [rid for _, rid in _state(cid)[7]] == [None, None]          # re-linked: the old rids forgotten


@pytest.mark.parametrize("ref", ["42", ""])
def test_the_link_route_links_a_campaign_that_is_not_a_local_run_as_before(client, acme, operator, calls,
                                                                            ref):
    cid = _gophish_campaign(client, acme, operator)
    r = _link(client, acme, cid, _token(acme, ["campaigns:link"]), ref)
    assert (r.status_code, r.json()) == (200, {"campaign_id": cid, "external_ref": ref})
    assert calls["forget_rids"] == [(cid,)]
    assert [rid for _, rid in _state(cid)[7]] == [None, None]


# --- a value Manage does not know: refused before any rule (the manager's question, chat 70) ----------------
# CampaignUpdate's own validators (schemas.py: VALID_STATUS, VALID_VECTORS, VALID_TIERS) answer it as a 422 -
# so m.CampaignStatus(...) and m.AttackVector(...) never meet one, for a local run as for any campaign.
UNKNOWN = [{"status": "bogus"}, {"status": ""}, {"status": "Running"}, {"attack_vector": "bogus"},
           {"attack_vector": ""}, {"tier": 7}, {"tier": 0}]


@pytest.mark.parametrize("body", UNKNOWN, ids=lambda body: repr(body))
@pytest.mark.parametrize("kind", ["local run", "campaign"])
def test_a_value_manage_does_not_know_is_a_422_and_changes_nothing(client, acme, operator, calls, body, kind):
    cid = _run(client, acme, operator, "running") if kind == "local run" else _gophish_campaign(
        client, acme, operator)
    before = _state(cid)
    r = _patch(client, acme, cid, operator, body)
    assert r.status_code == 422, r.text
    [problem] = r.json()["detail"]
    assert problem["loc"] == ["body", next(iter(body))]
    assert _state(cid) == before
    assert calls == {"forget_rids": [], "link_check": []}


def test_the_values_manage_knows_are_the_models_own():
    """What makes the 422 whole: each value set the edit accepts is its column's enum's, no more, no less."""
    from app.api import schemas
    assert schemas.VALID_STATUS == {s.value for s in m.CampaignStatus}
    assert schemas.VALID_VECTORS == {v.value for v in m.AttackVector}
