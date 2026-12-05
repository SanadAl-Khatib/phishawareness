"""A NUL character (0x00) in a request's text never reaches the portal's database: the engine refuses
it, and the request is answered as the house refuses a malformed value - 422, one sentence (Phase 8,
review S56-2, N1806), as PhishAwareness answers it. Run on SQLite (test_nul_refused.py) and on
Postgres (test_nul_refused_on_postgres.py): psycopg2 refuses a str holding a NUL with a ValueError - a
500 -, and SQLite stores the text, which its own functions then cut short.

Each case works on the engine the portal has now (app.db.engine), on a client of its own, under names
of its own; the cases through the administrators' pages need the fake_pa fixture."""
from collections import Counter
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, text
from sqlalchemy.engine import Engine

import app.db as dbm
from app import models as m
from app.main import app
from app.tests.accounts import LOGIN, admin_sign_in

# the answer, word for word (FINAL WORDS - S9's log)
SAID = "The request holds a NUL character (0x00), which cannot be accepted - remove it and try again."


def refused(r):
    """The house's refusal of a malformed value: 422, the sentence - never the value sent."""
    assert r.status_code == 422, r.text
    assert r.json() == {"detail": SAID}


def refused_by_the_engine(run):
    """`run()` is stopped by the engine's own refusal (app/db.py `NulInText`) - never the driver's
    error, never stored."""
    with pytest.raises(Exception) as caught:
        run()
    assert type(caught.value).__name__ == "NulInText", repr(caught.value)


def _named(what: str) -> str:
    return f"{what}_{uuid4().hex[:12]}"


# --- the engine: nothing with a NUL is given to the driver ------------------------------------------

def a_bound_text_with_a_nul_is_refused_before_the_driver():
    """psycopg2 would raise a ValueError (a 500); SQLite would store it. The connection goes on:
    nothing was sent."""
    with dbm.engine.connect() as conn:
        refused_by_the_engine(lambda: conn.execute(text("SELECT :x"), {"x": "a\x00b"}))
        assert conn.execute(text("SELECT :x"), {"x": "ab"}).scalar() == "ab"


def a_nul_inside_a_json_value_is_refused():
    """A JSON column's dict or list: a value, a key, a list deep inside - read as Python has them,
    before they become the json text (where the NUL is the escape \\u0000)."""
    action = _named("nul_probe")
    for detail in ({"note": "a\x00b"}, {"a\x00": 1}, {"deep": {"list": ["fine", "a\x00"]}}, ["a\x00"]):
        with dbm.SessionLocal() as s:
            s.add(m.PortalAuditLog(action=action, detail=detail))
            refused_by_the_engine(s.commit)
    with dbm.SessionLocal() as s:
        assert s.query(m.PortalAuditLog).filter_by(action=action).count() == 0


def a_driver_statements_values_are_read_too():
    """A statement sent as the driver's own text (exec_driver_sql) has no compiled values: its own
    are read."""
    with dbm.engine.connect() as conn:
        mark = "?" if conn.dialect.paramstyle == "qmark" else "%s"
        refused_by_the_engine(lambda: conn.exec_driver_sql(f"SELECT {mark}", ("a\x00b",)))
        assert conn.exec_driver_sql(f"SELECT {mark}", ("ab",)).scalar() == "ab"


def a_nul_in_the_statements_own_text_is_refused():
    """libpq would run what comes before the NUL and drop the rest without a word; SQLite refuses the
    statement (a 500). No route builds a statement from what was sent - nothing could carry one
    through if it did."""
    with dbm.engine.connect() as conn:
        refused_by_the_engine(lambda: conn.exec_driver_sql("SELECT 1 -- \x00 and the rest"))


