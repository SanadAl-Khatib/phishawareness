"""Phase 9b, chat 65 (the second review's S1 and T3; the manager's call N3080 - the read-moment rule): every
writer of an organisation's stored scores - the manual Recompute (api/routes.py recompute), the portal's
floor write (routes_portal.portal_set_risk_floor) and the nightly step (upkeep.recompute_organisation) -
reads the organisation's events and scores them with no lock (seconds for a large one), then stores them.
Two of them can overlap, and the one that read first can store last.

* N3002 guarded the nightly step alone, and judged the other store by the moment it was WRITTEN
  (computed_at, the column's default at the insert - after that store's read and scoring): a Recompute that
  read BEFORE the step and wrote during its scoring counted as newer, and the step left its own fresher
  scores - a click it had read stayed out of the stored scores, and so out of the portal, until the next
  recompute (S1).
* The Recompute and the floor write had no rule at all: of the two, or of two floor writes, the one that
  read first could store last, over the other's newer scores - a hire's floor, or a click, went out of the
  stored scores until the next night (T3).

Now each writer takes its read moment - models._now() just before its read; the floor write after its floor
is committed - and persist_scores stamps it as every stored row's computed_at; under the organisation's lock
it LEAVES the stored scores when they were read later than its own read (their newest computed_at is
later). Recompute then answers as before, plus that it left them (`left`, `newer_scores_at`); the floor
write answers with the person's stored row, which holds its floor (a store that read after its read moment
read after its floor's commit); the nightly step writes its row of the night saying so (N3002's row) and
stores nothing. The Overview's "Scores as of" now says when the events were read.

Each case runs the real routes, each in a thread of its own and held after its read until the test lets it
store (_Writes: the routes' own persist_scores wrapped, the real one called inside); the second starts once
the first has read and the clock has moved on (_after_a_tick), so its read moment is the later one, and one
of the people clicks between the two reads, which tells them apart. Every figure checked is a count, a floor
or a band derived by hand - none depends on the day the tests run (Recompute scores as of now)."""
from __future__ import annotations

import threading
import time as clock
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

import app.db.base as base
from app.accounts import upkeep
from app.api import routes, routes_portal
from app.db import models as m
from app.main import app
from app.scoring import persist
from app.tests.accounts import headers_for
from app.tests.test_nightly_recompute import (  # noqa: F401 - heard, nightly: its fixtures
    NIGHT,
    _event,
    _organisation,
    _rows,
    _score_ids,
    _stored,
    heard,
    nightly,
)

UTC = timezone.utc
TOKEN = "portal-service-token-read-moment-0123456789"     # a test value, not a secret
LEFT = "newer scores were stored after its read"          # the words of a writer that left them
WAIT_S = 10
DOCS = Path(__file__).resolve().parents[3] / "docs"
# By hand: a person with no event is 0.0 - held at the portal's floor of 35.0: Moderate (25 to 49), org risk
# 35.0 x 1.0 (no seniority), nothing scored or engaged with, the summary stating the floored HRS (Phase 9c,
# C3); with no floor 0.0, Low
FLOORED = (35.0, "Moderate", 0.0, 35.0, 0, "HRS 35.0/100 (Moderate), held at the remediation portal's "
           "baseline floor; no campaigns scored yet.", 0)
NOT_FLOORED = (0.0, "Low", 0.0, 0.0, 0, "No campaigns scored yet.", 0)


def _after_a_tick() -> None:
    """Wait until the wall clock has moved on: a moment read after this is later than every moment read
    before it, whatever the clock's steps (about 16 ms on Windows)."""
    before = datetime.now(UTC)
    while datetime.now(UTC) <= before:
        clock.sleep(0.001)


def _org() -> dict:
    """test_nightly_recompute's Northwind - one and two clicked its campaign Winter, Spring has no event
    yet, a third person has left - with its portal token, two hires with no event (A and B: "a", "b") and an
    organisation administrator's headers ("admin")."""
    org = _organisation("Northwind")
    with base.SessionLocal() as s:
        s.get(m.Tenant, org["tid"]).portal_service_token = TOKEN
        hires = [m.Employee(tenant_id=org["tid"], full_name=f"Northwind {n}", email=f"p{n}@northwind.test",
                            department="Sales", job_title="Clerk") for n in (4, 5)]
        s.add_all(hires)
        s.commit()
        org["a"], org["b"] = (hire.id for hire in hires)
    org["admin"] = headers_for(TestClient(app), org["tid"], "org_admin")
    return org


