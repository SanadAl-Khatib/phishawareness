"""Phase 9c, K6 (PLAN_PHASE9C_BUILD.md 5.5 - every cap its test; section 12's row "the caps reserved before
each call; the dollar cap; the breaker; AI_DRAFTS; the worst case per attempt and the settle's day; in
flight"; decision 7; SR-03, SR-08, SR-10, CP-13, N3107, N3127, N3128): every call to Claude goes through ONE
entry point, caps.guarded - a run's draft (drafting.write), the AI provider's Test call and its sample draft
(K7).

* The switch first (AI_DRAFTS off - an off word or any value not known, "of" too: no call at all, nothing
  read, reserved or sent); then the key (one that cannot be read reserves and sends nothing - CP-13); then the
  breaker; then the reservation, one short transaction: one of the install's two call slots, the run's own
  slot, the day's draft and the call's worst case - refused when the day's drafts would pass the daily draft
  cap, or settled + reserved + the worst case would pass the daily dollar cap.
* The worst case (SR-03): per attempt, max_tokens at the table's highest output price and the prompt's bound -
  its UTF-8 bytes plus a fixed framing margin - at the highest input price; doubled when a fallback may run,
  the fallback's input holding the declined partial too; two attempts (the SDK's one retry).
* The settle, on the UTC day the call was reserved: the cost measured from usage.iterations, plus one
  attempt's worst case when the SDK's retry ran; a call with no answer keeps its whole reservation; a refusal
  before any work releases it; a call that never left this PC gives its draft back too.
* In flight (SR-08): one draft a run (a second: 409), two calls for the install (a third: 429 with
  Retry-After), the Test call and the sample draft counted among the two; both slots freed together when the
  settle has run and the call's worker has ended, in whichever order the two come (the run's too - K-f-3,
  N3370: a second draft of the run while a timed-out first still runs is refused), the settle waiting a moment
  for the worker's end; a slot older than five minutes is free - and one whose start is more than a minute
  ahead of the clock: the clock was put back since (the final review's SEC-2).
* drafting.write(spend=None) - K-e's default - goes through the real caps (the gap K-e left, closed).

Every client is built on the tests' mock HTTP client (K2's guard); every key is a made-up value of the right
form built in the test. The races of two reservations at once are here on SQLite and in test_postgres.py.
"""
from __future__ import annotations

import json
import logging
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import httpx2
import pytest
from sqlalchemy import select, text, update

import app.db.base as base
from app.ai import breaker, caps, claude, client, cost, drafting, errors, prompt, provider
from app.config import settings
from app.db import models as m
from app.logging_config import LOGGER_NAME
from app.tests.ai_provider_cases import made_up_key, own_key, under_another_key  # noqa: F401 (a fixture)
from eval import claude_guard

OPUS, SONNET = "claude-opus-5-5", "claude-sonnet-5-5"
ACTOR = "op@accounts.test"
T = datetime(2026, 12, 19, 14, 0, tzinfo=timezone.utc)
DAY = date(2026, 12, 19)
BOUND = 5.0                    # every wait in these tests ends within this many seconds
MEASURED = 1_000 * 4 + 500 * 20                 # the default answer's usage at Claude Opus 5.5's rates
ANSWER = {"subject": "Your staff portal password expires on Friday", "sender_role": "IT Service Desk",
          "greeting": "Hello,", "paragraphs": ["Our records show that your password expires this week."],
          "button_label": "Keep my access", "sign_off": "Thank you, IT Service Desk"}


def message(*, stop="end_turn", model=OPUS, usage=None, stop_details=None) -> dict:
    return {"id": "msg_test", "type": "message", "role": "assistant", "model": model,
            "content": [{"type": "text", "text": json.dumps(ANSWER)}], "stop_reason": stop,
            "stop_sequence": None, "stop_details": stop_details,
            "usage": usage or {"input_tokens": 1_000, "output_tokens": 500}}


def failure(status: int, type_: str, *, retry: bool = True) -> httpx2.Response:
    """The API's error answer; `retry` False: the SDK is told not to try again (x-should-retry)."""
    headers = {"retry-after-ms": "1"} if retry else {"x-should-retry": "false"}
    return httpx2.Response(status, json={"type": "error", "error": {"type": type_, "message": "x"}},
                           headers=headers)


def timeout(request):
    raise httpx2.ReadTimeout("timed out", request=request)


def unreachable(request):
    raise httpx2.ConnectError("no route", request=request)


class Mock:
    """The tests' mock HTTP client (K2's guard): each request answered in turn from `answers` - a message's
    JSON, an httpx2.Response or a function of the request - the last one again after the end; `during` runs
    first, inside the call."""

    def __init__(self, *answers, during=None):
        self.answers = list(answers) or [message()]
        self.during = during
        self.requests: list[httpx2.Request] = []
        self.http = claude_guard.mock_http_client(self._handle)

    def _handle(self, request):
        self.requests.append(request)
        if self.during is not None:
            self.during()
        answer = self.answers[min(len(self.requests), len(self.answers)) - 1]
        if callable(answer):
            answer = answer(request)
        return answer if isinstance(answer, httpx2.Response) else httpx2.Response(200, json=answer)


class Blocked:
    """A call that waits inside itself until released (`inside` is set once it is there)."""

    def __init__(self, answer=None):
        self.inside, self.release = threading.Event(), threading.Event()
        self.answer = answer if answer is not None else message()
        self.mock = Mock(self._wait)

    def _wait(self, request):
        self.inside.set()
        self.release.wait(BOUND)
        answer = self.answer
        return answer if isinstance(answer, httpx2.Response) else httpx2.Response(200, json=answer)


@pytest.fixture
def clock(monkeypatch):
    """The caps' clock (caps._now) at [the moment the test sets], T at first - and the breaker's stopwatch
    with it, as time passes on both."""
    now = [T]
    monkeypatch.setattr(caps, "_now", lambda: now[0])
    monkeypatch.setattr(breaker, "_monotonic", lambda: (now[0] - T).total_seconds())
    return now


@pytest.fixture
def claude_on(monkeypatch):
    """AI_DRAFTS on (the suite's own is off - K2)."""
    monkeypatch.setattr(settings, "AI_DRAFTS", True)
    monkeypatch.setattr(settings, "AI_DRAFTS_NOT_KNOWN", None)


@pytest.fixture
def heard(monkeypatch, caplog):
    monkeypatch.setattr(logging.getLogger(LOGGER_NAME), "propagate", True)
    monkeypatch.setattr(errors, "_said", {})
    caplog.set_level(logging.DEBUG)
    return caplog


@pytest.fixture
def run(fresh_db, own_key, clock, claude_on):  # noqa: F811
    """A ticked organisation with a profile and an event, two Tier 2 credential_harvest local runs of two
    made-up people each, and the Claude key saved (the caps at a new row's: 50 drafts, 500 cents a day)."""
    key = made_up_key()
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind")
        s.add(tenant)
        s.flush()
        tid = tenant.id
        s.add(m.AIProviderTenant(tenant_id=tid, ticked_by="root@accounts.test"))
        s.add(m.CompanyProfile(tenant_id=tid, org_name="Northwind Trading", industry="Logistics",
                               sending_domain="mail.northwind.test", locale="en"))
        s.add(m.CompanyEvent(tenant_id=tid, title="Warehouse system migration",
                             event_date=datetime(2026, 12, 1, tzinfo=timezone.utc)))
        runs = []
        for name in ("December run", "January run"):
            campaign = m.Campaign(tenant_id=tid, name=name, tier=2,
                                  attack_vector=m.AttackVector.credential_harvest)
            s.add(campaign)
            s.flush()
            s.add(m.SimRun(campaign_id=campaign.id, tenant_id=tid, created_by=ACTOR))
            for n in (1, 2):
                person = m.Employee(tenant_id=tid, full_name=f"Person {name[0]}{n}",
                                    email=f"p{name[0]}{n}@northwind.test", department="Finance",
                                    job_title="Clerk")
                s.add(person)
                s.flush()
                s.add(m.CampaignTarget(tenant_id=tid, campaign_id=campaign.id, employee_id=person.id,
                                       assigned_vector=m.AttackVector.credential_harvest, effective_tier=2,
                                       gophish_rid=secrets.token_urlsafe(16)))
            runs.append(campaign.id)
        s.add(m.AIProvider(id=m.AI_PROVIDER_ROW, api_key=key))
        s.commit()
    return {"tid": tid, "run": runs[0], "run2": runs[1], "key": key}


def write(run, mock=None, *, which="run", **options) -> drafting.Stored:
    with base.SessionLocal() as db:
        return drafting.write(db, tenant_id=run["tid"], campaign_id=run[which], actor=ACTOR,
                              http_client=None if mock is None else mock.http, **options)


def built(run, which="run") -> prompt.Prompt:
    with base.SessionLocal() as s:
        return prompt.build(prompt.context_for_run(s, run["tid"], run[which]))


