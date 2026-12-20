"""The AI provider's API shapes (Phase 9c, area K - PLAN_PHASE9C_BUILD.md 5.3 and 5.6; BD-03): the answers
exactly as the plan writes them, so the console's view (K8) codes against them. Kept here, beside schemas.py,
which takes no new models (2.3); every refusal is the house's ErrorOut - or, where a code is typed,
ErrorOrStepRefused - and a route's `responses=` come from the house's refusals() (all three re-exported for
the area's routes). The sample's `Draft` is the local runs' own DraftOut (sim_schemas.py - the plan's 5.6
`Draft`, one shape for both): imported, never copied.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.ai import provider
from app.api.schemas import ErrorOrStepRefused, ErrorOut, refusals
from app.api.sim_schemas import DraftOut

__all__ = ["AIKeyRemoveIn", "AIKeyTestIn", "AIKeyTestOut", "AIModelOut", "AIProviderIn", "AIProviderOut",
           "AISampleIn", "AISampleOut", "AIUsageOut", "DraftOut", "ErrorOrStepRefused", "ErrorOut",
           "LastTestOut", "TickedOut", "TodayOut", "refusals"]

_OFFERED = tuple(model for model, _ in provider.MODELS)


def _cap(name: str):
    low, high = provider.BOUNDS[name]
    return Field(ge=low, le=high, strict=True)        # a whole number: no "5", no 5.5, no true


class AIProviderIn(BaseModel):
    """One save of the AI provider's form: the model (one of those offered), the three caps (N3106's
    bounds), the organisations allowed (each one that exists, listed once) and, optionally, a new key - null
    or empty keeps the key there is. `code`: the code the saver's authenticator shows now - needed when the
    save holds a new key or changes the organisations allowed (decision 45 (1), N3105), and then used up;
    otherwise neither checked nor used. The key's form is checked by the route, never here: each refusal is
    a sentence of its own, never quoting the key."""
    model: str = Field(max_length=64)
    per_run_cap: int = _cap("per_run_cap")
    daily_draft_cap: int = _cap("daily_draft_cap")
    daily_cost_cap_cents: int = _cap("daily_cost_cap_cents")
    tenant_ids: list[Annotated[str, Field(min_length=1, max_length=36)]] = Field(
        max_length=provider.TICKED_MAX)
    key: Optional[str] = None
    code: Optional[str] = Field(default=None, max_length=64)

    @field_validator("model")
    @classmethod
    def _offered(cls, v: str) -> str:
        if v not in _OFFERED:
            raise ValueError(f"not a model this server offers ({' or '.join(_OFFERED)})")
        return v

    @field_validator("tenant_ids")
    @classmethod
    def _once(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("an organisation is listed twice")
        return v


class AIKeyRemoveIn(BaseModel):
    """The key's removal: the code the remover's authenticator shows now (decision 45 (1))."""
    code: str = Field(min_length=1, max_length=64)


class AIModelOut(BaseModel):
    """A model the super administrator may choose (decision 6): its API id and its name."""
    id: str
    name: str


class TickedOut(BaseModel):
    """An organisation allowed to draft with Claude (decision 5)."""
    id: str
    name: str


class LastTestOut(BaseModel):
    """The last Test call (K7): when, whether Claude answered, how long it took, with which model, and a
    status word - never the key or the API's text."""
    at: datetime
    ok: bool
    ms: int
    model: str
    status: str


class TodayOut(BaseModel):
    """Today's counts (the UTC day - N3108): the drafts counted (Test calls and sample drafts too), the
    settled cost and the worst cases reserved for calls in flight, in millionths of a US dollar."""
    day: date
    drafts: int
    cost_micro_usd: int
    reserved_micro_usd: int


class AIProviderOut(BaseModel):
    """The install's AI provider as its screen shows it. Never the key, nor any part of it: `key_set` only,
    read without decrypting, with when and by whom. Every field is always sent; `?` ones may be null: no
    key, no Test yet, no save yet."""
    provider: str
    key_set: bool
    key_set_at: Optional[datetime]
    key_set_by: Optional[str]
    model: str
    models: list[AIModelOut]
    per_run_cap: int
    daily_draft_cap: int
    daily_cost_cap_cents: int
    ticked: list[TickedOut]
    last_test: Optional[LastTestOut]
    today: TodayOut
    drafts_off: bool
    breaker_open: bool
    updated_at: Optional[datetime]
    updated_by: Optional[str]


# --- K7: the Test call and the sample draft (PLAN_PHASE9C_BUILD.md 5.6) -------------------------------------
class AIKeyTestIn(BaseModel):
    """The Test call's body: `{}` - nothing to choose: the saved model is what is tested."""
    model_config = ConfigDict(extra="forbid")


class AIKeyTestOut(BaseModel):
    """A Test call that reached Anthropic: whether Claude answered (any 200 answer), how long the call took,
    the model asked and the status word - "ok", or the failure's kind (errors.py: authentication,
    overloaded, timeout, ...) - never the key or the API's text."""
    ok: bool
    ms: int
    model: str
    status: str


class AISampleIn(BaseModel):
    """The sample draft's body: the model (one of those offered; none - the saved one) and `use` - "claude"
    (the default) or "simulated", the simulated provider offered in Claude's place (N3376: never used
    silently - asked for by name)."""
    model_config = ConfigDict(extra="forbid")
    model: Optional[str] = Field(default=None, max_length=64)
    use: Literal["claude", "simulated"] = "claude"

    @field_validator("model")
    @classmethod
    def _offered(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in _OFFERED:
            raise ValueError(f"not a model this server offers ({' or '.join(_OFFERED)})")
        return v


class AIUsageOut(BaseModel):
    """One attempt of a call, as `usage.iterations` reports it: its type (message, fallback_message, ...),
    the model it ran on and its tokens."""
    type: str
    model: str
    input_tokens: int
    output_tokens: int


class AISampleOut(BaseModel):
    """A sample draft (decision 38's smoke call, N3104): who wrote it (`provider` anthropic or simulated), the
    model asked and the one that served, the gated draft (none when Claude's was not ready), the usage per
    attempt, the estimated cost in millionths of a US dollar, the time, the stop reason, the refusal's
    category and the failure's kind. `label`: "Simulated - not written by Claude" when the simulated provider
    wrote it, else null (N3376 - a field beside the plan's 5.6 shape). `model_asked` is null when the
    simulated provider wrote it - it is asked no model (K-g-4, N3376 amended; 5.6's `text`, null beside it).
    Every field is always sent; the `?` ones of 5.6 may be null."""
    provider: str
    model_asked: Optional[str]
    model_served: Optional[str]
    draft: Optional[DraftOut]
    usage: list[AIUsageOut]
    cost_micro_usd: int
    ms: int
    stop_reason: Optional[str]
    refusal_category: Optional[str]
    error_kind: Optional[str]
    label: Optional[str]
