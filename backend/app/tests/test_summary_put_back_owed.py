"""FX104 (the server re-review's RS2-1; the manager's call N630): a put-back of an organisation's claim on its
sign-in countries lines that fails - the database still busy, as it was when the run stopped (SQLite: another
writer past the busy timeout) - is OWED, not given up: kept in the process and made FIRST by the next summary,
before any claim is looked for, so the next run five minutes on says those lines, not 23 hours later. So for
both reasons a claim goes back: a run that stopped before its emails, and lines that reached no
administrator. While it stays owed its error is said at once, then about once a day, in words true now ("the
next run tries again"); once made, a WARNING says so and the next failure is news at once. The entries' own
put-back (7a's N127, N131) is not changed.
The database is a file; another writer (a second sqlite3 connection, BEGIN IMMEDIATE) takes its write lock
where the test says - the driver's busy timeout is 0.3 s for speed (30 s in the app). Only the clock and the
mail transport are replaced besides."""
from __future__ import annotations

import logging
import sqlite3
from datetime import timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.exc import OperationalError

import app.db.base as base
from app.accounts import upkeep
from app.db import models as m
from app.mail import mailer, templates
from app.tests import test_summary_countries as summary
from app.tests.accounts import sent_mail

tid, clock, org = summary.tid, summary.clock, summary.org      # Northwind on Block, no country data: a line
K = m.SignInEventKind
OWED = ("upkeep: putting back the sign-in countries lines of 1 organisation(s) that were not told failed "
        "(SQLITE_BUSY) - the next run tries again")
PAID = ("upkeep: the sign-in countries lines of 1 organisation(s) that were not told are put back - this "
        "summary says them")


@pytest.fixture(autouse=True)
def _nothing_owed_or_said(monkeypatch):
    """No other test's owed claims or logged failures - and none of these left behind."""
    monkeypatch.setattr(upkeep, "_owed", {}, raising=False)
    monkeypatch.setattr(upkeep, "_failures", {}, raising=False)


@pytest.fixture
def quick_busy(org, fresh_db):
    """fresh_db's file, behind an engine whose driver waits 0.3 s for the write lock: its path."""
    eng = create_engine(fresh_db.url, connect_args={"check_same_thread": False, "timeout": 0.3})
    base.engine = eng
    base.SessionLocal.configure(bind=eng)           # fresh_db puts its own back afterwards
    yield fresh_db.url.database
    eng.dispose()


@pytest.fixture
def heard():
    said = _Heard()
    upkeep.log.addHandler(said)
    yield said
    upkeep.log.removeHandler(said)