def a_test_call(mock, *, max_tokens=16):
    """A Test call as K7 makes it: a few max_tokens, no fallback, through the one entry point."""
    request = {"model": OPUS, "max_tokens": max_tokens, "messages": [{"role": "user", "content": "Say OK."}]}
    with base.SessionLocal() as db:
        return caps.guarded(db, caps.size_of(request), max_tokens=max_tokens, fallback=False,
                            work=lambda key, on_end: claude.call(key, request, http_client=mock.http,
                                                                 on_end=on_end),
                            spent=lambda called: caps.Spent.of_called(called, model_asked=OPUS))


def by_hand(size: int, *, max_tokens: int = 8000, fallback: bool = True) -> tuple[int, int]:
    """One attempt's worst case and the call's, from the rule: the table's highest rates ($5 in, $25 out per
    million tokens: 5 and 25 millionths of a dollar a token), the prompt's bytes plus 2,000 tokens of framing;
    the fallback's run on the same request, its input holding the declined partial (max_tokens) too; two
    attempts."""
    prompt_tokens = size + 2_000
    first = max_tokens * 25 + prompt_tokens * 5
    rescue = max_tokens * 25 + (prompt_tokens + max_tokens) * 5 if fallback else 0
    return first + rescue, 2 * (first + rescue)


def day_row(day: date = DAY):
    """The day's counts as stored: (drafts, cost_micro_usd, reserved_micro_usd), None with no row."""
    with base.SessionLocal() as s:
        row = s.execute(select(m.AIDay.drafts, m.AIDay.cost_micro_usd, m.AIDay.reserved_micro_usd)
                        .where(m.AIDay.day == day)).first()
        return None if row is None else tuple(row)


def set_day(drafts: int = 0, cost_: int = 0, reserved: int = 0, day: date = DAY) -> None:
    with base.SessionLocal() as s:
        s.merge(m.AIDay(day=day, drafts=drafts, cost_micro_usd=cost_, reserved_micro_usd=reserved))
        s.commit()


def set_provider(**values) -> None:
    with base.SessionLocal() as s:
        s.execute(update(m.AIProvider).where(m.AIProvider.id == m.AI_PROVIDER_ROW).values(**values))
        s.commit()


def call_slots() -> tuple:
    with base.SessionLocal() as s:
        return tuple(s.execute(select(m.AIProvider.call_slot_a_at, m.AIProvider.call_slot_b_at)).one())


def run_slot(run, which="run"):
    with base.SessionLocal() as s:
        return s.execute(select(m.SimRun.drafting_since).where(m.SimRun.campaign_id == run[which])).scalar()


def eventually(check, bound: float = BOUND) -> bool:
    """`check()` true within `bound` seconds (a call's worker ends after its caller has its answer)."""
    deadline = time.monotonic() + bound
    while not check():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.01)
    return True


def all_free(run) -> bool:
    return call_slots() == (None, None) and run_slot(run) is None and run_slot(run, "run2") is None


def drafts_stored() -> int:
    with base.SessionLocal() as s:
        return s.execute(text("SELECT count(*) FROM ai_drafts")).scalar()


# --- the worst case (SR-03) ---------------------------------------------------------------------------------
def test_the_worst_case_by_its_parts():
    worst = cost.worst_case(10_000, max_tokens=8_000, attempts=2, fallback=True)
    # the first model's run: 8,000 x 25 + (10,000 + 2,000) x 5 = 200,000 + 60,000
    # the fallback's run: 8,000 x 25 + (12,000 + 8,000) x 5 = 200,000 + 100,000
    assert (worst.first, worst.rescue, worst.attempt, worst.call) == (260_000, 300_000, 560_000, 1_120_000)


def test_the_worst_case_with_no_fallback_and_one_attempt():
    assert cost.worst_case(10_000, max_tokens=8_000, attempts=2, fallback=False).call == 520_000
    worst = cost.worst_case(10, max_tokens=16, attempts=1, fallback=False)
    assert (worst.rescue, worst.attempt, worst.call) == (0, 16 * 25 + 2_010 * 5, 16 * 25 + 2_010 * 5)


def test_the_worst_case_is_at_the_tables_highest_rates_and_its_margin():
    assert (cost.HIGHEST.input, cost.HIGHEST.output) == (5, 25)          # Claude Opus 4.8 / Claude Opus 5's
    assert cost.FRAMING_TOKENS == 2_000
    assert caps.ATTEMPTS == 2 == 1 + client.MAX_RETRIES                 # the SDK's one retry (decision 13)


def test_the_prompts_bound_is_its_utf8_bytes():
    assert cost.worst_case(len(chr(0xE9).encode()), max_tokens=1, attempts=1, fallback=False).call == (
        1 * 25 + (2 + 2_000) * 5)


def test_a_drafts_reservation_is_its_worst_case_whatever_the_model(run):
    set_provider(model=SONNET)                       # $2 / $10 - the reservation still at the highest rates
    seen = []
    write(run, Mock(during=lambda: seen.append(day_row())))
    assert seen == [(1, 0, by_hand(built(run).size)[1])]


def test_the_size_of_a_request_is_its_jsons_utf8_bytes():
    request = {"model": OPUS, "messages": [{"role": "user", "content": "Say OK - " + chr(0xE9)}]}
    assert caps.size_of(request).size == len(json.dumps(request, ensure_ascii=False).encode("utf-8"))


# --- the reservation and the settle -------------------------------------------------------------------------
def test_a_call_reserves_one_draft_and_its_worst_case_and_settles_to_its_measured_cost(run):
    seen = []
    write(run, Mock(during=lambda: seen.append((day_row(), call_slots(), run_slot(run)))))
    worst = by_hand(built(run).size)[1]
    assert seen == [((1, 0, worst), (T, None), T)]       # during the call: reserved, both slots held
    assert day_row() == (1, MEASURED, 0)                            # after it: settled, nothing reserved
    assert eventually(lambda: all_free(run))


def test_a_draft_written_with_no_spend_given_goes_through_the_caps(run):
    """K-e's drafting.write(spend=None) - the default - lets no Claude call past the caps (K-e's gap)."""
    set_day(drafts=50)
    mock = Mock()
    with pytest.raises(caps.Refused) as refused:
        write(run, mock)                             # no spend given
    assert refused.value.kind == caps.DRAFTS_CAP
    assert (mock.requests, drafts_stored(), day_row()) == ([], 0, (50, 0, 0))


def test_the_51st_draft_of_a_day_is_refused(run):
    set_day(drafts=50, cost_=20_000)
    mock = Mock()
    with pytest.raises(caps.Refused) as refused:
        write(run, mock)
    r = refused.value
    assert (r.kind, r.status, r.headers) == (caps.DRAFTS_CAP, 429, {"Retry-After": str(10 * 3600)})
    assert "draft" in r.message and "midnight UTC" in r.message
    assert (mock.requests, day_row(), drafts_stored()) == ([], (50, 20_000, 0), 0)
    assert all_free(run)                              # the slots it took went back with the refusal


def test_the_50th_draft_of_a_day_is_written(run):
    set_day(drafts=49)
    write(run, Mock())
    assert day_row() == (50, MEASURED, 0)


def test_the_draft_cap_is_the_saved_one(run):
    set_provider(daily_draft_cap=3)
    set_day(drafts=3)
    with pytest.raises(caps.Refused) as refused:
        write(run, Mock())
    assert refused.value.kind == caps.DRAFTS_CAP
    set_day(drafts=2)
    write(run, Mock())
    assert day_row()[0] == 3


@pytest.mark.parametrize(("settled", "reserved"), [(1, 0), (0, 1)], ids=["settled", "reserved"])
def test_the_dollar_cap_refuses_a_call_whose_worst_case_would_pass_it(run, settled, reserved):
    worst = by_hand(built(run).size)[1]
    over = 500 * 10_000 - worst + 1                   # 500 cents: 5,000,000 millionths of a dollar
    set_day(cost_=over if settled else 0, reserved=over if reserved else 0)
    mock = Mock()
    with pytest.raises(caps.Refused) as refused:
        write(run, mock)
    r = refused.value
    assert (r.kind, r.status, r.headers) == (caps.COST_CAP, 429, {"Retry-After": str(10 * 3600)})
    assert "dollar cap" in r.message
    assert (mock.requests, day_row()) == ([], (0, over * settled, over * reserved))
    assert all_free(run)


def _test_call_in_flight() -> caps.Caps:
    """A Test call reserved and in flight (its worker still running): one of the install's slots, its worst
    case reserved - a call of this process."""
    request = {"model": OPUS, "max_tokens": 16, "messages": [{"role": "user", "content": "Say OK."}]}
    c = caps.Caps(max_tokens=16, fallback=False)
    with base.SessionLocal() as db:
        c.reserve(db, caps.size_of(request))
    return c


