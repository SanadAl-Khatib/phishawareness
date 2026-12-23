"""Phase 9c, R2 - a local run's draft (PLAN_PHASE9C_BUILD.md section 7 R2; decisions 4, 15, 34, 39; SR-04,
SR-05, CP-08, CP-09, CP-24, BD-08, N3118, N3120, N3128; section 12's rows "only ticked organisations", "no
profile, no draft", "no transaction during the call", "the Test call and the run's steps audited"):
POST /api/v1/tenants/{tid}/sim/runs/{id}/draft - body {use?, events?, draft?, kind?} - answers `Run`.

* Claude's draft through K's code alone (drafting.write - the caps inside it, the call under its deadline,
  the output gate, the store): synchronous; the model saved; the profile's org_name and no person's name in
  the request; the events chosen, each the organisation's own (all of them when none are named). What it came
  to is stored - ready, refused, failed - and answered: the run with its drafts. On a draft that is not ready
  the answer offers the labelled simulated draft (use "simulated", always) and the kept drafts on offer
  (`kept`).
* The key sitting's finding (BD-19): Claude Opus 5.5 declined a sample and the server-side fallback's
  claude-opus-4-8 wrote it - a run's draft keeps the model asked, the model that served and that a fallback
  served it (`rescued`, design call N3462 - kept in the stored usage), on the draft and in its audit row.
* A Tier 3 run with people who have no manager on file also gets the Tier 2 draft (one more call, counted) -
  only when needed, and only after a ready draft of the run's own (design call N3464); `kind` names one kind
  (N3461), refused when nobody of the run is sent it now.
* use "kept" (decision 34, N3118): one of the organisation's earlier approved Claude drafts of the run's tier,
  vector and kind, found in one query by the organisation - copied, not moved, with its date, starting ready.
* Refused (nothing sent, reserved or stored): a run that is not a draft any more, an organisation no longer
  ticked or with no profile (checked again at each draft), a run with nobody in it, another organisation's
  event, more events than a draft takes, a kept draft not on offer, a draft in flight for the run (409 - the
  caps' for Claude, the same for the simulated and kept ones), the caps' and the key's refusals; a draft that
  lands after the run was sent is not kept - the send's claim and the store hold the run's row (design call
  N3465) - and the send reads the drafts after its claim; a call that never left this PC is no draft.
* Each draft stored writes one audit row: who generated what - the provider, the model asked and the model
  that served (spec :213, CP-08).

Claude is the tests' mock HTTP client (K2's guard - client.new_http_client, ai_smoke_cases.claude); every key
is a made-up value built in the test.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select, text, update
from sqlalchemy.exc import IntegrityError

import app.db.base as base
from app.ai import caps, errors, gate, prompt, provider, simulated
from app.ai import claude as claude_call
from app.api import sim_runs
from app.config import settings
from app.db import models as m
from app.main import app
from app.tests import ai_provider_cases, ai_smoke_cases
from app.tests.ai_provider_cases import made_up_key, under_another_key
from app.tests.ai_smoke_cases import ANSWER, failure, message, timeout
from app.tests.local_runs import (
    TICKED_BY,
    draft,
    make_run,
    organisation,
    person,
    runs_path,
    send,
    sent_run,
    signed_in,
)

own_key, claude = ai_provider_cases.own_key, ai_smoke_cases.claude                   # the shared fixtures
OPUS, SONNET, OPUS_48 = "claude-opus-5-5", "claude-sonnet-5-5", "claude-opus-4-8"
NOT_KEPT = "draft_sim_run_not_kept"                  # a Claude call made whose draft was not kept (re-5)
T0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
BOSS = "zed.boss@acme.example"


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


@pytest.fixture
def acme(fresh_db, own_key, claude):
    """A ticked organisation with a profile and two events, the install's Claude key saved (Claude Sonnet 5.5,
    the model the user chose at the key sitting), AI_DRAFTS on and Claude the mock (the claude fixture)."""
    tid = organisation("Acme")
    with base.SessionLocal() as s:
        s.add(m.AIProvider(id=m.AI_PROVIDER_ROW, api_key=made_up_key(), model=SONNET))
        s.add_all([m.CompanyEvent(tenant_id=tid, title="Warehouse system migration", event_date=T0),
                   m.CompanyEvent(tenant_id=tid, title="Year-end payroll",
                                  event_date=T0 + timedelta(days=5))])
        s.commit()
    return tid


@pytest.fixture
def operator(acme):
    return signed_in(acme, "operator")


def events_of(tid) -> dict[str, str]:
    with base.SessionLocal() as s:
        return {e.title: e.id for e in s.query(m.CompanyEvent).filter_by(tenant_id=tid)}


def post_draft(client, tid, run_id, auth, **body):
    return client.post(runs_path(tid, f"/{run_id}/draft"), headers=auth, json=body)


def rows(run_id) -> list[m.AIDraft]:
    with base.SessionLocal() as s:
        return (s.query(m.AIDraft).filter_by(campaign_id=run_id)
                .order_by(m.AIDraft.created_at, m.AIDraft.id).all())


def audits(action="draft_sim_run") -> list[tuple]:
    with base.SessionLocal() as s:
        return [(a.tenant_id, a.actor, a.detail) for a in
                s.query(m.AuditLog).filter_by(action=action).order_by(m.AuditLog.created_at, m.AuditLog.id)]


def today() -> tuple | None:
    with base.SessionLocal() as s:
        row = s.execute(select(m.AIDay.drafts, m.AIDay.reserved_micro_usd)
                        .where(m.AIDay.day == provider.utc_day(datetime.now(timezone.utc)))).first()
        return None if row is None else tuple(row)


def a_run(client, tid, auth, people=None, **kw) -> dict:
    return make_run(client, tid, auth, people or [person(tid, "Ann Lee"), person(tid, "Bob Ray")], **kw)


def data_block(body: dict) -> dict:
    """The request's one user message: the JSON between <data> and </data>."""
    content = body["messages"][0]["content"]
    return json.loads(content[len("<data>\n"):-len("\n</data>")])


GATED = gate.check(dict(ANSWER))


# --- Claude's draft -----------------------------------------------------------------------------------------
def test_a_claude_draft_is_written_stored_and_answered_with_the_run(client, acme, operator, claude):
    auth, account = operator
    run = a_run(client, acme, auth)
    claude.answers = [message(model=SONNET)]
    r = post_draft(client, acme, run["id"], auth)
    assert r.status_code == 200, r.text
    (d,) = r.json()["drafts"]
    assert {k: d[k] for k in ("kind", "tier", "provider", "status", "model_asked", "model_served",
                              "cost_micro_usd", "stop_reason", "refusal_category", "error_kind",
                              "kept_from_at", "created_by", "approved_at", "approved_by", "rescued")} == {
        "kind": "main", "tier": 2, "provider": "anthropic", "status": "ready", "model_asked": SONNET,
        "model_served": SONNET, "cost_micro_usd": 1_000 * 2 + 500 * 10, "stop_reason": "end_turn",
        "refusal_category": None, "error_kind": None, "kept_from_at": None, "created_by": account["email"],
        "approved_at": None, "approved_by": None, "rescued": False}
    assert d["content"] == GATED and isinstance(d["elapsed_ms"], int)
    assert r.json()["id"] == run["id"] and r.json()["status"] == "draft"
    (body,) = claude.bodies
    assert body["model"] == SONNET and body["max_tokens"] == claude_call.DRAFT_MAX_TOKENS
    sent = data_block(body)
    assert sent["organisation"] == {"name": "Acme Trading", "industry": "Retail", "language": "en"}
    assert [e["title"] for e in sent["events"]] == ["Year-end payroll", "Warehouse system migration"]
    assert "Ann Lee" not in json.dumps(body) and "Bob Ray" not in json.dumps(body)     # never a person's name
    assert "Ann" not in json.dumps(sent) and "Bob" not in json.dumps(sent)
    (row,) = rows(run["id"])
    ids = events_of(acme)
    assert row.events_used == [ids["Year-end payroll"], ids["Warehouse system migration"]]
    assert today()[0] == 1                                                      # counted in the caps


