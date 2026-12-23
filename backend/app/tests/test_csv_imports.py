"""Phase 9c, I-d (chat 73's last check, last-sec-1; the annex's D 17): how the two CSV imports - the events'
(POST /events/csv) and the roster's (Manage, employees/import) - read their file.

csv.DictReader fills every column a short row lacks, so a file cost its columns times its rows: 28 KB of 3,000
column names over 6,000 one-character rows made 18 million cells, and the events import kept them all at once
(595 MB). Both read through uploads.csv_lines and csv_rows now: a row is as wide as it is, only the columns
the import knows are taken from it, and no row is kept (N3735). Here csv.DictReader is the reference: whatever
it read of those columns is read the same, row for row, however odd the file - but for a column's name, which
is read without its capitals and the spaces round it (chat 75, H-4). The cost is asked of what is built, never
of a clock.

What the csv module cannot read was an error page (500): it is refused with a sentence, nothing stored."""
import csv
import io
import random
import tracemalloc
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import app.db.base as base
from app.api import routes, uploads
from app.api.manage import roster
from app.db import models as m
from app.db.base import _holds_nul
from app.main import app
from app.tests.local_runs import organisation, person, signed_in

EVENTS = ("campaign_id", "employee_id", "event_type", "value", "breached", "occurred_at")
ROSTER = ("full_name", "email", "department", "job_title", "manager_email", "seniority_level")
NUL, BOM = chr(0), chr(0xFEFF)

UNREADABLE = ("Row {row} of the file cannot be read as CSV, so nothing was imported: a cell in it is longer "
              "than 131,072 characters - often a quotation mark that is never closed - or a line in it ends "
              "in a carriage return without a line feed.")


# --- what is read: as csv.DictReader read it ----------------------------------------------------------------
def _until_refused(rows) -> tuple[list, str | None]:
    """The rows read, and how the reading ended: None at the file's end, else what was raised."""
    read = []
    try:
        for row in rows:
            read.append(row)
    except (csv.Error, HTTPException) as e:
        return read, type(e).__name__
    return read, None


def _as_dictreader(raw: str, columns) -> tuple:
    """The reference: the column names and, of each row, the columns the import knows - as both imports read
    them until I-d; the names in small letters, without spaces round them."""
    reader = csv.DictReader(io.StringIO(raw))
    try:
        header = reader.fieldnames = [name.strip().lower() for name in reader.fieldnames or []]
    except csv.Error:
        return None, [], "Error"
    return (header, *_until_refused({k: v for k, v in row.items() if k in columns} for row in reader))


def _as_the_imports(raw: str, columns) -> tuple:
    try:
        header = uploads.column_names(raw)
    except HTTPException:
        return None, [], "Error"
    rows, refused = _until_refused(uploads.csv_rows(raw, columns))
    return header, rows, refused and "Error"


def _first_nul_of_dictreader(raw: str) -> int | None:
    """roster._first_nul as it was until I-d."""
    reader = csv.DictReader(io.StringIO(raw))
    if _holds_nul(reader.fieldnames or []):
        return 1
    return next((n for n, row in enumerate(reader, start=2) if _holds_nul(row)), None)