def test_a_call_refused_while_another_in_flight_holds_todays_room_is_told_to_try_again_soon(run):
    """K-f-5 (N3373), then K-g-2 (N3408): settled + this worst case within the cap, settled + reserved + worst
    not, and the room held by the reservation of a call in flight: it is released at that call's settle - in a
    minute, not at midnight."""
    worst = by_hand(built(run).size)[1]
    other = _test_call_in_flight()
    held = other.worst.call
    set_day(drafts=1, cost_=500 * 10_000 - worst, reserved=held)
    mock = Mock()
    with pytest.raises(caps.Refused) as refused:
        write(run, mock)
    r = refused.value
    assert (r.kind, r.status, r.headers) == (caps.COST_IN_FLIGHT, 429, {"Retry-After": "30"})
    assert r.message == ("A call to Claude in flight holds today's room under the daily dollar cap - nothing "
                         "was sent. Try again in a minute.")
    assert (mock.requests, day_row(), run_slot(run)) == ([], (1, 500 * 10_000 - worst, held), None)
    assert call_slots() == (T, None)                                 # the slot it took went back
    other.ended()
    _settle(other, caps.Spent(cost_micro_usd=0))                     # the other call settled: room again
    assert write(run, Mock()).outcome.status == "ready"


def test_the_room_a_crashed_calls_reservation_holds_is_told_midnight_beside_a_call_in_flight(run):
    """K-g-2 (D/c69_adv3_findings.md): a crashed call's leftover reservation - no call of this process holds
    it - and a Test call in flight holding a little: the room the leftover holds lasts until midnight, so the
    draft is told so, not "in a minute" (the Test call's own reservation would not make the room)."""
    worst = by_hand(built(run).size)[1]
    other = _test_call_in_flight()
    leftover = 200_000
    set_day(drafts=2, cost_=500 * 10_000 - worst - 100_000, reserved=leftover + other.worst.call)
    with pytest.raises(caps.Refused) as refused:
        write(run, Mock())
    assert (refused.value.kind, refused.value.headers) == (caps.COST_CAP, {"Retry-After": str(10 * 3600)})
    other.ended()
    _settle(other, caps.Spent(cost_micro_usd=0))
    with pytest.raises(caps.Refused) as again:
        write(run, Mock())
    assert again.value.kind == caps.COST_CAP                         # the same, the Test call gone


def test_a_settled_call_whose_worker_still_runs_holds_no_room(run):
    """K-g-2's second form: a draft that timed out settled with its whole worst case kept as cost - it holds
    no reservation - while its worker still runs, so its slot is held: the room is gone until midnight."""
    worst = by_hand(built(run).size)[1]
    other = caps.Caps(run_id=run["run2"])
    with base.SessionLocal() as db:
        other.reserve(db, built(run, "run2"))
    set_day(drafts=1, cost_=500 * 10_000 - worst - other.worst.call - 1_000,
            reserved=other.worst.call + 2_000)
    _settle(other, caps.Spent(error=errors.AIError(errors.TIMEOUT)))  # its worker still runs: slot held
    assert call_slots()[0] is not None and run_slot(run, "run2") is not None
    with pytest.raises(caps.Refused) as refused:
        write(run, Mock())
    assert (refused.value.kind, refused.value.headers) == (caps.COST_CAP, {"Retry-After": str(10 * 3600)})
    other.ended()


def _held_room(run, other: caps.Caps, day: date = DAY) -> None:
    """The day's counts as when `other`'s reservation alone holds the room a draft needs."""
    worst = by_hand(built(run).size)[1]
    set_day(drafts=1, cost_=500 * 10_000 - worst - 1_000, reserved=other.worst.call, day=day)


def test_a_call_in_flight_counts_only_while_its_slot_holds_its_start_and_is_not_stale(run, clock):
    """N3408 (the mutation check): a call of this process counts as in flight only while its slot still holds
    its own start time, five minutes at most - a slot another call took, or one gone stale (a crash, the
    five-minute rule), holds no room of its: the draft is told midnight."""
    set_provider(call_slot_a_at=T)                                   # slot a another's: the call takes b
    other = _test_call_in_flight()
    set_provider(call_slot_a_at=None)
    assert call_slots() == (None, T)
    _held_room(run, other)
    with pytest.raises(caps.Refused) as in_flight:
        write(run, Mock())
    assert in_flight.value.kind == caps.COST_IN_FLIGHT               # its slot holds its start: in flight
    set_provider(call_slot_b_at=T - timedelta(seconds=1))           # another call's now
    with pytest.raises(caps.Refused) as taken:
        write(run, Mock())
    assert taken.value.kind == caps.COST_CAP
    set_provider(call_slot_b_at=T)
    clock[0] = T + caps.STALE + timedelta(seconds=1)                # its own still, but stale
    with pytest.raises(caps.Refused) as stale:
        write(run, Mock())
    assert stale.value.kind == caps.COST_CAP


def test_a_call_in_flight_holds_no_room_on_another_day(run, clock):
    """N3408: a call reserved at 23:59 UTC holds the room of its own day - a draft just after midnight whose
    day's room is held is told midnight, not "in a minute"."""
    clock[0] = datetime(2026, 12, 19, 23, 59, tzinfo=timezone.utc)
    other = _test_call_in_flight()
    clock[0] = datetime(2026, 12, 20, 0, 1, tzinfo=timezone.utc)
    _held_room(run, other, day=date(2026, 12, 20))
    with pytest.raises(caps.Refused) as refused:
        write(run, Mock())
    assert refused.value.kind == caps.COST_CAP


@pytest.mark.parametrize("other", [None, T - caps.STALE - timedelta(seconds=1)], ids=["free", "stale"])
def test_a_reservation_no_call_in_flight_holds_is_kept_to_midnight(run, other):
    """A reservation left by a call that crashed (K-f-1, not freed - the safe side) with no call in flight:
    the honest answer is midnight UTC."""
    worst = by_hand(built(run).size)[1]
    set_day(cost_=500 * 10_000 - worst, reserved=1)
    set_provider(call_slot_b_at=other)
    with pytest.raises(caps.Refused) as refused:
        write(run, Mock())
    assert (refused.value.kind, refused.value.headers) == (caps.COST_CAP, {"Retry-After": str(10 * 3600)})


def test_a_call_whose_worst_case_alone_passes_the_dollar_cap_is_told_so(run):
    """K-f-5 with K-f-2 (N3373): a call whose worst case is more than the whole cap fits no day - no
    Retry-After, the sentence says to raise the cap. A prompt of 60,000 bytes: 920,000 + 20 x 60,000 =
    2,120,000 millionths, over the lowest cap's 2,000,000."""
    set_provider(daily_cost_cap_cents=200)
    assert cost.worst_case(60_000, max_tokens=8000, attempts=2, fallback=True).call == 2_120_000
    for day in ((0, 0, 0), (3, 1_500_000, 0), (3, 0, 900_000)):
        set_day(*day)
        with base.SessionLocal() as db, pytest.raises(caps.Refused) as refused:
            caps.Caps(run_id=run["run"]).reserve(db, caps.Size(60_000))
        r = refused.value
        assert (r.kind, r.status, r.headers) == (caps.COST_OVER_CAP, 409, {})
        assert r.message == ("This call's worst case alone is more than the daily dollar cap, so no day can "
                             "take it - nothing was sent. Raise the cap on the AI provider screen.")
        assert day_row() == day and all_free(run)
    set_day()
    with base.SessionLocal() as db:                                  # 54,000 bytes: exactly the cap - made
        caps.Caps().reserve(db, caps.Size(54_000))
    assert day_row() == (1, 0, 2_000_000)


def test_the_draft_cap_is_told_before_the_worst_case_alone(run):
    set_provider(daily_cost_cap_cents=200)
    set_day(drafts=50)
    with base.SessionLocal() as db, pytest.raises(caps.Refused) as refused:
        caps.Caps().reserve(db, caps.Size(60_000))
    assert refused.value.kind == caps.DRAFTS_CAP


def test_a_call_whose_worst_case_reaches_the_dollar_cap_exactly_is_made(run):
    worst = by_hand(built(run).size)[1]
    set_day(cost_=500 * 10_000 - worst)
    write(run, Mock())
    assert day_row() == (1, 500 * 10_000 - worst + MEASURED, 0)


def test_the_dollar_cap_is_the_saved_one(run):
    worst = by_hand(built(run).size)[1]
    set_provider(daily_cost_cap_cents=1_000)
    set_day(cost_=1_000 * 10_000 - worst)
    write(run, Mock())                                # $10.00 a day: it fits
    set_day(cost_=1_000 * 10_000 - worst + 1)
    with pytest.raises(caps.Refused) as refused:
        write(run, Mock())
    assert refused.value.kind == caps.COST_CAP


def test_the_lowest_dollar_cap_the_form_takes_lets_one_draft_through(run):
    """K-f-2 (N3371, a change of N3106): the floor of the daily dollar cap is $2.00 - one draft's worst case
    (about $1.00 on this run's prompt, $0.92 on an empty one) fits it on an empty day, where the old floor of
    10 cents refused every draft for ever."""
    lowest = provider.BOUNDS["daily_cost_cap_cents"][0]
    assert lowest == 200
    assert by_hand(0)[1] <= by_hand(built(run).size)[1] <= lowest * 10_000
    set_provider(daily_cost_cap_cents=lowest)
    assert write(run, Mock()).outcome.status == "ready"
    assert day_row() == (1, MEASURED, 0)


