"""The local runs' request and answer shapes (Phase 9c, area R - PLAN_PHASE9C_BUILD.md section 7; BD-03).

Area R's own module (2.3: no new model goes into schemas.py). Each answer is written as the plan writes it,
so the console's shape checks (simApi.js, R10) code against the plan: `Run` (RunOut), its list row
(RunRowOut), the run form's context (ContextOut), `Message` (MessageOut) and the trace (TraceOut). The send's
body is SendIn, the open's and the report's NothingIn. A refusal is ErrorOut ({detail: a sentence}) - or
FastAPI's own 422 for a body of the wrong shape, which never echoes what was sent (main.py's handler).
"""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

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


AN_ID = Annotated[str, Field(min_length=1, max_length=36)]


class DraftIn(BaseModel):
    """POST .../sim/runs/{id}/draft (R2): who writes it - `use` "claude" (the default), "simulated" (the
    labelled simulated draft) or "kept" (a copy of one of the organisation's earlier approved Claude drafts on
    offer - `draft` its id; decision 34, N3118); `events` - the organisation's events this draft uses
    (omitted: all of them, the newest first, at most ten - more chosen is refused with a sentence; a kept
    draft keeps its own, so none is given with it); `kind` - which of the run's drafts (design call N3461:
    omitted, every kind the run needs now - its own, and in a Tier 3 run the Tier 2 draft for its people with
    no manager on file; a kept draft is of its own kind). Nothing else: a field not named here is refused, so
    a misspelt `events` never means "all of them"."""
    model_config = ConfigDict(extra="forbid")
    use: Literal["claude", "simulated", "kept"] = "claude"
    events: Optional[list[AN_ID]] = None
    draft: Optional[AN_ID] = None
    kind: Optional[Literal["main", "tier2_fallback"]] = None

    @model_validator(mode="after")
    def _kept_names_its_draft(self) -> "DraftIn":
        if (self.use == "kept") != (self.draft is not None):
            raise ValueError("a kept draft is named by its id (`draft`) - with use \"kept\", and only then")
        if self.use == "kept" and (self.events is not None or self.kind is not None):
            raise ValueError("a kept draft keeps its own events and kind - give neither with it")
        return self


class ApproveIn(BaseModel):
    """POST .../sim/runs/{id}/approve (R2): the one draft approved - its id (SR-04)."""
    model_config = ConfigDict(extra="forbid")
    draft: AN_ID


class SendIn(BaseModel):
    """POST .../sim/runs/{id}/send: the "authorised" tick, as a GoPhish launch asks it (decision 42 (1)) - a
    strict true or false: "true", 1 and null are not a tick. `drafts` - the approved drafts the sender's
    page showed, by id: the newest of each kind the run's people are sent now (those with a preview). A send
    that would take any other is refused, so another manager's draft approved meanwhile is never sent unseen
    (design call N3580); omitted - a client older than the field - it is not asked. Nothing else: a field
    not named here is refused, so a misspelt `drafts` never means "not asked"."""
    model_config = ConfigDict(extra="forbid")
    authorized: Annotated[bool, Field(strict=True)]
    drafts: Optional[list[AN_ID]] = None


class NothingIn(BaseModel):
    """POST .../messages/{id}/open and .../report (R8): `{}` - the address says it all. A field is refused."""
    model_config = ConfigDict(extra="forbid")


class RunPersonOut(BaseModel):
    """One person of a run: who, their department now, and the tier their message is written at (the run's,
    through the Tier-3 fallback - recipients.effective_tier): by their manager on file now while the run is
    not sent (design call N3624), as it was sent after."""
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


class MessageBodyOut(BaseModel):
    """A message's body in our frame (R3): the greeting with the person's first name, then the draft's
    paragraphs, button label and sign-off - plain text, drawn by the inbox as text, never as HTML."""
    greeting: str
    paragraphs: list[str]
    button_label: str
    sign_off: str


class PreviewOut(BaseModel):
    """A draft in our frame as one person of the run will receive it (R2: "the approval shows the draft in our
    frame as one person of the run will receive it"; frame(), design call N3463): whom it is for - the first
    by name of the run's people this kind is for at the send, by their effective tier now -, our frame's From
    line, the subject and the body with their first name. No link: a person's link is made only in a sent
    message (the messages read is the one answer that carries a rid)."""
    full_name: str
    sender_name: str
    sender_address: str
    subject: str
    body: MessageBodyOut


class DraftRowOut(BaseModel):
    """One draft of a run (R2): the plan's `DraftRow`, and two more (design calls N3462, N3463 - told to
    R10-a): `rescued` - a fallback model served it (Claude's server-side fallback: the model asked declined
    and the one in `model_served` wrote it; kept in the stored usage, each attempt's type) - and `preview` -
    the draft in our frame as one person of the run will receive it, while the run is not sent (null for a
    draft with no content, and when nobody of the run is sent its kind now)."""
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
    rescued: bool
    preview: Optional[PreviewOut] = None


class KeptOut(BaseModel):
    """An earlier approved Claude draft of the organisation on offer for the run (decision 34, N3118; R2): one
    written for the run's tier and vector, of a kind the run takes - copied by POST .../draft {use: "kept",
    draft: id}."""
    id: str
    kind: str
    approved_at: datetime


class RunOut(BaseModel):
    """The plan's `Run`: the campaign's name, tier, vector and status; the sim_runs row's department, who and
    when; its people; its drafts, the oldest first, and the kept drafts on offer, the newest first. Never a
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


class MessageOut(BaseModel):
    """The plan's `Message` - one person's message of a run as the demo inbox shows it (R3): who it is for,
    our frame's From line, subject and body, and its link, made on read from the landing base and the
    person's target's rid - the only link it has; null when the target has no rid (N3214: the plan's `link:
    text` became `text?`). `simulated`: the simulated provider wrote its draft
    ("Simulated - not written by Claude"); `kept_from_at`: its draft was kept from an earlier run's
    (decision 34). `opened_at`, `reported_at`: when the inbox's Open and Report first recorded the person's
    "opened" and "reported" (R8) - null: not yet."""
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


class TracePersonOut(BaseModel):
    """One person of a run's live trace (R9): when each signal first came - null: not yet -, the longest stay
    on the landing page in whole seconds (rounded up; null: none told yet), and the compromise depth (points)
    and penetration ratio (0 to 1, of what the run's vector can reach) of the events so far, as the engine
    scores them. `typed_at`: typed without sending the form, as it was first told - it stays when the form is
    then sent, and scores nothing from there."""
    employee_id: str
    full_name: str
    sent_at: Optional[datetime] = None
    opened_at: Optional[datetime] = None
    clicked_at: Optional[datetime] = None
    longest_stay_s: Optional[int] = None
    field_focus_at: Optional[datetime] = None
    typed_at: Optional[datetime] = None
    submitted_at: Optional[datetime] = None
    reported_at: Optional[datetime] = None
    compromise_depth: float
    penetration_ratio: float


class TraceOut(BaseModel):
    """GET .../runs/{id}/trace (R9; N3121): the run's people, by name. `status`: the run's, read before its
    events - polled while it is "running"; `as_of`: when this was read."""
    run_id: str
    status: str
    as_of: datetime
    people: list[TracePersonOut]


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
    its newest profile (null: none), its events, and the people a run may have now (`per_run_cap`: what the
    create holds it to - design call N3581)."""
    ticked: bool
    profile: Optional[ContextProfileOut] = None
    events: list[ContextEventOut]
    per_run_cap: int
