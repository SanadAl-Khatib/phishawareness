"""Phase 9b, chat 65 (the second review's T2; the manager's call N3080): the read-moment rule is bounded by
the present. A writer leaves the stored scores when they were read later than its own read
(test_scores_read_moment.py) - but a stored stamp later than NOW is no newer read: the clock was moved forward
and back (for a demo of decay, say), or another host's clock runs ahead. Unbounded, the nightly step left the
organisation's scores every night - and Recompute and the floor write left them too - until the clock caught
up with that stamp: new clicks were never stored, the portal's counts and bands froze, and nothing above INFO
said why; the Overview's note on old scores could not show either (their age was negative).

Now such a stamp counts as older: the scores are replaced as usual, and the server log says so - one
WARNING, naming the organisation, the stamp and the present (never a secret); the new rows carry the new
read's moment, so the next store has nothing to say. The stamps are moved a day ahead with SQL, as such a
clock would leave them; nothing of the code is replaced."""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import update

import app.db.base as base
from app.accounts import upkeep
from app.db import models as m
from app.scoring import persist
from app.scoring.service import score_tenant_from_db
from app.tests.test_nightly_recompute import (  # noqa: F401 - heard, nightly: its fixtures
    NIGHT,
    _event,
    _rows,
    _stored,
    heard,
    nightly,
)
from app.tests.test_scores_read_moment import _after_a_tick, _counts, _org, _recompute, _stamps
from app.tests.test_upkeep_failure_names import _Heard

AHEAD = timedelta(days=1)
GUIDE = Path(__file__).resolve().parents[3] / "docs" / "Administration.md"


@pytest.fixture
def said(monkeypatch) -> _Heard:
    """What persist_scores says, as heard."""
    catch = _Heard()
    monkeypatch.setattr(persist, "log", catch, raising=False)
    return catch


def _a_day_ahead(tid: str):
    """The organisation's stored scores - its people's and its campaign scores' - stamped a day after now, as
    a clock moved forward for a Recompute and back again leaves them. The stamp."""
    stamp = m._now() + AHEAD
    with base.SessionLocal() as s:
        for model in (m.EmployeeScoreRow, m.CampaignScoreRow):
            s.execute(update(model).where(model.tenant_id == tid).values(computed_at=stamp))
        s.commit()
    assert _stamps(tid) == {stamp}
    return stamp


def _warning(tid: str, stamp) -> str:
    return (f"scoring: the stored scores of organisation {tid} are stamped {stamp.isoformat()}, later than "
            "the present (")


def test_the_nightly_step_stores_over_scores_stamped_ahead_and_says_it_once(nightly, said):  # noqa: F811
    org = _org()
    tid, one, two = org["tid"], *org["people"]
    assert _recompute(org).status_code == 200
    stamp = _a_day_ahead(tid)
    _event(org, one, org["spring"])                     # one clicks Spring after that Recompute
    before = m._now()
    assert upkeep.recompute_organisation(tid, NIGHT, NIGHT) is True
    # by hand: the step read one's Spring click and both Winter clicks - (2, 2), two (1, 1), A and B none: 4
    # people, 3 campaign scores - and stored them, its row saying so; its rows carry its read's moment
    assert _counts(_stored(tid)) == {one: (2, 2), two: (1, 1), org["a"]: (0, 0), org["b"]: (0, 0)}
    [(at, detail)] = _rows(tid)
    assert (at, detail["employees_scored"], detail["campaign_scores"]) == (NIGHT, 4, 3)
    assert "left" not in detail
    [now] = _stamps(tid)
    assert before <= now < stamp
    [(level, line, exc)] = said.records
    assert (level, exc) == ("WARNING", None)
    assert line.startswith(_warning(tid, stamp))
    assert line.endswith(") - has the clock moved back? They count as older: replaced as usual")
    # once: the next store finds the step's rows - stamped with its read, older than its own, never ahead
    answer = _recompute(org)
    assert (answer.status_code, "left" in answer.json()) == (200, False)
    assert len(said.records) == 1


def test_recompute_stores_over_scores_stamped_a_day_ahead_and_says_it(fresh_db, said):
    """Recompute, as the nightly step: it stores - its answer has no `left` - and the server log says it."""
    org = _org()
    tid = org["tid"]
    assert _recompute(org).status_code == 200
    stamp = _a_day_ahead(tid)
    before = m._now()
    answer = _recompute(org)
    # by hand: one's and two's Winter clicks - 4 active people, 2 campaign scores
    assert (answer.status_code, answer.json()) == (200, {"tenant_id": tid, "employees_scored": 4,
                                                         "campaign_scores": 2})
    [now] = _stamps(tid)
    assert before <= now < stamp
    [(level, line, _)] = said.records
    assert level == "WARNING" and line.startswith(_warning(tid, stamp))


def test_a_stamp_up_to_the_present_is_still_a_newer_read(fresh_db, said):
    """The bound is the present, not the writer's own read moment: stored scores read later than its read -
    here a Recompute's, stored between this writer's read and its store - and not after now stay, as
    before, and nothing is said."""
    org = _org()
    tid = org["tid"]
    read_at = m._now()
    with base.SessionLocal() as s:
        scores = score_tenant_from_db(s, tid)
    _after_a_tick()
    assert _recompute(org).status_code == 200            # read later, stored first
    [theirs] = _stamps(tid)
    with base.SessionLocal() as s:
        assert persist.persist_scores(s, tid, *scores, read_at=read_at) == theirs
    assert _stamps(tid) == {theirs} and said.records == []


def test_the_guide_says_a_stamp_after_the_present_counts_as_older():
    guide = " ".join(GUIDE.read_text(encoding="utf-8").split())
    dates = guide[guide.index("### The Overview's dates"):guide.index("## Two-step sign-in")]
    assert ("Saved scores stamped later than the server's present, because its clock was moved forward and "
            "back, count as older: they are replaced as usual, and the server log says so.") in dates
