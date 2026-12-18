"""Phase 9b, chat 65 (the two reviews' M4 = P3, its catch-up; the manager's call N3003 (b)): the nightly
recompute's catch-up waits FIRST_DAILY after the job starts, as the cleanup and the summary do. A process's
first run is a new night for it, and the job's thread runs at once (upkeep._loop): a server that was off at
NIGHTLY_RECOMPUTE_AT did the whole write - on SQLite under the database's write lock, sign-ins refused as busy
meanwhile (test_nightly_write_what_waits.py) - seconds after it started. Now nothing of the step runs in the
job's first FIRST_DAILY - neither a listing nor a score; its first run after that does the catch-up: in
production the second, EVERY (5 minutes) after the start, as nothing else wakes the job. The other steps of
those runs are not held back. A night that comes while the job runs is not held back either - after its first
minute, the first run at or after the night's boundary stores, as before.

The job's clock (each run's `now`, its `started`) is the test's; nothing else is replaced."""
from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path

from app.accounts import upkeep
from app.tests.test_nightly_recompute import (  # noqa: F401 - heard, listed, nightly, scored: its fixtures
    EAST,
    NIGHT,
    NIGHT_BEFORE,
    _event,
    _organisation,
    _rows,
    heard,
    listed,
    nightly,
    scored,
)

ROOT = Path(__file__).resolve().parents[3]


def test_at_its_start_the_step_waits_first_daily_then_catches_up(nightly, scored, listed,  # noqa: F811
                                                                    monkeypatch):
    a = _organisation("Northwind")
    delivered = []
    monkeypatch.setattr(upkeep, "deliver", lambda now: delivered.append(now) or 0)
    started = NIGHT + timedelta(hours=7)              # off at 02:00, started at 09:00
    job = upkeep.Job(zone=EAST, started=started)
    assert job._nightly(started) == 0                 # the start: nothing - not even a look at the list
    job.run_once(started)
    job.run_once(started + upkeep.FIRST_DAILY - timedelta(seconds=1))
    assert (scored, listed, _rows(a["tid"])) == ([], [], [])
    job.run_once(started + upkeep.FIRST_DAILY)        # FIRST_DAILY after its start: the catch-up
    assert scored == [a["tid"]] and [at for at, _ in _rows(a["tid"])] == [started + upkeep.FIRST_DAILY]
    # the other steps were not held back: the delayed emails at each of the three runs
    assert delivered == [started, started + upkeep.FIRST_DAILY - timedelta(seconds=1),
                         started + upkeep.FIRST_DAILY]


def test_a_bad_clock_time_is_still_said_at_the_start(nightly, scored, monkeypatch):  # noqa: F811
    """The clock time is read at the job's first run, before the wait: a bad NIGHTLY_RECOMPUTE_AT is said as
    the job starts, once - not a minute later - while the step itself waits."""
    a = _organisation("Northwind")
    monkeypatch.setattr(upkeep.settings, "NIGHTLY_RECOMPUTE_AT", "25:00")
    started = NIGHT + timedelta(hours=7)
    job = upkeep.Job(zone=EAST, started=started)
    job.run_once(started)
    assert scored == []                               # the step waits ...
    [(level, line, _)] = [record for record in nightly.records if "NIGHTLY_RECOMPUTE_AT" in record[1]]
    assert level == "WARNING" and line.endswith("using 02:00")     # ... the bad clock time is said at once
    job.run_once(started + upkeep.EVERY)              # the second run: the catch-up, at 02:00's night
    assert scored == [a["tid"]]
    assert len([record for record in nightly.records if "NIGHTLY_RECOMPUTE_AT" in record[1]]) == 1


def test_in_production_the_catch_up_is_the_jobs_second_run():
    """The job's runs come EVERY apart from its start (nothing else wakes it - upkeep.wake is the tests'):
    the first, at the start, is within FIRST_DAILY; the second is not."""
    assert upkeep.FIRST_DAILY == timedelta(minutes=1) and upkeep.EVERY == timedelta(minutes=5)
    assert timedelta(0) < upkeep.FIRST_DAILY <= upkeep.EVERY


def test_a_night_that_comes_while_the_job_runs_is_not_held_back(nightly, scored):  # noqa: F811
    a = _organisation("Northwind")
    started = NIGHT - timedelta(hours=3)              # started at 23:00 the evening before
    job = upkeep.Job(zone=EAST, started=started)
    job.run_once(started)                             # the start: the night before's catch-up waits
    assert scored == []
    job.run_once(started + upkeep.EVERY)              # its second run: the catch-up of the night before
    _event(a, a["people"][0], a["spring"])
    job.run_once(NIGHT - timedelta(minutes=1))        # 01:59: not yet
    job.run_once(NIGHT)                               # 02:00: the night's, at once
    assert scored == [a["tid"], a["tid"]]
    assert [at for at, _ in _rows(a["tid"])] == [started + upkeep.EVERY, NIGHT]
    assert NIGHT_BEFORE < started + upkeep.EVERY < NIGHT


# --- the documents ------------------------------------------------------------------------------------------
def _text(path: Path) -> str:
    """A document, its lines joined - its wrapping is not what is held."""
    return " ".join(path.read_text(encoding="utf-8").split())


def _comments(path: Path) -> str:
    """An .env.example, each line's leading "#" taken off and the lines joined."""
    lines = [re.sub(r"^#", "", line) for line in path.read_text(encoding="utf-8").splitlines()]
    return " ".join(" ".join(lines).split())


def test_the_documents_say_when_it_catches_up():
    every = int(upkeep.EVERY.total_seconds() // 60)
    assert upkeep.FIRST_DAILY == timedelta(minutes=1)        # "a minute" below
    guide = _text(ROOT / "docs" / "Administration.md")
    dates = guide[guide.index("### The Overview's dates"):guide.index("## Two-step sign-in")]
    assert ("or, when the server was off then, at its first run a minute or more after it starts - the job's "
            f"second run, about {every} minutes after the start (it runs every {every} minutes) - not at the "
            "start itself.") in dates
    assert "or at its first run after that when the server was off then" not in dates
    example = _comments(ROOT / "backend" / ".env.example")
    assert ("or, when the server was off then, at the job's first run a minute or more after it starts "
            f"(about {every} minutes after: the job runs every {every} minutes), not at the start itself.") \
        in example
