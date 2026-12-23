"""Phase 9c, K5 (PLAN_PHASE9C_BUILD.md 5.4's "no transaction during the call"; section 12's row "no
transaction during the call (4.2)"; TR-18, CP-13, SR-03, N3128): a local run's draft, made and stored.

- The order: the run's context read (prompt.context_for_run) and the key read (client.key_for_call) - BEFORE
  any reservation, so a key that cannot be read reserves, sends and stores nothing (CP-13); then the caps'
  reservation in its own short transaction (K6's `Spend`, K-f), committed; then `give_back(db)` - no
  connection held and no transaction open while the call runs; then the call; then the settle (K6) and the
  draft stored, each in a new short transaction - the store reads the run again (gone meanwhile: nothing
  stored).
- THE TEST of the rule: during the provider's call, another session gets the pool's ONLY connection and
  writes (one_connection_pool) - and, as the control, it cannot when the connection is not given back.
- What is stored: every outcome - a ready draft's gated content, a refusal and its category, a stop, the
  output gate's rule, a failed call's kind - with the provider, the models, the usage per attempt, the cost,
  the time, the events used, the kind, the tier and the vector; the simulated provider's draft with
  provider "simulated", no key read and nothing reserved.

Every client is built on the tests' mock HTTP client (K2's guard); every key is a made-up value of the right
form built in the test. AI_DRAFTS is on for these tests (the suite's own is off - K2): a Claude draft goes
through the caps' one entry point (caps.guarded, K6), the real caps when no spend is given - the caps' own
tests are test_ai_caps.py.
"""
from __future__ import annotations

import json
import secrets
import time
from datetime import datetime, timezone

import httpx2
import pytest
from sqlalchemy import event, select, text
from sqlalchemy.exc import IntegrityError

import app.db.base as base
from app.ai import caps, drafting, errors, gate, prompt, schema, simulated
from app.config import settings
from app.db import models as m
from app.tests.ai_provider_cases import made_up_key, own_key, under_another_key  # noqa: F401 (a fixture)
from eval import claude_guard

OPUS, SONNET = "claude-opus-5-5", "claude-sonnet-5-5"
ACTOR = "op@accounts.test"
ANSWER = {
    "subject": "Your staff portal password expires on Friday",
    "sender_role": "IT Service Desk",
    "greeting": "Hello,",
    "paragraphs": ["Our records show that your password expires this week.",
                   "Please sign in below to keep your access - or see https://evil.example now."],
    "button_label": "Keep my access",
    "sign_off": "Thank you, IT Service Desk",
}


def message(*, stop="end_turn", answer=None, model=SONNET, usage=None, stop_details=None, text_=None) -> dict:
    body = text_ if text_ is not None else json.dumps(ANSWER if answer is None else answer)
    return {"id": "msg_test", "type": "message", "role": "assistant", "model": model,
            "content": [{"type": "text", "text": body}], "stop_reason": stop, "stop_sequence": None,
            "stop_details": stop_details, "usage": usage or {"input_tokens": 1_000, "output_tokens": 500}}


class Mock:
    """The tests' mock HTTP client: each request answered by `answer` (a message's JSON, an httpx2.Response,
    or a function of the request); `during` runs first, inside the call."""

    def __init__(self, answer=None, during=None):
        self.answer = message() if answer is None else answer
        self.during = during
        self.requests: list[httpx2.Request] = []
        self.http = claude_guard.mock_http_client(self._handle)

    def _handle(self, request):
        self.requests.append(request)
        if self.during is not None:
            self.during()
        answer = self.answer(request) if callable(self.answer) else self.answer
        return answer if isinstance(answer, httpx2.Response) else httpx2.Response(200, json=answer)

    def body(self) -> dict:
        return json.loads(self.requests[0].content)


def a_connection(then=None) -> bool:
    """Another user of the database gets one of the pool's connections now (one_connection_pool: its only one;
    it gives up after 2 s); `then(session)` runs with it, committed."""
    from sqlalchemy.exc import TimeoutError as NoConnection
    try:
        with base.SessionLocal() as other:
            other.execute(text("SELECT 1"))
            if then is not None:
                then(other)
            other.commit()
    except NoConnection:
        return False
    return True


