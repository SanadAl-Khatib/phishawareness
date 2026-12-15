"""A NUL character (0x00) in a request's text never reaches the portal's database: the engine refuses
it, and the request is answered as the house refuses a malformed value - 422, one sentence (Phase 8,
review S56-2, N1806), as PhishAwareness answers it. Run on SQLite (test_nul_refused.py) and on
Postgres (test_nul_refused_on_postgres.py): psycopg2 refuses a str holding a NUL with a ValueError - a
500 -, and SQLite stores the text, which its own functions then cut short.

A NUL the request did not bring is said for what it is (N1816, review S56b-1 and C56b-3): the sync
passes over the one person whose text holds one and syncs the rest; a ticket's row keeps a note for a
text that held one; a text PhishAwareness sent while the request ran, or one kept from before the
guard (SQLite only: STORED_ON_SQLITE), is answered 500 with a sentence of its own - never "remove it".

Each case works on the engine the portal has now (app.db.engine), on a client of its own, under names
of its own; the cases through the administrators' pages need the fake_pa fixture."""
import asyncio
import logging
from collections import Counter
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, text
from sqlalchemy.engine import Engine

import app.db as dbm
from app import models as m
from app.main import app
from app.tests.accounts import LOGIN, admin_sign_in, make_employee
from app.tests.conftest import set_setting

# the answer, word for word (FINAL WORDS - S9's log)
SAID = "The request holds a NUL character (0x00), which cannot be accepted - remove it and try again."


def refused(r):
    """The house's refusal of a malformed value: 422, the sentence - never the value sent."""
    assert r.status_code == 422, r.text
    assert r.json() == {"detail": SAID}


def refused_by_the_engine(run):
    """`run()` is stopped by the engine's own refusal (app/db.py `NulInText`) - never the driver's
    error, never stored. Returns the refusal."""
    with pytest.raises(Exception) as caught:
        run()
    assert type(caught.value).__name__ == "NulInText", repr(caught.value)
    return caught.value


# what is answered when the NUL did not come with the request - a text kept from before the guard, or one
# another system sent while the request ran (FINAL WORDS - S11's log; N1816, review C56b-3; as the backend's)
ELSEWHERE = ("This could not be done: a text that did not come with the request - one kept from before, or "
             "one another system sent - holds a NUL character (0x00). The server log says where it was met.")
# a person the sync could not sync, and a ticket's text it did not keep (FINAL WORDS - S11's log; N1816)
NOT_SYNCED = ("A text for them holds a NUL character (0x00), which cannot be stored or used - the server log "
              "says where.")
NOT_KEPT = "(not kept: it held a NUL character (0x00))"


def answered_as_not_the_requests(r):
    """A NUL the request did not bring is never called the request's: 500, a sentence of its own."""
    assert r.status_code == 500, r.text
    assert r.json() == {"detail": ELSEWHERE}


def logged_by(module, level="warning"):
    """The lines `module`'s logger writes at `level` while the `with` lasts, as written."""
    lines = []
    logger = getattr(module, "log", None) or logging.getLogger(module.__name__)
    return lines, patch.object(logger, level, lambda msg, *a, **kw: lines.append(msg % a))


def _pa():
    """The fake PhishAwareness the runner's fake_pa fixture put in place."""
    from app import pa_client
    return pa_client.login_verify.__self__


def _admin(client) -> dict:
    """An administrator signed in on `client` (fake PhishAwareness): the headers of their session."""
    return {"Authorization": f"Bearer {admin_sign_in(client)['session']}"}


def _ticketing(client, headers) -> None:
    assert client.put("/api/portal/admin/ticket-config", headers=headers, json={
        "enabled": True, "webhook_url": "https://tickets.example/hook"}).status_code == 200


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