def test_the_draft_writes_one_audit_row_who_generated_what(client, acme, operator, claude):
    auth, account = operator
    run = a_run(client, acme, auth)
    claude.answers = [message(model=SONNET)]
    post_draft(client, acme, run["id"], auth)
    (row,) = rows(run["id"])
    assert audits() == [(acme, account["email"], {
        "run": run["id"], "draft": row.id, "kind": "main", "use": "claude", "provider": "anthropic",
        "status": "ready", "model_asked": SONNET, "model_served": SONNET, "rescued": False,
        "cost_micro_usd": 7_000, "error_kind": None, "refusal_category": None,
        "events": row.events_used, "kept_from": None})]


def test_a_rescued_draft_keeps_the_model_asked_the_model_that_served_and_that_a_fallback_served_it(
        client, acme, operator, claude):
    """The key sitting (BD-19): Claude Opus 5.5 declined (no output) and the server-side fallback's
    claude-opus-4-8 wrote the draft - both attempts billed, each at its own model's rates."""
    auth, account = operator
    with base.SessionLocal() as s:
        s.execute(update(m.AIProvider).values(model=OPUS))
        s.commit()
    run = a_run(client, acme, auth)
    usage = {"input_tokens": 1_000, "output_tokens": 500, "iterations": [
        {"type": "message", "model": OPUS, "input_tokens": 1_000, "output_tokens": 0},
        {"type": "fallback_message", "model": OPUS_48, "input_tokens": 1_000, "output_tokens": 500}]}
    claude.answers = [message(model=OPUS_48, usage=usage)]
    (d,) = post_draft(client, acme, run["id"], auth).json()["drafts"]
    cost = 1_000 * 4 + 0 * 20 + 1_000 * 5 + 500 * 25
    assert (d["model_asked"], d["model_served"], d["rescued"], d["status"], d["cost_micro_usd"]) == (
        OPUS, OPUS_48, True, "ready", cost)
    (row,) = rows(run["id"])
    assert [(a["type"], a["model"]) for a in row.usage] == [("message", OPUS), ("fallback_message", OPUS_48)]
    detail = audits()[0][2]
    assert (detail["model_asked"], detail["model_served"], detail["rescued"], detail["cost_micro_usd"]) == (
        OPUS, OPUS_48, True, cost)


def test_a_draft_its_own_model_wrote_is_not_rescued_nor_is_a_refusal_of_the_whole_chain():
    def row(status, *types):
        return m.AIDraft(status=m.DraftStatus(status), usage=[{"type": t} for t in types])
    assert sim_runs.rescued(row("ready", "message")) is False
    assert sim_runs.rescued(row("ready", "message", "fallback_message")) is True
    assert sim_runs.rescued(row("approved", "message", "fallback_message")) is True
    assert sim_runs.rescued(row("failed", "message", "fallback_message")) is True        # the gate refused it
    assert sim_runs.rescued(row("refused", "message", "fallback_message")) is False      # claude.read's rule
    assert sim_runs.rescued(m.AIDraft(status=m.DraftStatus.ready, usage=None)) is False


def test_a_refused_draft_is_stored_refused_and_the_answer_offers_the_kept_drafts(client, acme, operator,
                                                                                 claude):
    auth, _ = operator
    earlier = a_run(client, acme, auth, name="Autumn check")
    kept_id = draft(earlier["id"], provider="anthropic", model_asked=SONNET, model_served=SONNET)
    run = a_run(client, acme, auth)
    claude.answers = [message(stop="refusal", stop_details={"type": "refusal", "category": "cyber"})]
    j = post_draft(client, acme, run["id"], auth).json()
    (d,) = j["drafts"]
    assert (d["status"], d["refusal_category"], d["content"], d["preview"]) == (
        "refused", "cyber", None, None)
    assert [k["id"] for k in j["kept"]] == [kept_id]


def test_a_failed_call_is_stored_failed_with_its_kind(client, acme, operator, claude):
    auth, _ = operator
    run = a_run(client, acme, auth)
    claude.answers = [failure(529, "overloaded_error")]
    (d,) = post_draft(client, acme, run["id"], auth).json()["drafts"]
    assert (d["status"], d["error_kind"], d["content"], d["model_asked"]) == (
        "failed", errors.OVERLOADED, None, SONNET)


# --- the Tier 2 draft of a Tier 3 run (decision 4 (1), N3120) -----------------------------------------------
def _tier3(client, tid, auth, *, managers: tuple[bool, ...]):
    """A Tier 3 run of people with a manager on file or not, in that order (named P1, P2, ...)."""
    person(tid, "Zed Boss", email=BOSS)
    people = [person(tid, f"P{n} Person", manager_email=BOSS if has else None)
              for n, has in enumerate(managers, 1)]
    return make_run(client, tid, auth, people, tier=3)


def test_a_tier_3_run_with_someone_without_a_manager_gets_the_tier_2_draft_too(client, acme, operator,
                                                                               claude):
    auth, _ = operator
    run = _tier3(client, acme, auth, managers=(True, False))
    j = post_draft(client, acme, run["id"], auth).json()
    assert [(d["kind"], d["tier"], d["status"]) for d in j["drafts"]] == [
        ("main", 3, "ready"), ("tier2_fallback", 2, "ready")]
    vector = "credential_harvest"
    assert [b["system"] for b in claude.bodies] == [prompt.system_prompt(3, vector),
                                                     prompt.system_prompt(2, vector)]
    assert today()[0] == 2 and len(audits()) == 2                              # one more call, counted


def test_a_tier_3_run_whose_people_all_have_a_manager_gets_one_draft(client, acme, operator,
                                                                     claude):
    auth, _ = operator
    run = _tier3(client, acme, auth, managers=(True, True))
    j = post_draft(client, acme, run["id"], auth).json()
    assert [d["kind"] for d in j["drafts"]] == ["main"] and len(claude.requests) == 1


def test_a_tier_3_run_whose_people_have_no_manager_gets_the_tier_2_draft_alone(client, acme, operator,
                                                                               claude):
    auth, _ = operator
    run = _tier3(client, acme, auth, managers=(False, False))
    j = post_draft(client, acme, run["id"], auth).json()
    assert [(d["kind"], d["tier"]) for d in j["drafts"]] == [("tier2_fallback", 2)]