def _recompute(org: dict):
    """An administrator's Recompute (POST .../recompute), on a client of its own."""
    return TestClient(app).post(f"/api/v1/tenants/{org['tid']}/recompute", headers=org["admin"])


def _floor(org: dict, hire: str):
    """The portal's floor write of 35 for a hire (POST .../portal/employees/{id}/risk-floor)."""
    return TestClient(app).post(f"/api/v1/tenants/{org['tid']}/portal/employees/{org[hire]}/risk-floor",
                                json={"value": 35}, headers={"X-Portal-Token": TOKEN})


REQUESTS = {"recompute": _recompute, "floor A": lambda org: _floor(org, "a"),
            "floor B": lambda org: _floor(org, "b")}


def _stamps(tid: str) -> set[datetime]:
    """Every computed_at of the organisation's stored scores - its people's and its campaign scores'."""
    e, c = m.EmployeeScoreRow, m.CampaignScoreRow
    with base.SessionLocal() as s:
        return set(s.scalars(select(e.computed_at).where(e.tenant_id == tid))) | \
            set(s.scalars(select(c.computed_at).where(c.tenant_id == tid)))


def _newest(tid: str) -> datetime | None:
    e = m.EmployeeScoreRow
    with base.SessionLocal() as s:
        return s.execute(select(func.max(e.computed_at)).where(e.tenant_id == tid)).scalar()


def _counts(stored: dict) -> dict[str, tuple[int, int]]:
    """Each person's stored (campaigns scored, campaigns engaged with)."""
    return {person: (row[4], row[6]) for person, row in stored["people"].items()}


class _Writes:
    """The writers' stores held: every call of persist_scores through the routes' own names for it
    (api/routes.py, routes_portal.py) waits at its start - its route has read and scored - until the test
    lets it go; then the real one is called. Numbered in the order they come. Put back on leaving."""

    def __init__(self, calls: int = 2):
        self.arrived = [threading.Event() for _ in range(calls)]
        self.go = [threading.Event() for _ in range(calls)]
        self.done = [threading.Event() for _ in range(calls)]
        self.answers: list = [None] * calls
        self._next, self._lock = iter(range(calls)), threading.Lock()
        self._real = {module: module.persist_scores for module in (routes, routes_portal)}

    def __enter__(self) -> _Writes:
        for module, real in self._real.items():
            module.persist_scores = self._held(real)
        return self

    def __exit__(self, *exc) -> None:
        for event in self.go:                  # nothing left waiting, whatever happened
            event.set()
        for module, real in self._real.items():
            module.persist_scores = real

    def _held(self, real):
        def store(*args, **kwargs):
            with self._lock:
                n = next(self._next)
            self.arrived[n].set()
            assert self.go[n].wait(WAIT_S), f"store {n} was never let go"
            try:
                self.answers[n] = real(*args, **kwargs)
                return self.answers[n]
            finally:
                self.done[n].set()
        return store

    def let(self, n: int) -> None:
        """Let the n-th store go, and wait until it is through."""
        self.go[n].set()
        assert self.done[n].wait(WAIT_S), f"store {n} did not finish"


def _in_turn(org: dict, first: str, second: str, first_writes: bool) -> dict:
    """`first`'s request, then `second`'s, each in a thread of its own and held after its read: the second
    starts once the first has read, the clock has moved on and one has clicked Spring (so the second's read
    moment is the later one, and its read holds the click). Then their stores are let go - the first's first
    when `first_writes`. Their answers, and after each store the stored scores' stamps and row ids."""
    with _Writes() as writes, ThreadPoolExecutor(max_workers=2) as pool:
        one = pool.submit(REQUESTS[first], org)
        assert writes.arrived[0].wait(WAIT_S), f"{first} never reached its store"
        _after_a_tick()
        _event(org, org["people"][0], org["spring"])              # one clicks Spring: after the first read
        two = pool.submit(REQUESTS[second], org)
        assert writes.arrived[1].wait(WAIT_S), f"{second} never reached its store"
        after = {}
        for n in ((0, 1) if first_writes else (1, 0)):
            writes.let(n)
            after[n] = (_stamps(org["tid"]), _score_ids(org["tid"]))
        return {"answers": (one.result(WAIT_S), two.result(WAIT_S)), "after": after,
                "persisted": tuple(writes.answers)}