def _odd(columns) -> dict[str, str]:
    a, b, c, d = columns[:4]
    head = f"{a},{b},{c},{d}"
    return {
        "plain": f"{head}\n1,2,3,4\n5,6,7,8\n",
        "no line end after the last row": f"{head}\n1,2,3,4",
        "Windows line ends": f"{head}\r\n1,2,3,4\r\n\r\n5,6,7,8\r\n",
        "the columns in another order, others between": f"x,{d},{c},y,{b},{a},z\n1,2,3,4,5,6,7\n",
        "a header with spaces and capitals": f" {a},{b.upper()},{c} ,{d}\n1,2,3,4\n",
        "a column twice": f"{a},{b},{a},{c}\n1,2,3,4\n1,2\n1,2,3\n",
        "a column three times, an unknown one twice": f"{a},x,{a},x,{a}\n1,2,3,4,5\n1,2,3,4\n1\n",
        "empty lines": f"{head}\n\n1,2,3,4\n\n\n5,6,7,8\n\n",
        "a line of spaces, a line of commas": f"{head}\n   \n,,,\n",
        "short rows": f"{head}\n1\n1,2\n1,2,3\n,\n",
        "long rows": f"{head}\n1,2,3,4,5,6\n1,2,3,4,\n",
        "a quoted line break": f'{head}\n"1\n1",2,"3\r\n3",4\n5,6,7,8\n',
        "a quoted line break in the header": f'{a},"{b}\n",{c}\n1,2,3\n',
        "quotes inside": f'{head}\n"a ""b""",a"b,"x"y,"p,q"\n',
        "a quotation mark never closed": f'{head}\n1,"2,3,4\n5,6,7,8\n',
        "a BOM before the header": f"{BOM}{head}\n1,2,3,4\n",
        "no header": "1,2,3,4\n5,6,7,8\n",
        "an empty line first": f"\n{head}\n1,2,3,4\n",
        "a header alone": f"{head}\n",
        "a header alone, no line end": head,
        "an empty column name": f"{a},,{b},\n1,2,3,4\n",
        "none of its columns": "x,y\n1,2\n",
        "empty": "",
        "an empty line alone": "\n",
        "a NUL in a column it knows": f"{head}\n1,2,3,4\n\n5,6{NUL},7,8\n9,{NUL},1,1\n",
        "a NUL in an unknown column": f"{head},x\n1,2,3,4,5\n1,2,3,4,{NUL}5\n",
        "a NUL past the last column": f"{head}\n1,2,3,4\n1,2,3,4,5,{NUL}\n",
        "a NUL in a short row": f"{head}\n1,2,3,4\n1{NUL}\n",
        "a NUL in an unknown column's name": f"{head},x{NUL}\n1,2,3,4,5\n",
        "a NUL inside a quoted line break": f'{head}\n1,"2\n{NUL}",3,4\n',
        "UTF-16 read as UTF-8": "".join(ch + NUL for ch in f"{head}\n1,2,3,4\n"),
        "a carriage return alone": f"{head}\n1,2,3,4\n5,6\r7,8\n",
        "a carriage return alone in the header": f"{a},{b}\r1,2\r",
        "a cell as long as may be": f"{head}\n1,{'x' * 131072},3,4\n5,6,7,8\n",
        "a cell too long": f"{head}\n1,2,3,4\n1,{'x' * 131073},3,4\n5,6,7,8\n",
        "a cell too long, unknown": f"{head},x\n1,2,3,4,{'x' * 131073}\n",
        "a column name too long": f"{head},{'x' * 131073}\n1,2,3,4\n",
    }


@pytest.mark.parametrize("columns", [EVENTS, ROSTER], ids=["events", "roster"])
@pytest.mark.parametrize("name", _odd(EVENTS))
def test_an_odd_file_is_read_as_dictreader_read_it(columns, name):
    raw = _odd(columns)[name]
    want = _as_dictreader(raw, columns)
    assert _as_the_imports(raw, columns) == want
    if want[2] is None:                     # the roster's look for a NUL reads the file to its end
        assert roster._first_nul(raw) == _first_nul_of_dictreader(raw)


def test_any_file_is_read_as_dictreader_read_it():
    """6,000 files put together by chance (the same ones each time) of what makes a file odd."""
    pick = random.Random(73)
    cells = ["a", "b", "c", "a", "b", " a", "A", "", "1", '"x\ny"', '"p,q"', '"', "\r", NUL, " "]
    seen = {"refused": 0, "read to the end": 0, "a NUL": 0, "a column twice": 0}
    for _ in range(6000):
        lines = [",".join(pick.choice(cells[:7] if n == 0 and pick.random() < .8 else cells)
                          for _ in range(pick.randrange(6))) for n in range(pick.randrange(6))]
        raw = pick.choice(["\n", "\r\n"]).join(lines)
        want = _as_dictreader(raw, ("a", "b"))
        assert _as_the_imports(raw, ("a", "b")) == want, repr(raw)
        header, _, refused = want
        twice = len(set(header or [])) < len(header or [])
        seen["refused" if refused else "read to the end"] += 1
        seen["a column twice"] += twice
        if not refused and not twice:
            assert roster._first_nul(raw) == _first_nul_of_dictreader(raw), repr(raw)
            seen["a NUL"] += NUL in raw
    assert min(seen.values()) > 300, seen


def test_a_nul_in_a_cell_that_a_second_column_of_its_name_hides_refuses_the_file_too():
    """The one difference (N3736): csv.DictReader dropped that cell, so the import never saw the NUL. The
    guide says a file that holds one is refused whole, its row named."""
    raw = f"full_name,email,department,job_title,email\nA,x{NUL},IT,Clerk,a@corp.example\n"
    assert (_first_nul_of_dictreader(raw), roster._first_nul(raw)) == (None, 2)


