"""A NUL character (0x00) in a request's text never reaches the database: the engine refuses it, and
the request is answered as the house refuses a malformed value - 422, one sentence (Phase 8, review
S56-2, N1806). Run on SQLite (test_nul_refused.py) and on Postgres (test_postgres.py). Without it the
engines answered differently: psycopg2 refuses a str holding a NUL with a ValueError - a 500 -, and
keeps the escape \\u0000 in a json column, whose every ->> read then fails (the integration status read
is one); SQLite stores the text, and its own functions cut it short.

Each case makes what it needs on the engine the application has now (base.engine), on a client of its
own, under names of its own (a Postgres database outlives a run)."""
from collections import Counter
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, text
from sqlalchemy.engine import Engine

import app.db.base as base
from app.api import routes_account
from app.db import models as m
from app.main import app
from app.tests.accounts import login, make_user, seed_headers

# the answer, word for word (FINAL WORDS - S9's log)
SAID = "The request holds a NUL character (0x00), which cannot be accepted - remove it and try again."


def refused(r):
    """The house's refusal of a malformed value: 422, the sentence - never the value sent."""
    assert r.status_code == 422, r.text
    assert r.json() == {"detail": SAID}


def refused_by_the_engine(run):
    """`run()` is stopped by the engine's own refusal (app/db/base.py `NulInText`) - never the
    driver's error, never stored."""
    with pytest.raises(Exception) as caught:
        run()
    assert type(caught.value).__name__ == "NulInText", repr(caught.value)


def _named(what: str) -> str:
    return f"{what}_{uuid4().hex[:12]}"


# --- the engine: nothing with a NUL is given to the driver ------------------------------------------

def a_bound_text_with_a_nul_is_refused_before_the_driver():
    """psycopg2 would raise a ValueError (a 500); SQLite would store it. The connection goes on:
    nothing was sent."""
    with base.engine.connect() as conn:
        refused_by_the_engine(lambda: conn.execute(text("SELECT :x"), {"x": "a\x00b"}))
        assert conn.execute(text("SELECT :x"), {"x": "ab"}).scalar() == "ab"


def a_nul_inside_a_json_value_is_refused():
    """A JSON column's dict or list: a value, a key, a list deep inside - read as Python has them,
    before they become the json text (where the NUL is the escape \\u0000, which Postgres keeps and
    then fails to read)."""
    action = _named("nul_probe")
    for detail in ({"note": "a\x00b"}, {"a\x00": 1}, {"deep": {"list": ["fine", "a\x00"]}}, ["a\x00"]):
        with base.SessionLocal() as s:
            s.add(m.AuditLog(action=action, detail=detail))
            refused_by_the_engine(s.commit)
    with base.SessionLocal() as s:
        assert s.query(m.AuditLog).filter_by(action=action).count() == 0


def a_driver_statements_values_are_read_too():
    """A statement sent as the driver's own text (exec_driver_sql) has no compiled values: its own
    are read."""
    with base.engine.connect() as conn:
        mark = "?" if conn.dialect.paramstyle == "qmark" else "%s"
        refused_by_the_engine(lambda: conn.exec_driver_sql(f"SELECT {mark}", ("a\x00b",)))
        assert conn.exec_driver_sql(f"SELECT {mark}", ("ab",)).scalar() == "ab"


def a_nul_in_the_statements_own_text_is_refused():
    """libpq would run what comes before the NUL and drop the rest without a word; SQLite refuses the
    statement (a 500). No route builds a statement from what was sent - nothing could carry one
    through if it did."""
    with base.engine.connect() as conn:
        refused_by_the_engine(lambda: conn.exec_driver_sql("SELECT 1 -- \x00 and the rest"))


def what_only_looks_like_a_nul_is_kept():
    """The six characters \\u0000 are text, not a NUL - in a column and in a JSON value; bytes are not
    text."""
    with base.engine.connect() as conn:
        assert conn.execute(text("SELECT :x"), {"x": "\\u0000"}).scalar() == "\\u0000"
        assert bytes(conn.execute(text("SELECT :b"), {"b": b"a\x00b"}).scalar()) == b"a\x00b"
    action = _named("nul_lookalike")
    with base.SessionLocal() as s:
        s.add(m.AuditLog(action=action, detail={"note": "\\u0000"}))
        s.commit()
    with base.SessionLocal() as s:
        assert s.query(m.AuditLog).filter_by(action=action).one().detail == {"note": "\\u0000"}


