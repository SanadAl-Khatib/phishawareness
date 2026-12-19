"""Phase 9b, chat 65 (the two reviews' P2 = M2; the manager's call N3002): the nightly recompute never puts
older scores over newer ones. It reads an organisation's events and scores them with no lock - seconds for a
large one - then takes the organisation's lock and writes. A manual Recompute (api/routes.py recompute) or the
portal's floor write (routes_portal.portal_set_risk_floor) that stored the organisation's scores in between
wrote no row the step looks for, and was overwritten with the step's older scores: a click that Recompute had
counted went out of the stored scores again (the portal's kept count fell, and rose at the next recompute - a
second module for one click); a new hire's floor went until the next night.

Now, under the lock, after its look for the night's row: when the organisation's stored scores were READ
after the moment just before the step's read, they stay: the step writes the night's audit row (its claim of
the night), which says it left them, and no score. Since N3080 (the second review's S1 - the read-moment rule
of persist_scores, every writer's: test_scores_read_moment.py) each store stamps its rows with its own read's
moment, models._now() just before its read - until then they were stamped at the insert, after the read and
the scoring, and a store that read BEFORE the step but wrote during its scoring counted as newer.
Strictly after: two reads stamped at the same moment of the clock (it moves in steps of about 16 ms here)
cannot be told apart - the later store replaces the other's, as before the rule. With nothing stored since,
it stores as before.

Each case holds its window open in the step's own code - the lock or the read wrapped, the real one called
inside - and waits for the clock to move on before the other store (_after_a_tick): that store's read moment
is then later than the step's whatever the clock's steps. Only the clock of the read's moment is set, in one
case; nothing else of the code is replaced."""
from __future__ import annotations

import time as clock
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, select

import app.db.base as base
from app.accounts import upkeep
from app.db import models as m
from app.scoring.persist import persist_scores
from app.scoring.service import score_tenant_from_db
from app.tests.test_nightly_recompute import (  # noqa: F401 - heard, nightly, scored: its fixtures
    NIGHT,
    _event,
    _job,
    _organisation,
    _rows,
    _score_ids,
    _stored,
    heard,
    nightly,
    scored,
)

UTC = timezone.utc
LEFT = "newer scores were stored after its read"       # the night's row's word for it (upkeep.NEWER_STORED)
GUIDE = Path(__file__).resolve().parents[3] / "docs" / "Administration.md"


def _after_a_tick() -> None:
    """Wait until the wall clock has moved on: whatever is stamped after this is later than every moment
    read before it - the step's read's moment among them - whatever the clock's steps."""
    before = datetime.now(UTC)
    while datetime.now(UTC) <= before:
        clock.sleep(0.001)


def _recompute(tid: str) -> None:
    """An administrator's Recompute - the route's calls (api/routes.py recompute), as of the night: its read
    moment just before its read (N3080), the read and scoring, the store."""
    with base.SessionLocal() as s:
        read_at = m._now()
        persist_scores(s, tid, *score_tenant_from_db(s, tid, as_of=NIGHT), read_at=read_at)


def _newest(tid: str) -> datetime:
    """When the organisation's newest stored score was read - its stamp (N3080)."""
    e = m.EmployeeScoreRow
    with base.SessionLocal() as s:
        return s.execute(select(func.max(e.computed_at)).where(e.tenant_id == tid)).scalar()


def _counts(stored: dict) -> dict[str, tuple[int, int]]:
    """Each person's stored (campaigns scored, campaigns engaged with) - _stored's fifth and seventh."""
    return {person: (row[4], row[6]) for person, row in stored["people"].items()}


def _meanwhile(store, seen: dict):
    """upkeep._lock_organisation, with `store` run once first - after the step's read and scoring, before
    its lock: what `store` left is kept in `seen`. Once: a store that takes the lock itself goes straight to
    the real one."""
    real, once = upkeep._lock_organisation, []

    def lock(db, tenant_id):
        if not once:
            once.append(tenant_id)
            _after_a_tick()
            store(tenant_id)
            seen.update(stored=_stored(tenant_id), ids=_score_ids(tenant_id), newest=_newest(tenant_id))
        return real(db, tenant_id)
    return lock


def _a_click_and_a_recompute(org: dict):
    """One clicks Spring - then an administrator presses Recompute."""
    def store(tenant_id):
        _event(org, org["people"][0], org["spring"])
        _recompute(tenant_id)
    return store