class Spend:
    """K6's part, as K-f fills it: here it notes when each step runs and whether the database was free."""

    def __init__(self, *, pending=False, commits=True):
        self.steps = []
        self.pending = pending
        self.commits = commits                # False: it writes and commits nothing - the connection held
        self.settled = None

    def reserve(self, db, built):
        self.steps.append("reserve")
        if not self.commits:
            return
        db.execute(text("UPDATE ai_provider SET call_slot_a_at = :now"), {"now": datetime.now(timezone.utc)})
        if self.pending:
            db.add(m.AIDay(day=datetime.now(timezone.utc).date()))       # left pending: give_back refuses it
        else:
            db.commit()
        self.size = built.size

    def ended(self):
        self.steps.append("ended")

    def done(self) -> list:
        """The steps, once the call's worker has ended (its callback may run after write returns): those of
        this thread in their order, then "ended"."""
        deadline = time.monotonic() + 5
        while "ended" not in self.steps and time.monotonic() < deadline:
            time.sleep(0.01)
        return [step for step in self.steps if step != "ended"] + [s for s in self.steps if s == "ended"]

    def settle(self, db, outcome):
        self.steps.append("settle")
        self.settled = outcome


@pytest.fixture
def run(fresh_db, own_key, monkeypatch):  # noqa: F811
    """A ticked organisation with a profile and an event, two made-up people in a Tier 2 credential_harvest
    local run, and the Claude key saved; AI_DRAFTS on - with it off (the suite's own), caps.guarded refuses
    every Claude draft first. Set here, after fresh_db: monkeypatch set up before fresh_db would put a stale
    engine back after one_connection_pool (the conftest's pytest_runtest_teardown says why)."""
    monkeypatch.setattr(settings, "AI_DRAFTS", True)
    monkeypatch.setattr(settings, "AI_DRAFTS_NOT_KNOWN", None)
    key = made_up_key()
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind")
        s.add(tenant)
        s.flush()
        tid = tenant.id
        s.add(m.AIProviderTenant(tenant_id=tid, ticked_by="root@accounts.test"))
        s.add(m.CompanyProfile(tenant_id=tid, org_name="Northwind Trading", industry="Logistics",
                               sending_domain="mail.northwind.test", locale="en"))
        event = m.CompanyEvent(tenant_id=tid, title="Warehouse system migration",
                               event_date=datetime(2026, 12, 1, tzinfo=timezone.utc))
        s.add(event)
        people = [m.Employee(tenant_id=tid, full_name=f"Person {n}", email=f"p{n}@northwind.test",
                             department="Finance", job_title="Clerk") for n in (1, 2)]
        s.add_all(people)
        campaign = m.Campaign(tenant_id=tid, name="December run", tier=2,
                              attack_vector=m.AttackVector.credential_harvest)
        s.add(campaign)
        s.flush()
        s.add(m.SimRun(campaign_id=campaign.id, tenant_id=tid, created_by=ACTOR))
        for person in people:
            s.add(m.CampaignTarget(tenant_id=tid, campaign_id=campaign.id, employee_id=person.id,
                                   assigned_vector=m.AttackVector.credential_harvest, effective_tier=2,
                                   gophish_rid=secrets.token_urlsafe(16)))
        s.add(m.AIProvider(id=m.AI_PROVIDER_ROW, api_key=key))
        s.commit()
        return {"tid": tid, "run": campaign.id, "key": key, "event": event.id}


def write(run, mock=None, **options) -> drafting.Stored:
    with base.SessionLocal() as db:
        return drafting.write(db, tenant_id=run["tid"], campaign_id=run["run"], actor=ACTOR,
                              http_client=None if mock is None else mock.http, **options)


def drafts() -> list[m.AIDraft]:
    with base.SessionLocal() as s:
        return s.query(m.AIDraft).order_by(m.AIDraft.created_at).all()


# --- THE RULE: no transaction during the call (TR-18) -------------------------------------------------------
def test_during_the_call_another_session_can_write(run, one_connection_pool):
    had = []
    mock = Mock(during=lambda: had.append(a_connection(lambda other: other.execute(
        text("UPDATE tenants SET name = 'Renamed meanwhile' WHERE id = :t"), {"t": run["tid"]}))))
    stored = write(run, mock, spend=Spend())
    assert had == [True]
    with base.SessionLocal() as s:
        assert s.get(m.AIDraft, stored.draft_id).status == m.DraftStatus.ready
        assert s.execute(text("SELECT name FROM tenants")).scalar() == "Renamed meanwhile"


