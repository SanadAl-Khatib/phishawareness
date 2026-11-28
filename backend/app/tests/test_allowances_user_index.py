"""FX27 (Phase 7b review: the database review's D4; design call N510): the
allowances' foreign key to the account, `sign_in_allowances.user_id` (ON
DELETE CASCADE), has a full index of its own. Its only index was the partial
"active" one (`removed_at IS NULL`), which a foreign-key search cannot use:
on SQLite every `sessions.lock_person` - a no-op UPDATE of the account's key,
at every sign-in, step-up, code check and outside event - read the whole
allowances table twice under the write lock, and deleting an account scanned
it (on Postgres too). Read from SQLite's own plans of the real statements, on
a migrated database (fresh_db: the migrations, not create_all)."""
from __future__ import annotations

import pytest
from sqlalchemy import event

import app.db.base as base
from app.accounts import sessions
from app.db import models as m
from app.tests.accounts import make_user

INDEX = "ix_sign_in_allowances_user_id"


def _opened(conn, statement, parameters):
    """What SQLite's bytecode for `statement` opens: tables and indexes by name."""
    names = dict(conn.exec_driver_sql("SELECT rootpage, name FROM sqlite_master WHERE rootpage > 0").all())
    return [names.get(row[3], row[3]) for row in conn.exec_driver_sql("EXPLAIN " + statement, parameters)
            if row[1] in ("OpenRead", "OpenWrite")]


@pytest.fixture
def person(fresh_db):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind")
        s.add(tenant)
        s.commit()
        tenant_id = tenant.id
    return make_user(tenant_id, "operator")


def test_locking_a_person_reads_the_allowances_by_their_index_only(person, fresh_db):
    seen = []

    def grab(conn, cursor, statement, parameters, context, executemany):
        if " ".join(statement.split()).upper().startswith("UPDATE USERS"):
            seen.append((statement, parameters))
    event.listen(fresh_db, "before_cursor_execute", grab)
    try:
        with base.SessionLocal() as s:
            sessions.lock_person(s, person["id"])        # the real statement, as a sign-in sends it
            s.rollback()
    finally:
        event.remove(fresh_db, "before_cursor_execute", grab)
    [(statement, parameters)] = seen
    with fresh_db.connect() as c:
        opened = _opened(c, statement, parameters)
    assert INDEX in opened
    assert "sign_in_allowances" not in opened                       # never the whole table


def test_deleting_an_account_finds_its_allowances_by_the_index(fresh_db):
    """ON DELETE CASCADE deletes the account's allowances by its id."""
    with fresh_db.connect() as c:
        [plan] = [row[-1] for row in c.exec_driver_sql(
            "EXPLAIN QUERY PLAN DELETE FROM sign_in_allowances WHERE user_id = ?", ("someone",))]
    assert plan.startswith("SEARCH sign_in_allowances USING ") and f"INDEX {INDEX} (user_id=?)" in plan
