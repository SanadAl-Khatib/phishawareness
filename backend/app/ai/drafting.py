"""A local run's draft, made and stored - with no transaction open during the call (Phase 9c, K5 -
PLAN_PHASE9C_BUILD.md 5.4's "no transaction during the call"; the gate's 3.2 and 4.2; TR-18, CP-13, SR-03,
N3128; K6's caps - 5.5).

`write(db, tenant_id=, campaign_id=, actor=, kind=, use=, event_ids=, spend=, then=) -> Stored`, in this order
(N3337):

1. the run's context read (prompt.context_for_run: the run, the tick, the newest profile, the events - each
   refused there) and the request built (prompt.build);
2. for Claude, the model saved, then the call through the caps' ONE entry point, caps.guarded (K6): the
   switch AI_DRAFTS, the key (client.key_for_call - BEFORE any reservation, so a key that cannot be read, or
   none, reserves, sends and stores nothing: CP-13, its AIError goes to the caller), the breaker, the caps'
   reservation and the slots in their own short transaction (`spend.reserve(db, built)`, committed), then
   `give_back(db)` (db/base.py) - no connection is held and no transaction stays open while the call runs;
   then the call (`produce`), under claude.py's overall deadline - `spend.ended`, the slot's release, runs
   when the call's worker ends (claude.draft's `on_end`), which may be after this returns; then the settle
   (`spend.settle(db, outcome)`), a new short transaction of its own - it stands whatever the store does: the
   call's cost was spent. `spend`: the caps' own (caps.Caps of the run) when none is given - a Claude call
   never runs outside the caps (the gap K-e left, closed by K-f: N3342); the tests may give their own. A
   refusal of the caps (caps.Refused: the switch, the breaker, a cap, a slot) goes to the caller, nothing
   reserved, sent or stored; for the simulated provider, `give_back(db)` alone;
3. the draft stored, a new short transaction that reads the run again (gone meanwhile - its campaign deleted,
   before that read or between it and the INSERT, whose foreign key then fails -: RunGone, nothing stored; it
   carries the draft's Outcome, so that the caller can record what a call made was asked, served and paid -
   N3577) and runs `then(db, row)` before it commits - the caller's own reads and audit row (R2's "who
   generated what"); a `then` that raises stores nothing. Dated last, once `then` has held the run's row: the
   newest of its kind, whatever the clock says (`made_at`).

`use`: CLAUDE, or SIMULATED - the simulated provider (simulated.py), asked for by name, never used silently
(decision 15): no key read, nothing reserved, nothing sent - also while AI_DRAFTS is off; stored with provider
"simulated". Every outcome is stored (N3338): a ready draft with its gated content; a refusal (its category);
a stop or an answer that is not JSON (claude.Drafted.failure); a draft the output gate refused (its rule,
gate.GateFailed.kind); a call that failed after the reservation (its kind, errors.AIError) - each with the
provider, the models, the usage per attempt, the estimated cost, the time, the events used, the kind, the
tier and the vector. `Outcome.offers_simulated`: Claude's draft is not ready - the caller offers the labelled
simulated draft (and a kept one, R2).

`produce(built, use=, key=, model=, ...) -> Outcome`: the call alone, with no database - for K7's sample draft
too (K-g), on a context of its own, through caps.guarded.
"""
from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai import caps, claude, errors, gate, prompt, simulated
from app.db import models as m
from app.db.base import give_back

CLAUDE, SIMULATED = "claude", "simulated"
USES = (CLAUDE, SIMULATED)
ANTHROPIC = m.DraftProvider.anthropic.value
READY, REFUSED, FAILED = m.DraftStatus.ready.value, m.DraftStatus.refused.value, m.DraftStatus.failed.value
STOP_MAX, MODEL_MAX = 40, 64                  # ai_drafts.stop_reason, model_served: String(40), String(64)
_NOT_A_WORD = re.compile(r"[^A-Za-z0-9_.:-]")


class Spend(Protocol):
    """K6's part of a call (caps.Caps): the caps' reservation and the in-flight slots, the settle after."""

    def reserve(self, db: Session, built: prompt.Prompt) -> None:
        """Reserve the call (its worst case from `built.size`) and take its slots - committed before it
        returns; refused with an exception of its own."""

    def ended(self) -> None:
        """The call's worker ended (any thread; it may be after the deadline): free its slot."""

    def settle(self, db: Session, outcome: Outcome) -> None:
        """Settle the reservation by `outcome` - in the transaction `write` commits after it."""