def test_without_the_connection_given_back_no_other_session_can(run, one_connection_pool, monkeypatch):
    """The control: the same test would fail if the call held its connection - give_back taken out of the
    entry point (caps.guarded gives it back for a Claude draft), and a reservation that commits nothing (a
    committed one gives the connection back too)."""
    monkeypatch.setattr(caps, "give_back", lambda db: None)
    had = []
    mock = Mock(during=lambda: had.append(a_connection()))
    write(run, mock, spend=Spend(commits=False))
    assert had == [False]


def test_the_entry_point_gives_the_connection_back_whatever_the_spend_did(run, one_connection_pool):
    """A reservation that commits nothing leaves the connection held - caps.guarded's give_back returns it."""
    had = []
    write(run, Mock(during=lambda: had.append(a_connection())), spend=Spend(commits=False))
    assert had == [True]


def test_a_reservation_left_uncommitted_stops_the_draft_before_the_call(run):
    mock = Mock()
    with pytest.raises(RuntimeError, match="changes pending"):
        write(run, mock, spend=Spend(pending=True))
    assert mock.requests == [] and drafts() == []


def test_the_steps_in_their_order(run):
    spend = Spend()
    mock = Mock(during=lambda: spend.steps.append("call"))
    write(run, mock, spend=spend)
    assert spend.done() == ["reserve", "call", "settle", "ended"]
    assert spend.size == prompt.build(_context(run)).size


def _context(run):
    with base.SessionLocal() as s:
        return prompt.context_for_run(s, run["tid"], run["run"])


# --- the key first (CP-13) ----------------------------------------------------------------------------------
def test_a_key_that_cannot_be_read_reserves_sends_and_stores_nothing(run):
    under_another_key(made_up_key())
    spend, mock = Spend(), Mock()
    with pytest.raises(errors.AIError) as refused:
        write(run, mock, spend=spend)
    assert refused.value.kind == errors.KEY_UNREADABLE
    assert "cannot be read with this server's key - enter it again" in refused.value.message
    assert (spend.steps, mock.requests, drafts()) == ([], [], [])


def test_no_key_no_call(run):
    with base.SessionLocal() as s:
        s.execute(text("UPDATE ai_provider SET api_key = NULL"))
        s.commit()
    spend, mock = Spend(), Mock()
    with pytest.raises(errors.AIError) as refused:
        write(run, mock, spend=spend)
    assert refused.value.kind == errors.NO_KEY and (spend.steps, mock.requests, drafts()) == ([], [], [])


def test_a_run_refused_before_anything_is_read(run):
    with base.SessionLocal() as s:
        s.execute(text("DELETE FROM ai_provider_tenants"))
        s.commit()
    spend, mock = Spend(), Mock()
    with pytest.raises(prompt.NotTicked):
        write(run, mock, spend=spend)
    assert (spend.steps, mock.requests, drafts()) == ([], [], [])


# --- what the call is sent ----------------------------------------------------------------------------------
def test_the_request_is_the_prompt_as_built_with_the_saved_model(run):
    with base.SessionLocal() as s:
        s.execute(text("UPDATE ai_provider SET model = :m"), {"m": OPUS})
        s.commit()
    mock = Mock()
    write(run, mock)
    built, body = prompt.build(_context(run)), mock.body()
    assert body["model"] == OPUS
    assert body["system"] == built.system
    assert body["messages"] == [{"role": "user", "content": built.user}]
    assert body["output_config"]["format"]["schema"] == schema.SCHEMA
    assert mock.requests[0].headers["authorization"] == f"Bearer {run['key']}"
    assert drafts()[0].model_asked == OPUS