# --- T3: of two writers, the newer read's scores stay - whichever stores last ------------------------------
READERS = [("recompute", "floor A"), ("floor A", "recompute"), ("floor A", "floor B"), ("floor B", "floor A")]
CASES = [(first, second, first_writes) for first, second in READERS for first_writes in (True, False)]


def _case(first: str, second: str, first_writes: bool) -> None:
    """One order of two writers' reads and stores - derived by hand:

    * Stored at the end, in every order: the second read's scores - it read after the first and after the
      click, and every floor written was committed before it: one has Winter and Spring, both engaged with
      (a click each) - (2, 2); two Winter - (1, 1); a hire whose floor was written held at it (FLOORED),
      one whose floor was not at 0.0, Low (NOT_FLOORED).
    * The first stores first: it stores its own (one stamp, its read's moment), then the second stores over
      them (one stamp, later). It stores last: the second's are newer - it LEAVES them: the same stamp and
      the same rows after it as before, and persist_scores answers their stamp.
    * Their answers: Recompute's as before - the tenant's id, the four active people it scored (one, two,
      A, B; not the one who left), its campaign scores (Winter for one and two - and Spring for one when it
      read after the click) - plus `left` and `newer_scores_at` when it left the stored scores; the floor
      write's, the hire's stored row in either case - its floor held: 35.0, Moderate, nothing scored."""
    org = _org()
    tid, one, two = org["tid"], *org["people"]
    run = _in_turn(org, first, second, first_writes)
    stored = _stored(tid)
    assert _counts(stored) == {one: (2, 2), two: (1, 1), org["a"]: (0, 0), org["b"]: (0, 0)}
    floored = {hire for name, hire in (("floor A", "a"), ("floor B", "b")) if name in (first, second)}
    assert {hire: stored["people"][org[hire]] for hire in ("a", "b")} == \
        {hire: FLOORED if hire in floored else NOT_FLOORED for hire in ("a", "b")}
    final, _ = run["after"][1 if first_writes else 0]          # after the last store
    assert len(final) == 1, final                               # every row of one store: one stamp
    if first_writes:                                            # the first stored its own, then the second
        assert len(run["after"][0][0]) == 1 and max(run["after"][0][0]) < max(final)
        assert run["persisted"] == (None, None)
    else:                                                       # the first left the second's as they were
        assert run["after"][0] == run["after"][1]
        assert run["persisted"] == (max(final), None)
    for name, answer, read in zip((first, second), run["answers"], ("first", "second"), strict=True):
        assert answer.status_code == 200, (name, answer.text)
        if name == "recompute":
            expected = {"tenant_id": tid, "employees_scored": 4,
                        "campaign_scores": 3 if read == "second" else 2}
            if read == "first" and not first_writes:
                expected.update(left=LEFT, newer_scores_at=max(final).isoformat())
            assert answer.json() == expected
        else:
            signal = answer.json()
            assert (signal["hrs"], signal["hrs_band"], signal["campaigns_scored"],
                    signal["campaigns_engaged"], signal["risk_floor"]) == (35.0, "Moderate", 0, 0, 35.0), name


@pytest.mark.parametrize("first, second, first_writes", CASES)
def test_the_newer_reads_scores_stay_whichever_stores_last(fresh_db, first, second, first_writes):
    _case(first, second, first_writes)