def test_the_tier_2_draft_waits_for_a_ready_draft_of_the_runs_own(client, acme, operator, claude):
    """N3464: the run's own draft refused - the Tier 2 draft is not written (no second call): the answer
    offers the simulated and kept drafts for both."""
    auth, _ = operator
    run = _tier3(client, acme, auth, managers=(True, False))
    claude.answers = [message(stop="refusal", stop_details={"type": "refusal", "category": "cyber"})]
    j = post_draft(client, acme, run["id"], auth).json()
    assert [(d["kind"], d["status"]) for d in j["drafts"]] == [("main", "refused")]
    assert len(claude.requests) == 1


def test_the_tier_2_draft_refused_by_the_caps_says_the_runs_own_was_written(client, acme, operator,
                                                                            claude):
    auth, _ = operator
    with base.SessionLocal() as s:
        s.execute(update(m.AIProvider).values(daily_draft_cap=1))
        s.commit()
    run = _tier3(client, acme, auth, managers=(True, False))
    r = post_draft(client, acme, run["id"], auth)
    refused = caps.Refused(caps.DRAFTS_CAP)
    assert (r.status_code, r.json()) == (429, {"detail": sim_runs.SECOND_NOT_WRITTEN.format(
        why=refused.message)})
    assert int(r.headers["Retry-After"]) > 0
    assert [(d.kind, d.status) for d in rows(run["id"])] == [(m.DraftKind.main, m.DraftStatus.ready)]


@pytest.mark.parametrize("kind", ["main", "tier2_fallback"])
def test_one_kind_asked_by_name_is_the_one_written(client, acme, operator, claude, kind):
    auth, _ = operator
    run = _tier3(client, acme, auth, managers=(True, False))
    j = post_draft(client, acme, run["id"], auth, kind=kind).json()
    assert [d["kind"] for d in j["drafts"]] == [kind] and len(claude.requests) == 1


@pytest.mark.parametrize("tier3, managers, kind", [
    (False, None, "tier2_fallback"),          # a Tier 2 run has no Tier 2 draft of its own
    (True, (True, True), "tier2_fallback"),   # everyone has a manager on file
    (True, (False, False), "main"),           # nobody has: the run's own draft reaches no one
])
def test_a_kind_nobody_of_the_run_is_sent_is_refused(client, acme, operator, claude, tier3, managers,
                                                     kind):
    auth, _ = operator
    run = _tier3(client, acme, auth, managers=managers) if tier3 else a_run(client, acme, auth)
    r = post_draft(client, acme, run["id"], auth, kind=kind)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.KIND_NOT_NEEDED.format(
        label=sim_runs.KIND_LABELS[m.DraftKind(kind)])})
    assert claude.requests == [] and rows(run["id"]) == [] and today() is None


# --- the simulated draft, by name (decision 15) -------------------------------------------------------------
def test_the_simulated_draft_is_written_by_name_with_claude_off_sending_and_counting_nothing(
        client, acme, operator, claude, monkeypatch):
    auth, account = operator
    monkeypatch.setattr(settings, "AI_DRAFTS", False)
    run = a_run(client, acme, auth)
    r = post_draft(client, acme, run["id"], auth, use="simulated")
    assert r.status_code == 200, r.text
    (d,) = r.json()["drafts"]
    assert (d["provider"], d["status"], d["model_asked"], d["model_served"], d["cost_micro_usd"]) == (
        simulated.PROVIDER, "ready", None, None, 0)
    assert d["content"] == simulated.draft(2, "credential_harvest")
    assert claude.requests == [] and today() is None
    assert audits()[0][2]["use"] == "simulated" and audits()[0][2]["provider"] == "simulated"


