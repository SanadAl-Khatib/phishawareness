"""FX102 (the server re-review's RQ2-2; the manager's call N625): the note of the portal's read of the
setting (trusted_countries.note_portal_read - FX18, N501) never fails that read - also when the request's
session has changes of its own pending, which base.side_write will not commit with the note (its
RuntimeError): the note is skipped, a WARNING says so, the read answers - and the caller's pending work is
kept for its own commit, never thrown away. The real side_write runs; only the clock is set."""
from __future__ import annotations

import logging
import uuid
from datetime import timedelta

import app.db.base as base
from app.accounts import trusted_countries as tc
from app.db import models as m
from app.tests import test_portal_read_on_record as rr

tid, clock = rr.tid, rr.clock      # their fixtures: Northwind (a portal token), a clock (09:00:15 UTC)


def test_a_session_with_changes_pending_skips_the_note_and_keeps_them(tid, clock):
    rr._trusts(tid, saved=clock[0] - timedelta(hours=2))            # saved, never read by its portal
    told = rr._Told()
    tc.log.addHandler(told)
    try:
        with base.SessionLocal() as db:
            setting = tc.stored(db, tid)
            pending = m.AuditLog(id=str(uuid.uuid4()), tenant_id=tid, actor="test", action="test.pending",
                                 created_at=clock[0], detail={})
            db.add(pending)                                         # the request's own work, not committed
            tc.note_portal_read(db, tid, setting, clock[0])         # the real side_write refuses: not raised
            assert pending in db.new                                # the caller's work is still there ...
            db.commit()                                             # ... for its own commit
    finally:
        tc.log.removeHandler(told)
    with base.SessionLocal() as db:
        assert db.get(m.AuditLog, pending.id) is not None
    assert rr._noted(tid) is None                                   # skipped: the next read notes it
    assert [level for level, _ in told.lines] == [logging.WARNING]
    line = told.lines[0][1]
    assert tid in line and "changes pending" in line and "the next one notes it" in line
    assert rr._read(tid).status_code == 200 and rr._noted(tid) == clock[0]