def test_the_draft_cap_is_told_before_the_dollar_cap(run):
    set_day(drafts=50, cost_=500 * 10_000)
    with pytest.raises(caps.Refused) as refused:
        write(run, Mock())
    assert refused.value.kind == caps.DRAFTS_CAP


@pytest.mark.parametrize(("now", "left"), [
    (datetime(2026, 12, 19, 23, 59, 30, tzinfo=timezone.utc), 30),
    (datetime(2026, 12, 19, 23, 59, 59, 600_000, tzinfo=timezone.utc), 1),        # 0.4 s: rounded up
    (datetime(2026, 12, 20, 1, 30, tzinfo=timezone(timedelta(hours=3))), 5_400),  # 22:30 UTC on the 19th
])
def test_a_caps_retry_after_is_the_next_midnight_utc(run, clock, now, left):
    clock[0] = now
    set_day(drafts=50, day=provider.utc_day(now))
    with pytest.raises(caps.Refused) as refused:
        write(run, Mock())
    assert refused.value.retry_after == left


def test_a_timeout_then_a_success_keeps_one_attempts_worst_case_beyond_the_measured_cost(run):
    mock = Mock(timeout, message())
    stored = write(run, mock)
    assert len(mock.requests) == 2 and stored.outcome.retries_taken == 1
    attempt, _ = by_hand(built(run).size)
    assert day_row() == (1, MEASURED + attempt, 0)


def test_two_timeouts_keep_the_whole_reservation(run):
    mock = Mock(timeout)
    stored = write(run, mock)
    assert len(mock.requests) == 2 and stored.outcome.error_kind == errors.TIMEOUT
    assert day_row() == (1, by_hand(built(run).size)[1], 0)
    assert eventually(lambda: all_free(run))


@pytest.mark.parametrize("answer", [failure(500, "api_error"), failure(529, "overloaded_error"), unreachable],
                         ids=["5xx", "529", "the network"])
def test_a_call_with_no_answer_keeps_the_whole_reservation(run, answer):
    stored = write(run, Mock(answer))
    assert stored.outcome.error.keeps_reservation
    assert day_row() == (1, by_hand(built(run).size)[1], 0)


@pytest.mark.parametrize("body", [{}, {"type": "error", "error": {"type": "api_error", "message": "x"}},
                                  {**message(), "usage": None}],
                         ids=["an empty object", "an error object", "no usage"])
def test_a_200_that_is_no_message_keeps_the_whole_reservation_and_is_a_failure(run, body):
    """The final review's AI-2: each was a draft that cost $0, its reservation released, and told the breaker
    that Claude works."""
    for n in (1, 2, 3):
        stored = write(run, Mock(httpx2.Response(200, json=body)))
        assert (stored.outcome.status, stored.outcome.error_kind) == ("failed", errors.ANSWER)
        assert day_row() == (n, n * by_hand(built(run).size)[1], 0)
    with base.SessionLocal() as s:
        kinds = s.execute(select(m.AIDraft.status, m.AIDraft.error_kind, m.AIDraft.content)).all()
    assert [(status.value, *rest) for status, *rest in kinds] == [("failed", "answer", None)] * 3
    with pytest.raises(caps.Refused) as refused:
        write(run, Mock())
    assert refused.value.kind == caps.BREAKER


@pytest.mark.parametrize(("status", "type_"), [
    (400, "invalid_request_error"), (401, "authentication_error"), (402, "billing_error"),
    (403, "permission_error"), (404, "not_found_error"), (429, "rate_limit_error")])
def test_a_refusal_before_any_work_releases_the_reservation(run, status, type_):
    stored = write(run, Mock(failure(status, type_, retry=False)))
    assert stored.outcome.error is not None and not stored.outcome.error.keeps_reservation
    assert stored.outcome.retries_taken == 0
    assert day_row() == (1, 0, 0)                     # the draft counted, nothing kept
    assert eventually(lambda: all_free(run))


def test_a_refusal_after_the_sdks_retry_keeps_one_attempts_worst_case(run):
    """A 429 the SDK tried again: the first attempt may have been billed (conservative after a 429)."""
    mock = Mock(failure(429, "rate_limit_error"))
    stored = write(run, mock)
    assert len(mock.requests) == 2 and stored.outcome.retries_taken == 1
    assert day_row() == (1, by_hand(built(run).size)[0], 0)


@pytest.mark.parametrize("answer", [
    message(stop="refusal", stop_details={"type": "refusal", "category": "cyber"}),
    message(stop="max_tokens")], ids=["refused", "max_tokens"])
def test_an_answer_that_is_no_draft_is_settled_at_its_measured_cost(run, answer):
    write(run, Mock(answer))
    assert day_row() == (1, MEASURED, 0)


def test_a_rescued_draft_is_settled_over_both_of_its_iterations(run):
    usage = {"input_tokens": 1_000, "output_tokens": 500,
             "iterations": [{"type": "message", "model": OPUS, "input_tokens": 1_000, "output_tokens": 50},
                            {"type": "fallback_message", "model": "claude-opus-4-8", "input_tokens": 1_000,
                             "output_tokens": 500}]}
    write(run, Mock(message(model="claude-opus-4-8", usage=usage)))
    assert day_row() == (1, (1_000 * 4 + 50 * 20) + (1_000 * 5 + 500 * 25), 0)


def test_a_call_reserved_before_midnight_utc_settles_on_that_day(run, clock):
    clock[0] = datetime(2026, 12, 19, 23, 59, 59, 900_000, tzinfo=timezone.utc)

    def midnight_passes():
        clock[0] = datetime(2026, 12, 20, 0, 0, 5, tzinfo=timezone.utc)
    write(run, Mock(during=midnight_passes))
    assert (day_row(DAY), day_row(date(2026, 12, 20))) == ((1, MEASURED, 0), None)


def test_a_call_that_never_left_this_pc_gives_its_draft_back(run, monkeypatch):
    """Every worker busy until the call's deadline (K-d's kind `busy`, sent False): nothing was sent - it is
    no draft, and nothing is kept."""
    pool = ThreadPoolExecutor(max_workers=1)
    monkeypatch.setattr(claude, "_POOL", pool)
    release = threading.Event()
    pool.submit(release.wait, BOUND)
    mock = Mock()
    try:
        stored = write(run, mock, deadline_s=0.2)
    finally:
        release.set()
        pool.shutdown(wait=True)
    assert (stored.outcome.error_kind, mock.requests) == (errors.BUSY, [])
    assert day_row() == (0, 0, 0) and all_free(run)


def test_a_failure_of_the_code_keeps_the_whole_reservation_and_frees_its_slots(run):
    def broken(key, on_end):
        raise RuntimeError("a bug")
    b = built(run)
    with base.SessionLocal() as db, pytest.raises(RuntimeError):
        caps.guarded(db, b, run_id=run["run"], work=broken)
    assert day_row() == (1, by_hand(b.size)[1], 0) and all_free(run)
    assert breaker.is_open() is False


def test_a_failed_settle_leaves_the_reservation_kept(run, monkeypatch):
    """The settle's own transaction fails: rolled back - the worst case stays reserved for its day (the safe
    side), and the error reaches the caller."""
    def no_database(*args, **kwargs):
        raise RuntimeError("the database went away")
    monkeypatch.setattr(caps.Caps, "_settle_day", no_database)
    with pytest.raises(RuntimeError):
        write(run, Mock())
    assert day_row() == (1, 0, by_hand(built(run).size)[1]) and drafts_stored() == 0


# --- in flight (SR-08, N3128) -------------------------------------------------------------------------------
def _meanwhile(fn, *args, **kwargs):
    """`fn` in a thread of its own; its future."""
    pool = ThreadPoolExecutor(max_workers=1)
    future = pool.submit(fn, *args, **kwargs)
    pool.shutdown(wait=False)
    return future


def test_a_second_draft_of_the_same_run_during_the_first_is_refused(run):
    first = Blocked()
    writing = _meanwhile(write, run, first.mock)
    try:
        assert first.inside.wait(BOUND)
        second = Mock()
        with pytest.raises(caps.Refused) as refused:
            write(run, second)
        r = refused.value
        assert (r.kind, r.status, r.message, r.headers) == (
            caps.RUN_BUSY, 409, "A draft is being written for this run.", {})
        assert second.requests == [] and day_row()[0] == 1          # the second reserved nothing
        assert call_slots()[1] is None                                # ... and gave back the slot it took
    finally:
        first.release.set()
    assert writing.result(BOUND).outcome.status == "ready"
    assert eventually(lambda: all_free(run)) and day_row() == (1, MEASURED, 0)


def test_another_runs_draft_meanwhile_is_written(run):
    first = Blocked()
    writing = _meanwhile(write, run, first.mock)
    try:
        assert first.inside.wait(BOUND)
        assert write(run, Mock(), which="run2").outcome.status == "ready"
    finally:
        first.release.set()
    writing.result(BOUND)
    assert day_row()[0] == 2