def test_claude_off_refuses_a_claude_draft_and_offers_nothing_silently(client, acme, operator, claude,
                                                                      monkeypatch):
    auth, _ = operator
    monkeypatch.setattr(settings, "AI_DRAFTS", False)
    run = a_run(client, acme, auth)
    r = post_draft(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (503, {"detail": caps.REFUSALS[caps.OFF].sentence})
    assert claude.requests == [] and rows(run["id"]) == []


# --- the events a draft uses (decision 39, CP-24, SR-05) ----------------------------------------------------
def test_the_events_chosen_are_the_ones_sent_and_kept(client, acme, operator, claude):
    auth, _ = operator
    run = a_run(client, acme, auth)
    chosen = events_of(acme)["Warehouse system migration"]
    post_draft(client, acme, run["id"], auth, events=[chosen])
    assert [e["title"] for e in data_block(claude.bodies[0])["events"]] == ["Warehouse system migration"]
    assert rows(run["id"])[0].events_used == [chosen]


def test_another_organisations_event_is_refused_and_named_nowhere(client, acme, operator, claude):
    auth, _ = operator
    other = organisation("Globex")
    with base.SessionLocal() as s:
        theirs = m.CompanyEvent(tenant_id=other, title="Globex merger")
        s.add(theirs)
        s.commit()
        theirs_id = theirs.id
    run = a_run(client, acme, auth)
    r = post_draft(client, acme, run["id"], auth, events=[events_of(acme)["Year-end payroll"], theirs_id])
    assert (r.status_code, r.json()) == (422, {"detail": sim_runs.EVENTS_NOT_OURS})
    assert claude.requests == [] and rows(run["id"]) == [] and today() is None


def test_more_events_than_a_draft_takes_are_refused(client, acme, operator, claude):
    auth, _ = operator
    with base.SessionLocal() as s:
        more = [m.CompanyEvent(tenant_id=acme, title=f"Event {n}") for n in range(prompt.EVENTS_MAX)]
        s.add_all(more)
        s.commit()
    run = a_run(client, acme, auth)
    r = post_draft(client, acme, run["id"], auth, events=list(events_of(acme).values()))
    assert (r.status_code, r.json()) == (422, {"detail": sim_runs.TOO_MANY_EVENTS})
    assert claude.requests == [] and today() is None


# --- the kept drafts (decision 34, N3118; SR-04, SR-05) -----------------------------------------------------
def _approved_claude_draft(client, tid, auth, *, at=T0, **kw) -> str:
    """An earlier run of the organisation with an approved Claude draft (written `at`, approved 30 s after):
    the draft's id."""
    earlier = a_run(client, tid, auth, name="Autumn check", **{k: kw.pop(k) for k in ("tier", "vector")
                                                              if k in kw})
    return draft(earlier["id"], provider=kw.pop("provider", "anthropic"), model_asked=SONNET,
                 model_served=SONNET, at=at,
                 events_used=["an-event"], usage=[{"type": "message", "model": SONNET, "input_tokens": 1,
                                                   "output_tokens": 2}], cost_micro_usd=7_000, **kw)


def test_a_kept_draft_is_copied_not_moved_starts_ready_and_keeps_its_date(client, acme, operator,
                                                                          claude):
    auth, account = operator
    source_id = _approved_claude_draft(client, acme, auth)
    run = a_run(client, acme, auth)
    r = post_draft(client, acme, run["id"], auth, use="kept", draft=source_id)
    assert r.status_code == 200, r.text
    (d,) = r.json()["drafts"]
    assert (d["provider"], d["status"], d["kept_from_at"], d["model_asked"], d["model_served"],
            d["cost_micro_usd"], d["created_by"], d["approved_at"]) == (
        "anthropic", "ready", "2026-12-01T09:00:00Z", SONNET, SONNET, 0, account["email"], None)
    with base.SessionLocal() as s:
        source, copy = s.get(m.AIDraft, source_id), s.get(m.AIDraft, d["id"])
        assert (copy.kept_from_id, copy.content, copy.events_used, copy.kind, copy.tier) == (
            source_id, source.content, ["an-event"], m.DraftKind.main, 2)
        assert source.status == m.DraftStatus.approved and source.campaign_id != run["id"]    # not moved
    assert claude.requests == [] and today() is None                          # no call, nothing counted
    assert audits()[0][2] == {
        "run": run["id"], "draft": d["id"], "kind": "main", "use": "kept", "provider": "anthropic",
        "status": "ready", "model_asked": SONNET, "model_served": SONNET, "rescued": False,
        "cost_micro_usd": 0, "error_kind": None, "refusal_category": None, "events": ["an-event"],
        "kept_from": source_id}


def test_a_copy_of_a_kept_copy_keeps_the_date_claude_wrote_it(client, acme, operator, claude):
    auth, _ = operator
    source_id = _approved_claude_draft(client, acme, auth)
    second = a_run(client, acme, auth, name="Winter check")
    copied = post_draft(client, acme, second["id"], auth, use="kept", draft=source_id).json()
    copy_id = copied["drafts"][0]["id"]
    with base.SessionLocal() as s:
        s.execute(update(m.AIDraft).where(m.AIDraft.id == copy_id).values(
            status=m.DraftStatus.approved, approved_at=datetime.now(timezone.utc), approved_by=TICKED_BY))
        s.commit()
    run = a_run(client, acme, auth)
    (d,) = post_draft(client, acme, run["id"], auth, use="kept", draft=copy_id).json()["drafts"]
    assert d["kept_from_at"] == "2026-12-01T09:00:00Z"


@pytest.mark.parametrize("how", ["another tier", "another vector", "another kind", "not approved",
                                 "simulated", "another organisation's", "none such"])
def test_a_kept_draft_not_on_offer_is_refused(client, acme, operator, claude, how):
    auth, _ = operator
    if how == "another organisation's":
        other = organisation("Globex")
        source_id = _approved_claude_draft(client, other, signed_in(other, "operator")[0])
    elif how == "none such":
        source_id = "no-such-draft"
    else:
        source_id = _approved_claude_draft(client, acme, auth, **{
            "another tier": {"tier": 1}, "another vector": {"vector": "link_only"},
            "another kind": {"kind": "tier2_fallback", "tier": 2}, "not approved": {"status": "ready"},
            "simulated": {"provider": "simulated"}}[how])
    run = a_run(client, acme, auth)
    r = post_draft(client, acme, run["id"], auth, use="kept", draft=source_id)
    assert (r.status_code, r.json()) == (422, {"detail": sim_runs.KEPT_NOT_ON_OFFER})
    assert rows(run["id"]) == [] and audits() == []


def test_the_kept_drafts_on_offer_are_the_organisations_approved_claude_drafts_of_the_run_newest_first(
        client, acme, operator, claude):
    auth, _ = operator
    older = _approved_claude_draft(client, acme, auth)
    newer = _approved_claude_draft(client, acme, auth, at=T0 + timedelta(days=3))
    _approved_claude_draft(client, acme, auth, tier=1)                         # another tier
    _approved_claude_draft(client, acme, auth, provider="simulated")           # not Claude's
    _approved_claude_draft(client, acme, auth, status="ready")                 # not approved
    other = organisation("Globex")
    _approved_claude_draft(client, other, signed_in(other, "operator")[0])     # another organisation's
    run = a_run(client, acme, auth)
    j = client.get(runs_path(acme, f"/{run['id']}"), headers=auth).json()
    assert [(k["id"], k["kind"]) for k in j["kept"]] == [(newer, "main"), (older, "main")]
    tier3 = _tier3(client, acme, auth, managers=(True, False))
    t2 = _approved_claude_draft(client, acme, auth, tier=3, kind="tier2_fallback")    # a Tier 3 run's, tier 2
    j = client.get(runs_path(acme, f"/{tier3['id']}"), headers=auth).json()
    assert [k["id"] for k in j["kept"]] == [t2]


def test_a_sent_run_has_no_kept_drafts_on_offer_and_no_preview(client, acme, operator, claude):
    auth, _ = operator
    _approved_claude_draft(client, acme, auth)
    run = sent_run(client, acme, auth, [person(acme, "Cy Doe")])
    assert run["kept"] == [] and [d["preview"] for d in run["drafts"]] == [None]


# what an earlier output gate let through (the check's probe: K-h0's gate left the first paragraph whole), and
# a subject today's gate empties
EARLIER = {"subject": "Your mailbox is almost full", "sender_role": "IT Service Desk", "greeting": "Hello,",
           "paragraphs": ["Write to it-desk (at) acme-payroll . net before Friday.",
                          "Or visit https://evil.example.com/login today.", "Thank you."],
           "button_label": "Review my mailbox", "sign_off": "Kind regards,",
           "red_flags": ["A request to write to an address in the email", "A deadline that rushes you"]}
EMPTIED = {**EARLIER, "subject": "https://evil.example.com/login"}


def test_a_kept_draft_is_copied_as_todays_output_gate_leaves_it(client, acme, operator, claude):
    """re-4: a kept draft is an approved Claude draft of any age, and the gate has changed since some were
    approved - the copy passes today's gate (gate.check) and is stored as it leaves it; its source is left as
    it is."""
    auth, _ = operator
    today_s = gate.check(dict(EARLIER))
    assert today_s != EARLIER                                     # the premise: today's gate changes it
    source_id = _approved_claude_draft(client, acme, auth, content=EARLIER)
    run = a_run(client, acme, auth)
    r = post_draft(client, acme, run["id"], auth, use="kept", draft=source_id)
    assert r.status_code == 200, r.text
    (d,) = r.json()["drafts"]
    assert d["content"] == today_s and "evil.example.com" not in r.text and "acme-payroll" not in r.text
    assert d["preview"]["body"]["paragraphs"] == today_s["paragraphs"]
    (copy,) = rows(run["id"])
    assert copy.content == today_s
    with base.SessionLocal() as s:
        assert s.get(m.AIDraft, source_id).content == EARLIER             # the source as it was approved


def test_a_kept_draft_todays_gate_refuses_is_not_copied(client, acme, operator, claude):
    """re-4: a kept draft today's gate fails (here its subject, an address alone, is emptied) is refused
    with a sentence of its own - nothing stored, no audit row."""
    auth, _ = operator
    with pytest.raises(gate.GateFailed) as failed:
        gate.check(dict(EMPTIED))                                  # the premise: its subject emptied
    assert failed.value.kind == "gate_emptied:subject"
    source_id = _approved_claude_draft(client, acme, auth, content=EMPTIED)
    run = a_run(client, acme, auth)
    r = post_draft(client, acme, run["id"], auth, use="kept", draft=source_id)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.KEPT_FAILS_THE_GATE})
    assert rows(run["id"]) == [] and audits() == []
    with base.SessionLocal() as s:
        assert s.get(m.AIDraft, source_id).content == EMPTIED


