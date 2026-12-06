"""A NUL character (0x00) in a request's text never reaches the database: the engine refuses it, and
the request is answered as the house refuses a malformed value - 422, one sentence (Phase 8, review
S56-2, N1806). Run on SQLite (test_nul_refused.py) and on Postgres (test_postgres.py). Without it the
engines answered differently: psycopg2 refuses a str holding a NUL with a ValueError - a 500 -, and
keeps the escape \\u0000 in a json column, whose every ->> read then fails (the integration status read
is one); SQLite stores the text, and its own functions cut it short.

A NUL the request did not bring is said for what it is (N1816, review C56b-3): a roster file's names
the file's row; a directory's or GoPhish's record is passed over and the rest synced; a text another
system sent while the request ran, or one kept from before the guard (SQLite only: STORED_ON_SQLITE),
is answered 500 with a sentence of its own - never "remove it".

Each case makes what it needs on the engine the application has now (base.engine), on a client of its
own, under names of its own (a Postgres database outlives a run)."""
import logging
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
from app.mail.mailer import mask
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
    driver's error, never stored. Returns the refusal."""
    with pytest.raises(Exception) as caught:
        run()
    assert type(caught.value).__name__ == "NulInText", repr(caught.value)
    return caught.value


# what is answered when the NUL did not come with the request - a text kept from before the guard, or one
# another system sent while the request ran (FINAL WORDS - S11's log; N1816, review C56b-3)
ELSEWHERE = ("This could not be done: a text that did not come with the request - one kept from before, or "
             "one another system sent - holds a NUL character (0x00). The server log says where it was met.")


def answered_as_not_the_requests(r):
    """A NUL the request did not bring is never called the request's: 500, a sentence of its own."""
    assert r.status_code == 500, r.text
    assert r.json() == {"detail": ELSEWHERE}


def logged_by(module, level="warning"):
    """The lines `module`'s logger writes at `level` while the `with` lasts, as written."""
    lines = []
    logger = getattr(module, "log", None) or logging.getLogger(module.__name__)
    return lines, patch.object(logger, level, lambda msg, *a, **kw: lines.append(msg % a))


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


def the_refusal_names_the_statement_and_the_value_never_the_value():
    """For a log line (N1816): the statement's verb, its first table and the name of the value that held
    the NUL - a column, a bound parameter, a driver statement's place - or its own text; never a value."""
    with base.engine.connect() as conn:
        mark = "?" if conn.dialect.paramstyle == "qmark" else "%s"
        assert refused_by_the_engine(
            lambda: conn.execute(text("SELECT :x"), {"x": "a\x00b"})).where == "SELECT, in x"
        assert refused_by_the_engine(
            lambda: conn.exec_driver_sql(f"SELECT {mark}, {mark}", ("ab", "a\x00b"))).where == "SELECT, in 1"
        assert refused_by_the_engine(
            lambda: conn.exec_driver_sql("SELECT 1 -- \x00")).where == "SELECT, in its own text"
        assert refused_by_the_engine(lambda: conn.execute(
            text("SELECT id FROM audit_log WHERE action = :what"), {"what": "a\x00"})).where == \
            "SELECT audit_log, in what"
        assert refused_by_the_engine(lambda: conn.execute(
            text("UPDATE audit_log SET action = :what WHERE id = 'none'"), {"what": "a\x00"})).where == \
            "UPDATE audit_log, in what"
    with base.SessionLocal() as s:
        s.add(m.AuditLog(action=_named("nul_where"), detail={"note": "a\x00b"}))
        refusal = refused_by_the_engine(s.commit)
    assert refusal.where == "INSERT audit_log, in detail"
    assert str(refusal) == ("a text bound for the database holds a NUL character (0x00): "
                            "INSERT audit_log, in detail")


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
          a_nul_in_the_last_batch_of_a_flush_is_refused_and_nothing_stored,
          the_refusal_names_the_statement_and_the_value_never_the_value]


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


# a roster file's NUL is the FILE's, and the row of the first one is named (FINAL WORDS - S11's log; C56b-3,
# N2014)
IN_ROW = ("Row {row} of the file holds a NUL character (0x00), which cannot be imported - nothing was "
          "imported. It cannot be seen on screen: type that row again, then import the file again.")
IN_HEADER = ("Row 1 of the file, its column names, holds a NUL character (0x00) - a file saved as UTF-16 has "
             "one after every letter. Save the file as CSV UTF-8 and import it again; nothing was imported.")


