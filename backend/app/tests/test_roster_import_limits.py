"""A roster file never holds the others up (the final security review, be-data-5, and row D17 of the annex;
design calls N3777 and N3778). The import took the organisation's lock first - on SQLite the whole database's
write lock - and then checked, looked up and wrote each row on its own. Measured by the review: a 1 MB file of
one-character rows held it 15 seconds, 19,000 good people 24 seconds, and nobody of any organisation could
sign in meanwhile. Each refused row's sentence was kept, about 1.2 GB for 10 MB of them, and 50 were answered.

Every row is checked before the lock now, a file has at most 50,000 rows and 1,000 refused ones, 50 sentences
are kept, and under the lock the people are read once and written together."""
from __future__ import annotations

import time
import tracemalloc
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import event

import app.db.base as base
from app.api.manage import roster
from app.db import models as m
from app.main import app
from app.tests.local_runs import organisation, signed_in

HEAD = "full_name,email,department,job_title,manager_email,seniority_level\n"
USER = SimpleNamespace(email="op@acme.example")


def _people(n: int, title="Clerk", start=0) -> str:
    return "".join(f"P {i},p{i}@acme.example,IT,{title},,\n" for i in range(start, start + n))


@pytest.fixture
def tid(fresh_db):
    return organisation("Acme")


def _import(tid, raw):
    with base.SessionLocal() as s:
        return roster._import_rows(s, tid, raw, USER)


def _on_record(tid) -> dict:
    with base.SessionLocal() as s:
        return {e.email: (e.full_name, e.department, e.job_title, e.manager_email,
                          e.seniority_level and e.seniority_level.value)
                for e in s.query(m.Employee).filter_by(tenant_id=tid)}


def _refused(tid, raw) -> str:
    with pytest.raises(HTTPException) as e:
        _import(tid, raw)
    assert e.value.status_code == 422
    assert _on_record(tid) == {}
    with base.SessionLocal() as s:
        assert s.query(m.AuditLog).filter_by(action="import_roster").count() == 0
    return e.value.detail


def _refused_more(tid, raw) -> str:
    """The refusal of a second file: what the first brought stays."""
    before = _on_record(tid)
    with pytest.raises(HTTPException) as e:
        _import(tid, raw)
    assert _on_record(tid) == before
    return e.value.detail


# --- what is done before the lock --------------------------------------------------------------------------
def test_every_row_is_checked_before_the_lock(tid, monkeypatch):
    order = []
    create, lock = roster.s.EmployeeCreate, roster.lock_roster
    monkeypatch.setattr(roster.s, "EmployeeCreate", lambda **kw: order.append("row") or create(**kw))
    monkeypatch.setattr(roster, "lock_roster", lambda *a: order.append("lock") or lock(*a))
    _import(tid, HEAD + _people(30) + "x\n" + _people(5, start=30))
    assert order == ["row"] * 36 + ["lock"]


@pytest.mark.parametrize("raw", ["x\n" * 1001, "x\n" * 60_000, HEAD.replace("email,", "") + "a,b,c\n",
                                 HEAD.replace("job_title", "password") + "a,b,c,d\n"],
                         ids=["1,001 refused rows", "60,000 rows", "a column missing", "a password column"])
def test_a_refused_file_never_takes_the_lock(tid, monkeypatch, raw):
    monkeypatch.setattr(roster, "lock_roster", lambda *a: pytest.fail("the lock was taken"))
    with pytest.raises(HTTPException) as e:
        _import(tid, raw if raw.startswith("full") else HEAD + raw)
    assert e.value.status_code in (400, 422)


# --- the limits --------------------------------------------------------------------------------------------
def test_after_1000_refused_rows_the_file_is_refused_whole(tid):
    said = _refused(tid, HEAD + _people(3) + "x\n" * 1001)
    assert said.startswith("More than 1,000 rows of the file cannot be imported") and "row 5: " in said


def test_up_to_1000_refused_rows_the_others_are_imported_and_50_are_said(tid):
    out = _import(tid, HEAD + "x\n" * 1000 + _people(3))
    assert (out.created, out.updated, out.skipped, len(out.errors)) == (3, 0, 1000, 50)
    assert out.errors[0].startswith("row 2: ") and out.errors[49].startswith("row 51: ")
    assert len(_on_record(tid)) == 3


def test_a_file_has_at_most_50000_rows(tid, monkeypatch):
    assert roster.MAX_ROWS == 50_000
    monkeypatch.setattr(roster, "MAX_ROWS", 40)
    assert "more than 40 rows" in _refused(tid, HEAD + _people(41))
    assert _import(tid, HEAD + _people(40) + "\n\n").created == 40             # an empty line is no row


BLANKS = {"commas": ",,,,,\n", "spaces": " , ,\t,,,\n", "quotes": '"","","","","",""\n', "fewer": ",\n"}


@pytest.mark.parametrize("blank", BLANKS)
def test_a_row_of_empty_cells_is_no_row(tid, monkeypatch, blank):
    """A spreadsheet saves the rows below its list too: 1,100 of them refused a list of 300 people whole, and
    60,000 were "more than 50,000 rows" (py-3 of the check of the fixes; N3870)."""
    monkeypatch.setattr(roster, "MAX_ROWS", 40)
    out = _import(tid, HEAD + _people(20) + BLANKS[blank] * 1100 + _people(20, start=20))
    assert (out.created, out.skipped, out.errors) == (40, 0, [])
    assert "more than 40 rows" in _refused_more(tid, HEAD + _people(41) + BLANKS[blank] * 1100)


