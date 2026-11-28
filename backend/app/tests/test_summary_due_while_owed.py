"""FX128 (the final review's FS-4, N638): the upkeep job keeps the administrators' summary DUE while a
put-back of an organisation's claim is owed (FX104): its next run - five minutes on - pays it back first and
says those lines, and the summary counts as done only when its step went through AND nothing is owed. So the
ERROR's "the next run tries again" is true in both cases the job left a day late: (B) lines no
administrator got whose put-back met the busy database; (C) a run whose own pay-back failed while the rest of
it went through. Through Job.run_once - summarise's only caller - as the review's proof
(pt_c47/rr3/final_server/proof/test_fs_fx104_through_the_job.py).
The database is a file; another writer (a second sqlite3 connection, BEGIN IMMEDIATE) takes its write lock
where the test says; only the clock and the mail transport are replaced besides; the country-data step does
nothing (nothing of it is under test)."""
from __future__ import annotations

import sqlite3
from datetime import timedelta

import pytest

from app.accounts import upkeep
from app.mail import mailer, templates
from app.tests import test_summary_put_back_owed as owed

tid, clock, org = owed.tid, owed.clock, owed.org          # Northwind on Block, no country data: a line
quick_busy, heard = owed.quick_busy, owed.heard          # its fixtures, and its autouse one:
_nothing_owed_or_said = owed._nothing_owed_or_said


@pytest.fixture(autouse=True)
def _no_country_data_step(monkeypatch):
    monkeypatch.setattr(upkeep.country_data, "upkeep_step", lambda now: False)


def test_lines_no_administrator_got_are_said_by_the_jobs_next_run(org, clock, quick_busy, heard,
                                                                   monkeypatch):
    t0 = clock[0]
    job = upkeep.Job(started=t0 - timedelta(minutes=2))      # its first summary is due now
    holder = sqlite3.connect(quick_busy, timeout=0.3)
    real = mailer.send

    def refused(mail):                                       # the mail server says no - meanwhile another
        if not holder.in_transaction:                        # writer takes the lock, before the claim is back
            holder.execute("BEGIN IMMEDIATE")
        raise mailer.MailError("the mail server said no")
    monkeypatch.setattr(mailer, "send", refused)
    try:
        job.run_once(t0)                                     # the step went through: none sent, a claim owed
    finally:
        holder.rollback()
        holder.close()
    monkeypatch.setattr(mailer, "send", real)
    assert len(upkeep._owed) == 1 and job.summarised is None            # still due: something is owed
    job.run_once(t0 + timedelta(minutes=5))                  # "the next run tries again": paid back, and said
    assert upkeep._owed == {} and owed._lines_told(org["admin"]) == [templates.COUNTRIES_SUBJECT]
    assert job.summarised == t0 + timedelta(minutes=5)      # done: nothing owed
    assert heard.about_the_lines() == [("ERROR", owed.OWED), ("WARNING", owed.PAID)]


def test_a_pay_back_that_fails_in_a_run_that_goes_through_keeps_the_summary_due(org, clock, quick_busy,
                                                                                 heard, monkeypatch):
    t0 = clock[0]
    owed._entry(org, clock)                                  # one entry, so the entries' claim writes
    job = upkeep.Job(started=t0 - timedelta(minutes=2))
    holder = sqlite3.connect(quick_busy, timeout=0.3)
    real_claim = owed._busy_at_the_entries(holder, monkeypatch)
    try:
        job.run_once(t0)                                     # run 1 fails at the entries: the claim is owed
    finally:
        holder.rollback()
    monkeypatch.setattr(upkeep, "_claim_for_summary", real_claim)
    assert len(upkeep._owed) == 1 and job.summarised is None
    real_pay = upkeep._pay_back

    def busy_at_the_pay_back(now):                           # run 2: the writer holds the lock only while
        holder.execute("BEGIN IMMEDIATE")                    # the put-back is tried, then lets it go
        try:
            real_pay(now)
        finally:
            holder.rollback()
    monkeypatch.setattr(upkeep, "_pay_back", busy_at_the_pay_back)
    job.run_once(t0 + timedelta(minutes=5))                  # its pay-back fails, the rest goes through
    monkeypatch.setattr(upkeep, "_pay_back", real_pay)
    holder.close()
    assert len(upkeep._owed) == 1 and owed._lines_told(org["admin"]) == []
    assert job.summarised is None                            # still due: the claim is owed
    job.run_once(t0 + timedelta(minutes=10))                 # the next run: paid back, and said
    assert upkeep._owed == {} and owed._lines_told(org["admin"]) == [templates.COUNTRIES_SUBJECT]
    assert job.summarised == t0 + timedelta(minutes=10)