# --- the two imports ----------------------------------------------------------------------------------------
@pytest.fixture
def org(fresh_db):
    """Acme, its operator, a campaign that is no local run, and one person: both imports on it."""
    tid = organisation("Acme")
    eid = person(tid, "Ann Lee")
    with base.SessionLocal() as s:
        campaign = m.Campaign(tenant_id=tid, name="Autumn", tier=1, status=m.CampaignStatus.running,
                              attack_vector=m.AttackVector.credential_harvest)
        s.add(campaign)
        s.commit()
        cid = campaign.id
    auth, _ = signed_in(tid, "operator")
    paths = {"events": f"/api/v1/tenants/{tid}/events/csv",
             "roster": f"/api/v1/tenants/{tid}/manage/employees/import"}

    def send(which: str, text: str):
        return TestClient(app).post(paths[which], headers=auth,
                                    files={"file": ("f.csv", text.encode(), "text/csv")})
    return SimpleNamespace(tid=tid, cid=cid, eid=eid, send=send)


def _on_record(tid: str) -> tuple:
    """(The events' kinds and values, everybody's name and department, the imports' audit rows.)"""
    with base.SessionLocal() as s:
        return (sorted(((e.event_type.value, e.value) for e in s.query(m.InteractionEvent)), key=repr),
                sorted((e.full_name, e.department) for e in s.query(m.Employee).filter_by(tenant_id=tid)),
                [a.detail for a in s.query(m.AuditLog).filter(
                    m.AuditLog.action.in_(["ingest_csv", "import_roster"]))])


def test_an_odd_events_file_is_stored_as_before(org):
    """A BOM, a column twice, a quoted line break, an empty line, a short row, a long one, a value that is no
    number - the answer it had before I-d."""
    who, before = f"{org.cid},{org.eid}", _on_record(org.tid)
    r = org.send("events", f"{BOM}campaign_id,employee_id,event_type,note,value,event_type\n"
                           f'{who},opened,"two\nlines",3.5,clicked\n'
                           "\n"
                           f"{who},clicked\n"                       # the second event_type is not there
                           f"{who},x,,,opened,more,cells\n"
                           f"{who},x,,abc,opened\n")
    assert (r.status_code, r.json()) == (200, {"ingested": 2, "rejected": 2, "tenant_id": org.tid})
    assert _on_record(org.tid) == ([("clicked", 3.5), ("opened", None)], before[1],
                                   [{"ingested": 2, "rejected": 2}])


def test_an_odd_roster_file_is_stored_as_before(org):
    """The same for the roster; a row's number counts no empty line, as before."""
    before = _on_record(org.tid)
    r = org.send("roster", f"{BOM}full_name,email,department,job_title,note,department\n"
                           'Bo Ray,bo@corp.example,x,Clerk,"two\nlines",Finance\n'
                           "\n"
                           "Cy Fox,cy@corp.example,IT,Clerk\n"      # the second department is not there
                           "Di Poe,di@corp.example,x,Clerk,,Legal,more,cells\n")
    assert r.status_code == 200, r.text
    said = r.json()
    assert (said["created"], said["updated"], said["skipped"]) == (2, 0, 1)
    assert len(said["errors"]) == 1 and said["errors"][0].startswith("row 3: department: ")
    assert _on_record(org.tid)[1] == sorted([*before[1], ("Bo Ray", "Finance"), ("Di Poe", "Legal")])


def test_every_column_an_import_knows_is_read(org):
    assert org.send("events", ",".join(EVENTS) + f"\n{org.cid},{org.eid},dwell,12.5,yes,"
                                                 "2026-12-01T09:30:00+00:00\n").json()["ingested"] == 1
    assert org.send("roster", ",".join(ROSTER) + "\nBo Ray,bo@corp.example,Finance,Clerk,"
                                                 "ann@corp.example,Director\n").json()["created"] == 1
    with base.SessionLocal() as s:
        e = s.query(m.InteractionEvent).one()
        bo = s.query(m.Employee).filter_by(email="bo@corp.example").one()
        assert (e.campaign_id, e.employee_id, e.event_type.value, e.value, e.breached, e.occurred_at) == (
            org.cid, org.eid, "dwell", 12.5, True, datetime(2026, 12, 1, 9, 30, tzinfo=timezone.utc))
        assert (bo.full_name, bo.department, bo.job_title, bo.manager_email, bo.seniority_level.value) == (
            "Bo Ray", "Finance", "Clerk", "ann@corp.example", "Director")


@pytest.mark.parametrize("write", [str.upper, str.title, lambda name: f"  {name} "],
                         ids=["CAMPAIGN_ID", "Campaign_Id", "spaces"])
