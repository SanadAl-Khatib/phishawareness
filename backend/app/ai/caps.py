"""The caps of Claude's calls, and the one entry point every call goes through (Phase 9c, K6 -
PLAN_PHASE9C_BUILD.md 5.5; decision 7; SR-03, SR-08, SR-10, CP-13, TR-13, TR-18; N3107, N3108, N3127, N3128).

`guarded(db, built, work=, ...)` - THE ONE ENTRY POINT of a call to Claude: a run's draft (drafting.write -
R2's), the AI provider's Test call and its sample draft (K7's). In this order:

1. the switch AI_DRAFTS (provider.drafts_on): off - an off word or any value not known - no call at all:
   nothing is read, reserved or sent (N3127, SR-10; Refused OFF);
2. the key, read by the client factory (client.key_for_call) BEFORE anything is reserved: no key, a key this
   server cannot read, the environment's ANTHROPIC_CUSTOM_HEADERS - its AIError, nothing reserved or sent
   (CP-13);
3. the breaker (breaker.py): open - Refused BREAKER, its seconds left as Retry-After;
4. the reservation (Caps.reserve): ONE short transaction, committed - one of the install's two call slots,
   the run's own slot (a draft), the day's draft and the call's worst case, each by a conditional UPDATE;
5. give_back(db) (db/base.py): no connection held and no transaction open while the call runs (K-e's rule,
   TR-18);
6. the call: `work(key, on_end)` - `on_end` is Caps.ended, which the call's worker runs when it ends (K-d's
   claude.within_deadline: a Future's done-callback - it may come after this returns) - inside
   claude.permitted: ONE send of what was reserved for, `max_tokens`, `fallback` and `built.size` (N3436,
   caps-4: a request that asks for more, a second send, a send after the work returned are refused by
   claude.call before anything is sent - claude.Unreserved, a fault of the code: the whole reservation kept);
7. the breaker told - an answer (a draft, a refusal, a stop, an answer the output gate refused) closes it, a
   failure it counts (errors.AIError.counts_in_breaker) counts; a kind that never left this PC is neither -
   then the settle (Caps.settle) in a new short transaction, committed. The settle runs whatever the call came
   to: an AIError the work raised is settled by its kind and raised again; any other exception (a bug) keeps
   the whole reservation and is raised again.

`work`'s result is returned; the settle reads `cost_micro_usd`, `retries_taken` and `error` from it - a
drafting.Outcome has them - or from `spent(result)` when given (K7's Test call: `Spent.of_called`).

THE RESERVATION (decision 7; the countries/lookup.py `_reserve` pattern): the day is the UTC day (N3108) of
`_now()`, and the day's row is made first if there is none (INSERT ... ON CONFLICT DO NOTHING, as
integrations/recipients does, so two first calls of a day never fail on the key); then one UPDATE takes the
draft and the worst case only WHERE the day's drafts are below the saved daily draft cap AND settled +
reserved + this worst case is within the saved daily dollar cap - atomic on both databases (a second
transaction waits for the first's row lock on Postgres, and re-reads it; SQLite has one writer). The locks are
always taken in one order - ai_provider, sim_runs, ai_days - in the reservation and in the settle.

THE WORST CASE (SR-03): cost.worst_case of the prompt's bytes (`built.size`), max_tokens and ATTEMPTS (the
first and the SDK's one retry - `max_retries=1` stays, decision 13 (1)), doubled when a fallback may run (a
draft's `fallbacks="default"`), every run at the table's highest rates.

THE SETTLE (N3107), on the day the call was reserved, kept with it (a call reserved at 23:59 UTC that answers
after midnight settles on its own day): the reserved worst case leaves `reserved_micro_usd`, and
`cost_micro_usd` keeps
- a call with no answer (a timeout, the network, the overall deadline, an answer that cannot be read -
  `keeps_reservation`), or a failure of the code: the whole worst case;
- a call Anthropic answered with an error of its own (a 5xx, a 529 - `keeps_by_attempt`): one attempt's
  worst case for each attempt made - the whole after the SDK's retry, one when it was not run (a wait too
  long for the call, client.py; the API's own `x-should-retry: false`): no other attempt is ever sent
  (N3686);
- a call that never left this PC (`sent` False - every worker busy until its deadline): nothing, and its draft
  is given back - it is no draft (N3343);
- any other: the cost measured from its usage.iterations, plus one attempt's worst case when the SDK's retry
  ran (`retries_taken` >= 1: the retried attempt may have been billed after a timeout or a dropped
  connection; conservative after a 429 or a 5xx) - a refusal before any work (400-404, a 429 not retried)
  keeps nothing. Its draft stays counted.
A settle whose own transaction fails leaves the worst case reserved for its day (the safe side; an exception).

IN FLIGHT (SR-08, N3128): at most two calls for the install - `ai_provider.call_slot_a_at`, `call_slot_b_at`
- and one draft a run - `sim_runs.drafting_since`; each a slot holding its start time, taken in the
reservation's transaction, free when NULL or older than STALE (5 minutes: two attempts of 60 s, their
connects and the deadline's margin), so a crash never blocks drafting - and free when its start is more than
AHEAD (a minute) ahead of the clock: the clock was put back since, and a slot a crash had left then would be
held for as long as the clock had been ahead (N3689, H-a - the final review's SEC-2; a call still running
when its clock is put back by more than that may be joined by one more, reserved and capped as any).
`slot_held` is the same rule for a slot already read (sim_runs._drafting). BOTH slots are freed together,
when the settle has run AND the call's worker has ended, in whichever order the two come (N3344, and N3370
for the run's - K-f-3: N3128's "its slot is held until the worker ends") - at the settle when the worker had
ended first, by the worker's end in a short session of its own otherwise - so a call past its overall
deadline holds its install slot AND its run's until its worker ends (claude.py's pool has twice the workers):
a second draft of the run meanwhile is refused 409, never sent beside the first. The settle waits END_WAIT_S
at most for the worker's end first: a worker ends a moment after its answer (a done-callback runs after the
waiter wakes), so a call that answered frees both slots in the settle's own transaction - a second draft
right after the first is never refused for a slot still held. Each slot is freed only while it still holds
this call's own start time: a slot another call took after this one's went stale is never freed by this one.
The Test call and the sample draft hold an install slot like a draft (Caps(run_id=None)).

REFUSED (Refused - before anything is sent; nothing held, the transaction rolled back): OFF 503; BREAKER 503
with Retry-After; CALLS_BUSY 429 with Retry-After (BUSY_RETRY_S); RUN_BUSY 409 "A draft is being written for
this run."; DRAFTS_CAP 429 with Retry-After until the next midnight UTC (N3345); and the dollar cap's three
(K-f-5, N3373), told in this order after the draft cap: COST_OVER_CAP 409, no Retry-After - this call's worst
case alone is more than the whole cap, so no day can take it (raise the cap); COST_IN_FLIGHT 429 with
Retry-After BUSY_RETRY_S - settled + reserved + this worst case is not within the cap, but it would be without
the reservations of the calls in flight (K-g-2, N3408: this process's calls reserved and not yet settled whose
slots still hold their start times - LIVE; a call leaves it only once its settle's own write has committed or
rolled back, N3437, caps-6), or the room is there when the row is read again (a settle committed meanwhile -
Postgres's READ COMMITTED, N3437): they go at their settles, in a minute; COST_CAP 429 with
Retry-After until the next midnight UTC - the rest (a reservation no call in flight holds is a crashed call's,
kept to its day's end - the safe side - and a call settled whose worker still runs holds none: a timeout kept
its whole worst case as cost). The server runs one process (uvicorn with no workers), so LIVE holds every call
in flight; a call of another process would be told midnight (its message alone). `status`, `message` and
`headers` are what the routes answer (R2's, K7's).

PEOPLE PER RUN (5.5's third point): checked at the run's create (R1, sim_runs.people_cap - never past 10); a
draft is one per run whatever its people, and nothing of them reaches Claude, so the caps check nothing of
them again.
"""
from __future__ import annotations

