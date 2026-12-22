"""Phase 9c, R-d (the second adversarial check's R-c-1; audit M4; TR-01, N3112; PLAN_PHASE9C_BUILD.md section
12: "Each event once, whatever its source"): two landing-page requests of one person at the same moment store
one event and one audit row - two opens of a local run's link, two sends of its form, two beacon posts of a
flag or of the same stay. recipients.record_landing_events, when something would be stored, holds the person's
target row (hold_target) and asks again what is stored already, so the second request waits for the first
one's commit and then reads its row. Two real connections on the test's own SQLite file (fresh_db) -
test_postgres.py runs the same cases on Postgres (landing_race_cases).

And a person's target gone between the look-up and the hold (its run deleted meanwhile) stores nothing: the
hold finds no row (design call N3391).

And a request that would store nothing takes no lock (R-d2 - the fifth adversarial check's rd-2): while
another connection holds SQLite's write lock (a raw BEGIN IMMEDIATE - as a directory sync, a CSV import or the
nightly recompute holds it for its whole run), a repeat open of the link, a repeat send of the form, the
beacon's repeat click, a repeat flag and a shorter or an equal stay answer at once and store nothing; before,
each waited for the lock (30 s) and answered 500. The app's busy timeout is shortened to LOCK_WAIT for that
test only, so a request that does wait gives up at once (design call N3440).
"""
import sqlite3
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event

import app.db.base as base
from app.db import models as m
from app.main import app
from app.tests import landing_race_cases as cases


@pytest.mark.usefixtures("fresh_db")        # a database FILE: two connections see each other's commits
@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_two_landing_requests_of_one_person_at_once_record_once(case):
    case()


def test_a_run_deleted_between_the_look_up_and_the_hold_stores_nothing(fresh_db):
    """The run's campaign deleted (Manage's delete: its targets and events with it) after the route found the
    person's target and before it held the row: the hold finds no row and nothing is stored - no event that
    names a deleted campaign, no 500."""
    tid, cid, rid = cases._person(local_run=True)
    deleted = []

    def delete_the_run(conn, cursor, statement, parameters, context, executemany):
        if deleted or cases._kind(statement) != "hold":
            return
        deleted.append(True)
        with base.SessionLocal() as s:
            s.delete(s.get(m.Campaign, cid))
            s.commit()

    event.listen(fresh_db, "before_cursor_execute", delete_the_run)
    try:
        r = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000),
                       raise_server_exceptions=False).get(f"/sim/l?rid={rid}")
    finally:
        event.remove(fresh_db, "before_cursor_execute", delete_the_run)
    assert deleted == [True]
    assert r.status_code == 200
    with base.SessionLocal() as s:
        assert s.get(m.Campaign, cid) is None
        assert s.query(m.InteractionEvent).count() == 0
        assert s.query(m.AuditLog).filter_by(tenant_id=tid, action="ingest_landing_event").count() == 0


LOCK_WAIT = 1       # seconds: the app's busy timeout under write_lock_held (its own: base.engine_options, 30)


@contextmanager
def write_lock_held(engine):
    """SQLite's write lock held by another connection - the database's, whichever rows it writes - while the
    app's own waits for it LOCK_WAIT seconds only (`engine`: the test's fresh_db)."""
    url = engine.url.render_as_string(hide_password=False)
    options = base.engine_options(url)
    waits = {**options["connect_args"], "timeout": LOCK_WAIT}
    short = create_engine(url, **{**options, "connect_args": waits})
    holder = sqlite3.connect(engine.url.database, timeout=5, isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")
    base.engine = short
    base.SessionLocal.configure(bind=short)
    try:
        yield
    finally:
        base.SessionLocal.configure(bind=engine)
        base.engine = engine
        holder.execute("ROLLBACK")
        holder.close()
        short.dispose()


def test_a_request_that_stores_nothing_answers_at_once_while_another_writer_holds_the_lock(fresh_db):
    """The fifth adversarial check's rd-2 (its probe, as a test): another connection holds SQLite's write lock
    while the requests come (landing_race_cases)."""
    cases.nothing_to_store_waits_for_no_lock(lambda tenant_id, campaign_id: write_lock_held(fresh_db))