def test_a_third_call_is_refused_and_the_test_call_counts_among_the_two(run):
    draft, tested = Blocked(), Blocked()
    writing, testing = _meanwhile(write, run, draft.mock), _meanwhile(a_test_call, tested.mock)
    try:
        assert draft.inside.wait(BOUND) and tested.inside.wait(BOUND)
        assert None not in call_slots()                               # the two: a draft and a Test call
        third = Mock()
        with pytest.raises(caps.Refused) as refused:
            write(run, third, which="run2")
        r = refused.value
        assert (r.kind, r.status, r.headers) == (caps.CALLS_BUSY, 429, {"Retry-After": "30"})
        with pytest.raises(caps.Refused) as refused_too:
            a_test_call(third)                                        # a Test call or a sample: the same
        assert refused_too.value.kind == caps.CALLS_BUSY
        assert third.requests == [] and run_slot(run, "run2") is None and day_row()[0] == 2
    finally:
        draft.release.set()
        tested.release.set()
    writing.result(BOUND)
    testing.result(BOUND)
    assert eventually(lambda: all_free(run))


@pytest.mark.parametrize("answer", [failure(401, "authentication_error"), timeout],
                         ids=["an error", "timeouts"])
def test_both_kinds_of_slot_are_freed_after_a_failed_call(run, answer):
    write(run, Mock(answer))
    assert all_free(run)          # the worker ended with its answer: both freed at the settle (K-f-3, N3370)


def test_past_the_overall_deadline_both_slots_are_held_until_the_worker_ends(run):
    """K-f-3 (N3370; N3128: "its slot is held until the worker ends"): the run's slot too - a second draft of
    the run while a timed-out first still runs is refused 409, nothing sent."""
    late = Blocked()
    stored = write(run, late.mock, deadline_s=0.3)
    try:
        assert stored.outcome.error_kind == errors.TIMEOUT
        assert (call_slots(), run_slot(run)) == ((T, None), T)        # the worker still runs: both held
        assert day_row() == (1, by_hand(built(run).size)[1], 0)       # no answer: the whole reservation kept
        second = Mock()
        with pytest.raises(caps.Refused) as refused:
            write(run, second)
        assert (refused.value.kind, refused.value.status) == (caps.RUN_BUSY, 409)
        assert second.requests == [] and day_row()[0] == 1
    finally:
        late.release.set()
    assert eventually(lambda: all_free(run))                          # ... until it ends
    assert write(run, Mock()).outcome.status == "ready"               # then the run is drafted again


def _reserved(run, **options) -> caps.Caps:
    c = caps.Caps(run_id=run["run"], **options)
    with base.SessionLocal() as db:
        c.reserve(db, built(run))
    return c


def _settle(c: caps.Caps, outcome=None) -> None:
    """A settle as caps.guarded's `_after` makes it: committed, then out of flight (N3437)."""
    with base.SessionLocal() as db:
        c.settle(db, outcome or caps.Spent(cost_micro_usd=MEASURED))
        db.commit()
    c.out_of_flight()


def test_the_worker_ending_before_the_settle_frees_both_slots_at_the_settle(run):
    c = _reserved(run)
    c.ended()
    assert call_slots() == (T, None) and run_slot(run) == T          # not settled yet: both held
    _settle(c)
    assert all_free(run) and day_row() == (1, MEASURED, 0)


def test_the_worker_ending_after_the_settle_frees_both_slots_then(run, monkeypatch):
    monkeypatch.setattr(caps, "END_WAIT_S", 0.05)
    c = _reserved(run)
    _settle(c)
    assert call_slots() == (T, None) and run_slot(run) == T          # the worker still runs: both held
    c.ended()
    assert all_free(run)


def test_the_settle_waits_a_moment_for_the_workers_end(run):
    """A call's worker ends a moment after its answer (a done-callback - K-d's within_deadline): the settle
    waits for it (END_WAIT_S), so both slots are free when the call's caller has its answer - a second draft
    of the run right after the first is never refused for a slot still held."""
    assert caps.END_WAIT_S == 1.0
    c = _reserved(run)
    later = threading.Timer(0.3, c.ended)
    later.start()
    try:
        started = time.monotonic()
        _settle(c)
        took = time.monotonic() - started
        assert all_free(run)                                          # freed in the settle's own transaction
        assert 0.25 < took < 0.8                                      # it waited for the end, and no longer
    finally:
        later.join(BOUND)


def test_the_settle_waits_no_longer_than_its_moment(run, monkeypatch):
    monkeypatch.setattr(caps, "END_WAIT_S", 0.2)
    c = _reserved(run)
    started = time.monotonic()
    _settle(c)
    assert time.monotonic() - started < BOUND and run_slot(run) == T  # the worker still runs: held
    c.ended()
    assert all_free(run)


def test_a_settle_and_an_end_said_twice_count_once(run):
    c = _reserved(run)
    _settle(c)
    _settle(c)
    c.ended()
    c.ended()
    assert day_row() == (1, MEASURED, 0) and all_free(run)


def test_a_late_end_never_frees_a_slot_another_call_took_since(run, clock):
    c = _reserved(run)
    _settle(c)
    clock[0] = T + caps.STALE + timedelta(seconds=1)                  # stale: another call takes it
    other = caps.Caps()
    with base.SessionLocal() as db:
        other.reserve(db, built(run))
    assert call_slots() == (clock[0], None)
    c.ended()                                                         # the first call's worker ends at last
    assert call_slots() == (clock[0], None)


def _left_since(run, which: str, since: datetime) -> None:
    """The slots of `which` held since `since` - as a call that crashed left them."""
    if which == "call slots":
        set_provider(call_slot_a_at=since, call_slot_b_at=since)
        return
    with base.SessionLocal() as s:
        s.execute(update(m.SimRun).where(m.SimRun.campaign_id == run["run"]).values(drafting_since=since))
        s.commit()


@pytest.mark.parametrize(("which", "kind"), [("call slots", caps.CALLS_BUSY), ("run slot", caps.RUN_BUSY)])
def test_a_slot_left_by_a_crash_is_free_after_five_minutes(run, which, kind):
    assert caps.STALE == timedelta(minutes=5)
    _left_since(run, which, T - timedelta(minutes=5))
    with pytest.raises(caps.Refused) as refused:                      # five minutes exactly: still held
        write(run, Mock())
    assert refused.value.kind == kind
    _left_since(run, which, T - timedelta(minutes=5, microseconds=1))
    assert write(run, Mock()).outcome.status == "ready"               # older than five minutes: free


@pytest.mark.parametrize(("which", "kind"), [("call slots", caps.CALLS_BUSY), ("run slot", caps.RUN_BUSY)])
def test_a_slot_whose_start_is_ahead_of_the_clock_is_free(run, which, kind):
    """The final review's SEC-2: a call cut off while the PC's clock was ahead left its slots taken for as
    long as the clock had been ahead. A minute is let: a small correction never frees a call still running."""
    assert caps.AHEAD == timedelta(minutes=1)
    _left_since(run, which, T + timedelta(minutes=1))
    with pytest.raises(caps.Refused) as refused:                      # a minute exactly: still held
        write(run, Mock())
    assert refused.value.kind == kind
    _left_since(run, which, T + timedelta(minutes=1, microseconds=1))
    assert write(run, Mock()).outcome.status == "ready"
    assert None in call_slots() and run_slot(run) is None             # taken by the call, and freed after it


def test_calls_cut_off_while_the_clock_was_a_day_ahead_block_nothing_once_it_is_right(run, clock):
    clock[0] = T + timedelta(days=1)
    _reserved(run)                                                    # the server stops while it is written
    left = caps.Caps(max_tokens=16, fallback=False)                   # ... and while a Test call runs
    with base.SessionLocal() as db:
        left.reserve(db, caps.Size(100))
    assert None not in call_slots() and run_slot(run) == clock[0]
    clock[0] = T                                                      # the clock put right
    assert write(run, Mock()).outcome.status == "ready"               # the same run, at once


def test_a_clock_corrected_by_half_a_minute_during_a_call_frees_nothing_of_it(run, clock):
    first = Blocked()
    writing = _meanwhile(write, run, first.mock)
    try:
        assert first.inside.wait(BOUND)
        clock[0] = T - timedelta(seconds=30)
        with pytest.raises(caps.Refused) as refused:
            write(run, Mock())
        assert refused.value.kind == caps.RUN_BUSY
    finally:
        first.release.set()
    assert writing.result(BOUND).outcome.status == "ready" and all_free(run)


@pytest.mark.parametrize(("since", "held"), [
    (None, False), (T, True), (T - timedelta(minutes=5), True), (T + timedelta(minutes=1), True),
    (T - timedelta(minutes=5, microseconds=1), False), (T + timedelta(minutes=1, microseconds=1), False),
    (T + timedelta(days=200), False)])
def test_whether_a_slot_is_held_as_the_two_updates_ask_it(since, held):
    assert caps.slot_held(since, T) is held


def test_a_run_gone_before_its_reservation_is_no_local_run(run):
    c = caps.Caps(run_id="no-such-run")
    with base.SessionLocal() as db, pytest.raises(prompt.NotALocalRun):
        c.reserve(db, built(run))
    assert day_row() is None and all_free(run)