import json
import math
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from typing import Any, TypeVar

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.ai import breaker, claude, client, cost, errors, prompt, provider
from app.db import base
from app.db import models as m
from app.db.base import give_back
from app.logging_config import get_logger

log = get_logger(__name__)

ATTEMPTS = 1 + client.MAX_RETRIES          # the first attempt and the SDK's one retry (decision 13 (1))
STALE = timedelta(minutes=5)               # a slot older than this is free: a crash never blocks drafting
AHEAD = timedelta(minutes=1)               # ... and one that starts later than this from now (N3689)
CALL_SLOTS = ("call_slot_a_at", "call_slot_b_at")      # the install's two calls in flight
MICRO_PER_CENT = 10_000                    # millionths of a dollar in a US cent
BUSY_RETRY_S = 30                          # the Retry-After of a third call: a call takes about this long
END_WAIT_S = 1.0                           # the settle's wait for the call's worker to end (N3370)
# this process's calls reserved and not yet settled (K-g-2, N3408): id(Caps) -> (its day, its slot, the slot's
# start time, its worst case) - put in before the reservation commits, so a call refused after that commit
# sees it; taken out once the settle's own transaction has ended (`out_of_flight`, N3437: a reservation
# refused while the settle waits to write reads the row and LIVE alike), or when the reservation does not
# commit
LIVE: dict[int, tuple] = {}
_LIVE_LOCK = threading.Lock()

