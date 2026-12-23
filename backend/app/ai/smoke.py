"""The AI provider's two smoke calls - its Test call and its sample draft (Phase 9c, K7 -
PLAN_PHASE9C_BUILD.md 5.6; decision 38, N3104; design calls N3375, N3376). What they send; the routes
(api/routes_ai_provider.py) make them through the caps' one entry point (caps.guarded).

`key_test_request(model)`: the Test call's request - one tiny Messages call: the saved model, TEST_MAX_TOKENS
max_tokens and one user message, NOTHING else (no system prompt, no beta, no fallback, no thinking setting -
Claude Opus 5.5 and both 5.6 models always think, and `disabled` is a 400: the answer may well stop at
max_tokens, and any 200 answer passes). Sent by claude.call, so under the overall deadline and with the
SDK's one retry - never again by the route.

`SAMPLE`: the sample draft's FIXED made-up context, in this code - a fictional organisation and one event of
its, the run's department, Tier 2 and credential_harvest (a local run's commonest pair). No real brand,
person, address or number: every text passes the output gate's cleaning unchanged, and the event has no date
(a date's digits are a number the gate would strip; a run's real draft sends its events' days). Nothing of any
organisation of the install is read. `sample_prompt()`: prompt.build(SAMPLE) - the request the client's own
draft code sends (claude.draft: the answer's schema, effort low, the fallback), with the model chosen.
"""
from __future__ import annotations

from app.ai import prompt

TEST_MAX_TOKENS = 16                  # "a few max_tokens" (5.6): a handful of output tokens' worth of cost
TEST_ASKED = "Reply with the single word OK."
OK = "ok"                             # the Test's status word when Claude answered (else the failure's kind)


def key_test_request(model: str) -> dict:
    """The Test call's request, as claude.call takes it."""
    return {"model": model, "max_tokens": TEST_MAX_TOKENS,
            "messages": [{"role": "user", "content": TEST_ASKED}]}


SAMPLE_EVENT = prompt.Event(
    id="sample-event",
    title="Move to a new staff portal",
    description="Next month the staff portal moves to a new system, and everyone signs in to it again once.",
    tags=("staff portal", "change"),
    day=None)

SAMPLE = prompt.Context(
    org_name="Example Training Organisation",
    industry="Logistics",
    language="en",
    tier=2,
    vector="credential_harvest",
    department="Finance",
    events=(SAMPLE_EVENT,))


def sample_prompt() -> prompt.Prompt:
    """The sample draft's request: the fixed context as a draft's prompt is built."""
    return prompt.build(SAMPLE)