def _a_store_during_the_read(writer: str) -> None:
    """Each route's read moment comes just before its read, not after it: a whole store made between that
    moment and the read's first query - here the nightly step's, which reads and stores in that window
    (the route's read wrapped, the real one called after it) - read after the route's moment, so it is newer
    and stays (each of the route's queries reads what is committed when it runs: a store from then on may
    hold what part of its read did not see). By hand: the step read one's and two's Winter clicks and A
    with no floor - or, in the floor write's case, A held at 35.0, its floor committed before the route's
    read moment; the route leaves the step's rows - their stamp, the step's read moment, stays. Recompute
    answers as before - 4 people, 2 campaign scores - plus `left` and that stamp; the floor write answers
    with A's stored row, the step's: FLOORED."""
    org = _org()
    module = routes if writer == "recompute" else routes_portal
    real, seen = module.score_tenant_from_db, {}

    def reading(db, tenant_id, *args, **kwargs):
        if not seen:
            _after_a_tick()
            seen["stepped"] = upkeep.recompute_organisation(tenant_id, NIGHT, NIGHT)
            seen["stamps"], seen["ids"] = _stamps(tenant_id), _score_ids(tenant_id)
        return real(db, tenant_id, *args, **kwargs)
    module.score_tenant_from_db = reading
    try:
        answer = REQUESTS[writer](org)
    finally:
        module.score_tenant_from_db = real
    [stamp] = seen["stamps"]
    assert seen["stepped"] is True and answer.status_code == 200, answer.text
    assert (_stamps(org["tid"]), _score_ids(org["tid"])) == (seen["stamps"], seen["ids"])
    if writer == "recompute":
        assert answer.json() == {"tenant_id": org["tid"], "employees_scored": 4, "campaign_scores": 2,
                                 "left": LEFT, "newer_scores_at": stamp.isoformat()}
    else:
        assert (answer.json()["hrs"], answer.json()["hrs_band"]) == (35.0, "Moderate")
        assert _stored(org["tid"])["people"][org["a"]] == FLOORED


@pytest.mark.parametrize("writer", ["recompute", "floor A"])
def test_a_store_made_during_a_routes_read_is_newer_and_stays(fresh_db, writer):
    _a_store_during_the_read(writer)


def _the_look_and_the_store_are_one_step() -> None:
    """Under the organisation's lock the look at the stored scores and the store are ONE step: two stores at
    once - the older read's (a Recompute) looks first, finds nothing stored, and is held there, after its
    look and before its write (persist._newer wrapped, the real one called); the newer read's (a floor write,
    after one's click) comes to the lock meanwhile and WAITS there - SQLite's write lock, taken by the no-op
    UPDATE; Postgres' row lock - for as long as the older one is held (a second here); then, once the older
    one has stored, it looks, finds their stamp older than its read, and stores its own. Without the lock
    around the look - or with the look before it - the newer store would go through while the older one is
    held, and the older one's write would then put its scores over it. By hand: the Recompute stores (4
    people, 2 campaign scores, no `left`); the floor write's scores stay: one (2, 2), A held at the floor."""
    org = _org()
    one = org["people"][0]
    looked, go_on, looks = threading.Event(), threading.Event(), []
    real = persist._newer

    def look(session, tenant_id, read_at):
        newer = real(session, tenant_id, read_at)
        looks.append(newer)
        if len(looks) == 1:
            looked.set()
            assert go_on.wait(WAIT_S)
        return newer
    persist._newer = look
    try:
        with _Writes() as writes, ThreadPoolExecutor(max_workers=2) as pool:
            older = pool.submit(_recompute, org)
            assert writes.arrived[0].wait(WAIT_S)
            _after_a_tick()
            _event(org, one, org["spring"])
            newer = pool.submit(_floor, org, "a")
            assert writes.arrived[1].wait(WAIT_S)
            writes.go[0].set()                         # the older read's store: its lock, its look - held
            assert looked.wait(WAIT_S)
            writes.go[1].set()                         # the newer read's store comes to the lock meanwhile
            waited = not writes.done[1].wait(1.0)      # ... and waits there while the older one is held
            go_on.set()
            assert writes.done[0].wait(WAIT_S) and writes.done[1].wait(WAIT_S)
            answers = older.result(WAIT_S), newer.result(WAIT_S)
    finally:
        go_on.set()
        persist._newer = real
    assert waited, "the newer store went through while the older one was held after its look"
    assert looks == [None, None] and writes.answers == [None, None]
    assert answers[0].json() == {"tenant_id": org["tid"], "employees_scored": 4, "campaign_scores": 2}
    assert answers[1].status_code == 200 and answers[1].json()["hrs"] == 35.0
    stored = _stored(org["tid"])
    assert _counts(stored)[one] == (2, 2) and stored["people"][org["a"]] == FLOORED