OFF, BREAKER, CALLS_BUSY, RUN_BUSY, DRAFTS_CAP, COST_CAP = (
    "off", "breaker", "calls_busy", "run_busy", "drafts_cap", "cost_cap")
COST_IN_FLIGHT, COST_OVER_CAP = "cost_in_flight", "cost_over_cap"       # K-f-5 (N3373)


@dataclass(frozen=True)
class Refusal:
    status: int
    sentence: str


REFUSALS: dict[str, Refusal] = {
    OFF: Refusal(503, "Calls to Claude are turned off on this server (AI_DRAFTS) - nothing was sent."),
    BREAKER: Refusal(503, "Claude failed three times in a row, so no call is made for five minutes - nothing "
                          "was sent. Try again later."),
    CALLS_BUSY: Refusal(429, "Two calls to Claude are running now - nothing was sent. Try again in a "
                             "moment."),
    RUN_BUSY: Refusal(409, "A draft is being written for this run."),              # the plan's sentence
    DRAFTS_CAP: Refusal(429, "Today's drafts are used up (the daily draft cap) - nothing was sent. The count "
                             "starts again at midnight UTC."),
    COST_CAP: Refusal(429, "This call could take today's estimated spend past the daily dollar cap - nothing "
                           "was sent. The spend starts again at midnight UTC."),
    COST_IN_FLIGHT: Refusal(429, "A call to Claude in flight holds today's room under the daily dollar cap - "
                                 "nothing was sent. Try again in a minute."),
    COST_OVER_CAP: Refusal(409, "This call's worst case alone is more than the daily dollar cap, so no day "
                                "can take it - nothing was sent. Raise the cap on the AI provider screen."),
}


class Refused(Exception):
    """A call the caps refused before anything was sent: nothing reserved and no slot held."""

    def __init__(self, kind: str, *, retry_after: int | None = None):
        if kind not in REFUSALS:
            raise ValueError(f"not a refusal of the caps: {kind!r}")
        self.kind = kind
        self.retry_after = retry_after
        super().__init__(REFUSALS[kind].sentence)

    @property
    def status(self) -> int:
        return REFUSALS[self.kind].status

    @property
    def message(self) -> str:
        return REFUSALS[self.kind].sentence

    @property
    def headers(self) -> dict[str, str]:
        return {} if self.retry_after is None else {"Retry-After": str(self.retry_after)}


@dataclass(frozen=True)
class Spent:
    """What a call came to, as the settle reads it (drafting.Outcome has the same three)."""
    cost_micro_usd: int = 0
    retries_taken: int = 0
    error: errors.AIError | None = None
    no_answer: bool = False                # the code failed: no answer to count it by

    @classmethod
    def of_called(cls, called: claude.Called, *, model_asked: str) -> Spent:
        """A call that is not a draft (K7's Test call): its cost from its answer's usage, its retries."""
        message = called.message
        attempts = cost.attempts(message.usage, model_asked=model_asked, model_served=message.model)
        return cls(cost.total(attempts), called.retries_taken)


NO_ANSWER = Spent(no_answer=True)


@dataclass(frozen=True)
class Size:
    """A prompt's bound for a call that has no prompt.Prompt (K7's Test call)."""
    size: int