def _import(client, tid, headers, content: bytes):
    return client.post(f"/api/v1/tenants/{tid}/manage/employees/import", headers=headers,
                       files={"file": ("roster.csv", content, "text/csv")})


def a_roster_file_names_the_row_of_its_first_nul():
    """A NUL in a roster file - invisible in a spreadsheet - refuses the whole import, and the answer names
    the FILE's row where the first one is: in a new person's name, in an address, or in a known person's
    row (an update is written only at a later row's flush, or at the end - the row is found in the file,
    not at the statement). Nothing of the import is stored: not the good rows, not the update, not its
    audit row."""
    tid, headers, client = _org()
    with base.SessionLocal() as s:
        known = s.query(m.Employee).filter_by(tenant_id=tid).order_by(m.Employee.email).first()
        was = (known.email, known.job_title)
    head, fine = "full_name,email,department,job_title", "Fine Person,fine@corp.example,IT,Engineer"
    for rows, row in (([head, fine, "Nul Name\x00,nul@corp.example,IT,Engineer"], 3),
                      ([head, fine, "Nul Address,nul\x00@corp.example,IT,Engineer"], 3),
                      ([head, fine, f"Known Person,{known.email},IT,Lead\x00",
                        "Next Person,next@corp.example,IT,Engineer",
                        "Nul Name\x00,nul@corp.example,IT,Engineer"], 3)):
        r = _import(client, tid, headers, ("\n".join(rows) + "\n").encode())
        assert r.status_code == 422, r.text
        assert r.json() == {"detail": IN_ROW.format(row=row)}
    with base.SessionLocal() as s:
        assert s.query(m.Employee).filter(m.Employee.tenant_id == tid, m.Employee.email.in_(
            ["fine@corp.example", "nul@corp.example", "next@corp.example"])).count() == 0
        assert (lambda e: (e.email, e.job_title))(s.get(m.Employee, known.id)) == was
        assert s.query(m.AuditLog).filter_by(tenant_id=tid, action="import_roster").count() == 0
    taken = _import(client, tid, headers, (head + "\n" + fine + "\n").encode())
    assert (taken.status_code, taken.json()["created"]) == (200, 1)


def a_roster_file_saved_as_utf16_is_told_so():
    """A file saved as UTF-16 has a NUL after every letter: its column names never matched, and it was
    refused as "CSV missing required columns" - which misled. Now its first row is named, and why."""
    tid, headers, client = _org()
    content = "full_name,email,department,job_title\nUtf Sixteen,utf16@corp.example,IT,Engineer\n"
    r = _import(client, tid, headers, content.encode("utf-16"))
    assert r.status_code == 422, r.text
    assert r.json() == {"detail": IN_HEADER}
    with base.SessionLocal() as s:
        assert s.query(m.Employee).filter_by(tenant_id=tid, email="utf16@corp.example").count() == 0


def a_directory_record_with_a_nul_is_passed_over_and_the_rest_synced():
    """A directory sync (Entra here; LDAP calls the same upsert) meets a NUL in what it read from the
    directory: that ONE record is passed over - counted as not synced (N1827), named in the log - and
    every other record is synced (N1816); before, "Sync now" answered the request's sentence and
    stored nothing.
    A known person whose record holds one keeps what they had."""
    from app.integrations import directory_sync, entra
    tid, headers, client = _org()
    with base.SessionLocal() as s:
        known = s.query(m.Employee).filter_by(tenant_id=tid).order_by(m.Employee.email).first()
        was = (known.full_name, known.job_title)
    def user(name, mail, department="IT", title="Engineer"):
        return {"displayName": name, "mail": mail, "department": department, "jobTitle": title}
    users = [user("Ada New", "ada.dir@corp.example"), user("Bad\x00Name", "bad.dir@corp.example"),
             user(known.full_name, known.email, known.department, "Lead\x00"),
             user("Cy New", "cy.dir@corp.example")]
    lines, listening = logged_by(directory_sync)
    with patch.object(entra, "fetch_users", lambda tenant, limit=None: users), listening:
        r = client.post(f"/api/v1/tenants/{tid}/manage/integration/entra/sync", headers=headers)
    assert r.status_code == 200, r.text
    assert tuple(r.json()[k] for k in ("created", "updated", "skipped", "not_synced")) == (2, 0, 0, 2)
    with base.SessionLocal() as s:
        emails = {e.email for e in s.query(m.Employee).filter_by(tenant_id=tid)}
        assert {"ada.dir@corp.example", "cy.dir@corp.example"} <= emails
        assert "bad.dir@corp.example" not in emails
        assert (lambda e: (e.full_name, e.job_title))(s.get(m.Employee, known.id)) == was
    assert lines == [
        f"directory record b***@corp.example not synced in tenant {tid}: its full_name holds a NUL character "
        "(0x00), which cannot be stored",
        f"directory record {mask(known.email)} not synced in tenant {tid}: its job_title holds a NUL "
        "character (0x00), which cannot be stored"]


