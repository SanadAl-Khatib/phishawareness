"""FX55 (Phase 7b review: found by the main session reading fix run 5; design
call N521): the portal's summary claims of two processes that summarise in the
same clock tick (Windows ticks in about 15 ms - both workers' first summary a
minute after a shared start) are told apart. Before, a run took as its own
every entry marked with its `now`: it counted the other run's entries too,
and, when PhishAwareness throttled it, put them ALL back - the other run had
told them, and they were counted again the next day. Now each run marks its
claims with a value of its own (FX88: a fresh random value per run), and a
run counts and puts back only what carries it. Only httpx (the outermost
I/O) is faked."""
from __future__ import annotations

from sqlalchemy import update

import app.db as dbm
from app import models as m
from app import upkeep
from app.tests import test_portal_summary_job as job_tests
from app.tests.test_portal_summary_job import NOTHING, T0, THROTTLED, _entry, _summarised, _told

backend, people = job_tests.backend, job_tests.people


def _another_run_takes_in_the_same_tick(monkeypatch, entry_id):
    """Another process's run claims `entry_id` between this run's read and its
    claim - marked with the SAME `now` (one clock tick)."""
    read = upkeep._new_entries

    def read_then_another_claims(db, now):
        rows = read(db, now)
        with dbm.SessionLocal() as other:
            other.execute(update(m.PortalSignInEvent).where(m.PortalSignInEvent.id == entry_id)
                          .values(summarised_at=now, summary_run="another-run"))     # its own value (FX88)
            other.commit()
        return rows
    monkeypatch.setattr(upkeep, "_new_entries", read_then_another_claims)


def test_an_entry_another_run_took_in_the_same_tick_is_not_this_runs(backend, people, monkeypatch):
    theirs, mine = _entry(people["ann"]), _entry(people["bob"], "code_lock")
    _another_run_takes_in_the_same_tick(monkeypatch, theirs)
    assert upkeep.summarise(T0) == 1
    assert _told(backend) == [{**NOTHING, "entries": 1, "high": 1, "employees": 1}]
    assert (_summarised(theirs), _summarised(mine)) == (T0, T0)


def test_a_throttled_run_puts_back_only_what_it_claimed(backend, people, monkeypatch):
    theirs, mine = _entry(people["ann"]), _entry(people["bob"], "code_lock")
    _another_run_takes_in_the_same_tick(monkeypatch, theirs)
    backend.answer = THROTTLED
    assert upkeep.summarise(T0) == 0
    assert (_summarised(theirs), _summarised(mine)) == (T0, None)    # the other run's claim stays