def test_the_rows_keep_their_numbers_past_the_empty_ones(tid):
    out = _import(tid, HEAD + _people(1) + ",,,,,\n" * 3 + "x\n" + _people(1, start=1))
    assert (out.created, out.skipped) == (2, 1) and out.errors[0].startswith("row 6: ")
    with pytest.raises(HTTPException) as e:
        _import(tid, HEAD + ",,,,,\n" * 3 + "a\x00b,,,\n")
    assert "Row 5 of the file holds a NUL" in e.value.detail


def test_a_row_that_says_something_in_another_column_is_refused_as_before(tid):
    """Judged by the whole line: a name typed into a column the import does not know is somebody left out."""
    head = HEAD.replace("\n", ",notes\n")
    out = _import(tid, head + ",,,,,,Ann Smith\n" + ",,,,,,\n")
    assert (out.created, out.skipped, len(out.errors)) == (0, 1, 1)


def test_the_route_says_it(tid):
    auth, _ = signed_in(tid, "operator")
    r = TestClient(app).post(f"/api/v1/tenants/{tid}/manage/employees/import", headers=auth,
                             files={"file": ("f.csv", (HEAD + "x\n" * 1001).encode(), "text/csv")})
    assert r.status_code == 422 and "nothing was imported" in r.json()["detail"]


@pytest.mark.parametrize("rows, name", [(49_999, "x"), (4_000_000, ""), (200_000, ",,,,,")],
                         ids=["one character", "empty lines", "a sheet's rows of empty cells"])
def test_a_file_of_nothing_costs_little_memory(tid, rows, name):
    """Of 10 MB of one-character rows each sentence was kept: 1.2 GB (row D17)."""
    raw = HEAD + f"{name}\n" * rows
    tracemalloc.start()
    try:
        try:
            _import(tid, raw)
        except HTTPException as refused:
            assert refused.status_code == 422
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 4 * len(raw) + 6 * 2**20, f"{peak / 2**20:.1f} MB"


# --- under the lock ----------------------------------------------------------------------------------------
def test_the_people_are_read_once_and_written_together(tid):
    """600 people: a handful of statements, not one or two a row."""
    _import(tid, HEAD + _people(300))
    statements = []

    def told(conn, cursor, statement, parameters, context, executemany):
        statements.append(" ".join(statement.split()[:3]))
    event.listen(base.engine, "before_cursor_execute", told)
    try:
        out = _import(tid, HEAD + _people(600, title="Lead"))
    finally:
        event.remove(base.engine, "before_cursor_execute", told)
    assert (out.created, out.updated) == (300, 300)
    assert len(statements) <= 8, statements
    assert {title for _, _, title, *_ in _on_record(tid).values()} == {"Lead"}


def test_20000_new_people_hold_the_lock_a_few_seconds(tid):
    """The review measured 23.9 s for 19,000 - and more than ten minutes for a full file of good rows, it
    reckoned. A clock is asked with room to spare: this takes about a second."""
    held = {}
    lock = roster.lock_roster

    def locked(*a):
        held["from"] = time.monotonic()
        return lock(*a)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(roster, "lock_roster", locked)
        assert _import(tid, HEAD + _people(20_000)).created == 20_000
    assert time.monotonic() - held["from"] < 12


# --- what a file does, as before ---------------------------------------------------------------------------
def test_an_address_twice_in_a_file_is_one_person_as_the_last_row_says(tid):
    """The first row makes the person, each later one updates them; a seniority or nothing: the one before."""
    out = _import(tid, HEAD + "Ann,ann@acme.example,IT,Clerk,boss@acme.example,Manager\n"
                              " Ann Lee , ANN@acme.example,Sales,Lead,,\n"
                              "Bo,bo@acme.example,IT,Clerk,,\n")
    assert (out.created, out.updated, out.skipped, out.errors) == (2, 1, 0, [])
    assert _on_record(tid) == {"ann@acme.example": ("Ann Lee", "Sales", "Lead", None, "Manager"),
                               "bo@acme.example": ("Bo", "IT", "Clerk", None, None)}


def test_somebody_known_is_updated_and_keeps_what_the_file_does_not_say(tid):
    _import(tid, HEAD + "Ann,ann@acme.example,IT,Clerk,boss@acme.example,Manager\n"
                        "Bo,bo@acme.example,IT,Clerk,,\n")
    with base.SessionLocal() as s:
        ann = s.query(m.Employee).filter_by(email="ann@acme.example").one()
        ann.office_location, ann.active, ann.directory_id = "Muscat", False, "entra:1"
        s.commit()
        before = ann.id, ann.created_at
    out = _import(tid, HEAD + "Ann Lee,ann@acme.example,IT,Clerk,,\nBo,bo@acme.example,IT,Clerk,,\n")
    assert (out.created, out.updated) == (0, 2)
    with base.SessionLocal() as s:
        ann = s.query(m.Employee).filter_by(email="ann@acme.example").one()
        assert (ann.full_name, ann.manager_email, ann.seniority_level.value) == ("Ann Lee", None, "Manager")
        assert (ann.office_location, ann.active, ann.directory_id) == ("Muscat", False, "entra:1")
        assert (ann.id, ann.created_at) == before


def test_a_new_person_has_what_every_new_person_has(tid):
    _import(tid, HEAD + "Ann,ann@acme.example,IT,Clerk,,\n")
    with base.SessionLocal() as s:
        ann = s.query(m.Employee).one()
        assert len(ann.id) == 36 and ann.created_at is not None
        assert (ann.active, ann.needs_inperson_awareness, ann.risk_floor) == (True, False, None)


def test_another_organisations_person_of_that_address_is_left_alone(tid):
    other = organisation("Other")
    _import(other, HEAD + "Ann,ann@acme.example,IT,Clerk,,\n")
    assert _import(tid, HEAD + "Ann Lee,ann@acme.example,Sales,Lead,,\n").created == 1
    assert _on_record(other)["ann@acme.example"][0] == "Ann"