def what_only_looks_like_a_nul_is_kept():
    """The six characters \\u0000 are text, not a NUL - in a column and in a JSON value; bytes are not
    text."""
    with dbm.engine.connect() as conn:
        assert conn.execute(text("SELECT :x"), {"x": "\\u0000"}).scalar() == "\\u0000"
        assert bytes(conn.execute(text("SELECT :b"), {"b": b"a\x00b"}).scalar()) == b"a\x00b"
    action = _named("nul_lookalike")
    with dbm.SessionLocal() as s:
        s.add(m.PortalAuditLog(action=action, detail={"note": "\\u0000"}))
        s.commit()
    with dbm.SessionLocal() as s:
        assert s.query(m.PortalAuditLog).filter_by(action=action).one().detail == {"note": "\\u0000"}


# --- a large flush: SQLAlchemy sends it in batches of 1,000 rows ("insertmanyvalues") -------------------
ROWS = 2500             # three batches


def the_rows_of_one_flush_are_read_once():
    """Review C56b-1, as the backend's: a large INSERT goes in batches, on Postgres and on SQLite, and the
    guard is called for each batch with the same context - whose compiled values hold EVERY row of the
    flush. They are read at its first batch only: each row once, not once per batch."""
    action, reads, sent = _named("nul_batches"), Counter(), []
    real = dbm._holds_nul

    def reading(value):
        if isinstance(value, dict) and value.get("action") == action:         # a row of this flush
            reads[id(value)] += 1
        return real(value)

    def sending(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("INSERT INTO PORTAL_AUDIT_LOG"):
            sent.append(1)
    event.listen(Engine, "before_cursor_execute", sending)
    try:
        with patch.object(dbm, "_holds_nul", reading), dbm.SessionLocal() as s:
            s.add_all([m.PortalAuditLog(action=action, detail={"row": i}) for i in range(ROWS)])
            s.commit()
    finally:
        event.remove(Engine, "before_cursor_execute", sending)
    assert len(sent) > 1, "sent as one statement: this case no longer tries the batches"
    assert len(reads) == ROWS and set(reads.values()) == {1}, (
        f"each row read {sorted(set(reads.values()))} times")
    with dbm.SessionLocal() as s:
        assert s.query(m.PortalAuditLog).filter_by(action=action).count() == ROWS


def a_nul_in_the_last_batch_of_a_flush_is_refused_and_nothing_stored():
    """Read once - so at the first batch: a NUL in a JSON value of the flush's LAST row (in the last
    batch, whose text for the driver holds only the escape) is still refused, and nothing of the flush
    is stored."""
    action = _named("nul_batches")
    with dbm.SessionLocal() as s:
        s.add_all([m.PortalAuditLog(action=action, detail={"row": i}) for i in range(ROWS - 1)]
                  + [m.PortalAuditLog(action=action, detail={"row": "the last\x00"})])
        refused_by_the_engine(s.commit)
    with dbm.SessionLocal() as s:
        assert s.query(m.PortalAuditLog).filter_by(action=action).count() == 0


ENGINE = [a_bound_text_with_a_nul_is_refused_before_the_driver, a_nul_inside_a_json_value_is_refused,
          a_driver_statements_values_are_read_too, a_nul_in_the_statements_own_text_is_refused,
          what_only_looks_like_a_nul_is_kept, the_rows_of_one_flush_are_read_once,
          a_nul_in_the_last_batch_of_a_flush_is_refused_and_nothing_stored]


# --- through the portal -----------------------------------------------------------------------------

def an_employees_sign_in_with_a_nul_is_refused():
    """The address goes straight into the account's look-up - no account needed."""
    client = TestClient(app)
    refused(client.post(LOGIN, json={"email": "alice\x00@acme.test", "password": "x"}))
    assert client.post(LOGIN, json={"email": "alice@acme.test", "password": "x"}).status_code == 401


def an_administrators_path_id_with_a_nul_is_refused():
    """`%00` in the path is decoded into the path's id, which is looked up (an employee's page). Needs
    fake_pa."""
    client = TestClient(app)
    admin_sign_in(client)
    refused(client.get("/api/portal/admin/employees/%00"))
    assert client.get("/api/portal/admin/employees/nobody").status_code == 404


THROUGH_THE_APP = [an_employees_sign_in_with_a_nul_is_refused,
                   an_administrators_path_id_with_a_nul_is_refused]
