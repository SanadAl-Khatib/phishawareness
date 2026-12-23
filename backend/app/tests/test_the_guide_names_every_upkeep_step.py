"""The administrators' guide's list of the upkeep job's work - "*The upkeep job* runs in the backend's own
thread every 5 minutes: ..." (its sign-in watch's "Running it (ops notes)") - names every step the job runs
(Phase 9b, chat 65 - the builders' found item of chat 64: it left out the nightly recompute, 3a88418, and
the country data's step, Phase 7b). Held to the code: the steps are read from upkeep.Job.run_once itself,
so a step added there fails here until the guide - and STEPS - follow; what the list says of the country
data's step is held to refresh.upkeep_step, its order to run_once's. The guide is read as a file, its lines
joined."""
from __future__ import annotations

import inspect
import re
from datetime import timedelta
from pathlib import Path

from app.accounts import upkeep
from app.countries import refresh

GUIDE = Path(__file__).resolve().parents[3] / "docs" / "Administration.md"
# each step, by the name run_once gives _step, and what the guide's list says of it
STEPS = {
    "the wrong passwords' write": "1. writes the wrong-password counts;",
    "the delayed sign-in emails": "2. sends the delayed emails;",
    "the 90-day cleanup": "3. once a day, deletes what is old (the table below);",
    "the country data": ("4. reads the country data's saved table again when another writer changed it and, "
                         "once a day, refreshes it: with the download on, the registries' file is fetched "
                         "when it changed, in a thread of its own so that the other steps do not wait;"),
    "the administrators' summary": "5. once a day, sends the administrators' summary;",
    "the nightly recompute": ("6. once a night, recomputes every organisation's scores "
                              "([\"The nightly recompute\"]"),
    "the -wal's checkpoint": "7. on SQLite, empties the `-wal` file into the database.",
}
IN_ORDER = tuple(STEPS)          # the guide numbers them all, in the job's own order


def _steps() -> list[str]:
    """The steps of a run, in their order: the names run_once gives _step."""
    return re.findall(r'_step\(\s*"([^"]+)"', inspect.getsource(upkeep.Job.run_once))


def _item() -> str:
    """The guide's part on the job, its lines joined: from its heading to the next one."""
    text = " ".join(GUIDE.read_text(encoding="utf-8").split())
    start = text.index("### The upkeep job This job runs in the backend's own thread every 5 minutes. "
                       "In this order it")
    return text[start:text.index(" ### ", start + 1)]


def test_the_guide_names_every_step_the_upkeep_job_runs():
    assert sorted(_steps()) == sorted(STEPS)
    for step, said in STEPS.items():
        assert said in _item(), step


def test_its_order_is_the_jobs_where_it_gives_one():
    """Every step, numbered as run_once runs them; the checkpoint last."""
    steps, item = _steps(), _item()
    assert [steps.index(step) for step in IN_ORDER] == sorted(steps.index(step) for step in IN_ORDER)
    assert steps[-1] == "the -wal's checkpoint"
    said = [item.index(STEPS[step]) for step in IN_ORDER]
    assert said == sorted(said)


def test_what_it_says_of_the_country_datas_step_is_the_codes():
    """At every run the saved table is read when another writer changed it; the refresh is due once a day;
    with the download on it runs in a thread of its own - off, in the job's thread, with nothing to fetch."""
    step = inspect.getsource(refresh.upkeep_step)
    assert "\n    load(now)                                 # a table imported or saved meanwhile" in step
    assert ("\n    if not due(now):\n        return False\n    if not downloading():\n        daily(now)\n"
            in step)
    assert "\n        _start_thread(run)\n" in step
    assert refresh.DAY == timedelta(days=1)
    assert "\n    _next = now + (DAY if done else RETRY)\n" in inspect.getsource(refresh.daily)
    assert "\n    if not downloading():\n        return True\n" in inspect.getsource(refresh.refresh)