# --- what is stored -----------------------------------------------------------------------------------------
def test_a_ready_draft_is_stored_gated(run):
    stored = write(run, Mock())
    (row,) = drafts()
    assert row.id == stored.draft_id
    assert (row.tenant_id, row.campaign_id, row.kind, row.tier, row.vector, row.provider, row.status) == (
        run["tid"], run["run"], m.DraftKind.main, 2, m.AttackVector.credential_harvest,
        m.DraftProvider.anthropic, m.DraftStatus.ready)
    assert row.content == gate.check(dict(ANSWER))
    assert "evil.example" not in json.dumps(row.content) and row.content["red_flags"] == []
    assert (row.model_asked, row.model_served, row.stop_reason, row.refusal_category, row.error_kind) == (
        SONNET, SONNET, "end_turn", None, None)
    assert row.usage == [{"type": "message", "model": SONNET, "input_tokens": 1_000, "output_tokens": 500,
                          "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}]
    assert row.cost_micro_usd == 1_000 * 2 + 500 * 10          # Sonnet 5.5's $2 and $10
    assert isinstance(row.elapsed_ms, int) and row.elapsed_ms >= 0
    assert (row.events_used, row.created_by) == ([run["event"]], ACTOR)
    assert stored.outcome.status == "ready" and not stored.outcome.offers_simulated


def test_a_refusal_is_stored_refused_with_its_category(run):
    write(run, Mock(message(stop="refusal", stop_details={"type": "refusal", "category": "cyber",
                                                          "explanation": "x"})))
    (row,) = drafts()
    assert (row.status, row.content, row.stop_reason, row.refusal_category) == (
        m.DraftStatus.refused, None, "refusal", "cyber")


def test_a_stop_at_max_tokens_is_stored_failed(run):
    stored = write(run, Mock(message(stop="max_tokens")))
    (row,) = drafts()
    assert (row.status, row.content, row.stop_reason, row.error_kind) == (
        m.DraftStatus.failed, None, "max_tokens", "max_tokens")
    assert stored.outcome.offers_simulated


@pytest.mark.parametrize("answer, kind", [
    ({**ANSWER, "subject": "https://evil.example/"}, "gate_emptied:subject"),
    ({**ANSWER, "paragraphs": []}, "gate_count:paragraphs"),
    ({**ANSWER, "sign_off": "x" * 81}, "gate_length:sign_off"),
    ({**ANSWER, "greeting": "Hi" + chr(0)}, "gate_nul:greeting"),
    ({k: v for k, v in ANSWER.items() if k != "subject"}, "gate_schema:subject"),
    ([1, 2], "gate_schema"),
])
def test_a_draft_the_gate_refuses_is_stored_failed_with_the_rules_name(run, answer, kind):
    spend = Spend()
    write(run, Mock(message(answer=answer)), spend=spend)
    (row,) = drafts()
    assert (row.status, row.content, row.error_kind, row.stop_reason) == (
        m.DraftStatus.failed, None, kind, "end_turn")
    assert row.cost_micro_usd > 0 and spend.settled.error_kind == kind


def test_a_failed_call_is_stored_with_its_kind(run):
    spend = Spend()
    overloaded = httpx2.Response(529, json={"type": "error", "error": {"type": "overloaded_error",
                                                                      "message": "x"}},
                                 headers={"retry-after-ms": "1"})
    stored = write(run, Mock(overloaded), spend=spend)
    (row,) = drafts()
    assert (row.status, row.content, row.error_kind, row.stop_reason, row.model_asked) == (
        m.DraftStatus.failed, None, errors.OVERLOADED, None, SONNET)
    assert stored.outcome.error.kind == errors.OVERLOADED and stored.outcome.error.keeps_reservation
    assert spend.settled is stored.outcome and stored.outcome.offers_simulated
    assert spend.done() == ["reserve", "settle", "ended"]


def test_the_apis_words_are_kept_within_their_columns(run):
    write(run, Mock(message(stop="s" * 50, model="m" * 80)))
    (row,) = drafts()
    assert (row.stop_reason, row.model_served, row.error_kind) == ("s" * 40, "m" * 64, "stop_reason")
    assert (drafting.STOP_MAX, drafting.MODEL_MAX) == (40, 64)


def test_the_tier_two_draft_of_a_tier_three_run(run):
    with base.SessionLocal() as s:
        s.execute(text("UPDATE campaigns SET tier = 3 WHERE id = :c"), {"c": run["run"]})
        s.commit()
    write(run, Mock(), kind="tier2_fallback")
    (row,) = drafts()
    assert (row.kind, row.tier) == (m.DraftKind.tier2_fallback, 2)


def test_the_events_chosen_are_the_ones_kept(run):
    write(run, Mock(), event_ids=[])
    assert drafts()[0].events_used == []


# --- the simulated provider ---------------------------------------------------------------------------------
def test_the_simulated_draft_is_stored_as_simulated_with_no_key_and_nothing_reserved(run):
    with base.SessionLocal() as s:
        s.execute(text("UPDATE ai_provider SET api_key = 'not-a-token'"))        # unreadable: never read
        s.commit()
    spend, mock = Spend(), Mock()
    stored = write(run, mock, use="simulated", spend=spend)
    (row,) = drafts()
    assert (row.provider, row.status, row.content) == (
        m.DraftProvider.simulated, m.DraftStatus.ready, simulated.draft(2, "credential_harvest"))
    assert (row.model_asked, row.model_served, row.usage, row.cost_micro_usd) == (None, None, [], 0)
    assert (spend.steps, mock.requests) == ([], [])
    assert stored.outcome.provider == simulated.PROVIDER and not stored.outcome.offers_simulated


def test_a_use_not_known_is_refused(run):
    with pytest.raises(ValueError):
        write(run, Mock(), use="kept")
    assert drafts() == []


# --- the store reads again ----------------------------------------------------------------------------------
def test_a_run_deleted_during_the_call_stores_nothing_but_is_settled(run, one_connection_pool):
    def delete():
        with base.SessionLocal() as other:
            other.execute(text("DELETE FROM campaign_targets"))
            other.execute(text("DELETE FROM campaigns"))            # its sim_runs row goes with it (CASCADE)
            other.commit()
    spend = Spend()
    with pytest.raises(drafting.RunGone) as gone:
        write(run, Mock(message(model=OPUS), during=delete), spend=spend)
    assert drafts() == [] and spend.done() == ["reserve", "settle", "ended"]
    _the_outcome_of_the_call(gone.value.outcome, spend)


def _the_outcome_of_the_call(outcome, spend):
    """RunGone's outcome is the one settled: what was asked (the model saved - a new row's), served and paid
    (N3577; each answer names the model that served it, Claude Opus 5.5)."""
    assert outcome is spend.settled
    assert (outcome.status, outcome.model_asked, outcome.model_served, outcome.rescued,
            outcome.cost_micro_usd) == ("ready", m.AI_DEFAULT_MODEL, OPUS, False, 1_000 * 4 + 500 * 20)


def _at_the_insert(act):
    """`act(conn)` right before the draft's INSERT - after the store's own read of the run."""
    def before(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().startswith("INSERT INTO ai_drafts"):
            act(conn)
    return before


@pytest.mark.parametrize("gone", [True, False])
def test_an_insert_that_fails_is_the_runs_delete_only_when_the_run_is_gone(run, gone):
    """The run deleted between the store's read of it and the INSERT (its foreign key - re-1, N3490): RunGone,
    with the call's outcome, as when the read finds it gone; any other IntegrityError is raised as it is."""
    def fails(conn):
        if gone:
            with base.SessionLocal() as other:
                other.execute(text("DELETE FROM campaign_targets"))
                other.execute(text("DELETE FROM campaigns"))
                other.commit()
        raise IntegrityError("INSERT INTO ai_drafts", {}, Exception("a constraint"))
    spend, hook = Spend(), _at_the_insert(fails)
    event.listen(base.engine, "before_cursor_execute", hook)
    try:
        with pytest.raises(drafting.RunGone if gone else IntegrityError) as raised:
            write(run, Mock(message(model=OPUS)), spend=spend)
    finally:
        event.remove(base.engine, "before_cursor_execute", hook)
    assert drafts() == []
    if gone:
        _the_outcome_of_the_call(raised.value.outcome, spend)


def test_then_runs_in_the_stores_transaction(run):
    seen = []

    def then(db, row):
        seen.append(db.execute(select(m.AIDraft.id).where(m.AIDraft.id == row.id)).scalar())
        db.add(m.AuditLog(tenant_id=run["tid"], actor=ACTOR, action="draft_sim_run",
                          detail={"draft": row.id}))
    stored = write(run, Mock(), then=then)
    assert seen == [stored.draft_id]
    with base.SessionLocal() as s:
        assert s.query(m.AuditLog).filter_by(action="draft_sim_run").count() == 1


def test_a_then_that_refuses_stores_nothing_but_the_settle_stands(run):
    spend = Spend()

    def then(db, row):
        raise LookupError("the run was sent meanwhile")
    with pytest.raises(LookupError):
        write(run, Mock(), spend=spend, then=then)
    assert drafts() == [] and spend.steps[-1] == "settle"