@dataclass(frozen=True)
class Outcome:
    """What one draft came to - what its ai_drafts row keeps."""
    provider: str                              # anthropic or simulated (models.DraftProvider)
    status: str                                # ready, refused or failed (models.DraftStatus)
    content: dict | None                       # the gated draft: a ready one's only
    model_asked: str | None = None
    model_served: str | None = None
    usage: list = field(default_factory=list)  # each attempt's (cost.Attempt.as_dict)
    cost_micro_usd: int = 0
    stop_reason: str | None = None
    refusal_category: str | None = None
    error_kind: str | None = None              # why it failed: a stop, the gate's rule, the call's kind
    elapsed_ms: int | None = None
    rescued: bool = False
    retries_taken: int = 0
    error: errors.AIError | None = None        # the call's failure: K6 reads `sent`, `keeps_reservation`, ...

    @property
    def offers_simulated(self) -> bool:
        return self.provider == ANTHROPIC and self.status != READY


@dataclass(frozen=True)
class Stored:
    draft_id: str
    outcome: Outcome


class RunGone(LookupError):
    """The run was deleted while its draft was being written: nothing was stored. `outcome`: what the draft
    came to all the same."""

    def __init__(self, outcome: Outcome):
        super().__init__("the run was deleted while its draft was being written")
        self.outcome = outcome