def test_a_column_is_known_by_its_name_whatever_its_capitals_and_spaces(org, write):
    """Chat 75, H-4 (N3843): the check of the columns took "Full_Name", and then every row was refused - each
    of them lacked a name."""
    head = [",".join(map(write, names)) for names in (EVENTS, ROSTER)]
    r = org.send("events", f"{head[0]}\n{org.cid},{org.eid},dwell,12.5,yes,2026-12-01T09:30:00+00:00\n")
    assert r.json() == {"ingested": 1, "rejected": 0, "tenant_id": org.tid}
    r = org.send("roster", f"{head[1]}\nBo Ray,bo@corp.example,Finance,Clerk,ann@corp.example,Director\n")
    assert r.json() == {"created": 1, "updated": 0, "skipped": 0, "errors": []}
    with base.SessionLocal() as s:
        bo = s.query(m.Employee).filter_by(email="bo@corp.example").one()
        assert (bo.full_name, bo.manager_email, bo.seniority_level.value) == (
            "Bo Ray", "ann@corp.example", "Director")


# --- what the csv module cannot read ------------------------------------------------------------------------
def _file(org, which: str, *more: str) -> str:
    """A file of the import: its column names and one more, a good row, an empty line, then `more`."""
    if which == "events":
        head, good = EVENTS[:3], (org.cid, org.eid, "clicked")
    else:
        head, good = ROSTER[:4], ("Bo Ray", "bo@corp.example", "Finance", "Clerk")
    return "\n".join([",".join([*head, "note"]), ",".join([*good, "x"]), "", *more]) + "\n"


@pytest.mark.parametrize("which", ["events", "roster"])
@pytest.mark.parametrize("bad", ["x" * 131073, '"never closed\n' + "1,2,3,4\n" * 20000, "a\rb"],
                         ids=["a cell too long", "a quotation mark never closed", "a carriage return alone"])
def test_a_file_that_cannot_be_read_as_csv_is_refused_and_nothing_is_stored(org, which, bad):
    """In a row after a good one - the good one is not stored either -, and in the column names."""
    before = _on_record(org.tid)
    for file, row in ((_file(org, which, bad), 3), (f"{bad},{_file(org, which)}", 1)):
        r = org.send(which, file)
        assert (r.status_code, r.json()) == (400, {"detail": UNREADABLE.format(row=row)})
        assert _on_record(org.tid) == before


@pytest.mark.parametrize("which", ["events", "roster"])
def test_a_cell_as_long_as_may_be_is_read(org, which):
    r = org.send(which, _file(org, which).replace(",x\n", f",{'x' * 131072}\n"))
    assert r.status_code == 200, r.text
    assert r.json()["ingested" if which == "events" else "created"] == 1


# --- what a file costs --------------------------------------------------------------------------------------
def _run(org, which: str, raw: str):
    user = SimpleNamespace(email="script@acme.example")
    with base.SessionLocal() as s:
        return (routes._ingest_csv_rows if which == "events" else roster._import_rows)(s, org.tid, raw, user)


def _wide(which: str, columns: int, rows: int) -> str:
    """Column names without end over rows of one character."""
    head = EVENTS if which == "events" else ROSTER
    return ",".join([*head, *(f"c{n}" for n in range(columns))]) + "\n" + "x\n" * rows


@pytest.mark.parametrize("columns, rows", [(1000, 2000), (0, 100_000)], ids=["a wide header", "many rows"])
def test_the_events_import_keeps_no_row(org, columns, rows):
    """Its memory at the most, by what is allocated: 50 MB for the first file (10 KB) and 27 MB for the
    second (200 KB) when the rows were kept, each growing with the file - as columns times rows, and by 1.4 GB
    for a file of the 10 MB that may be uploaded."""
    raw = _wide("events", columns, rows)
    _run(org, "events", _wide("events", 0, 1))      # what the first import of all sets up is not the file's
    tracemalloc.start()
    try:
        out = _run(org, "events", raw)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert out.rejected == rows
    assert peak < 5 * 2**20, f"{peak / 2**20:.1f} MB for a file of {len(raw) / 1024:.0f} KB"


@pytest.mark.parametrize("which", ["events", "roster"])
def test_an_import_makes_no_more_cells_than_the_file_has(org, monkeypatch, which):
    """300 unknown columns over 300 one-character rows: 606 cells in the file. Counted: each row that
    csv.DictReader makes, that is looked through for a NUL, or that the import is given."""
    made = []

    def counted(rows):
        for row in rows:
            made.append(len(row))
            yield row
    dictreader_next = csv.DictReader.__next__
    monkeypatch.setattr(csv.DictReader, "__next__", lambda self: next(counted([dictreader_next(self)])))
    monkeypatch.setattr(roster, "_holds_nul", lambda row: _holds_nul(next(counted([row]))))
    for module in (routes, roster):
        rows_of = getattr(module, "csv_rows", None)
        monkeypatch.setattr(module, "csv_rows", lambda *a, rows_of=rows_of: counted(rows_of(*a)),
                            raising=False)
    _run(org, which, _wide(which, 300, 300))
    in_the_file, known = 6 + 300 + 300, 6 * 300
    assert sum(made) <= known + (in_the_file if which == "roster" else 0)