# --- a large flush: SQLAlchemy sends it in batches of 1,000 rows ("insertmanyvalues") -------------------
ROWS = 2500             # three batches


def the_rows_of_one_flush_are_read_once():
    """Review C56b-1: a large INSERT goes in batches, on Postgres and on SQLite, and the guard is called
    for each batch with the same context - whose compiled values hold EVERY row of the flush. They are
    read at its first batch only: each row once, not once per batch (2,500 rows were read 7,500 times; a
    Recompute's 48,000 score rows 2.3 million times)."""
    action, reads, sent = _named("nul_batches"), Counter(), []
    real = base._holds_nul

    def reading(value):
        if isinstance(value, dict) and value.get("action") == action:         # a row of this flush
            reads[id(value)] += 1
        return real(value)

    def sending(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("INSERT INTO AUDIT_LOG"):
            sent.append(1)
    event.listen(Engine, "before_cursor_execute", sending)
    try:
        with patch.object(base, "_holds_nul", reading), base.SessionLocal() as s:
            s.add_all([m.AuditLog(action=action, detail={"row": i}) for i in range(ROWS)])
            s.commit()
    finally:
        event.remove(Engine, "before_cursor_execute", sending)
    assert len(sent) > 1, "sent as one statement: this case no longer tries the batches"
    assert len(reads) == ROWS and set(reads.values()) == {1}, (
        f"each row read {sorted(set(reads.values()))} times")
    with base.SessionLocal() as s:
        assert s.query(m.AuditLog).filter_by(action=action).count() == ROWS


def a_nul_in_the_last_batch_of_a_flush_is_refused_and_nothing_stored():
    """Read once - so at the first batch: a NUL in a JSON value of the flush's LAST row (in the last
    batch, whose text for the driver holds only the escape) is still refused, and nothing of the flush
    is stored."""
    action = _named("nul_batches")
    with base.SessionLocal() as s:
        s.add_all([m.AuditLog(action=action, detail={"row": i}) for i in range(ROWS - 1)]
                  + [m.AuditLog(action=action, detail={"row": "the last\x00"})])
        refused_by_the_engine(s.commit)
    with base.SessionLocal() as s:
        assert s.query(m.AuditLog).filter_by(action=action).count() == 0


ENGINE = [a_bound_text_with_a_nul_is_refused_before_the_driver, a_nul_inside_a_json_value_is_refused,
          a_driver_statements_values_are_read_too, a_nul_in_the_statements_own_text_is_refused,
          what_only_looks_like_a_nul_is_kept, the_rows_of_one_flush_are_read_once,
          a_nul_in_the_last_batch_of_a_flush_is_refused_and_nothing_stored]


# --- through the application: each way a text comes in ----------------------------------------------

def _org():
    """A sample organisation and one of its administrators: (its id, headers, a client of its own)."""
    client = TestClient(app)
    tid = client.post("/api/v1/seed/synthetic", headers=seed_headers(),
                      json={"n_employees": 4, "n_campaigns": 1, "seed": 56}).json()["tenant_id"]
    return tid, {"Authorization": f"Bearer {login(client, make_user(tid, 'org_admin'))}"}, client


def the_sign_ins_address_with_a_nul_is_refused():
    """The form's username goes straight into the account's look-up (`_check_password`) - no account
    needed."""
    client = TestClient(app)
    refused(client.post("/api/v1/auth/login", data={"username": "ann\x00@example.test", "password": "x"}))
    assert client.post("/api/v1/auth/login",
                       data={"username": "ann@example.test", "password": "x"}).status_code == 401


def a_path_id_with_a_nul_is_refused():
    """`%00` in the path is decoded into the path's id, which is looked up (the people's drill-down)."""
    tid, headers, client = _org()
    refused(client.get(f"/api/v1/tenants/{tid}/dashboard/employees/%00", headers=headers))
    assert client.get(f"/api/v1/tenants/{tid}/dashboard/employees/nobody", headers=headers).status_code == 404


def a_query_value_with_a_nul_is_refused():
    """The beacon's tenant_id is looked up before any token is checked - no account needed."""
    client = TestClient(app)
    batch = {"rid": "r56", "events": [{"type": "field_focus"}]}
    refused(client.post("/api/v1/integrations/beacon/events?tenant_id=%00", json=batch))
    assert client.post("/api/v1/integrations/beacon/events?tenant_id=nowhere", json=batch).status_code == 401


def the_forgot_address_with_a_nul_is_refused():
    """"Forgot password?" answers the same whatever became of the address - but a NUL is the request's
    own text: refused, and no traceback is logged for it (its catch-all logged one for each)."""
    client = TestClient(app)
    logged = []
    with patch.object(routes_account.log, "exception", lambda *a, **kw: logged.append(a[0] % a[1:])):
        refused(client.post("/api/v1/account/forgot", json={"email": "ann\x00@example.test"}))
        assert client.post("/api/v1/account/forgot", json={"email": "ann@example.test"}).status_code == 202
    assert logged == []


def an_events_metadata_with_a_nul_is_refused():
    """The events API's free metadata goes into a json column: nothing is stored, and the integration
    status read (`event_metadata ->> 'source'` over every event) still answers - one such row would
    have broken it on Postgres for good."""
    tid, headers, client = _org()
    with base.SessionLocal() as s:
        campaign = s.query(m.Campaign.id).filter_by(tenant_id=tid).first().id
        employee = s.query(m.Employee.id).filter_by(tenant_id=tid).first().id
        before = s.query(m.InteractionEvent).filter_by(tenant_id=tid).count()

    def event(metadata):
        return {"events": [{"campaign_id": campaign, "employee_id": employee, "event_type": "opened",
                            "event_metadata": metadata}]}
    for metadata in ({"source": "api", "note": "a\x00b"}, {"a\x00": "key"}):
        refused(client.post(f"/api/v1/tenants/{tid}/events", headers=headers, json=event(metadata)))
    with base.SessionLocal() as s:
        assert s.query(m.InteractionEvent).filter_by(tenant_id=tid).count() == before
    status = client.get(f"/api/v1/tenants/{tid}/manage/integration/status", headers=headers)
    assert status.status_code == 200, status.text
    taken = client.post(f"/api/v1/tenants/{tid}/events", headers=headers, json=event({"note": "ab"}))
    assert (taken.status_code, taken.json()["ingested"]) == (200, 1)


def a_roster_file_with_a_nul_is_refused_whole():
    """A CSV row's text: in a new person's name (written at that row's flush) or in an address (looked
    up first) - the whole import is refused and nothing of it is stored: not the good row before it,
    not its audit row."""
    tid, headers, client = _org()
    for bad in ("Nul Name\x00,nul@corp.example,IT,Engineer", "Nul Address,nul\x00@corp.example,IT,Engineer"):
        csv_body = ("full_name,email,department,job_title\n"
                    "Fine Person,fine@corp.example,IT,Engineer\n" + bad + "\n")
        refused(client.post(f"/api/v1/tenants/{tid}/manage/employees/import", headers=headers,
                            files={"file": ("roster.csv", csv_body.encode(), "text/csv")}))
    with base.SessionLocal() as s:
        assert s.query(m.Employee).filter(m.Employee.tenant_id == tid, m.Employee.email.in_(
            ["fine@corp.example", "nul@corp.example"])).count() == 0
        assert s.query(m.AuditLog).filter_by(tenant_id=tid, action="import_roster").count() == 0


THROUGH_THE_APP = [the_sign_ins_address_with_a_nul_is_refused, a_path_id_with_a_nul_is_refused,
                   a_query_value_with_a_nul_is_refused, the_forgot_address_with_a_nul_is_refused,
                   an_events_metadata_with_a_nul_is_refused, a_roster_file_with_a_nul_is_refused_whole]