def test_the_look_and_the_store_are_one_step_under_the_lock(fresh_db):
    _the_look_and_the_store_are_one_step()


def every_case_at_once() -> None:
    """Every order of _case, a store during each route's read and the look under the lock, one after the
    other - for test_postgres.py (the row lock and the stamps there)."""
    for first, second, first_writes in CASES:
        _case(first, second, first_writes)
    for writer in ("recompute", "floor A"):
        _a_store_during_the_read(writer)
    _the_look_and_the_store_are_one_step()


# --- S1: a store that READ before the nightly step is older, whenever it was written ------------------------
def test_a_recompute_read_before_the_night_and_stored_during_its_scoring_is_older(nightly):  # noqa: F811
    """A Recompute reads; one clicks Spring; the step reads (the click with it) and scores; the Recompute's
    store goes through then, before the step's lock - its rows were written after the step's read, but read
    before it. The step stores its own, over them: one's click stays in the stored scores."""
    org = _org()
    tid, one, two = org["tid"], *org["people"]
    real = upkeep._lock_organisation
    with _Writes(calls=1) as writes, ThreadPoolExecutor(max_workers=1) as pool:
        recompute = pool.submit(_recompute, org)
        assert writes.arrived[0].wait(WAIT_S)
        _after_a_tick()
        _event(org, one, org["spring"])

        def lock(db, tenant_id):              # after the step's read and scoring: the Recompute stores first
            if not writes.done[0].is_set():
                writes.let(0)
            return real(db, tenant_id)
        upkeep._lock_organisation = lock
        try:
            assert upkeep.recompute_organisation(tid, NIGHT, NIGHT) is True
        finally:
            upkeep._lock_organisation = real
        answer = recompute.result(WAIT_S)
    # by hand: the Recompute read one's and two's Winter clicks - 4 active people, 2 campaign scores - and
    # stored them; the step read one's Spring click too: (2, 2), two (1, 1), 3 campaign scores - which stay
    assert (answer.status_code, answer.json()) == (200, {"tenant_id": tid, "employees_scored": 4,
                                                         "campaign_scores": 2})
    assert _counts(_stored(tid)) == {one: (2, 2), two: (1, 1), org["a"]: (0, 0), org["b"]: (0, 0)}
    [(at, detail)] = _rows(tid)
    assert (at, detail["employees_scored"], detail["campaign_scores"]) == (NIGHT, 4, 3)
    assert "left" not in detail
    [(level, line, _)] = nightly.having(tid)
    assert level == "INFO" and line.startswith(
        f"upkeep: the nightly recompute stored the scores of organisation {tid}: 4 people, 3 campaign scores")


# --- the stamp: when the events were read -----------------------------------------------------------------
def test_every_stored_row_is_stamped_with_its_reads_moment_which_the_overview_shows(fresh_db):
    """Recompute held between its read and its store, the clock moved on meanwhile: its rows - every
    person's and every campaign score - carry ONE stamp, from before the hold (its read), not from the store.
    The Overview's summary serves it as "Scores as of"."""
    org = _org()
    before = m._now()
    with _Writes(calls=1) as writes, ThreadPoolExecutor(max_workers=1) as pool:
        recompute = pool.submit(_recompute, org)
        assert writes.arrived[0].wait(WAIT_S)
        _after_a_tick()
        held = m._now()                        # its read is done: its read moment is before this
        _after_a_tick()
        writes.let(0)
        assert recompute.result(WAIT_S).status_code == 200
    [stamp] = _stamps(org["tid"])
    assert before <= stamp < held
    summary = TestClient(app).get(f"/api/v1/tenants/{org['tid']}/dashboard/summary", headers=org["admin"])
    assert summary.status_code == 200 and summary.json()["scores_as_of"] == stamp.isoformat()