def test_the_runs_own_drafts_are_not_on_offer_to_it(client, acme, operator, claude):
    """re-6: the run's own approved Claude draft is not a kept draft on offer to it - copying it would make a
    ready copy its kind's newest and un-approve the run; it is on offer to the organisation's other runs."""
    auth, _ = operator
    run = a_run(client, acme, auth)
    own = draft(run["id"], provider="anthropic", model_asked=SONNET, model_served=SONNET)
    other = a_run(client, acme, auth, name="Winter check")
    assert client.get(runs_path(acme, f"/{run['id']}"), headers=auth).json()["kept"] == []
    offered = client.get(runs_path(acme, f"/{other['id']}"), headers=auth).json()["kept"]
    assert [k["id"] for k in offered] == [own]
    r = post_draft(client, acme, run["id"], auth, use="kept", draft=own)
    assert (r.status_code, r.json()) == (422, {"detail": sim_runs.KEPT_NOT_ON_OFFER})
    assert [d.id for d in rows(run["id"])] == [own] and audits() == []
    assert send(client, acme, run["id"], auth).status_code == 200            # still approved, still sendable


@pytest.mark.parametrize("managers, offered", [((True, True), "main"), ((False, False), "tier2_fallback"),
                                               ((True, False), "both")])
def test_the_kept_drafts_on_offer_are_of_the_kinds_the_runs_people_are_sent_now(client, acme, operator,
                                                                                  claude, managers, offered):
    """re-6: a Tier 3 run's kept drafts on offer are of the kinds its people are sent now - the run's own for
    people with a manager on file, the Tier 2 draft for those without; a copy of a kind nobody of it is sent
    is refused, as before (KIND_NOT_NEEDED)."""
    auth, _ = operator
    main = _approved_claude_draft(client, acme, auth, tier=3)
    t2 = _approved_claude_draft(client, acme, auth, tier=3, kind="tier2_fallback", at=T0 + timedelta(days=1))
    run = _tier3(client, acme, auth, managers=managers)
    kept = [k["id"] for k in client.get(runs_path(acme, f"/{run['id']}"), headers=auth).json()["kept"]]
    assert kept == {"main": [main], "tier2_fallback": [t2], "both": [t2, main]}[offered]
    if offered != "both":
        unused, kind = (t2, "tier2_fallback") if offered == "main" else (main, "main")
        r = post_draft(client, acme, run["id"], auth, use="kept", draft=unused)
        assert (r.status_code, r.json()) == (409, {"detail": sim_runs.KIND_NOT_NEEDED.format(
            label=sim_runs.KIND_LABELS[m.DraftKind(kind)])})
        assert rows(run["id"]) == []


def test_drafts_made_at_one_moment_are_listed_in_the_order_they_are_written(client, acme, operator, claude):
    """A Tier 3 run's two drafts of one request may share a moment (this PC's clock steps about every 2 ms):
    the run's own is listed first, as it is written, whatever their ids (design call N3497)."""
    auth, _ = operator
    run = _tier3(client, acme, auth, managers=(True, False))
    draft(run["id"], "main", status="ready", at=T0, id="ffffffff-0000-4000-8000-000000000001")
    draft(run["id"], "tier2_fallback", status="ready", at=T0, id="00000000-0000-4000-8000-000000000001")
    drafts = client.get(runs_path(acme, f"/{run['id']}"), headers=auth).json()["drafts"]
    assert [d["kind"] for d in drafts] == ["main", "tier2_fallback"]


# --- refused ------------------------------------------------------------------------------------------------
def test_a_run_that_is_not_a_draft_any_more_is_not_drafted(client, acme, operator, claude):
    auth, _ = operator
    run = sent_run(client, acme, auth, [person(acme)])
    r = post_draft(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.DRAFTS_BEFORE_SEND.format(
        status="running")})
    assert claude.requests == [] and today() is None


@pytest.mark.parametrize("use", ["claude", "simulated", "kept"])
@pytest.mark.parametrize("how", ["not ticked", "no profile"])
def test_an_organisation_no_longer_ticked_or_without_a_profile_cannot_draft(client, acme, operator, claude,
                                                                           use, how):
    auth, _ = operator
    source_id = _approved_claude_draft(client, acme, auth)
    run = a_run(client, acme, auth)
    with base.SessionLocal() as s:
        table = "ai_provider_tenants" if how == "not ticked" else "company_profiles"
        s.execute(text(f"DELETE FROM {table}"))
        s.commit()
    body = {"use": use, "draft": source_id} if use == "kept" else {"use": use}
    r = post_draft(client, acme, run["id"], auth, **body)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.NOT_TICKED_TO_DRAFT if how == "not ticked"
                                               else sim_runs.NO_PROFILE_TO_DRAFT})
    assert claude.requests == [] and rows(run["id"]) == [] and today() is None


def test_a_run_with_nobody_in_it_is_not_drafted(client, acme, operator, claude):
    auth, _ = operator
    ann = person(acme, "Ann Lee")
    run = make_run(client, acme, auth, [ann])
    assert client.delete(f"/api/v1/tenants/{acme}/manage/employees/{ann}", headers=auth).status_code == 200
    r = post_draft(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.NOBODY_TO_DRAFT})
    assert claude.requests == []


@pytest.mark.parametrize("body", [{"use": "kept"}, {"draft": "x"}, {"use": "simulated", "draft": "x"},
                                  {"use": "kept", "draft": "x", "events": []},
                                  {"use": "kept", "draft": "x", "kind": "main"}, {"use": "other"},
                                  {"kind": "other"}, {"event": ["x"]}, {"events": "x"}])
def test_a_body_of_the_wrong_shape_is_refused(client, acme, operator, claude, body):
    auth, _ = operator
    run = a_run(client, acme, auth)
    r = post_draft(client, acme, run["id"], auth, **body)
    assert r.status_code == 422 and isinstance(r.json()["detail"], list)      # FastAPI's list, no sentence
    assert claude.requests == [] and rows(run["id"]) == []


def test_another_organisations_run_is_not_found(client, acme, operator, claude):
    other = organisation("Globex")
    theirs = a_run(client, other, signed_in(other, "operator")[0])
    r = post_draft(client, acme, theirs["id"], operator[0])
    assert (r.status_code, r.json()) == (404, {"detail": sim_runs.RUN_NOT_FOUND})
    r = post_draft(client, other, theirs["id"], operator[0])
    assert r.status_code == 403 and rows(theirs["id"]) == []


@pytest.mark.parametrize("role", ["org_admin", "operator", "super_admin"])
def test_the_managers_may_draft(client, acme, operator, claude, role):
    run = a_run(client, acme, operator[0])
    auth, _ = signed_in(None if role == "super_admin" else acme, role)
    assert post_draft(client, acme, run["id"], auth, use="simulated").status_code == 200


def test_a_department_viewer_and_nobody_signed_in_cannot_draft(client, acme, operator, claude):
    run = a_run(client, acme, operator[0])
    viewer, _ = signed_in(acme, "dept_viewer", department_scope="Finance")
    assert post_draft(client, acme, run["id"], viewer, use="simulated").status_code == 403
    assert client.post(runs_path(acme, f"/{run['id']}/draft"), json={"use": "simulated"}).status_code == 401
    assert rows(run["id"]) == []


# --- a draft in flight (K6, N3128) and the caps' and the key's refusals -------------------------------------
@pytest.mark.parametrize("use", ["claude", "simulated", "kept"])
def test_a_second_draft_while_one_is_in_flight_is_refused(client, acme, operator, claude, use):
    auth, _ = operator
    source_id = _approved_claude_draft(client, acme, auth)
    run = a_run(client, acme, auth)
    with base.SessionLocal() as s:
        s.execute(update(m.SimRun).where(m.SimRun.campaign_id == run["id"])
                  .values(drafting_since=datetime.now(timezone.utc) - timedelta(minutes=4)))
        s.commit()
    body = {"use": use, "draft": source_id} if use == "kept" else {"use": use}
    r = post_draft(client, acme, run["id"], auth, **body)
    assert (r.status_code, r.json()) == (409, {"detail": caps.REFUSALS[caps.RUN_BUSY].sentence})
    assert claude.requests == [] and rows(run["id"]) == []