def test_a_reservation_with_changes_pending_is_refused_before_anything_is_written(run):
    c = caps.Caps(run_id=run["run"])
    with base.SessionLocal() as db:
        db.add(m.AIDay(day=date(2030, 1, 1)))
        with pytest.raises(RuntimeError, match="changes pending"):
            c.reserve(db, built(run))
        db.rollback()
    assert day_row() is None and all_free(run)


# --- the switch (SR-10, N3127) ------------------------------------------------------------------------------
def test_the_switch_off_refuses_every_call_before_anything_is_read_reserved_or_sent(run, monkeypatch):
    monkeypatch.setattr(settings, "AI_DRAFTS", False)
    under_another_key(made_up_key())                 # were the key read first, it would say so instead
    mock = Mock()
    for call in (lambda: write(run, mock), lambda: a_test_call(mock)):
        with pytest.raises(caps.Refused) as refused:
            call()
        r = refused.value
        assert (r.kind, r.status, r.headers) == (caps.OFF, 503, {})
        assert "AI_DRAFTS" in r.message
    assert (mock.requests, day_row(), drafts_stored()) == ([], None, 0) and all_free(run)


def test_ai_drafts_of_refuses_a_call(run, monkeypatch, heard):
    """AI_DRAFTS=of - as a backend reads it (test_ai_drafts_switch.py): off, and kept as not known."""
    monkeypatch.setattr(settings, "AI_DRAFTS", False)
    monkeypatch.setattr(settings, "AI_DRAFTS_NOT_KNOWN", "of")
    monkeypatch.setattr(provider, "_switch_said", False)
    mock = Mock()
    with pytest.raises(caps.Refused) as refused:
        write(run, mock)
    assert refused.value.kind == caps.OFF and mock.requests == [] and day_row() is None
    assert any("AI_DRAFTS='of'" in r.getMessage() for r in heard.records)


def test_the_simulated_draft_is_written_with_the_switch_off(run, monkeypatch):
    monkeypatch.setattr(settings, "AI_DRAFTS", False)
    stored = write(run, Mock(), use="simulated")
    assert stored.outcome.provider == "simulated" and day_row() is None


# --- the key first (CP-13) ----------------------------------------------------------------------------------
def test_a_key_that_cannot_be_read_reserves_nothing_and_the_days_counts_stay_as_they_were(run):
    under_another_key(made_up_key())
    set_day(drafts=7, cost_=70_000, reserved=0)
    mock = Mock()
    for call in (lambda: write(run, mock), lambda: a_test_call(mock)):
        with pytest.raises(errors.AIError) as refused:
            call()
        assert refused.value.kind == errors.KEY_UNREADABLE
    assert (mock.requests, day_row(), drafts_stored()) == ([], (7, 70_000, 0), 0) and all_free(run)


def test_no_key_reserves_nothing(run):
    set_provider(api_key=None)
    mock = Mock()
    with pytest.raises(errors.AIError) as refused:
        write(run, mock)
    assert refused.value.kind == errors.NO_KEY and (mock.requests, day_row()) == ([], None)


# --- the breaker through the calls (TR-13) ------------------------------------------------------------------
def test_three_failed_calls_open_the_breaker_and_the_next_is_refused_until_its_five_minutes_end(run, clock):
    for _ in range(3):
        stored = write(run, Mock(failure(401, "authentication_error")))
        assert stored.outcome.error_kind == errors.AUTHENTICATION
    assert breaker.is_open()
    clock[0] = T + timedelta(minutes=2)
    mock = Mock()
    for call in (lambda: write(run, mock), lambda: a_test_call(mock)):
        with pytest.raises(caps.Refused) as refused:
            call()
        r = refused.value
        assert (r.kind, r.status, r.headers) == (caps.BREAKER, 503, {"Retry-After": "180"})
    assert mock.requests == [] and day_row() == (3, 0, 0)
    clock[0] = T + timedelta(minutes=5)
    assert write(run, Mock()).outcome.status == "ready"               # tried again - and its answer closes it
    assert breaker.is_open() is False


@pytest.mark.parametrize("ahead", [timedelta(hours=2), timedelta(days=200)], ids=["two hours", "200 days"])
def test_the_clock_put_back_never_lengthens_the_breakers_five_minutes(run, clock, monkeypatch, ahead):
    """The final review's SEC-2: opened while the PC's clock was ahead (its certificates look expired, so
    every call fails), the breaker refused every call for as long as the clock had been ahead."""
    stopwatch = [1_000.0]
    monkeypatch.setattr(breaker, "_monotonic", lambda: stopwatch[0])
    clock[0] = T + ahead
    for _ in range(3):
        write(run, Mock(unreachable))
    clock[0] = T                                                      # the clock put right, 10 s later
    stopwatch[0] += 10
    with pytest.raises(caps.Refused) as refused:
        write(run, Mock())
    assert (refused.value.kind, refused.value.headers) == (caps.BREAKER, {"Retry-After": "290"})
    stopwatch[0] += 290
    assert write(run, Mock()).outcome.status == "ready"


def test_answers_that_are_no_draft_are_not_failures(run):
    refusal = message(stop="refusal", stop_details={"type": "refusal", "category": "cyber"})
    for answer in (failure(401, "authentication_error"), failure(401, "authentication_error"), refusal,
                   failure(401, "authentication_error"), failure(401, "authentication_error")):
        write(run, Mock(answer))
    assert breaker.is_open() is False                # the refusal answered: the count started again


def test_a_kind_that_never_left_this_pc_is_neither_a_failure_nor_an_answer(run):
    def never_sent(key, on_end):
        on_end()
        raise errors.AIError(errors.BUSY)
    b = built(run)
    for _ in range(2):
        write(run, Mock(failure(401, "authentication_error")))
    for _ in range(3):
        with base.SessionLocal() as db, pytest.raises(errors.AIError):
            caps.guarded(db, b, work=never_sent)
    assert breaker.is_open() is False                # not counted ...
    write(run, Mock(failure(401, "authentication_error")))
    assert breaker.is_open() is True                 # ... and the count not started again either


# --- the entry point K7 calls (Test and Sample draft) -------------------------------------------------------
def test_a_test_call_is_counted_like_a_draft_at_its_own_worst_case(run):
    request = {"model": OPUS, "max_tokens": 16, "messages": [{"role": "user", "content": "Say OK."}]}
    seen = []
    called = a_test_call(Mock(during=lambda: seen.append(day_row())))
    size = len(json.dumps(request, ensure_ascii=False).encode("utf-8"))
    assert seen == [(1, 0, by_hand(size, max_tokens=16, fallback=False)[1])]
    assert isinstance(called, claude.Called) and day_row() == (1, MEASURED, 0)
    assert eventually(lambda: call_slots() == (None, None))


def test_a_failed_test_call_is_settled_by_its_kind_and_raised(run):
    with pytest.raises(errors.AIError) as failed:
        a_test_call(Mock(failure(529, "overloaded_error")))
    assert failed.value.kind == errors.OVERLOADED
    request = {"model": OPUS, "max_tokens": 16, "messages": [{"role": "user", "content": "Say OK."}]}
    size = len(json.dumps(request, ensure_ascii=False).encode("utf-8"))
    assert day_row() == (1, by_hand(size, max_tokens=16, fallback=False)[1], 0)
    assert eventually(lambda: call_slots() == (None, None))


def test_a_sample_draft_through_the_entry_point(run):
    b = built(run)
    mock = Mock()
    with base.SessionLocal() as db:
        outcome = caps.guarded(db, b, work=lambda key, on_end: drafting.produce(
            b, use="claude", key=key, model=OPUS, http_client=mock.http, on_end=on_end))
    assert outcome.status == "ready" and day_row() == (1, MEASURED, 0)


def test_the_entry_point_gives_the_connection_back_during_the_call(run, one_connection_pool):
    had = []

    def other_writes():
        from sqlalchemy.exc import TimeoutError as NoConnection
        try:
            with base.SessionLocal() as other:
                other.execute(text("UPDATE tenants SET name = 'Renamed meanwhile'"))
                other.commit()
            had.append(True)
        except NoConnection:
            had.append(False)
    write(run, Mock(during=other_writes))
    assert had == [True]


# --- two reservations at the edge, at once (SQLite; test_postgres.py has Postgres's) ------------------------
def at_once(makers, b) -> list:
    """Each of `makers` (a function making a Caps) reserves for `b` in a session of its own, all at the same
    moment; the Caps that reserved, or the refusal."""
    barrier = threading.Barrier(len(makers))

    def one(make):
        c = make()
        with base.SessionLocal() as db:
            barrier.wait(BOUND)
            try:
                c.reserve(db, b)
                return c
            except caps.Refused as refused:
                return refused
    with ThreadPoolExecutor(max_workers=len(makers)) as pool:
        return [f.result(BOUND * 6) for f in [pool.submit(one, make) for make in makers]]


def _kinds(results) -> list:
    return sorted("reserved" if isinstance(r, caps.Caps) else r.kind for r in results)


