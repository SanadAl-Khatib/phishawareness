"""FX11 + DQ2 (Phase 7b review: chat 44's note O1, the database review's Q2;
N449; design calls N518-N519): how the administrators' daily summary takes
its claims.

* O1, checked: the entries' claim is read by the listed entries' index
  (ix_sign_in_events_listed: created_at, WHERE listed_at IS NOT NULL) even
  though it is ordered by id - SQLite sorts the few rows it finds; the
  portal's twin was the one that read its whole table in its primary key's
  order (its indexes differ). Pinned here; the order stays.
* Each organisation's lines are claimed in a short transaction of its own:
  its lock is held for its own check and record, then let go - not across
  the other organisations and the entries' claims, as the one commit at the
  end held them all (on Postgres N12's alerts, the portal's summary and the
  roster syncs of those organisations waited for the whole run). A run that
  fails after some claims puts them back: the next run says those lines.
Only the clock and the mail transport are replaced."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import event, select
from sqlalchemy.exc import OperationalError

import app.db.base as base
from app.accounts import upkeep
from app.db import models as m
from app.tests import test_summary_countries as summary

tid, clock, org = summary.tid, summary.clock, summary.org       # Northwind on Block, no data: a line
K = m.SignInEventKind


def _listed(user_id, at, event_id=None):
    with base.SessionLocal() as s:
        row = m.SignInEvent(user_id=user_id, app=m.SessionApp.console, kind=K.code_lock, created_at=at,
                            listed_at=at)
        if event_id is not None:
            row.id = event_id
        s.add(row)
        s.commit()
        return row.id


def _records(tenant_id) -> int:
    """The organisation's records of its lines that are COMMITTED - read on another connection."""
    a = m.AuditLog
    with base.SessionLocal() as s:
        return len(s.execute(select(a.id).where(a.tenant_id == tenant_id,
                                                a.action == upkeep.COUNTRY_CLAIM)).all())


def test_the_entries_are_read_by_the_listed_entries_index(org, clock):
    _listed(org["operator"]["id"], clock[0] - timedelta(hours=1))
    seen = []

    def note(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT") and "summarised_at IS NULL" in statement:
            seen.append((statement, parameters))
    event.listen(base.engine, "before_cursor_execute", note)
    try:
        upkeep.summarise(clock[0])
    finally:
        event.remove(base.engine, "before_cursor_execute", note)
    [(statement, parameters)] = seen
    with base.engine.connect() as conn:
        plan = " | ".join(str(row[-1]) for row in conn.exec_driver_sql("EXPLAIN QUERY PLAN " + statement,
                                                                         parameters))
    assert plan.startswith("SEARCH sign_in_events USING INDEX ix_sign_in_events_listed"), plan
    assert "SCAN sign_in_events" not in plan, plan


def test_an_organisations_claim_is_committed_before_the_entries_are_claimed(org, clock, monkeypatch):
    real, seen = upkeep._claim_for_summary, []

    def claim(db, now):
        seen.append(_records(org["tid"]))                     # what another connection sees meanwhile
        return real(db, now)
    monkeypatch.setattr(upkeep, "_claim_for_summary", claim)
    assert upkeep.summarise(clock[0]) == 2
    assert seen == [1]


def test_a_run_that_fails_after_the_claims_puts_them_back(org, clock, monkeypatch):
    real = upkeep._claim_for_summary

    def busy(db, now):
        raise OperationalError("UPDATE", {}, Exception("database is locked"))
    monkeypatch.setattr(upkeep, "_claim_for_summary", busy)
    said = []
    monkeypatch.setattr(upkeep.log, "warning", lambda msg, *args, **kw: said.append(msg % args))
    with pytest.raises(OperationalError):
        upkeep.summarise(clock[0])
    assert _records(org["tid"]) == 0                          # put back: nothing was said
    assert said == ["upkeep: the sign-in countries lines of 1 organisation(s) were not told: the summary "
                    "stopped before its emails - the next summary says them"]
    monkeypatch.setattr(upkeep, "_claim_for_summary", real)
    assert upkeep.summarise(clock[0] + timedelta(minutes=5)) == 2