def _gophish_campaign(gid, name, people, only_opened=()):
    """A GoPhish campaign as its API lists it: one result and one "Email Opened" per person (rid, address,
    and what GoPhish says of them besides), and an "Email Opened" of each address in `only_opened`."""
    return {"id": gid, "name": name, "status": "In progress",
            "results": [{"id": rid, "email": email, "first_name": "Pat", "last_name": "Person",
                         "position": "Engineer", **said} for rid, email, said in people],
            "timeline": [{"message": "Email Opened", "email": email, "time": "2026-12-01T09:00:00Z"}
                         for email in [email for _, email, _ in people] + list(only_opened)]}


def a_gophish_recipient_with_a_nul_is_left_out_and_the_rest_synced():
    """The GoPhish sync meets a NUL in what GoPhish sent: that ONE recipient - by their address, their
    rid, or the details a NEW roster record would be made from - is left out of the campaign (no roster
    record, no target, no event) and named in the log; a known person's GoPhish details are never
    stored, so they are synced. A new campaign whose name holds one is not synced; the others are
    (N1816) - before, "Sync now" answered the request's sentence after the campaigns before it were
    stored."""
    from app.integrations import gophish_sync
    NOT_SYNCED = "Its id or its name in GoPhish holds a NUL character (0x00), which cannot be stored."
    tid, headers, client = _org()
    with base.SessionLocal() as s:
        known = s.query(m.Employee).filter_by(tenant_id=tid).order_by(m.Employee.email).first().email
    campaigns = [_gophish_campaign(9101, "Spring drill", [
        ("rid-fine", "fine.gp@corp.example", {}), ("rid-addr", "addr\x00@corp.example", {}),
        ("rid\x00x", "rid.gp@corp.example", {}),
        ("rid-first", "first.gp@corp.example", {"first_name": "P\x00"}),
        ("rid-last", "last.gp@corp.example", {"last_name": "P\x00"}),
        ("rid-dept", "dept.gp@corp.example", {"department": "I\x00T"}),
        ("rid-pos", "pos.gp@corp.example", {"position": "E\x00"}),
        ("rid-known", known, {"first_name": "Kno\x00wn"})], only_opened=["late\x00@corp.example"]),
        _gophish_campaign(9102, "Bad\x00name", [("rid-other", "other.gp@corp.example", {})]),
        _gophish_campaign("9103\x00", "Odd id", [("rid-odd", "odd.gp@corp.example", {})])]
    lines, listening = logged_by(gophish_sync)
    with patch.object(gophish_sync, "list_campaigns", lambda tenant: campaigns), listening:
        r = client.post(f"/api/v1/tenants/{tid}/manage/integration/gophish/sync", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert {k: body[k] for k in ("campaigns_synced", "employees_created", "events_ingested",
                                 "recipients_not_synced", "campaigns_not_synced")} == {
        "campaigns_synced": 1, "employees_created": 1, "events_ingested": 2, "recipients_not_synced": 7,
        "campaigns_not_synced": 2}
    assert [(d["gophish_id"], d.get("recipients_not_synced"), d.get("not_synced"))
            for d in body["details"]] == [
        ("9101", 7, None), ("9102", None, NOT_SYNCED), ("9103?", None, NOT_SYNCED)]
    with base.SessionLocal() as s:
        drill = s.query(m.Campaign).filter_by(tenant_id=tid, external_ref="9101").one()
        targeted = {t.employee_id for t in s.query(m.CampaignTarget).filter_by(campaign_id=drill.id)}
        people = {e.email: e.id for e in s.query(m.Employee).filter_by(tenant_id=tid)}
        assert targeted == {people["fine.gp@corp.example"], people[known]}
        out = ("rid", "first", "last", "dept", "pos", "other", "odd")
        assert not {f"{who}.gp@corp.example" for who in out} & set(people)
        assert s.query(m.Campaign).filter(m.Campaign.tenant_id == tid,
                                          m.Campaign.external_ref != "9101").count() == 0
    left = ("left out of campaign 9101 in tenant " + tid
            + ": their {} holds a NUL character (0x00), which cannot be stored")
    assert lines == [
        "gophish sync: recipient a***@corp.example " + left.format("address"),
        "gophish sync: recipient r***@corp.example " + left.format("rid"),
        "gophish sync: recipient l***@corp.example " + left.format("address"),
        "gophish sync: recipient f***@corp.example " + left.format("first_name"),
        "gophish sync: recipient l***@corp.example " + left.format("last_name"),
        "gophish sync: recipient d***@corp.example " + left.format("department"),
        "gophish sync: recipient p***@corp.example " + left.format("position"),
        f"gophish sync: campaign 9102 not synced in tenant {tid}: its name holds a NUL character (0x00), "
        "which cannot be stored",
        f"gophish sync: campaign 9103? not synced in tenant {tid}: its id holds a NUL character (0x00), "
        "which cannot be stored"]


def a_text_another_system_sent_is_not_called_the_requests():
    """A text another system sent while the request ran is not the request's: GoPhish's campaign list
    with a NUL in a campaign's id (looked up to say whether it is linked) - the request brought none, so
    it is never answered "The request holds a NUL character ... remove it" (review C56b-3, N1816), and the
    log names the request and where it was met - never the value."""
    from app import main
    from app.integrations import gophish_sync
    tid, headers, client = _org()
    lines, listening = logged_by(main, "error")
    odd = [{"id": "77\x00", "name": "Odd"}]
    with patch.object(gophish_sync, "list_campaigns", lambda tenant: odd), listening:
        answered_as_not_the_requests(client.get(f"/api/v1/tenants/{tid}/manage/integration/gophish/campaigns",
                                                headers=headers))
    assert lines == [f"GET /api/v1/tenants/{tid}/manage/integration/gophish/campaigns met a NUL character "
                     "(0x00) in a text the request did not bring: SELECT campaigns, in external_ref_1"]


THROUGH_THE_APP = [the_sign_ins_address_with_a_nul_is_refused, a_path_id_with_a_nul_is_refused,
                   a_query_value_with_a_nul_is_refused, the_forgot_address_with_a_nul_is_refused,
                   an_events_metadata_with_a_nul_is_refused, a_roster_file_names_the_row_of_its_first_nul,
                   a_roster_file_saved_as_utf16_is_told_so,
                   a_directory_record_with_a_nul_is_passed_over_and_the_rest_synced,
                   a_gophish_recipient_with_a_nul_is_left_out_and_the_rest_synced,
                   a_text_another_system_sent_is_not_called_the_requests]


# --- a text kept from before the guard (a6df2f6): SQLite stored a NUL in any text column then; Postgres's
# driver refused one, so these run on SQLite only (test_nul_refused.py) ------------------------------------

def kept_from_before(table: str, column: str, value: str, row_id: str) -> None:
    """`value` written as SQLite kept it before the guard - through the driver's own connection, which no
    engine listener sees."""
    raw = base.engine.raw_connection()
    try:
        raw.cursor().execute(f"UPDATE {table} SET {column} = ? WHERE id = ?", (value, row_id))
        raw.commit()
    finally:
        raw.close()


def a_department_kept_from_before_is_not_called_the_requests():
    """A department viewer whose department was stored with a NUL before the guard: every view binds it
    again - the request brought none, so it is never answered "The request holds a NUL character ...
    remove it" (review S56b-1 (c), N1816); the log names the request and where it was met."""
    from app import main
    tid, _, client = _org()
    viewer = make_user(tid, "dept_viewer", department_scope="Finance")
    kept_from_before("users", "department_scope", "Fin\x00ance", viewer["id"])
    headers = {"Authorization": f"Bearer {login(client, viewer)}"}
    lines, listening = logged_by(main, "error")
    with listening:
        answered_as_not_the_requests(client.get(f"/api/v1/tenants/{tid}/dashboard/summary", headers=headers))
    assert lines == [f"GET /api/v1/tenants/{tid}/dashboard/summary met a NUL character (0x00) in a text "
                     "the request did not bring: SELECT employees, in department_1"]


STORED_ON_SQLITE = [a_department_kept_from_before_is_not_called_the_requests]