@pytest.mark.parametrize("edge", ["drafts", "dollars"])
def test_two_reservations_at_the_edge_one_is_refused(run, edge):
    b = built(run)
    worst = by_hand(b.size)[1]
    if edge == "drafts":
        set_day(drafts=49)
    else:
        set_day(cost_=500 * 10_000 - worst)
    results = at_once([caps.Caps, caps.Caps], b)
    # at the dollar edge the one refused sees the other in flight, holding the room (K-f-5, N3373)
    refused = caps.DRAFTS_CAP if edge == "drafts" else caps.COST_IN_FLIGHT
    assert _kinds(results) == sorted(["reserved", refused])
    assert day_row()[0] == (50 if edge == "drafts" else 1) and day_row()[2] == worst
    assert sum(slot is not None for slot in call_slots()) == 1        # the refused one's slot went back


def test_two_drafts_of_one_run_at_once_one_is_refused(run):
    results = at_once([lambda: caps.Caps(run_id=run["run"])] * 2, built(run))
    assert _kinds(results) == sorted(["reserved", caps.RUN_BUSY]) and day_row()[0] == 1


def test_three_calls_at_once_one_is_refused(run):
    results = at_once([caps.Caps] * 3, built(run))
    assert _kinds(results) == sorted(["reserved", "reserved", caps.CALLS_BUSY]) and day_row()[0] == 2


# --- what the mutation check showed was not yet held --------------------------------------------------------
@pytest.mark.parametrize(("retries", "attempts_kept"), [(3, 1), (-1, 0)])
def test_the_settle_keeps_at_most_one_attempt_for_the_retries_whatever_it_is_told(run, retries,
                                                                                    attempts_kept):
    c = _reserved(run)
    _settle(c, caps.Spent(cost_micro_usd=MEASURED, retries_taken=retries))
    assert day_row() == (1, MEASURED + attempts_kept * by_hand(built(run).size)[0], 0)


def test_a_settle_never_frees_a_run_slot_another_draft_took_since(run, clock):
    c = _reserved(run)
    c.ended()
    clock[0] = T + caps.STALE + timedelta(seconds=1)       # stale: another draft of the run takes it
    other = caps.Caps(run_id=run["run"])
    with base.SessionLocal() as db:
        other.reserve(db, built(run))
    _settle(c)
    assert run_slot(run) == clock[0]


def test_a_late_end_never_frees_a_run_slot_another_draft_took_since(run, clock, monkeypatch):
    monkeypatch.setattr(caps, "END_WAIT_S", 0.05)
    c = _reserved(run)
    _settle(c)
    clock[0] = T + caps.STALE + timedelta(seconds=1)       # stale: another draft of the run takes it
    other = caps.Caps(run_id=run["run"])
    with base.SessionLocal() as db:
        other.reserve(db, built(run))
    c.ended()                                              # the first call's worker ends at last
    assert run_slot(run) == clock[0]


def test_a_failure_of_the_code_tells_the_breaker_nothing(run):
    def broken(key, on_end):
        raise RuntimeError("a bug")
    for _ in range(2):
        write(run, Mock(failure(401, "authentication_error")))
    with base.SessionLocal() as db, pytest.raises(RuntimeError):
        caps.guarded(db, built(run), work=broken)
    write(run, Mock(failure(401, "authentication_error")))
    assert breaker.is_open() is True                 # the bug neither counted nor started the count again


def _test_call_worst(max_tokens: int = 16) -> tuple[int, int]:
    request = {"model": OPUS, "max_tokens": max_tokens, "messages": [{"role": "user", "content": "Say OK."}]}
    return by_hand(len(json.dumps(request, ensure_ascii=False).encode("utf-8")), max_tokens=max_tokens,
                   fallback=False)


def test_a_test_call_after_the_sdks_retry_keeps_one_attempts_worst_case(run):
    a_test_call(Mock(timeout, message()))
    assert day_row() == (1, MEASURED + _test_call_worst()[0], 0)


def test_a_test_call_refused_after_the_sdks_retry_keeps_one_attempts_worst_case(run):
    with pytest.raises(errors.AIError) as failed:
        a_test_call(Mock(failure(429, "rate_limit_error")))
    assert failed.value.retries_taken == 1
    assert day_row() == (1, _test_call_worst()[0], 0)


def test_a_call_is_reserved_once(run):
    c = _reserved(run)
    with base.SessionLocal() as db, pytest.raises(RuntimeError, match="reserved already"):
        c.reserve(db, built(run))
    assert day_row()[0] == 1


def test_a_refused_reservation_leaves_nothing_for_the_sessions_next_commit(run):
    """A caller that goes on with its session after a refusal (to write the simulated draft, say) commits
    none of the half-made reservation: it was rolled back."""
    set_day(drafts=50)
    with base.SessionLocal() as db:
        with pytest.raises(caps.Refused):
            caps.Caps(run_id=run["run"]).reserve(db, built(run))
        db.commit()
    assert all_free(run) and day_row() == (50, 0, 0)


# --- the fifth adversarial check (chat 70, D/c70_adv5_findings.md caps-4..6; design calls N3436, N3437) ----
# caps-4 (N3436): a call is sent only as its reservation covers it - claude.call refuses, before anything is
# sent, a request outside caps.guarded's work, a second send under one reservation, a send after its settle,
# and a request that asks for more max_tokens, a fallback or a bigger prompt than its reservation was made for
SAY_OK = {"model": OPUS, "max_tokens": 16, "messages": [{"role": "user", "content": "Say OK."}]}


def test_a_draft_reserved_for_fewer_tokens_than_it_asks_is_refused_before_it_is_sent(run):
    # D/c70_adv5_findings.md caps-4: a draft reserved as one token, no fallback, sent 8,000 max_tokens with
    # the fallback - and took the day past the dollar cap
    b = built(run)
    small = by_hand(b.size, max_tokens=1, fallback=False)[1]
    cap = 500 * 10_000
    set_day(cost_=cap - small)
    mock = Mock(message(usage={"input_tokens": 3_000, "output_tokens": 8_000}))
    with base.SessionLocal() as db, pytest.raises(claude.Unreserved):
        caps.guarded(db, b, max_tokens=1, fallback=False, work=lambda key, on_end: drafting.produce(
            b, use=drafting.CLAUDE, key=key, http_client=mock.http, on_end=on_end))
    assert mock.requests == [] and day_row() == (1, cap, 0)       # nothing sent; at the cap, not past it
    assert all_free(run)


@pytest.mark.parametrize(("max_tokens", "fallback"), [(8000, False), (7999, True)],
                         ids=["no-fallback", "fewer"])
def test_a_draft_reserved_for_no_fallback_or_fewer_tokens_is_refused(run, max_tokens, fallback):
    b, mock = built(run), Mock()
    with base.SessionLocal() as db, pytest.raises(claude.Unreserved):
        caps.guarded(db, b, max_tokens=max_tokens, fallback=fallback,
                     work=lambda key, on_end: drafting.produce(b, use=drafting.CLAUDE, key=key,
                                                               http_client=mock.http, on_end=on_end))
    assert mock.requests == []


def test_a_second_send_under_one_reservation_is_refused(run):
    mock = Mock()
    with base.SessionLocal() as db, pytest.raises(claude.Unreserved, match="second"):
        caps.guarded(db, caps.size_of(SAY_OK), max_tokens=16, fallback=False, work=lambda key, on_end: [
            claude.call(key, SAY_OK, http_client=mock.http) for _ in range(2)])
    assert len(mock.requests) == 1
    assert day_row() == (1, _test_call_worst()[1], 0)            # the first sent: its whole worst case kept


def test_a_send_after_its_settle_is_refused(run):
    mock = Mock()
    with base.SessionLocal() as db:
        later = caps.guarded(db, caps.size_of(SAY_OK), max_tokens=16, fallback=False,
                             work=lambda key, on_end: (lambda: claude.call(key, SAY_OK,
                                                                           http_client=mock.http)),
                             spent=lambda result: caps.Spent())
    with pytest.raises(claude.Unreserved):
        later()
    assert mock.requests == []


def test_a_send_outside_the_entry_point_is_refused(run):
    mock = Mock()
    with pytest.raises(claude.Unreserved):
        claude.call(run["key"], SAY_OK, http_client=mock.http)
    with pytest.raises(claude.Unreserved):
        claude.draft(run["key"], model=OPUS, system="s", user="u", schema={}, http_client=mock.http)
    assert mock.requests == []


@pytest.mark.parametrize("asked", [
    {**SAY_OK, "messages": [{"role": "user", "content": "x" * (cost.FRAMING_TOKENS + 1_000)}]},
    {**SAY_OK, "max_tokens": 17}, {**SAY_OK, "fallbacks": "default"},
    {**SAY_OK, "extra_body": {"max_tokens": 64_000}},
], ids=["a-bigger-prompt", "more-max-tokens", "a-fallback", "extra-body"])
def test_a_request_beyond_its_reservation_is_refused(run, asked):
    mock = Mock()
    with base.SessionLocal() as db, pytest.raises(claude.Unreserved):
        caps.guarded(db, caps.size_of(SAY_OK), max_tokens=16, fallback=False,
                     work=lambda key, on_end: claude.call(key, asked, http_client=mock.http))
    assert mock.requests == []