def the_refusal_names_the_statement_and_the_value_never_the_value():
    """For a log line (N1816): the statement's verb, its first table and the name of the value that held
    the NUL - a column, a bound parameter, a driver statement's place - or its own text; never a value."""
    with dbm.engine.connect() as conn:
        mark = "?" if conn.dialect.paramstyle == "qmark" else "%s"
        assert refused_by_the_engine(
            lambda: conn.execute(text("SELECT :x"), {"x": "a\x00b"})).where == "SELECT, in x"
        assert refused_by_the_engine(
            lambda: conn.exec_driver_sql(f"SELECT {mark}, {mark}", ("ab", "a\x00b"))).where == "SELECT, in 1"
        assert refused_by_the_engine(
            lambda: conn.exec_driver_sql("SELECT 1 -- \x00")).where == "SELECT, in its own text"
        assert refused_by_the_engine(lambda: conn.execute(
            text("SELECT id FROM portal_audit_log WHERE action = :what"), {"what": "a\x00"})).where == \
            "SELECT portal_audit_log, in what"
        updating = text("UPDATE portal_audit_log SET action = :what WHERE id = 'none'")
        assert refused_by_the_engine(lambda: conn.execute(updating, {"what": "a\x00"})).where == \
            "UPDATE portal_audit_log, in what"
    with dbm.SessionLocal() as s:
        s.add(m.PortalAuditLog(action=_named("nul_where"), detail={"note": "a\x00b"}))
        refusal = refused_by_the_engine(s.commit)
    assert refusal.where == "INSERT portal_audit_log, in detail"
    assert str(refusal) == ("a text bound for the database holds a NUL character (0x00): "
                            "INSERT portal_audit_log, in detail")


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
          a_nul_in_the_last_batch_of_a_flush_is_refused_and_nothing_stored,
          the_refusal_names_the_statement_and_the_value_never_the_value]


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


def a_person_whose_record_holds_a_nul_is_not_synced_and_the_rest_are():
    """The sync copies who someone is from their record in PhishAwareness: one whose record holds a NUL is
    not synced - named among those it could not sync, with why, and in the log - and every other person is
    (N1816, review S56b-1 (a)). Before, the sync stopped at them every run: nobody after them was synced,
    one who left was never closed, and "Sync now" answered the request's sentence."""
    from app import remediation
    fp, client = _pa(), TestClient(app)
    for email in ("ann@acme.test", "bob@acme.test", "cat@acme.test"):
        make_employee(fp, email)
    fp.emps["bob@acme.test"]["department"] = "Fin\x00ance"
    fp.emps["cat@acme.test"]["active"] = False                  # she left: the sync closes her
    headers = _admin(client)
    lines, listening = logged_by(remediation)
    with listening:
        r = client.post("/api/portal/admin/sync", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["synced"], body["changed"], body["not_synced"]) == (3, 1, 1)
    bob = next(x for x in body["results"] if x["email"] == "bob@acme.test")
    assert (bob["actions"], bob["why"]) == (["not_synced"], NOT_SYNCED)
    with dbm.SessionLocal() as s:
        users = {u.email: u for u in s.query(m.PortalUser)}
        assert users["ann@acme.test"].last_synced_at is not None
        assert (users["bob@acme.test"].last_synced_at, users["bob@acme.test"].department) == (None, "Finance")
        assert users["cat@acme.test"].status == m.STATUS_DEPARTED
    assert lines == ["sync: b***@acme.test was not synced - a text for them holds a NUL character (0x00): "
                     "UPDATE portal_users, in department"]
    # the automatic sync is not ok while someone could not be synced (/health says so)
    from app import main
    before = dict(main._last_sync)
    try:
        asyncio.run(main.run_auto_sync())
        assert (main._last_sync["ok"], main._last_sync["synced"]) == (False, 3)
    finally:
        main._last_sync.clear()
        main._last_sync.update(before)


def a_webhooks_answer_with_a_nul_is_kept_as_a_note():
    """"Send a test ticket": the organisation's webhook answered with a NUL (binary content, or UTF-16 read
    as UTF-8). The answer is kept as a note saying so, the ticket's row is written with the status the
    webhook gave, and the log has the answer made safe (N1816, review S56b-1 (b)). Before, the answer was
    the request's sentence and no row was written; in the sync, the ticket went out again every hour."""
    from app import ticket
    client = TestClient(app)
    headers = _admin(client)
    _ticketing(client, headers)
    lines, listening = logged_by(ticket)
    answer = SimpleNamespace(status_code=201, text="created\x00ABC-1")
    with patch.object(ticket.httpx, "post", lambda *a, **kw: answer), listening:
        r = client.post("/api/portal/admin/ticket-config/test", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "status_code": 201, "response": NOT_KEPT}
    row = client.get("/api/portal/admin/tickets", headers=headers).json()[0]
    assert (row["event"], row["ok"], row["status_code"], row["response_snippet"]) == (
        "test", True, 201, NOT_KEPT)
    assert lines == ["ticket test: the webhook's answer held a NUL character (0x00) - kept as a note, not as "
                     "it was: created?ABC-1"]


