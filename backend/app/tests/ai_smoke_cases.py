"""What the tests of the AI provider's Test call and sample draft share (Phase 9c, K7 - PLAN_PHASE9C_BUILD.md
5.6): the install (ai_provider_cases' accounts, its own ENCRYPTION_KEY, the route's clock), Claude's answers
from the tests' mock HTTP client, AI_DRAFTS on, the caps' clock on the route's, the route's stopwatch, a key
saved, and the day's counts.

No request leaves this PC: the client factory's HTTP client (client.new_http_client) is the tests' mock (K2's
guard - eval/claude_guard.mock_http_client), a fresh one for each call, as the factory builds one per call
and closes it after. Every key is a made-up value of the right form built in the test.
"""
from __future__ import annotations

import itertools
import json
from datetime import date, datetime

import httpx2
import pytest
from sqlalchemy import select, text, update

import app.db.base as base
from app.ai import caps, client
from app.api import routes_ai_provider as route
from app.config import settings
from app.db import models as m
from app.tests.ai_provider_cases import NOW, SONNET, made_up_key, saved_row
from eval import claude_guard

DAY = date(2026, 12, 19)                        # NOW's UTC day
STARTED, TOOK_S = 100.0, 0.8125                 # the stopwatch: every call takes 812.5 ms (exact in binary)
MS = 812
ANSWER = {"subject": "Your staff portal password expires on Friday", "sender_role": "IT Service Desk",
          "greeting": "Hello,", "paragraphs": ["Our records show that your password expires this week."],
          "button_label": "Keep my access", "sign_off": "Thank you, IT Service Desk"}
USAGE = {"input_tokens": 1_000, "output_tokens": 500}
MEASURED = {"claude-opus-5-5": 1_000 * 4 + 500 * 20, "claude-sonnet-5-5": 1_000 * 2 + 500 * 10,
            "claude-opus-5-6": 1_000 * 4 + 500 * 20, "claude-sonnet-5-6": 1_000 * 2 + 500 * 10}


def message(*, stop="end_turn", model=SONNET, usage=None, stop_details=None, content=None) -> dict:
    """The API's answer as JSON: by default a draft of ANSWER, ended, at USAGE."""
    body = json.dumps(ANSWER if content is None else content)
    return {"id": "msg_test", "type": "message", "role": "assistant", "model": model,
            "content": [{"type": "text", "text": body}], "stop_reason": stop, "stop_sequence": None,
            "stop_details": stop_details, "usage": usage or dict(USAGE)}


def failure(status: int, type_: str, *, retry: bool = True) -> httpx2.Response:
    """The API's error answer; `retry` False: the SDK is told not to try again (x-should-retry)."""
    headers = {"retry-after-ms": "1"} if retry else {"x-should-retry": "false"}
    return httpx2.Response(status, json={"type": "error", "error": {"type": type_, "message": "x"}},
                           headers=headers)


def timeout(request):
    raise httpx2.ReadTimeout("timed out", request=request)


class Answers:
    """Claude as the tests' mock HTTP client: each request answered in turn from `answers` (a message's JSON,
    an httpx2.Response or a function of the request; the last one again after the end); `during` runs first,
    inside the call. `requests`: every request sent; `bodies`: their JSON."""

    def __init__(self, *answers, during=None):
        self.answers = list(answers) or [message()]
        self.during = during
        self.requests: list[httpx2.Request] = []

    def handle(self, request):
        self.requests.append(request)
        if self.during is not None:
            self.during()
        answer = self.answers[min(len(self.requests), len(self.answers)) - 1]
        if callable(answer):
            answer = answer(request)
        return answer if isinstance(answer, httpx2.Response) else httpx2.Response(200, json=answer)

    def http(self):
        return claude_guard.mock_http_client(self.handle)

    @property
    def bodies(self) -> list[dict]:
        return [json.loads(r.content) for r in self.requests]


@pytest.fixture
def claude(monkeypatch):
    """Claude's answers for the routes' calls: set `claude.answers` (and `during`) in the test. AI_DRAFTS on
    (the suite's own is off - K2), the caps' clock on the route's NOW."""
    answers = Answers()
    monkeypatch.setattr(client, "new_http_client", answers.http)
    monkeypatch.setattr(settings, "AI_DRAFTS", True)
    monkeypatch.setattr(settings, "AI_DRAFTS_NOT_KNOWN", None)
    return answers


@pytest.fixture
def same_clock(clock, monkeypatch):
    """The caps' clock (caps._now) is the route's (ai_provider_cases' clock)."""
    monkeypatch.setattr(caps, "_now", lambda: clock[0])
    return clock


@pytest.fixture
def stopwatch(monkeypatch):
    """The route's stopwatch (route._monotonic): each reading TOOK_S after the last - so every call it times
    takes TOOK_S, whatever a refused request read before (13/16 of a second steps: exact in binary)."""
    ticks = itertools.count()
    monkeypatch.setattr(route, "_monotonic", lambda: STARTED + next(ticks) * TOOK_S)


@pytest.fixture
def keyed(install, same_clock, stopwatch, claude):
    """The install with a key saved (Claude Sonnet 5.5 the model, the caps at a new row's)."""
    key = made_up_key()
    saved_row(api_key=key)
    return {**install, "key": key}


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


def last_test() -> tuple:
    """The last Test as stored: (at, ok, ms, model, detail)."""
    p = m.AIProvider
    with base.SessionLocal() as s:
        return tuple(s.execute(select(p.last_test_at, p.last_test_ok, p.last_test_ms, p.last_test_model,
                                      p.last_test_detail).where(p.id == m.AI_PROVIDER_ROW)).one())


def call_slots() -> tuple:
    with base.SessionLocal() as s:
        return tuple(s.execute(select(m.AIProvider.call_slot_a_at, m.AIProvider.call_slot_b_at)).one())


def drafts_stored() -> int:
    with base.SessionLocal() as s:
        return s.execute(text("SELECT count(*) FROM ai_drafts")).scalar()


def worst(size: int, *, max_tokens: int, fallback: bool) -> int:
    """A call's worst case by hand (K6, N3341): the table's highest rates, $5 in and $25 out per million
    tokens; the prompt's bytes plus 2,000 tokens of framing; the fallback's run on the same request holding
    the declined partial too; two attempts."""
    prompt_tokens = size + 2_000
    first = max_tokens * 25 + prompt_tokens * 5
    rescue = max_tokens * 25 + (prompt_tokens + max_tokens) * 5 if fallback else 0
    return 2 * (first + rescue)


def at(value: str) -> datetime:
    return datetime.fromisoformat(value)


__all__ = ["ANSWER", "Answers", "DAY", "MEASURED", "MS", "NOW", "USAGE", "at", "call_slots", "claude",
           "day_row", "drafts_stored", "failure", "keyed", "last_test", "message", "same_clock", "set_day",
           "set_provider", "stopwatch", "timeout", "worst"]