# --- the floor write's read moment comes after its floor is committed --------------------------------------
def test_a_store_made_while_the_floor_is_being_written_is_older_than_the_floor_writes_read(fresh_db):
    """A Recompute that reads and stores while the floor write is between setting the floor and committing
    it (its audit row added - routes_portal._audit) reads no floor; the floor write's read moment comes after
    the floor's commit, so that Recompute's scores are older than its own, and it stores them over: A held
    at the floor. Taken before the commit, the Recompute would count as newer and its 0.0 would stay."""
    org = _org()
    real, answers = routes_portal._audit, []

    def audit(db, tenant_id, action, detail=None):
        real(db, tenant_id, action, detail)
        if not answers:
            _after_a_tick()                    # its read moment later than any taken before the floor's set
            answers.append(_recompute(org))
    routes_portal._audit = audit
    try:
        floor = _floor(org, "a")
    finally:
        routes_portal._audit = real
    assert [(r.status_code, r.json()["employees_scored"]) for r in answers] == [(200, 4)]
    assert "left" not in answers[0].json()
    assert floor.status_code == 200 and floor.json()["hrs"] == 35.0
    assert _stored(org["tid"])["people"][org["a"]] == FLOORED


# --- a floor write that leaves them answers 200 for an organisation whose other secrets cannot be read ------
def test_a_floor_write_that_left_them_answers_where_the_secrets_cannot_be_read(fresh_db):
    """The left store ends its transaction with a commit - nothing written - never a rollback: a rollback
    would expire the organisation's row that the portal's token check loaded with its other secrets
    deferred, and the answer's read of its name would then load it whole - a CryptoError, a 500 (the second
    review's R3). The organisation's five other secrets saved under another key
    (test_requests_secret_it_cannot_read); the nightly step reads after the floor write and stores first."""
    from app.tests.test_requests_secret_it_cannot_read import OTHER, _under_another_key
    org = _org()
    _under_another_key(org["tid"], OTHER)
    with _Writes(calls=1) as writes, ThreadPoolExecutor(max_workers=1) as pool:
        floor = pool.submit(_floor, org, "a")
        assert writes.arrived[0].wait(WAIT_S)
        _after_a_tick()
        assert upkeep.recompute_organisation(org["tid"], NIGHT, NIGHT) is True   # read later, stored first
        writes.let(0)
        answer = floor.result(WAIT_S)
    assert writes.answers[0] == _newest(org["tid"])               # it left the step's
    assert answer.status_code == 200, answer.text
    assert (answer.json()["hrs"], answer.json()["hrs_band"]) == (35.0, "Moderate")
    assert _stored(org["tid"])["people"][org["a"]] == FLOORED


# --- the documents say it ----------------------------------------------------------------------------------
def _text(name: str) -> str:
    return " ".join((DOCS / name).read_text(encoding="utf-8").split())


def test_the_guide_says_when_the_scores_were_read_and_that_the_newer_read_wins():
    guide = _text("Administration.md")
    dates = guide[guide.index("### The Overview's dates"):guide.index("## Two-step sign-in")]
    assert ("The Overview's tiles, risk bands and department heatmap are drawn from the scores saved at the "
            "last recompute (**Recompute**, the portal's floor write or the nightly one below), and each "
            "says when the events those scores count were read (\"Scores as of ...\": the moment that "
            "recompute began to read them; the scores are worked out from what it read).") in dates
    assert "each says when those were computed" not in dates
    assert ("Two recomputes can overlap - a **Recompute** while the portal writes a new hire's floor, or "
            "while the nightly one runs. The scores of the one that read the events later are kept, "
            "whichever of the two finishes first: the other, read earlier, leaves them as they are and saves "
            "nothing of its own.") in dates


def test_the_gophish_guide_says_what_recomputes_answer_says_when_it_left_them():
    gophish = _text("GoPhish_Integration.md")
    section = gophish[gophish.index("## 7. Recompute scores"):gophish.index("## 8.")]
    assert ("Its answer counts what it scored (`employees_scored`, `campaign_scores`); when scores read "
            "after its own read were saved first - by another recompute, the portal's floor write or the "
            f"nightly one - it leaves those as they are and says so: `\"left\": \"{LEFT}\"`, with "
            "`newer_scores_at`, when those were read.") in section
