"""The local runs' request and answer shapes (Phase 9c, area R - PLAN_PHASE9C_BUILD.md section 7; BD-03).

Area R's own module (2.3: no new model goes into schemas.py). Each answer is written as the plan writes it,
so the console's shape checks (simApi.js, R10) code against the plan: `Run` (RunOut), its list row
(RunRowOut), the run form's context (ContextOut) and `Message` (MessageOut). The send's body is SendIn. A
refusal is ErrorOut ({detail: a sentence}) - or FastAPI's own 422 for a body of the wrong shape, which never
echoes what was sent (main.py's handler).
"""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

# decision 47 (1): a local run is the landing page with its form, or the click alone - no tracked file and no
# chatbot is built for one, and never "mixed"
LOCAL_VECTORS = ("credential_harvest", "link_only")
NOT_A_LOCAL_VECTOR = ("a local run takes credential_harvest (the landing page and its form) or link_only "
                      "(the click alone) - no tracked file or chatbot is built for one")


class RunCreate(BaseModel):
    """POST .../sim/runs: a name, the tier (1-3), the vector, and the audience - one department or picked
    people, one of the two. Strict numbers: "2", 2.5 and true are not a tier."""
    name: str = Field(min_length=1, max_length=200)
    tier: Annotated[int, Field(strict=True, ge=1, le=3)]
    vector: str
    department: Optional[str] = Field(default=None, min_length=1, max_length=120)
    employee_ids: Optional[list[Annotated[str, Field(min_length=1, max_length=36)]]] = Field(
        default=None, min_length=1)

    @field_validator("name")
    @classmethod
    def _named(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("a run needs a name")
        return v

    @field_validator("vector")
    @classmethod
    def _local_vector(cls, v: str) -> str:
        if v not in LOCAL_VECTORS:
            raise ValueError(NOT_A_LOCAL_VECTOR)
        return v

    @field_validator("employee_ids")
    @classmethod
    def _each_once(cls, v: Optional[list[str]]) -> Optional[list[str]]:
        if v is not None and len(set(v)) != len(v):
            raise ValueError("each person is picked once")
        return v

    @model_validator(mode="after")
    def _one_audience(self) -> "RunCreate":
        if (self.department is None) == (self.employee_ids is None):
            raise ValueError("a run's audience is one department or picked people (employee_ids) - give "
                             "one of the two")
        return self


class SendIn(BaseModel):
    """POST .../sim/runs/{id}/send: the "authorised" tick, as a GoPhish launch asks it (decision 42 (1)) - a
    strict true or false: "true", 1 and null are not a tick."""
    authorized: Annotated[bool, Field(strict=True)]


class RunPersonOut(BaseModel):
    """One person of a run: who, their department now, and the tier their message is written at (the run's,
    through the Tier-3 fallback - recipients.effective_tier)."""
    employee_id: str
    full_name: str
    department: str
    effective_tier: int


class DraftOut(BaseModel):
    """A draft's gated fields - the plan's 5.6 `Draft` (K7's sample answer has the same; R2 may take K's own
    class once it has landed: the same fields). `red_flags` empty when none were given."""
    subject: str
    sender_role: str
    greeting: str
    paragraphs: list[str]
    button_label: str
    sign_off: str
    red_flags: list[str]


class DraftRowOut(BaseModel):
    """One draft of a run (R2): the plan's `DraftRow`."""
    id: str
    kind: str
    tier: int
    provider: str
    status: str
    model_asked: Optional[str] = None
    model_served: Optional[str] = None
    cost_micro_usd: int
    elapsed_ms: Optional[int] = None
    stop_reason: Optional[str] = None
    refusal_category: Optional[str] = None
    error_kind: Optional[str] = None
    content: Optional[DraftOut] = None
    kept_from_at: Optional[datetime] = None
    created_at: datetime
    created_by: str
    approved_at: Optional[datetime] = None
    approved_by: Optional[str] = None


class KeptOut(BaseModel):
    """An earlier approved Claude draft of the organisation on offer for the run (decision 34, N3118; R2)."""
    id: str
    kind: str
    approved_at: datetime


class RunOut(BaseModel):
    """The plan's `Run`: the campaign's name, tier, vector and status; the sim_runs row's department, who and
    when; its people; its drafts, the oldest first, and the kept drafts on offer (empty until R2). Never a
    rid: the rid is the traced link's, shown only in a sent message's link (R3)."""
    id: str
    name: str
    tier: int
    vector: str
    status: str
    department: Optional[str] = None
    people: list[RunPersonOut]
    created_at: datetime
    created_by: str
    sent_at: Optional[datetime] = None
    sent_by: Optional[str] = None
    halted_at: Optional[datetime] = None
    halted_by: Optional[str] = None
    completed_at: Optional[datetime] = None
    completed_by: Optional[str] = None
    drafting_since: Optional[datetime] = None
    drafts: list[DraftRowOut]
    kept: list[KeptOut]


class RunRowOut(BaseModel):
    """One run of the organisation's list: the campaign's name, tier, vector and status, how many people it
    has, and when it was made and sent."""
    id: str
    name: str
    tier: int
    vector: str
    status: str
    people: int
    created_at: datetime
    sent_at: Optional[datetime] = None


class MessageBodyOut(BaseModel):
    """A message's body in our frame (R3): the greeting with the person's first name, then the draft's
    paragraphs, button label and sign-off - plain text, drawn by the inbox as text, never as HTML."""
    greeting: str
    paragraphs: list[str]
    button_label: str
    sign_off: str


class MessageOut(BaseModel):
    """The plan's `Message` - one person's message of a run as the demo inbox shows it (R3): who it is for,
    our frame's From line, subject and body, and its link, made on read from the landing base and the
    person's target's rid - the only link it has; null when the target has no rid (N3214: the plan's `link:
    text` became `text?`). `simulated`: the simulated provider wrote its draft
    ("Simulated - not written by Claude"); `kept_from_at`: its draft was kept from an earlier run's
    (decision 34). `opened_at`, `reported_at`: the inbox's open and report, null until R8."""
    id: str
    employee_id: str
    full_name: str
    sender_name: str
    sender_address: str
    subject: str
    body: MessageBodyOut
    link: Optional[str]
    simulated: bool
    kept_from_at: Optional[datetime] = None
    sent_at: datetime
    opened_at: Optional[datetime] = None
    reported_at: Optional[datetime] = None


class ContextProfileOut(BaseModel):
    """The organisation's newest company profile, as much of it as the run's form shows (and K5's prompt
    reads) - never its key_contacts."""
    org_name: str
    industry: str
    locale: str
    sending_domain: str


class ContextEventOut(BaseModel):
    """One of the organisation's events a draft may use (R2 picks them): its title and date."""
    id: str
    title: str
    event_date: Optional[datetime] = None


class ContextOut(BaseModel):
    """What the run's form needs (GET .../sim/context - BD-16, TR-02): whether the organisation is ticked,
    its newest profile (null: none), its events."""
    ticked: bool
    profile: Optional[ContextProfileOut] = None
    events: list[ContextEventOut]