# --- what another writer stored after the step's read stays ------------------------------------------------
def test_a_recompute_stored_after_its_read_stays(nightly, monkeypatch):  # noqa: F811
    a = _organisation("Northwind")
    one, two = a["people"]
    seen: dict = {}
    monkeypatch.setattr(upkeep, "_lock_organisation", _meanwhile(_a_click_and_a_recompute(a), seen))
    assert upkeep.recompute_organisation(a["tid"], NIGHT, NIGHT) is False        # it stored no score
    # by hand: the step read one's Winter click only - (1 scored, 1 engaged) each; Recompute counted one's
    # Spring click too: two campaigns scored, both engaged with (a click) - and that is what stays
    assert _counts(seen["stored"]) == {one: (2, 2), two: (1, 1)}
    assert (_stored(a["tid"]), _score_ids(a["tid"])) == (seen["stored"], seen["ids"])   # no row written
    [(at, detail)] = _rows(a["tid"])                  # the night's row: its claim, saying what it did
    assert at == NIGHT and set(detail) == {"left", "newer_scores_at", "scoring_seconds"}
    assert detail["left"] == LEFT and detail["newer_scores_at"] == seen["newest"].isoformat()
    assert isinstance(detail["scoring_seconds"], float) and detail["scoring_seconds"] >= 0
    [(level, line, _)] = nightly.having(a["tid"])
    assert level == "INFO" and line == (
        f"upkeep: the nightly recompute left the scores of organisation {a['tid']} as they were - newer ones "
        f"were stored after its read (their events read at {seen['newest'].isoformat()}): a Recompute or the "
        "portal's floor write")


def test_a_floor_written_after_its_read_stays(nightly, monkeypatch):  # noqa: F811
    a = _organisation("Northwind")
    with base.SessionLocal() as s:                     # a new hire, no event yet: read with no floor
        hire = m.Employee(tenant_id=a["tid"], full_name="Northwind 4", email="p4@northwind.test",
                          department="Sales", job_title="Clerk")
        s.add(hire)
        s.commit()
        hire = hire.id

    def floor_write(tenant_id):        # routes_portal.portal_set_risk_floor: the floor committed, then (its
        with base.SessionLocal() as s:  # read moment, N3080) the whole organisation recomputed and stored
            s.get(m.Employee, hire).risk_floor = 35.0
            s.commit()
            read_at = m._now()
            persist_scores(s, tenant_id, *score_tenant_from_db(s, tenant_id, as_of=NIGHT), read_at=read_at)
    seen: dict = {}
    monkeypatch.setattr(upkeep, "_lock_organisation", _meanwhile(floor_write, seen))
    assert upkeep.recompute_organisation(a["tid"], NIGHT, NIGHT) is False
    # by hand: no campaign - 0.0 - held at the floor's 35.0: Moderate (25 to 49), org risk 35.0 x 1.0 (no
    # seniority), nothing scored or engaged with - the summary states the floored HRS (Phase 9c, C3); the
    # step's own scores had 0.0, Low
    held = (35.0, "Moderate", 0.0, 35.0, 0, "HRS 35.0/100 (Moderate), held at the remediation portal's "
            "baseline floor; no campaigns scored yet.", 0)
    assert _stored(a["tid"])["people"][hire] == held
    assert _stored(a["tid"]) == seen["stored"]


def test_a_store_during_its_read_counts_as_newer(nightly, monkeypatch):  # noqa: F811
    """The moment is the one before the read: a store that READ after it - here a whole Recompute between it
    and the read's first query - may hold events part of the read did not see (each query reads what is
    committed when it runs), so it stays too."""
    a = _organisation("Northwind")
    one, two = a["people"]
    real, seen = upkeep.load_tenant_inputs, {}

    def reading(db, tenant_id, *args, **kwargs):
        if not seen:
            _after_a_tick()
            _a_click_and_a_recompute(a)(tenant_id)
            seen["stored"], seen["ids"] = _stored(tenant_id), _score_ids(tenant_id)
        return real(db, tenant_id, *args, **kwargs)
    monkeypatch.setattr(upkeep, "load_tenant_inputs", reading)
    assert upkeep.recompute_organisation(a["tid"], NIGHT, NIGHT) is False
    assert (_stored(a["tid"]), _score_ids(a["tid"])) == (seen["stored"], seen["ids"])
    assert _counts(seen["stored"]) == {one: (2, 2), two: (1, 1)}
    [(_, detail)] = _rows(a["tid"])
    assert detail["left"] == LEFT


def test_its_row_of_the_night_is_the_nights_claim(nightly, scored, monkeypatch):  # noqa: F811
    """Having left them, the step is done with the organisation that night - neither another process nor a
    later run of its own scores it again; the next night it stores its own."""
    a = _organisation("Northwind")
    one = a["people"][0]
    seen: dict = {}
    monkeypatch.setattr(upkeep, "_lock_organisation", _meanwhile(_a_click_and_a_recompute(a), seen))
    job = _job()
    job.run_once(NIGHT)
    scored.clear()
    _job().run_once(NIGHT + timedelta(minutes=5))      # another process - or this one restarted
    job.run_once(NIGHT + timedelta(hours=1))           # this one, later that night
    assert scored == [] and len(_rows(a["tid"])) == 1
    assert (_stored(a["tid"]), _score_ids(a["tid"])) == (seen["stored"], seen["ids"])
    job.run_once(NIGHT + timedelta(days=1))            # the next night: nothing stored since its read
    assert scored == [a["tid"]]
    [_, (at, detail)] = _rows(a["tid"])
    assert (at, detail["employees_scored"], detail["campaign_scores"]) == (NIGHT + timedelta(days=1), 2, 3)
    assert not set(_score_ids(a["tid"]).values()) & set(seen["ids"].values())          # every row its own
    assert _counts(_stored(a["tid"]))[one] == (2, 2)