def a_text_phishawareness_sent_is_not_called_the_requests():
    """PhishAwareness's answer to an administrator's sign-in held a NUL (the organisation's id here): the
    request brought none, so it is never answered "The request holds a NUL character ... remove it" - a
    sentence of its own, the log naming the request and where it was met - and the session PhishAwareness
    began for it is ended, as for any sign-in not completed here (review C56b-3, N1816)."""
    from app import main
    fp, client = _pa(), TestClient(app)
    fp.tenants["ops@acme.test"] = "T1\x00"
    lines, listening = logged_by(main, "error")
    with listening:
        answered_as_not_the_requests(client.post("/api/portal/admin/auth/login", json={
            "email": "ops@acme.test", "password": "x", "code": "123456"}))
    assert fp.last_token in fp.ended
    assert lines == ["POST /api/portal/admin/auth/login met a NUL character (0x00) in a text the request did "
                     "not bring: UPDATE settings, in pa_tenant_id"]


THROUGH_THE_APP = [an_employees_sign_in_with_a_nul_is_refused,
                   an_administrators_path_id_with_a_nul_is_refused,
                   a_person_whose_record_holds_a_nul_is_not_synced_and_the_rest_are,
                   a_webhooks_answer_with_a_nul_is_kept_as_a_note,
                   a_text_phishawareness_sent_is_not_called_the_requests]


# --- a text kept from before the guard (a6df2f6): SQLite stored a NUL in any text column then; Postgres's
# driver refused one, so these run on SQLite only (test_nul_refused.py; they need fake_pa) -----------------

def kept_from_before(table: str, column: str, value: str, row_id: str) -> None:
    """`value` written as SQLite kept it before the guard - through the driver's own connection, which no
    engine listener sees."""
    raw = dbm.engine.raw_connection()
    try:
        raw.cursor().execute(f"UPDATE {table} SET {column} = ? WHERE id = ?", (value, row_id))
        raw.commit()
    finally:
        raw.close()


def a_name_kept_from_before_is_noted_in_the_tickets_row():
    """Someone whose name the portal copied with a NUL before the guard (their record in PhishAwareness
    holds it too) is escalated: the ticket goes out as built - JSON carries the NUL -, its row in the portal
    keeps a note for each text that held one, the escalation is done, and the next sync sends no ticket
    again (N1816). Before, the row's write failed after the ticket went out: the sync stopped there, and
    the ticket was sent again every hour."""
    from app import ticket
    fp, client = _pa(), TestClient(app)
    uid = make_employee(fp, "ann@acme.test")
    fp.emps["ann@acme.test"]["full_name"] = "Ann\x00 A"
    kept_from_before("portal_users", "full_name", "Ann\x00 A", uid)
    set_setting(inperson_after_days=0)
    fp.set_state("ann@acme.test", hrs=92, band="Critical", campaigns=1, engaged=1)
    headers = _admin(client)
    _ticketing(client, headers)
    sent = []
    lines, listening = logged_by(ticket)
    with patch.object(ticket.httpx, "post", lambda url, json=None, **kw: sent.append(json) or SimpleNamespace(
            status_code=201, text="ok")), listening:
        for _ in range(2):
            r = client.post("/api/portal/admin/sync", headers=headers)
            assert r.status_code == 200, r.text
    assert [one["employee"]["name"] for one in sent] == ["Ann\x00 A"]
    assert lines == ["ticket inperson_awareness_required: a text of what was sent held a NUL character "
                     "(0x00) - kept as a note, not as it was"]
    row = next(t for t in client.get("/api/portal/admin/tickets", headers=headers).json()
               if t["event"] == "inperson_awareness_required")
    assert row["ok"] is True
    assert (row["payload"]["summary"], row["payload"]["employee"]["name"],
            row["payload"]["employee"]["email"]) == (NOT_KEPT, NOT_KEPT, "ann@acme.test")
    with dbm.SessionLocal() as s:
        assert s.get(m.PortalUser, uid).inperson_escalated is True


STORED_ON_SQLITE = [a_name_kept_from_before_is_noted_in_the_tickets_row]
