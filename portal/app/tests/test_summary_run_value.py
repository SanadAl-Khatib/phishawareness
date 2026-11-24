"""FX88 (N622 - the manager's: keep RETURNING out of the portal): the portal's
summary claims are told apart by the run's own value, on every SQLite. Each
summary run takes a fresh random value; the claim's UPDATE sets it with
`summarised_at`; this run's rows are the ones that carry it; every put-back -
a throttled answer, a failed send, a failed batch (FX83) - clears by it and
clears it with the claim. Plain UPDATE and SELECT: SQLite's UPDATE ...
RETURNING needs 3.35, and the enterprise Linux family's own Python 3.12 has
an older one (3.34, 3.26). An existing portal.db gains the column at its next
start. Only httpx (the outermost I/O) is faked."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import Session

import app.db as dbm
from app import models as m
from app import upkeep
from app.config import settings
from app.tests import test_portal_summary_job as job_tests
from app.tests.test_portal_summary_job import ANN, T0, THROTTLED, _entry

backend, people = job_tests.backend, job_tests.people


def _runs(*ids):
    with dbm.SessionLocal() as db:
        return [(db.get(m.PortalSignInEvent, i).summarised_at, db.get(m.PortalSignInEvent, i).summary_run)
                for i in ids]


def test_the_claims_send_no_returning(backend, people):
    _entry(people["ann"])
    seen = []

    def note(conn, cursor, statement, parameters, context, executemany):
        seen.append(statement.upper())
    event.listen(dbm.engine, "before_cursor_execute", note)
    try:
        assert upkeep.summarise(T0) == 1
    finally:
        event.remove(dbm.engine, "before_cursor_execute", note)
    claims = [s for s in seen if s.lstrip().startswith("UPDATE PORTAL_SIGN_IN_EVENTS")]
    assert claims and not any("RETURNING" in s for s in seen)


def test_each_run_marks_its_claims_with_a_value_of_its_own(backend, people):
    first = _entry(people["ann"])
    assert upkeep.summarise(T0) == 1
    second = _entry(people["bob"], "code_lock", at=T0 + timedelta(hours=3))
    assert upkeep.summarise(T0 + timedelta(days=1)) == 1
    [(at1, run1), (at2, run2)] = _runs(first, second)
    assert (at1, at2) == (T0, T0 + timedelta(days=1))
    assert run1 and run2 and run1 != run2                      # told: each keeps its run's value


def test_a_put_back_clears_the_value_with_the_claim(backend, people):
    entry = _entry(people["ann"])
    backend.answer = THROTTLED
    assert upkeep.summarise(T0) == 0
    assert _runs(entry) == [(None, None)]


def test_an_existing_portal_database_gains_the_run_column_at_its_next_start(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'portal.db'}"
    db_engine = create_engine(url, future=True)
    monkeypatch.setattr(dbm, "engine", db_engine)
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    dbm.init_db()
    with Session(db_engine) as db:                              # an entry of before, told already
        user = m.PortalUser(email=ANN, full_name="Ann", password_hash="x")
        db.add(user)
        db.flush()
        db.add(m.PortalSignInEvent(id="e1", user_id=user.id, kind="copied_device", created_at=T0,
                                   listed_at=T0, summarised_at=T0))
        db.commit()
    with db_engine.begin() as conn:                             # the schema as it was before FX88
        conn.exec_driver_sql("ALTER TABLE portal_sign_in_events DROP COLUMN summary_run")
    dbm.init_db()
    dbm.init_db()                                               # a second start changes nothing
    assert "summary_run" in {c["name"] for c in inspect(db_engine).get_columns("portal_sign_in_events")}
    with db_engine.connect() as conn:
        assert conn.exec_driver_sql(
            "SELECT id, summarised_at IS NOT NULL, summary_run FROM portal_sign_in_events").all() == [
            ("e1", 1, None)]