def size_of(request: dict) -> Size:
    """A request's bound: the UTF-8 bytes of its JSON - every part of it the API reads."""
    return Size(len(json.dumps(request, ensure_ascii=False).encode("utf-8")))


def _now() -> datetime:
    return datetime.now(timezone.utc)


def slot_held(since: datetime | None, now: datetime) -> bool:
    """Whether a slot taken at `since` is held at `now` (as `_free`): not stale, not ahead of the clock."""
    return since is not None and now - STALE <= since <= now + AHEAD


def _free(slot, now: datetime):
    """The SQL of a slot's column that is free at `now`: empty, stale, or ahead of the clock."""
    return or_(slot.is_(None), slot < now - STALE, slot > now + AHEAD)


def _until_midnight(now: datetime) -> int:
    """Whole seconds, rounded up, to the next midnight UTC - when the day's counts start again (at least 1:
    the next midnight is always ahead)."""
    tomorrow = datetime.combine(provider.utc_day(now) + timedelta(days=1), time.min, tzinfo=timezone.utc)
    return math.ceil((tomorrow - now).total_seconds())


def _insert(db: Session):
    """INSERT for this database, with ON CONFLICT (integrations/recipients._insert_targets' switch)."""
    if db.get_bind().dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    return insert


class Caps:
    """One call's part of the caps - drafting.Spend's three steps: `reserve`, `ended`, `settle`.
    `run_id`: the local run a draft is for (its slot); None for the Test call and a sample draft."""

    def __init__(self, *, run_id: str | None = None, max_tokens: int = claude.DRAFT_MAX_TOKENS,
                 fallback: bool = True):
        self.run_id = run_id
        self.max_tokens = max_tokens
        self.fallback = fallback
        self.worst: cost.Worst | None = None
        self.day = None                    # the UTC day it was reserved on - and settles on
        self.at: datetime | None = None    # its slots' start time
        self.slot: str | None = None       # the install's slot it took
        self._bind = None                  # the database it reserved in (the slots' late release)
        self._lock = threading.Lock()
        self._ended = self._settled = self._freed = False
        self._worker_ended = threading.Event()

    # --- the reservation ------------------------------------------------------------------------------------
    def reserve(self, db: Session, built) -> None:
        """Take a call slot, the run's slot and the day's draft and worst case - in one transaction,
        committed; Refused (rolled back, nothing held) when any is not there to take."""
        if self.day is not None:
            raise RuntimeError("this call is reserved already")
        if db.new or db.dirty or db.deleted:
            raise RuntimeError("the session has changes pending - the reservation commits on its own")
        now = _now()
        worst = cost.worst_case(built.size, max_tokens=self.max_tokens, attempts=ATTEMPTS,
                                fallback=self.fallback)
        try:
            slot = self._take_call_slot(db, now)
            p = m.AIProvider
            saved = db.execute(select(p.daily_draft_cap, p.daily_cost_cap_cents)
                               .where(p.id == m.AI_PROVIDER_ROW)).one()
            if self.run_id is not None:
                self._take_run_slot(db, now)
            day = provider.utc_day(now)
            self._take_day(db, day, worst.call, saved, now)
            with _LIVE_LOCK:
                LIVE[id(self)] = (day, slot, now, worst.call)
            db.commit()
        except BaseException:
            with _LIVE_LOCK:
                LIVE.pop(id(self), None)
            db.rollback()
            raise
        self.worst, self.day, self.at, self.slot, self._bind = worst, day, now, slot, db.get_bind()

    def _take_call_slot(self, db: Session, now: datetime) -> str:
        p = m.AIProvider
        for name in CALL_SLOTS:
            column = getattr(p, name)
            took = db.execute(update(p).where(p.id == m.AI_PROVIDER_ROW, _free(column, now))
                              .values({name: now}).execution_options(synchronize_session=False))
            if took.rowcount == 1:
                return name
        if db.execute(select(p.id).where(p.id == m.AI_PROVIDER_ROW)).first() is None:
            raise errors.AIError(errors.NO_KEY)          # no row, no key: the key read says so first
        raise Refused(CALLS_BUSY, retry_after=BUSY_RETRY_S)

    def _take_run_slot(self, db: Session, now: datetime) -> None:
        r = m.SimRun
        took = db.execute(update(r).where(r.campaign_id == self.run_id, _free(r.drafting_since, now))
                          .values(drafting_since=now).execution_options(synchronize_session=False))
        if took.rowcount == 1:
            return
        if db.execute(select(r.campaign_id).where(r.campaign_id == self.run_id)).first() is None:
            raise prompt.NotALocalRun("no local run of this organisation has this id")
        raise Refused(RUN_BUSY)

    def _take_day(self, db: Session, day, worst: int, saved, now: datetime) -> None:
        d = m.AIDay
        cap = saved.daily_cost_cap_cents * MICRO_PER_CENT
        db.execute(_insert(db)(d.__table__).values(day=day, drafts=0, cost_micro_usd=0, reserved_micro_usd=0)
                   .on_conflict_do_nothing())
        took = db.execute(update(d).where(
            d.day == day, d.drafts < saved.daily_draft_cap,
            d.cost_micro_usd + d.reserved_micro_usd + worst <= cap,
        ).values(drafts=d.drafts + 1, reserved_micro_usd=d.reserved_micro_usd + worst)
            .execution_options(synchronize_session=False))
        if took.rowcount == 1:
            return
        row = db.execute(select(d.drafts, d.cost_micro_usd, d.reserved_micro_usd).where(d.day == day)).one()
        if row.drafts >= saved.daily_draft_cap:
            raise Refused(DRAFTS_CAP, retry_after=_until_midnight(now))
        if worst > cap:
            raise Refused(COST_OVER_CAP)
        if row.cost_micro_usd + row.reserved_micro_usd + worst <= cap:
            raise Refused(COST_IN_FLIGHT, retry_after=BUSY_RETRY_S)     # freed since the UPDATE (N3437)
        live = self._live_reserved(db, day, now)
        if live and row.cost_micro_usd + max(row.reserved_micro_usd - live, 0) + worst <= cap:
            raise Refused(COST_IN_FLIGHT, retry_after=BUSY_RETRY_S)
        raise Refused(COST_CAP, retry_after=_until_midnight(now))

    @staticmethod
    def _live_reserved(db: Session, day, now: datetime) -> int:
        """The worst cases reserved on `day` by this process's calls in flight (LIVE) - each while its slot
        still holds its start time and is not stale (a call settled, freed or long gone holds none)."""
        p = m.AIProvider
        slots = db.execute(select(*(getattr(p, name) for name in CALL_SLOTS))
                           .where(p.id == m.AI_PROVIDER_ROW)).one()
        held = dict(zip(CALL_SLOTS, slots, strict=True))
        with _LIVE_LOCK:
            calls = list(LIVE.values())
        return sum(worst for on, slot, at, worst in calls
                   if on == day and held.get(slot) == at and at >= now - STALE)

    # --- the slots' release ---------------------------------------------------------------------------------
    def _release_due(self, *, at_once: bool = False) -> bool:
        """Whether the call's slots are to be freed now - once (under self._lock)."""
        if self._freed or self.slot is None or not (at_once or (self._ended and self._settled)):
            return False
        self._freed = True
        return True

    def _free_slots(self, db: Session) -> None:
        """The install's slot and the run's, each while it still holds this call's start time - in the locks'
        order (ai_provider, then sim_runs)."""
        p = m.AIProvider
        column = getattr(p, self.slot)
        db.execute(update(p).where(p.id == m.AI_PROVIDER_ROW, column == self.at).values({self.slot: None})
                   .execution_options(synchronize_session=False))
        if self.run_id is not None:
            r = m.SimRun
            db.execute(update(r).where(r.campaign_id == self.run_id, r.drafting_since == self.at)
                       .values(drafting_since=None).execution_options(synchronize_session=False))

    def ended(self) -> None:
        """The call's worker ended (any thread; maybe after the deadline, maybe after the settle)."""
        with self._lock:
            if self._ended:
                return
            self._ended = True
            due = self._release_due()
        self._worker_ended.set()
        if not due:
            return
        try:
            with base.SessionLocal(bind=self._bind) as s:
                self._free_slots(s)
                s.commit()
        except Exception as exc:              # a done-callback: nothing above it would say so
            log.warning("Claude: a call's slots could not be freed when its worker ended (%s) - they are "
                        "free again five minutes after the call began", type(exc).__name__)

    # --- the settle -----------------------------------------------------------------------------------------
    def _kept(self, outcome) -> tuple[int, int]:
        """(the cost kept, the drafts given back) for `outcome`."""
        error = getattr(outcome, "error", None)
        if getattr(outcome, "no_answer", False):
            return self.worst.call, 0
        if error is not None and not error.sent:
            return 0, 1
        retried = min(max(int(getattr(outcome, "retries_taken", 0) or 0), 0), ATTEMPTS - 1)
        if error is not None and error.keeps_reservation:
            return (1 + retried) * self.worst.attempt if error.keeps_by_attempt else self.worst.call, 0
        return int(getattr(outcome, "cost_micro_usd", 0) or 0) + retried * self.worst.attempt, 0

    def _settle_day(self, db: Session, kept: int, back: int) -> None:
        d = m.AIDay
        db.execute(update(d).where(d.day == self.day).values(
            drafts=d.drafts - back, reserved_micro_usd=d.reserved_micro_usd - self.worst.call,
            cost_micro_usd=d.cost_micro_usd + kept).execution_options(synchronize_session=False))

    def settle(self, db: Session, outcome) -> None:
        """Settle by `outcome` in `db`'s transaction (the caller commits): the slots freed as due, the
        reserved worst case left for what is kept - on the day it was reserved. Once. It waits END_WAIT_S at
        most for the call's worker to end first, before its transaction opens (N3370)."""
        if self.day is None:
            raise RuntimeError("a call is settled only after it was reserved")
        no_answer = bool(getattr(outcome, "no_answer", False))
        if not no_answer:
            self._worker_ended.wait(END_WAIT_S)
        with self._lock:
            if self._settled:
                return
            self._settled = True
            due = self._release_due(at_once=no_answer)
        if due:                                                         # the locks' order: ai_provider,
            self._free_slots(db)                                        # sim_runs ...
        self._settle_day(db, *self._kept(outcome))                      # ... ai_days

    def out_of_flight(self) -> None:
        """The settle's own transaction has ended, committed or rolled back: the call is no longer in flight
        (LIVE, N3408) - never before its write has committed (N3437, caps-6)."""
        with _LIVE_LOCK:
            LIVE.pop(id(self), None)