def test_a_drafts_own_request_fits_its_reservation(run):
    # N3436's bound: the request's texts and numbers within its prompt's bytes and REQUEST_OVERHEAD - a
    # draft's own request (its keys, the model's name, the beta's) within it, one byte more of prompt not
    b = built(run)
    request = claude.draft_request(model=OPUS, system=b.system, user=b.user, schema=b.schema)
    assert claude.request_bytes(request) <= b.size + claude.REQUEST_OVERHEAD
    assert claude.REQUEST_OVERHEAD == 512
    room = b.size + claude.REQUEST_OVERHEAD - claude.request_bytes(request)

    def sent(extra: int) -> bool:
        mock, padded = Mock(), {**request, "system": b.system + "x" * extra}
        with base.SessionLocal() as db:
            try:
                caps.guarded(db, b, work=lambda key, on_end: claude.call(key, padded, http_client=mock.http,
                                                                         on_end=on_end),
                             spent=lambda called: caps.Spent())
            except claude.Unreserved:
                pass
        return len(mock.requests) == 1
    assert sent(room) and not sent(room + 1)


# caps-5 (N3437): caps.LIVE is emptied for every test (conftest's autouse) - a call one test reserved and
# never settled is never in flight in the next
def test_a_call_reserved_and_never_settled_by_a_test(run):
    other = _test_call_in_flight()
    assert id(other) in caps.LIVE


def test_no_call_of_another_test_is_in_flight(run):
    assert caps.LIVE == {}                            # the test before left one


# caps-6 (N3437): a call leaves LIVE only once its settle's own write has committed (or rolled back) - so a
# reservation refused meanwhile reads the row and LIVE alike
def test_a_call_is_in_flight_until_its_settle_has_committed(run, monkeypatch):
    seen, settle = [], caps.Caps.settle

    def settled(self, db, outcome):
        settle(self, db, outcome)
        seen.append(id(self) in caps.LIVE)                       # its write not yet committed
    monkeypatch.setattr(caps.Caps, "settle", settled)
    write(run, Mock())
    assert seen == [True] and caps.LIVE == {}


def test_a_failed_settle_takes_its_call_out_of_flight_too(run, monkeypatch):
    def no_database(self, db, kept, back):
        raise RuntimeError("the database went away")
    monkeypatch.setattr(caps.Caps, "_settle_day", no_database)
    with pytest.raises(RuntimeError):
        write(run, Mock())
    assert caps.LIVE == {}


def test_a_reservation_refused_while_another_calls_settle_waits_to_write_is_told_to_try_again_soon(run):
    # D/c70_adv5_findings.md caps-6: the other call's settle took it out of LIVE before its UPDATE, which
    # then waited for this reservation's write lock - told midnight (Retry-After 36000) for room freed a
    # moment later
    worst = by_hand(built(run).size)[1]
    other = _test_call_in_flight()
    other.ended()
    set_day(drafts=1, cost_=500 * 10_000 - worst - 1_000, reserved=other.worst.call)
    writing, settling = threading.Event(), {}
    free_slots, live_reserved = caps.Caps._free_slots, caps.Caps._live_reserved

    def about_to_write(self, db):
        writing.set()                                            # the other's settle reaches its first write
        free_slots(self, db)

    def meanwhile(db, day, now):
        settling["t"] = threading.Thread(target=_settle, args=(other, caps.Spent(cost_micro_usd=0)))
        settling["t"].start()
        assert writing.wait(BOUND)
        return live_reserved(db, day, now)
    caps.Caps._free_slots, caps.Caps._live_reserved = about_to_write, staticmethod(meanwhile)
    try:
        with pytest.raises(caps.Refused) as refused:
            write(run, Mock())
    finally:
        caps.Caps._free_slots, caps.Caps._live_reserved = free_slots, staticmethod(live_reserved)
    settling["t"].join(BOUND * 6)
    assert (refused.value.kind, refused.value.headers) == (caps.COST_IN_FLIGHT, {"Retry-After": "30"})
    assert write(run, Mock()).outcome.status == "ready"            # the other settled: room again


def test_room_freed_between_the_reservations_update_and_its_read_is_told_to_try_again_soon(run):
    # N3437 (Postgres's other order, caps-6: a settle that commits between this reservation's UPDATE and its
    # read of the row - READ COMMITTED shows it at once - and leaves LIVE before the read): the room is there
    # now, so "in a minute", never midnight. Here on SQLite by freeing it on this transaction's own
    # connection.
    from sqlalchemy import event
    worst = by_hand(built(run).size)[1]
    set_day(drafts=1, cost_=500 * 10_000 - worst, reserved=1_000)
    freed = []

    def free_after_the_update(conn, cursor, statement, parameters, context, executemany):
        if "ai_days.drafts <" in statement and cursor.rowcount == 0 and not freed:
            freed.append(True)
            cursor.connection.execute("UPDATE ai_days SET reserved_micro_usd = 0")
    event.listen(base.engine, "after_cursor_execute", free_after_the_update)
    try:
        with pytest.raises(caps.Refused) as refused:
            write(run, Mock())
    finally:
        event.remove(base.engine, "after_cursor_execute", free_after_the_update)
    assert freed
    assert (refused.value.kind, refused.value.headers) == (caps.COST_IN_FLIGHT, {"Retry-After": "30"})


# --- the seventh adversarial check (chat 70, D/c70_adv7_findings.md caps-1; design call N3483) --------------
# a client is built only for the send claude.call claimed - claude._send called in a work, client.built in a
# work, a send of another request than the one claimed, a second client under one claim: claude.Unreserved,
# nothing built nor sent; the reservation kept whole (a fault of the code) and the slots freed at once
DRAFT_ASK = claude.draft_request(model=OPUS, system="s", user="u", schema={"type": "object"})


def _ask(made, request):
    with made as c:
        return c.beta.messages.create(**request)


@pytest.mark.parametrize("how", ["_send", "built", "built-with-the-works-permit"])
def test_a_send_or_a_client_built_in_the_work_itself_is_refused_before_it_is_sent(run, how):
    # D/c70_adv7_findings.md caps-1: each sent 8,000 max_tokens and the fallback under a Test call's
    # reservation (16 tokens, none), took the day past the dollar cap and held a slot until STALE
    mock = Mock(message(usage={"input_tokens": 20_000, "output_tokens": 8_000}))
    work = {"_send": lambda key, on_end: claude._send(key, DRAFT_ASK, mock.http, time.monotonic()),
            "built": lambda key, on_end: _ask(client.built(key, mock.http), DRAFT_ASK),
            "built-with-the-works-permit": lambda key, on_end: _ask(
                client.built(key, mock.http, permit=claude._PERMIT.get()), DRAFT_ASK)}[how]
    with base.SessionLocal() as db, pytest.raises(claude.Unreserved):
        caps.guarded(db, caps.size_of(SAY_OK), max_tokens=16, fallback=False, work=work)
    assert mock.requests == []
    assert day_row() == (1, _test_call_worst()[1], 0) and all_free(run)


def test_a_send_of_another_request_than_the_one_claimed_is_refused(run):
    mock = Mock()

    def work(key, on_end):
        permit = claude._claim(SAY_OK)                       # the Test call's request, as reserved
        return claude._send(key, DRAFT_ASK, mock.http, time.monotonic(), permit)
    with base.SessionLocal() as db, pytest.raises(claude.Unreserved):
        caps.guarded(db, caps.size_of(SAY_OK), max_tokens=16, fallback=False, work=work)
    assert mock.requests == []


def test_a_second_client_under_one_claim_is_refused(run):
    mock, sent = Mock(), []

    def work(key, on_end):
        permit = claude._claim(SAY_OK)
        sent.append(claude._send(key, SAY_OK, mock.http, time.monotonic(), permit))
        return claude._send(key, SAY_OK, mock.http, time.monotonic(), permit)
    with base.SessionLocal() as db, pytest.raises(claude.Unreserved):
        caps.guarded(db, caps.size_of(SAY_OK), max_tokens=16, fallback=False, work=work)
    assert len(sent) == 1 and len(mock.requests) == 1


def test_a_client_built_outside_any_call_is_refused(run):
    mock = Mock()
    with pytest.raises(claude.Unreserved):
        _ask(client.built(run["key"], mock.http), SAY_OK)
    assert mock.requests == []


def test_a_call_outside_the_entry_point_is_refused_at_its_claim_before_the_pool(run):
    # N3436's refusal stays the first, at the claim in the caller's thread - nothing goes to the pool and the
    # call's on_end never runs; N3483's refusal of an unclaimed send in the worker is the second line (RUN 1's
    # survivor "N3436 no permit needed")
    ended, mock = [], Mock()
    with pytest.raises(claude.Unreserved, match="outside the caps' one entry point"):
        claude.call(run["key"], SAY_OK, http_client=mock.http, on_end=lambda: ended.append(True))
    assert ended == [] and mock.requests == []


def test_claude_call_builds_its_one_client_in_the_pools_worker(run):
    # the real path: the permit claimed in the caller's thread travels to the worker (which has no context
    # of its own) with its send - one client, one request, the Test call answered
    mock = Mock()
    called = a_test_call(mock)
    assert len(mock.requests) == 1 and called.message.stop_reason == "end_turn"