def test_a_slot_older_than_five_minutes_is_free(client, acme, operator, claude):
    auth, _ = operator
    run = a_run(client, acme, auth)
    with base.SessionLocal() as s:
        s.execute(update(m.SimRun).where(m.SimRun.campaign_id == run["id"])
                  .values(drafting_since=datetime.now(timezone.utc) - caps.STALE - timedelta(seconds=5)))
        s.commit()
    for use in ("simulated", "claude"):
        r = post_draft(client, acme, run["id"], auth, use=use)
        assert r.status_code == 200, r.text
    assert r.json()["drafting_since"] is None             # the stale slot taken by the call, and freed after


def test_a_slot_ahead_of_the_clock_is_free(client, acme, operator, claude):
    """The final review's SEC-2, the simulated draft's own ask (_drafting) by the caps' rule: a call cut off
    while the PC's clock was ahead does not hold the run once the clock is right."""
    auth, _ = operator
    run = a_run(client, acme, auth)
    for ahead, status in ((timedelta(seconds=40), 409), (timedelta(days=1), 200)):
        with base.SessionLocal() as s:
            s.execute(update(m.SimRun).where(m.SimRun.campaign_id == run["id"])
                      .values(drafting_since=datetime.now(timezone.utc) + ahead))
            s.commit()
        r = post_draft(client, acme, run["id"], auth, use="simulated")
        assert r.status_code == status, r.text


def test_the_answer_says_the_runs_slot_as_it_is_after_the_draft(client, acme, operator, claude):
    auth, _ = operator
    run = a_run(client, acme, auth)
    j = post_draft(client, acme, run["id"], auth).json()
    with base.SessionLocal() as s:
        assert s.get(m.SimRun, run["id"]).drafting_since is None
    assert j["drafting_since"] is None


@pytest.mark.parametrize("how, status", [("no key", 409), ("unreadable", 409)])
def test_the_key_refuses_before_anything_is_reserved_or_sent(client, acme, operator, claude, how,
                                                             status):
    auth, _ = operator
    run = a_run(client, acme, auth)
    if how == "no key":
        with base.SessionLocal() as s:
            s.execute(text("UPDATE ai_provider SET api_key = NULL"))
            s.commit()
    else:
        under_another_key(made_up_key())
    r = post_draft(client, acme, run["id"], auth)
    kind = errors.NO_KEY if how == "no key" else errors.KEY_UNREADABLE
    assert (r.status_code, r.json()) == (status, {"detail": errors.KINDS[kind].sentence})
    assert claude.requests == [] and rows(run["id"]) == [] and today() is None


def test_a_call_that_never_left_this_pc_is_no_draft(client, acme, operator, claude, monkeypatch):
    """Every worker busy until the call's deadline (claude.py's kind `busy`): nothing was sent - no draft is
    stored, and the caps gave its count back (N3343, N3377's rule for the sample)."""
    auth, _ = operator
    run = a_run(client, acme, auth)

    def busy(work, *, deadline_s, on_end=None):
        _sent_meanwhile(run["id"])()           # ... and the run sent meanwhile: still nothing left this PC
        if on_end is not None:
            on_end()
        raise errors.AIError(errors.BUSY, why="no worker free")
    monkeypatch.setattr(claude_call, "within_deadline", busy)
    r = post_draft(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (503, {"detail": errors.KINDS[errors.BUSY].sentence})
    assert rows(run["id"]) == [] and audits() == [] and today()[0] == 0
    assert audits(NOT_KEPT) == []                                # no call made: no "not kept" row (re-5)


# --- a draft and a send at once (N3465; R-b's note) ---------------------------------------------------------
def _sent_meanwhile(run_id):
    """The run sent by another console user while its draft is being written (its row's claim committed)."""
    def send_it():
        with base.SessionLocal() as s:
            s.execute(update(m.SimRun).where(m.SimRun.campaign_id == run_id)
                      .values(sent_at=datetime.now(timezone.utc), sent_by="other@acme.example"))
            s.get(m.Campaign, run_id).status = m.CampaignStatus.running
            s.commit()
    return send_it


@pytest.mark.parametrize("use", ["claude", "simulated"])
def test_a_draft_that_lands_after_the_run_was_sent_is_not_kept(client, acme, operator, claude, monkeypatch,
                                                               use):
    """Not kept, no draft_sim_run row - and a Claude call made and paid for writes its own audit row, in its
    own transaction: who asked, the provider, the models, the cost, why it was not kept (re-5, CP-08; it
    changes this test's "no audit row" for Claude - design call N3496). The simulated draft sent nothing."""
    auth, account = operator
    run = a_run(client, acme, auth)
    claude.answers = [message(model=OPUS)]              # not the model asked: the record names both
    if use == "claude":
        claude.during = _sent_meanwhile(run["id"])
    else:
        real = simulated.draft

        def sent_then_written(tier, vector):
            _sent_meanwhile(run["id"])()
            return real(tier, vector)
        monkeypatch.setattr(simulated, "draft", sent_then_written)
    r = post_draft(client, acme, run["id"], auth, use=use)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.SENT_WHILE_DRAFTING})
    assert rows(run["id"]) == [] and audits() == []
    if use == "claude":
        assert today()[0] == 1                       # the call was made: it stays counted (its settle stands)
        assert audits(NOT_KEPT) == [(acme, account["email"], {
            "run": run["id"], "kind": "main", "use": "claude", "provider": "anthropic", "status": "ready",
            "model_asked": SONNET, "model_served": OPUS, "rescued": False,
            "cost_micro_usd": 1_000 * 4 + 500 * 20, "error_kind": None, "refusal_category": None,
            "why": "sent"})]
    else:
        assert audits(NOT_KEPT) == []


def test_a_rescued_call_not_kept_says_the_model_that_served_it(client, acme, operator, claude):
    """re-5 with the key sitting's case: Claude Opus 5.5 declined and the fallback's claude-opus-4-8 wrote the
    draft, and the run was sent meanwhile - the "not kept" row keeps both models, the rescue and the cost of
    both attempts."""
    auth, _ = operator
    with base.SessionLocal() as s:
        s.execute(update(m.AIProvider).values(model=OPUS))
        s.commit()
    run = a_run(client, acme, auth)
    usage = {"input_tokens": 1_000, "output_tokens": 500, "iterations": [
        {"type": "message", "model": OPUS, "input_tokens": 1_000, "output_tokens": 0},
        {"type": "fallback_message", "model": OPUS_48, "input_tokens": 1_000, "output_tokens": 500}]}
    claude.answers = [message(model=OPUS_48, usage=usage)]
    claude.during = _sent_meanwhile(run["id"])
    assert post_draft(client, acme, run["id"], auth).status_code == 409
    ((_, _, detail),) = audits(NOT_KEPT)
    assert (detail["model_asked"], detail["model_served"], detail["rescued"], detail["cost_micro_usd"]) == (
        OPUS, OPUS_48, True, 1_000 * 4 + 0 * 20 + 1_000 * 5 + 500 * 25)


