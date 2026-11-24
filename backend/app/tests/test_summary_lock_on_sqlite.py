"""FX105 (the server re-review's RS2-2): the daily summary's organisation lock ON SQLITE, held by a test at
last. upkeep._lock_organisation's SQLite branch (FX60) - a no-op UPDATE of the organisation's name, which
takes the database's write lock before _claim_lines looks for the day's record - makes a second summary of
the same moment wait, then find the first's record: the organisation's lines are recorded once and each
administrator hears them once. FX14's own race test runs on Postgres only (test_postgres.py).
Two summaries at once on a file database, as two workers' first summaries a minute after a shared start;
each, once it has claimed and is reading the administrators, waits up to WAIT_S for the other to get that
far too - without the lock both do, and both write a record; with it the other is held at the lock and
never gets there. Only the clock and the mail transport are replaced besides."""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select

import app.db.base as base
from app.accounts import upkeep
from app.db import models as m
from app.mail import mailer, templates
from app.tests import test_summary_countries as summary
from app.tests.accounts import sent_mail

tid, clock, org = summary.tid, summary.clock, summary.org      # Northwind on Block, no country data: a line
WAIT_S = 3


def test_two_summaries_at_once_say_an_organisations_lines_once_on_sqlite(org, clock, monkeypatch):
    real, both = upkeep._organisation_admins, threading.Barrier(2)

    def meeting(db, tenant_id):              # inside the claim, its lock held: the other summary comes
        try:
            both.wait(WAIT_S)
        except threading.BrokenBarrierError:   # it did not get this far: it waits at the lock
            pass
        return real(db, tenant_id)
    monkeypatch.setattr(upkeep, "_organisation_admins", meeting)
    with ThreadPoolExecutor(max_workers=2) as pool:
        told = sorted(pool.map(lambda _: upkeep.summarise(clock[0]), range(2)))
    a = m.AuditLog
    with base.SessionLocal() as db:
        records = db.execute(select(a.id).where(a.tenant_id == org["tid"],
                                                a.action == upkeep.COUNTRY_CLAIM)).all()
    assert mailer.wait_until_sent()
    lines = [x for x in sent_mail(org["admin"]["email"]) if x["subject"] == templates.COUNTRIES_SUBJECT]
    assert (told, len(records), len(lines)) == ([0, 2], 1, 1)       # one summary told both administrators