T = TypeVar("T")


def _tell_breaker(outcome, now: datetime) -> None:
    if getattr(outcome, "no_answer", False):
        return
    error = getattr(outcome, "error", None)
    if error is None:
        breaker.worked()
    elif error.counts_in_breaker:
        breaker.failed(now)


def _after(db: Session, spend, outcome) -> None:
    _tell_breaker(outcome, _now())
    try:
        spend.settle(db, outcome)
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        leave = getattr(spend, "out_of_flight", None)            # a Caps's; the tests' own spends have none
        if leave is not None:
            leave()


def guarded(db: Session, built, *, work: Callable[[str, Callable[[], None]], T],
            spent: Callable[[T], Any] | None = None, run_id: str | None = None,
            max_tokens: int = claude.DRAFT_MAX_TOKENS, fallback: bool = True, spend=None) -> T:
    """One call to Claude through the caps (module docstring): `work(key, on_end)`'s result. `built`: the
    prompt (anything with `.size` - a prompt.Prompt, or `size_of(request)`); `run_id`: the run a draft is
    for; `max_tokens` and `fallback`: the request's, for its worst case; `spend`: drafting.Spend's three steps
    (a Caps of these by default - the tests may give their own)."""
    if not provider.drafts_on():
        raise Refused(OFF)
    key = client.key_for_call(db)
    wait = breaker.seconds_left()
    if wait:
        raise Refused(BREAKER, retry_after=wait)
    spending = spend if spend is not None else Caps(run_id=run_id, max_tokens=max_tokens, fallback=fallback)
    spending.reserve(db, built)
    give_back(db)
    try:
        with claude.permitted(max_tokens=max_tokens, fallback=fallback, size=built.size):
            result = work(key, spending.ended)
        outcome = result if spent is None else spent(result)
    except errors.AIError as error:
        _after(db, spending, Spent(retries_taken=error.retries_taken, error=error))
        raise
    except BaseException:
        _after(db, spending, NO_ANSWER)
        raise
    _after(db, spending, outcome)
    return result