def _deleted_meanwhile(run_id):
    """The run deleted by another console user while its draft is being written."""
    def delete():
        with base.SessionLocal() as s:
            s.execute(text("DELETE FROM campaign_targets WHERE campaign_id = :c"), {"c": run_id})
            s.execute(text("DELETE FROM campaigns WHERE id = :c"), {"c": run_id})
            s.commit()
    return delete


def test_a_run_deleted_while_its_draft_is_written_is_not_found(client, acme, operator, claude):
    """The run's 404, nothing stored - and the call made writes its "not kept" row (re-5) with what it came
    to: drafting.RunGone carries the call's outcome (design call N3577; before F-b all but the model asked was
    null)."""
    auth, account = operator
    run = a_run(client, acme, auth)
    claude.answers = [message(model=OPUS)]              # not the model asked: the record names both
    claude.during = _deleted_meanwhile(run["id"])
    r = post_draft(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (404, {"detail": sim_runs.RUN_NOT_FOUND})
    with base.SessionLocal() as s:
        assert s.query(func.count(m.AIDraft.id)).scalar() == 0
    assert audits() == [] and today()[0] == 1
    assert audits(NOT_KEPT) == [(acme, account["email"], {
        "run": run["id"], "kind": "main", "use": "claude", "provider": "anthropic", "status": "ready",
        "model_asked": SONNET, "model_served": OPUS, "rescued": False,
        "cost_micro_usd": 1_000 * 4 + 500 * 20, "error_kind": None, "refusal_category": None,
        "why": "deleted"})]


def test_a_run_deleted_while_its_second_draft_is_written_is_not_found_and_nothing_more(client, acme, operator,
                                                                                       claude):
    """A Tier 3 run's own draft written, the run deleted during the call for its Tier 2 draft: its first
    draft went with it, so the answer is the run's 404 alone - not "The run's draft was written; the Tier 2
    draft ... was not" (Phase 9c, F-c item 8)."""
    auth, _ = operator
    run = _tier3(client, acme, auth, managers=(True, False))
    delete = _deleted_meanwhile(run["id"])
    claude.during = lambda: delete() if len(claude.requests) == 2 else None
    r = post_draft(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (404, {"detail": sim_runs.RUN_NOT_FOUND})
    assert len(claude.requests) == 2 and rows(run["id"]) == []


REFUSED = message(stop="refusal", stop_details={"type": "refusal", "category": "cyber"})


@pytest.mark.parametrize("meanwhile", ["deleted", "sent"])
@pytest.mark.parametrize("answer, status, kind, category, served, cost, kept_in_full", [
    (timeout, "failed", errors.TIMEOUT, None, None, 0, True),
    (lambda request: failure(529, "overloaded_error", retry=False),
     "failed", errors.OVERLOADED, None, None, 0, True),
    (lambda request: failure(401, "authentication_error"),
     "failed", errors.AUTHENTICATION, None, None, 0, False),
    (REFUSED, "refused", None, "cyber", SONNET, 1_000 * 2 + 500 * 10, False),
], ids=["a timeout", "a 529", "a refused key", "a refusal"])
def test_a_call_sent_that_came_to_no_draft_of_a_run_gone_or_sent_meanwhile_has_its_row(
        client, acme, operator, claude, meanwhile, answer, status, kind, category, served, cost,
        kept_in_full):
    """It left this PC - the organisation's profile and events with it - so it is on the record like one that
    was answered (N3577), with why it came to nothing (N3582): the row's cost is the estimate from the
    answer's usage, 0 for a timeout as for a refused key, while the day keeps a timeout's whole worst case."""
    auth, account = operator
    run = a_run(client, acme, auth)
    claude.answers = [answer]
    claude.during = {"deleted": _deleted_meanwhile, "sent": _sent_meanwhile}[meanwhile](run["id"])
    r = post_draft(client, acme, run["id"], auth)
    assert (r.status_code, r.json()["detail"]) == {
        "deleted": (404, sim_runs.RUN_NOT_FOUND), "sent": (409, sim_runs.SENT_WHILE_DRAFTING)}[meanwhile]
    assert audits(NOT_KEPT) == [(acme, account["email"], {
        "run": run["id"], "kind": "main", "use": "claude", "provider": "anthropic", "status": status,
        "model_asked": SONNET, "model_served": served, "rescued": False, "cost_micro_usd": cost,
        "error_kind": kind, "refusal_category": category, "why": meanwhile})]
    assert audits() == [] and rows(run["id"]) == []
    with base.SessionLocal() as s:
        day = s.execute(select(m.AIDay.drafts, m.AIDay.cost_micro_usd, m.AIDay.reserved_micro_usd)).one()
    assert (day.drafts, day.reserved_micro_usd) == (1, 0)
    assert day.cost_micro_usd > 500_000 if kept_in_full else day.cost_micro_usd == cost


def test_a_rescued_call_of_a_run_deleted_meanwhile_says_the_model_that_served_it(client, acme, operator,
                                                                                 claude):
    """As the row of a run sent meanwhile (above): both models, the rescue and the cost of both attempts."""
    auth, _ = operator
    run = a_run(client, acme, auth)
    usage = {"input_tokens": 1_000, "output_tokens": 500, "iterations": [
        {"type": "message", "model": SONNET, "input_tokens": 1_000, "output_tokens": 0},
        {"type": "fallback_message", "model": OPUS_48, "input_tokens": 1_000, "output_tokens": 500}]}
    claude.answers = [message(model=OPUS_48, usage=usage)]
    claude.during = _deleted_meanwhile(run["id"])
    assert post_draft(client, acme, run["id"], auth).status_code == 404
    ((_, _, detail),) = audits(NOT_KEPT)
    assert (detail["model_asked"], detail["model_served"], detail["rescued"], detail["cost_micro_usd"],
            detail["why"]) == (SONNET, OPUS_48, True, 1_000 * 2 + 0 * 10 + 1_000 * 5 + 500 * 25, "deleted")


def test_a_call_that_never_left_this_pc_of_a_run_deleted_meanwhile_has_no_row(client, acme, operator,
                                                                              claude, monkeypatch):
    """No call was made, so there is none to record: the run's 404 alone (before F-b a row with nulls)."""
    auth, _ = operator
    run = a_run(client, acme, auth)

    def busy(work, *, deadline_s, on_end=None):
        _deleted_meanwhile(run["id"])()
        if on_end is not None:
            on_end()
        raise errors.AIError(errors.BUSY, why="no worker free")
    monkeypatch.setattr(claude_call, "within_deadline", busy)
    r = post_draft(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (404, {"detail": sim_runs.RUN_NOT_FOUND})
    assert audits(NOT_KEPT) == [] and audits() == [] and today()[0] == 0


def test_an_integrity_error_of_anything_but_the_runs_delete_is_raised(client, acme, operator, fresh_db):
    """re-1 (N3490): the store's IntegrityError is the run's 404 only when the run is gone - read again
    (drafting's store, since F-b); with the run still there it is raised as it is (a fault, never told as
    another cause)."""
    auth, _ = operator
    run = a_run(client, acme, auth)

    def broken(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().startswith("INSERT INTO ai_drafts"):
            raise IntegrityError("INSERT INTO ai_drafts", {}, Exception("another constraint"))
    event.listen(fresh_db, "before_cursor_execute", broken)
    try:
        with pytest.raises(IntegrityError):
            post_draft(client, acme, run["id"], auth, use="simulated")
    finally:
        event.remove(fresh_db, "before_cursor_execute", broken)


def test_the_send_reads_the_drafts_after_its_claim(client, acme, operator, fresh_db):
    """A newer draft of the kind stored as the send claims the run - here in the send's own transaction, right
    before its claim's write - is the one the send sees: not approved, the send refused (the store that comes
    after the claim finds the run sent - the test above)."""
    auth, _ = operator
    run = make_run(client, acme, auth, [person(acme, "Ann Lee")])
    draft(run["id"])

    def newer(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().startswith("UPDATE sim_runs SET sent_at"):
            conn.connection.dbapi_connection.execute(
                "INSERT INTO ai_drafts (id, tenant_id, campaign_id, kind, tier, vector, provider, status, "
                "cost_micro_usd, events_used, created_at, created_by) VALUES ('newer', ?, ?, 'main', 2, "
                "'credential_harvest', 'simulated', 'ready', 0, '[]', ?, 'x')",
                (acme, run["id"], (datetime.now(timezone.utc) + timedelta(days=1)).strftime(
                    "%Y-%m-%d %H:%M:%S.%f")))
    event.listen(fresh_db, "before_cursor_execute", newer)
    try:
        r = send(client, acme, run["id"], auth)
    finally:
        event.remove(fresh_db, "before_cursor_execute", newer)
    assert r.status_code == 409 and r.json()["detail"].startswith(sim_runs.NOT_APPROVED.split("{who}")[0])
    with base.SessionLocal() as s:
        assert s.get(m.SimRun, run["id"]).sent_at is None            # the claim rolled back with the refusal


# --- the preview: the draft in our frame as one person of the run will receive it (N3463) -------------------
def test_a_ready_drafts_preview_is_the_message_the_first_person_will_receive(client, acme, operator,
                                                                             claude):
    auth, _ = operator
    run = a_run(client, acme, auth, [person(acme, "Bob Ray"), person(acme, "Ann Lee")])
    (d,) = post_draft(client, acme, run["id"], auth).json()["drafts"]
    assert d["preview"] == {"full_name": "Ann Lee", "sender_name": "IT Service Desk",
                            "sender_address": "it.service.desk@acme.example", "subject": GATED["subject"],
                            "body": {"greeting": "Hello Ann,", "paragraphs": GATED["paragraphs"],
                                     "button_label": GATED["button_label"], "sign_off": GATED["sign_off"]}}


def test_in_a_tier_3_run_each_kinds_preview_is_for_someone_it_is_sent_to(client, acme, operator,
                                                                         claude):
    auth, _ = operator
    run = _tier3(client, acme, auth, managers=(True, False))
    main, second = post_draft(client, acme, run["id"], auth).json()["drafts"]
    first = main["preview"]
    assert (first["full_name"], first["sender_name"], first["sender_address"]) == (
        "P1 Person", "Zed Boss", BOSS)
    assert (second["preview"]["full_name"], second["preview"]["sender_address"]) == (
        "P2 Person", "it.service.desk@acme.example")



# --- each refusal of K's code answered as the route's own ---------------------------------------------------
@pytest.mark.parametrize("how", ["not ticked", "no profile"])
def test_the_tick_and_the_profile_are_asked_again_by_the_draft_itself(client, acme, operator, claude,
                                                                      monkeypatch, how):
    """The route asks them first; K's code (prompt.context_for_run) asks them again as it builds the prompt -
    an organisation un-ticked, or its profile deleted, between the two answers with the same sentence."""
    auth, _ = operator
    run = a_run(client, acme, auth)
    with base.SessionLocal() as s:
        table = "ai_provider_tenants" if how == "not ticked" else "company_profiles"
        s.execute(text(f"DELETE FROM {table}"))
        s.commit()
    if how == "not ticked":
        monkeypatch.setattr(sim_runs, "is_ticked", lambda db, tid: True)
    else:
        monkeypatch.setattr(sim_runs, "newest_profile", lambda db, tid: object())
    r = post_draft(client, acme, run["id"], auth)
    assert (r.status_code, r.json()) == (409, {"detail": sim_runs.NOT_TICKED_TO_DRAFT if how == "not ticked"
                                               else sim_runs.NO_PROFILE_TO_DRAFT})
    assert claude.requests == [] and rows(run["id"]) == [] and today() is None


def test_a_run_deleted_before_its_prompt_is_built_is_not_found(client, acme, operator, claude, fresh_db):
    auth, _ = operator
    run = a_run(client, acme, auth)
    gone = []

    def delete(conn, cursor, statement, parameters, context, executemany):
        if gone or not statement.lstrip().startswith("SELECT campaigns.tier, campaigns.attack_vector"):
            return
        gone.append(True)
        with base.SessionLocal() as s:
            s.execute(text("DELETE FROM campaign_targets WHERE campaign_id = :c"), {"c": run["id"]})
            s.execute(text("DELETE FROM campaigns WHERE id = :c"), {"c": run["id"]})
            s.commit()
    event.listen(fresh_db, "before_cursor_execute", delete)
    try:
        r = post_draft(client, acme, run["id"], auth)
    finally:
        event.remove(fresh_db, "before_cursor_execute", delete)
    assert gone == [True]
    assert (r.status_code, r.json()) == (404, {"detail": sim_runs.RUN_NOT_FOUND})
    assert claude.requests == [] and today() is None


@pytest.mark.parametrize("write", ["kept", "simulated", "claude"])
def test_a_run_gone_at_its_drafts_hold_is_not_found(client, acme, operator, claude, fresh_db, write):
    """The run's row gone when its draft's store, or its kept copy, holds it (another transaction's delete
    committed - what Postgres's READ COMMITTED shows): the run's 404, nothing stored - Claude's call made has
    its "not kept" row, why "deleted", with what the store saw of it (re-5)."""
    auth, account = operator
    source_id = _approved_claude_draft(client, acme, auth)
    run = a_run(client, acme, auth)
    claude.answers = [message(model=OPUS)]              # not the model asked: the record names both

    def delete(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().startswith("UPDATE sim_runs SET created_by"):
            raw = conn.connection.dbapi_connection
            raw.execute("DELETE FROM sim_runs WHERE campaign_id = ?", (run["id"],))
    event.listen(fresh_db, "before_cursor_execute", delete)
    try:
        body = {"use": "kept", "draft": source_id} if write == "kept" else {"use": write}
        r = post_draft(client, acme, run["id"], auth, **body)
    finally:
        event.remove(fresh_db, "before_cursor_execute", delete)
    assert (r.status_code, r.json()) == (404, {"detail": sim_runs.RUN_NOT_FOUND})
    assert rows(run["id"]) == [] and audits() == []
    assert audits(NOT_KEPT) == ([] if write != "claude" else [(acme, account["email"], {
        "run": run["id"], "kind": "main", "use": "claude", "provider": "anthropic", "status": "ready",
        "model_asked": SONNET, "model_served": OPUS, "rescued": False, "cost_micro_usd": 1_000 * 4 + 500 * 20,
        "error_kind": None, "refusal_category": None, "why": "deleted"})])
    with base.SessionLocal() as s:
        assert s.get(m.SimRun, run["id"]) is not None             # the refusal rolled the delete back too