class _Heard(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append((record.levelname, record.getMessage()))

    def about_the_lines(self) -> list:
        return [(level, line) for level, line in self.lines if "sign-in countries lines" in line]


def _entry(org, clock):
    """One entry new on "To review": the entries' claim then writes (it needs the write lock)."""
    at = clock[0] - timedelta(hours=1)
    with base.SessionLocal() as s:
        s.add(m.SignInEvent(user_id=org["operator"]["id"], app=m.SessionApp.console, kind=K.code_lock,
                            created_at=at, listed_at=at))
        s.commit()


def _records(tenant_id) -> int:
    a = m.AuditLog
    with base.SessionLocal() as s:
        return len(s.execute(select(a.id).where(a.tenant_id == tenant_id,
                                                a.action == upkeep.COUNTRY_CLAIM)).all())


def _lines_told(person) -> list:
    """The summaries `person` got that carry Northwind's line."""
    assert mailer.wait_until_sent()
    return [x["subject"] for x in sent_mail(person["email"])
            if x["subject"] in (templates.REVIEW_SUBJECT, templates.COUNTRIES_SUBJECT)
            and upkeep.NO_COUNTRY_DATA in x["body"]]


def _busy_at_the_entries(holder, monkeypatch):
    """Another writer (a roster import) takes the write lock once the organisations' claims are committed,
    before the entries' claim - and holds it."""
    real = upkeep._claim_for_summary

    def claim(db, now):
        if not holder.in_transaction:
            holder.execute("BEGIN IMMEDIATE")
        return real(db, now)
    monkeypatch.setattr(upkeep, "_claim_for_summary", claim)
    return real


def test_a_put_back_the_busy_database_refused_is_made_by_the_next_run(org, clock, quick_busy, heard,
                                                                     monkeypatch):
    _entry(org, clock)
    holder = sqlite3.connect(quick_busy, timeout=0.3)
    real = _busy_at_the_entries(holder, monkeypatch)
    try:
        with pytest.raises(OperationalError):
            upkeep.summarise(clock[0])               # the entries' claim waits, then fails - and the put-back
    finally:
        holder.rollback()                            # the other writer is done
        holder.close()
    monkeypatch.setattr(upkeep, "_claim_for_summary", real)
    assert _records(org["tid"]) == 1                 # the claim stands: owed
    assert upkeep.summarise(clock[0] + timedelta(minutes=5)) == 2         # the next run: put back first ...
    assert _lines_told(org["admin"]) == [templates.REVIEW_SUBJECT]        # ... and said, with the entry
    assert heard.about_the_lines() == [("ERROR", OWED), ("WARNING", PAID)]
    assert upkeep._owed == {}


def test_lines_no_administrator_got_whose_put_back_failed_are_said_by_the_next_run(org, clock, quick_busy,
                                                                                    heard, monkeypatch):
    """Through the upkeep job: its summary stays due while the claim is owed (FX128), so "the next run" is
    the job's own five minutes on."""
    monkeypatch.setattr(upkeep.country_data, "upkeep_step", lambda now: False)      # not under test here
    job = upkeep.Job(started=clock[0] - timedelta(minutes=2))                        # its summary is due
    holder = sqlite3.connect(quick_busy, timeout=0.3)
    real = mailer.send

    def refused(mail):                               # the mail server says no - meanwhile another writer
        if not holder.in_transaction:                # takes the lock, before the claim goes back
            holder.execute("BEGIN IMMEDIATE")
        raise mailer.MailError("the mail server said no")
    monkeypatch.setattr(mailer, "send", refused)
    try:
        job.run_once(clock[0])                       # the summary went through: none sent
    finally:
        holder.rollback()
        holder.close()
    monkeypatch.setattr(mailer, "send", real)
    assert _records(org["tid"]) == 1                 # its put-back failed: owed
    job.run_once(clock[0] + timedelta(minutes=5))    # the job's next run: put back first ...
    assert _lines_told(org["admin"]) == [templates.COUNTRIES_SUBJECT]     # ... and said
    assert heard.about_the_lines() == [("ERROR", OWED), ("WARNING", PAID)]


def test_while_a_put_back_stays_owed_its_error_is_said_about_once_a_day(org, clock, quick_busy, heard,
                                                                         monkeypatch):
    _entry(org, clock)
    holder = sqlite3.connect(quick_busy, timeout=0.3)
    real = _busy_at_the_entries(holder, monkeypatch)
    try:
        for at in (timedelta(0), timedelta(minutes=5), timedelta(days=1, minutes=5)):   # still held
            with pytest.raises(OperationalError):
                upkeep.summarise(clock[0] + at)
    finally:
        holder.rollback()
        holder.close()
    monkeypatch.setattr(upkeep, "_claim_for_summary", real)
    assert heard.about_the_lines() == [("ERROR", OWED),                   # at once; +5 min: not again
                                       ("ERROR", OWED + " - 1 more such failures since the last such line")]
    assert upkeep.summarise(clock[0] + timedelta(days=1, minutes=10)) == 2
    assert heard.about_the_lines()[2:] == [("WARNING", PAID)]
    with base.SessionLocal() as s:                   # another organisation with a line, the same day
        tenant = m.Tenant(name="Southwind")
        s.add(tenant)
        s.flush()
        s.add(m.SignInCountries(tenant_id=tenant.id, mode=m.CountryMode.block, countries=["FR"],
                                time_zone="Europe/Paris"))
        s.commit()
    holder = sqlite3.connect(quick_busy, timeout=0.3)
    _busy_at_the_entries(holder, monkeypatch)
    _entry(org, clock)
    try:
        with pytest.raises(OperationalError):
            upkeep.summarise(clock[0] + timedelta(days=1, minutes=15))
    finally:
        holder.rollback()
        holder.close()
    assert heard.about_the_lines()[3:] == [("ERROR", OWED)]               # made since: news at once


def test_the_claims_owed_are_bounded(monkeypatch):
    monkeypatch.setattr(upkeep, "OWED_MAX", 2)
    upkeep._owe(["a", "b"])
    upkeep._owe(["c"])
    assert list(upkeep._owed) == ["b", "c"]          # past OWED_MAX the oldest is let go