def _ms_since(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def _word(value, cap: int) -> str | None:
    """A value of the API's kept as a short word (its column's length; printable ASCII)."""
    return None if value is None else _NOT_A_WORD.sub("?", str(value))[:cap]


def model_saved(db: Session) -> str:
    """The model the super administrator saved (its column alone - never the row and its key)."""
    saved = db.execute(select(m.AIProvider.model).where(m.AIProvider.id == m.AI_PROVIDER_ROW)).scalar()
    return saved or m.AI_DEFAULT_MODEL


def _from_claude(built: prompt.Prompt, *, key: str, model: str, http_client, deadline_s: float,
                 on_end: Callable[[], None] | None) -> Outcome:
    started = time.monotonic()
    try:
        drafted = claude.draft(key, model=model, system=built.system, user=built.user, schema=built.schema,
                               http_client=http_client, deadline_s=deadline_s, on_end=on_end)
    except errors.AIError as error:
        return Outcome(ANTHROPIC, FAILED, None, model_asked=model, error_kind=error.kind,
                       elapsed_ms=_ms_since(started), retries_taken=error.retries_taken, error=error)
    common = dict(model_asked=drafted.model_asked, model_served=_word(drafted.model_served, MODEL_MAX),
                  usage=[attempt.as_dict() for attempt in drafted.attempts],
                  cost_micro_usd=drafted.cost_micro_usd, stop_reason=_word(drafted.stop_reason, STOP_MAX),
                  refusal_category=drafted.refusal_category, elapsed_ms=drafted.elapsed_ms,
                  rescued=drafted.rescued, retries_taken=drafted.retries_taken)
    if drafted.status != READY:
        return Outcome(ANTHROPIC, drafted.status, None, error_kind=drafted.failure, **common)
    try:
        content = gate.check(drafted.content)
    except gate.GateFailed as failure:
        return Outcome(ANTHROPIC, FAILED, None, error_kind=failure.kind, **common)
    return Outcome(ANTHROPIC, READY, content, **common)


def _from_simulated(built: prompt.Prompt) -> Outcome:
    started = time.monotonic()
    try:
        content = simulated.draft(built.tier, built.vector)
    except gate.GateFailed as failure:
        return Outcome(simulated.PROVIDER, FAILED, None, error_kind=failure.kind,
                       elapsed_ms=_ms_since(started))
    return Outcome(simulated.PROVIDER, READY, content, elapsed_ms=_ms_since(started))


def produce(built: prompt.Prompt, *, use: str, key: str | None = None, model: str | None = None,
            http_client=None, deadline_s: float = claude.DEADLINE_S,
            on_end: Callable[[], None] | None = None) -> Outcome:
    """One draft of `built` from `use` - gated, never stored. No database session is used."""
    if use == SIMULATED:
        return _from_simulated(built)
    if use != CLAUDE:
        raise ValueError(f"a draft is written by {' or '.join(USES)}, not {use!r}")
    return _from_claude(built, key=key, model=model or m.AI_DEFAULT_MODEL, http_client=http_client,
                        deadline_s=deadline_s, on_end=on_end)


def _still_there(db: Session, tenant_id: str, campaign_id: str) -> bool:
    r = m.SimRun
    return db.execute(select(r.campaign_id).where(r.campaign_id == campaign_id,
                                                  r.tenant_id == tenant_id)).first() is not None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def made_at(db: Session, campaign_id: str, kind: m.DraftKind, but: str | None = None) -> datetime:
    """When a draft of `kind` stored now is said to be made: now - and always after the run's newest of that
    kind (`but`: the draft itself, when it is stored already). A new draft is the newest of its kind (SR-04)
    for the approval, the send and the page, which all go by this date; the clock alone did not hold that:
    put back since the last draft, or in one step with it (about 2 ms), the older one stayed the newest - the
    new one could not be approved, and the send took the old (the final review's rundata-2; design call
    N3693). To be asked under the hold of the run's row (sim_runs._hold_unsent), where every store of a
    draft comes: no other is stored between this and the commit."""
    d = m.AIDraft
    newest = db.execute(select(func.max(d.created_at)).where(d.campaign_id == campaign_id, d.kind == kind,
                                                             d.id != but if but else True)).scalar()
    now = _now()
    return now if newest is None else max(now, newest + timedelta(microseconds=1))


def _store(db: Session, *, tenant_id: str, campaign_id: str, kind: str, built: prompt.Prompt, actor: str,
           outcome: Outcome, then: Callable[[Session, m.AIDraft], None] | None) -> str:
    try:
        if not _still_there(db, tenant_id, campaign_id):
            raise RunGone(outcome)
        row = m.AIDraft(tenant_id=tenant_id, campaign_id=campaign_id, kind=m.DraftKind(kind), tier=built.tier,
                        vector=m.AttackVector(built.vector), provider=m.DraftProvider(outcome.provider),
                        status=m.DraftStatus(outcome.status), model_asked=outcome.model_asked,
                        model_served=outcome.model_served, usage=list(outcome.usage),
                        cost_micro_usd=outcome.cost_micro_usd, stop_reason=outcome.stop_reason,
                        refusal_category=outcome.refusal_category, error_kind=outcome.error_kind,
                        elapsed_ms=outcome.elapsed_ms, content=outcome.content,
                        events_used=list(built.events_used), created_by=actor)
        db.add(row)
        db.flush()
        if then is not None:
            then(db, row)
        row.created_at = made_at(db, campaign_id, row.kind, but=row.id)
        db.commit()
        return row.id
    except IntegrityError:
        db.rollback()
        if _still_there(db, tenant_id, campaign_id):
            raise                                   # another constraint: a fault, raised as it is (N3490)
        raise RunGone(outcome) from None
    except BaseException:
        db.rollback()
        raise


def write(db: Session, *, tenant_id: str, campaign_id: str, actor: str, kind: str = "main", use: str = CLAUDE,
          event_ids=None, spend: Spend | None = None, http_client=None, deadline_s: float = claude.DEADLINE_S,
          then: Callable[[Session, m.AIDraft], None] | None = None) -> Stored:
    """A draft of the local run `campaign_id` made by `use` and stored - its row's id and its outcome."""
    if use not in USES:
        raise ValueError(f"a draft is written by {' or '.join(USES)}, not {use!r}")
    built = prompt.build(prompt.context_for_run(db, tenant_id, campaign_id, kind=kind, event_ids=event_ids))
    if use == CLAUDE:
        model = model_saved(db)
        outcome = caps.guarded(db, built, run_id=campaign_id, spend=spend, work=lambda key, on_end: produce(
            built, use=CLAUDE, key=key, model=model, http_client=http_client, deadline_s=deadline_s,
            on_end=on_end))
    else:
        give_back(db)
        outcome = produce(built, use=SIMULATED)
    draft_id = _store(db, tenant_id=tenant_id, campaign_id=campaign_id, kind=kind, built=built, actor=actor,
                      outcome=outcome, then=then)
    return Stored(draft_id, outcome)