def test_another_processes_night_stored_meanwhile_is_its_claim_alone(nightly, monkeypatch):  # noqa: F811
    """Another process's nightly recompute of the organisation - its scores AND its row of the night - stored
    between this one's read and its lock: the row is looked for first, so this one writes nothing, not a
    second row saying it left newer scores."""
    a = _organisation("Northwind")
    seen: dict = {}
    other = upkeep.recompute_organisation                # the real step, as another process runs it
    monkeypatch.setattr(upkeep, "_lock_organisation",
                        _meanwhile(lambda tenant_id: other(tenant_id, NIGHT, NIGHT), seen))
    assert other(a["tid"], NIGHT, NIGHT) is False        # this process: its read before the other's store
    [(at, detail)] = _rows(a["tid"])                    # the other's row - one
    assert (at, detail["employees_scored"]) == (NIGHT, 2) and "left" not in detail
    assert (_stored(a["tid"]), _score_ids(a["tid"])) == (seen["stored"], seen["ids"])


# --- what was stored before the read is replaced, as before -------------------------------------------------
def test_scores_stored_before_its_read_are_replaced_as_before(nightly):  # noqa: F811
    a = _organisation("Northwind")
    one, two = a["people"]
    _recompute(a["tid"])                               # an administrator's Recompute, before the night
    before = _score_ids(a["tid"])
    _event(a, one, a["spring"])                        # one clicks Spring after it
    assert upkeep.recompute_organisation(a["tid"], NIGHT, NIGHT) is True
    ids = _score_ids(a["tid"])
    assert set(ids) == set(before) and not set(ids.values()) & set(before.values())     # every row new
    # by hand: the two active people, Winter for each and Spring for one - 3 campaign scores; one (2, 2)
    [(at, detail)] = _rows(a["tid"])
    assert (at, detail["employees_scored"], detail["campaign_scores"]) == (NIGHT, 2, 3)
    assert _counts(_stored(a["tid"])) == {one: (2, 2), two: (1, 1)}


def test_another_organisations_newer_scores_are_not_its_own(nightly, monkeypatch):  # noqa: F811
    """A Recompute of ANOTHER organisation between the read and the lock: this one's scores are its own to
    store."""
    a, b = _organisation("Northwind"), _organisation("Southwind")
    seen: dict = {}
    monkeypatch.setattr(upkeep, "_lock_organisation", _meanwhile(lambda _: _recompute(b["tid"]), seen))
    before = _score_ids(a["tid"])
    assert upkeep.recompute_organisation(a["tid"], NIGHT, NIGHT) is True
    assert before == {} and set(_score_ids(a["tid"])) == set(a["people"])
    [(_, detail)] = _rows(a["tid"])
    assert "left" not in detail and detail["employees_scored"] == 2


def test_scores_stamped_at_the_very_moment_of_its_read_are_not_newer(nightly, monkeypatch):  # noqa: F811
    """Newer is later than the read's moment - not at it: the step's read moment set to the stored scores' own
    stamp (models._now, the clock every writer reads its moment on - the Recompute's stamp was its read's
    moment), and the step stores."""
    a = _organisation("Northwind")
    _recompute(a["tid"])
    stamp, before = _newest(a["tid"]), _score_ids(a["tid"])
    monkeypatch.setattr(m, "_now", lambda: stamp)
    assert upkeep.recompute_organisation(a["tid"], NIGHT, NIGHT) is True
    assert not set(_score_ids(a["tid"]).values()) & set(before.values())
    [(_, detail)] = _rows(a["tid"])
    assert "left" not in detail and detail["employees_scored"] == 2


# --- the guide says it --------------------------------------------------------------------------------------
def test_the_guide_says_its_audit_line_can_say_it_left_newer_scores():
    guide = " ".join(GUIDE.read_text(encoding="utf-8").split())
    dates = guide[guide.index("### The Overview's dates"):guide.index("## Two-step sign-in")]
    assert (f"leaves a `{upkeep.NIGHTLY}` line in its audit log (how many people and campaign scores, and "
            "how long the scoring took - or, when a **Recompute** or the portal's floor write read the "
            "events after it and saved its scores first, that it left those as they were)") in dates
