"""Phase 9c, R-d (the second adversarial check's R-c-1; audit M4; TR-01, N3112; PLAN_PHASE9C_BUILD.md section
12: "Each event once, whatever its source"): two landing-page requests of one person at the same moment store
one event and one audit row - two opens of a local run's link, two sends of its form, two beacon posts of a
flag or of the same stay. recipients.record_landing_events holds the person's target row before it asks what
is stored already (hold_target), so the second request waits for the first one's commit and then reads its
row. Two real connections on the test's own SQLite file (fresh_db) - test_postgres.py runs the same cases on
Postgres (landing_race_cases).

And a person's target gone between the look-up and the hold (its run deleted meanwhile) stores nothing: the
hold finds no row (design call N3391).
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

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
