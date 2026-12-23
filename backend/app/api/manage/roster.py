"""Manage -> Roster: employees (add, edit, delete, CSV import) and the
risk-score CSV export."""

from __future__ import annotations

import csv
import io
from array import array
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import ValidationError
from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api import schemas as s
from app.api.manage.common import (
    _ANY,
    _MANAGE,
    _audit,
    _require_tenant,
    hold_for_delete,
    written_or_gone,
)
from app.api.schemas import _FORBIDDEN_KEYS
from app.api.security import CurrentUser, dept_filter_for, enforce_tenant
from app.api.uploads import column_names, csv_lines, csv_rows
from app.db import models as m
from app.db.base import _holds_nul, get_db
from app.db.narrowed import of_tenant
from app.integrations import removed
from app.tenancy import lock_roster

router = APIRouter()

# the columns of a roster CSV
_ROSTER_COLUMNS = ("full_name", "email", "department", "job_title", "manager_email", "seniority_level")

# a roster file holding a NUL character - the FILE's, refused whole, its row named (review C56b-3, N2014)
NUL_IN_ROW = ("Row {row} of the file holds a NUL character (0x00), which cannot be imported - nothing was "
              "imported. It cannot be seen on screen: type that row again, then import the file again.")
NUL_IN_HEADER = ("Row 1 of the file, its column names, holds a NUL character (0x00) - a file saved as UTF-16 "
                 "has one after every letter. Save the file as CSV UTF-8 and import it again; nothing was "
                 "imported.")

# what one file may hold (be-data-5 and the annex's row D17; design call N3777): its rows, and how many of
# them may be refused before it is no roster. Phase 9b measured 12,000 people as a large organisation
MAX_ROWS = 50_000
MAX_REFUSED = 1_000
ERRORS_SAID = 50
TOO_MANY_ROWS = ("The file holds more than {most:,} rows, so nothing was imported. Split it into smaller "
                 "files and import them one after the other.")
NO_ROSTER = ("More than {most:,} rows of the file cannot be imported, so nothing was imported: this does not "
             "look like a roster file. The first of them - {first}")


# ============================================================
# Employees / roster
# ============================================================
def _emp_out(e) -> s.EmployeeOut:
    sl = (e.seniority_level.value if e.seniority_level and hasattr(e.seniority_level, "value")
          else e.seniority_level)
    return s.EmployeeOut(
        id=e.id, full_name=e.full_name, email=e.email, department=e.department,
        job_title=e.job_title, manager_email=e.manager_email, seniority_level=sl,
        office_location=e.office_location, primary_tools=e.primary_tools,
        active=e.active,
    )


@router.get("/employees", response_model=list[s.EmployeeOut])
def list_roster(tenant_id: str, db: Session = Depends(get_db),
                user: CurrentUser = Depends(_MANAGE)):
    enforce_tenant(user, tenant_id)
    _require_tenant(db, tenant_id)
    emps = (db.query(m.Employee).filter_by(tenant_id=tenant_id)
            .order_by(m.Employee.full_name).all())
    return [_emp_out(e) for e in emps]


@router.post("/employees", response_model=s.EmployeeOut, status_code=201)
def create_employee(tenant_id: str, body: s.EmployeeCreate,
                    db: Session = Depends(get_db), user: CurrentUser = Depends(_MANAGE)):
    enforce_tenant(user, tenant_id)
    _require_tenant(db, tenant_id)
    lock_roster(db, tenant_id)
    if db.query(m.Employee).filter_by(tenant_id=tenant_id, email=body.email).first():
        raise HTTPException(409, f"an employee with email {body.email} already exists")
    e = m.Employee(
        tenant_id=tenant_id, full_name=body.full_name, email=body.email,
        department=body.department, job_title=body.job_title,
        manager_email=body.manager_email,
        seniority_level=m.SeniorityLevel(body.seniority_level) if body.seniority_level else None,
        office_location=body.office_location, primary_tools=body.primary_tools,
    )
    db.add(e)
    _audit(db, tenant_id, user.email, "create_employee", {"email": body.email})
    try:
        db.commit()
    except IntegrityError:   # lost a race with a concurrent add of the same email
        db.rollback()
        raise HTTPException(409, f"an employee with email {body.email} already exists") from None
    db.refresh(e)
    return _emp_out(e)


@router.patch("/employees/{employee_id}", response_model=s.EmployeeOut)
def update_employee(tenant_id: str, employee_id: str, body: s.EmployeeUpdate,
                    db: Session = Depends(get_db), user: CurrentUser = Depends(_MANAGE)):
    enforce_tenant(user, tenant_id)
    e = db.query(m.Employee).filter_by(tenant_id=tenant_id, id=employee_id).first()
    if not e:
        raise HTTPException(404, "employee not found")
    if body.email and body.email != e.email:
        lock_roster(db, tenant_id)        # only an address change can clash
        if db.query(m.Employee).filter_by(tenant_id=tenant_id, email=body.email).first():
            raise HTTPException(409, f"email {body.email} already in use")
        before = db.query(m.Employee.email).filter_by(id=employee_id).scalar()      # as it is under the lock
        if before:                  # else deleted meanwhile: their 404 below
            removed.address_changed(db, tenant_id, user.email, employee_id, before)
        e.email = body.email
    for attr in ("full_name", "department", "job_title", "manager_email",
                 "office_location", "primary_tools"):
        val = getattr(body, attr)
        if val is not None:
            setattr(e, attr, val)
    if body.seniority_level is not None:
        e.seniority_level = m.SeniorityLevel(body.seniority_level) if body.seniority_level else None
    if body.active is not None and body.active != e.active:
        e.active = body.active
        e.deactivated_at = None if body.active else datetime.now(timezone.utc)
    _audit(db, tenant_id, user.email, "update_employee", {"id": employee_id})
    try:                     # the person deleted meanwhile: their 404 (Phase 9c, H-b)
        written_or_gone(db, select(m.Employee.id).where(m.Employee.id == employee_id), "employee not found")
    except IntegrityError:   # lost a race with a concurrent change to the same email
        db.rollback()
        raise HTTPException(409, f"email {body.email} already in use") from None
    # the answer is read before the commit, while the person's row is held: a delete waits for it
    db.refresh(e)
    out = _emp_out(e)
    db.commit()
    return out


@router.delete("/employees/{employee_id}")
def delete_employee(tenant_id: str, employee_id: str,
                    db: Session = Depends(get_db), user: CurrentUser = Depends(_MANAGE)):
    enforce_tenant(user, tenant_id)
    # Every row it takes, held before its first DELETE (Phase 9c, F-d; common.hold_for_delete): the
    # organisation's - a sync adding this person's targets or scores meanwhile would fail on the foreign key,
    # or deadlock with this delete -, their targets, then theirs. No event of theirs is stored from there on.
    t = m.CampaignTarget
    person = select(m.Employee.id).where(m.Employee.tenant_id == tenant_id, m.Employee.id == employee_id)
    # Searched by the person, never by the organisation (N3725): SQLite walked all of its targets, events and
    # scores for one person's, and every other writer waits until this commits.
    hold_for_delete(db, tenant_id, person, select(t.id).where(of_tenant(t.tenant_id, tenant_id),
                                                              t.employee_id == employee_id),
                    "employee not found")
    marks = removed.marks_of(db, tenant_id, employee_id)    # by which a GoPhish sync knows them (N3860)
    # their local runs' messages go with their targets, by the database's cascade (Phase 9c, R7; decision 44)
    for of in (m.InteractionEvent, t, m.CampaignScoreRow, m.EmployeeScoreRow):
        db.query(of).filter(of_tenant(of.tenant_id, tenant_id),
                            of.employee_id == employee_id).delete(synchronize_session=False)
    # a statement, not the ORM's delete of the object: that one took every event left that names the person,
    # another organisation's too (N3726)
    db.query(m.Employee).filter_by(tenant_id=tenant_id, id=employee_id).delete(synchronize_session=False)
    _audit(db, tenant_id, user.email, "delete_employee", {"id": employee_id, "removed": marks})
    db.commit()
    return {"deleted": employee_id}


@router.post("/employees/import", response_model=s.ImportResult)
async def import_roster(tenant_id: str, file: UploadFile = File(...),
                        db: Session = Depends(get_db), user: CurrentUser = Depends(_MANAGE)):
    """Bulk-load employees from CSV. Columns:
    full_name,email,department,job_title[,manager_email,seniority_level]
    Existing employees (matched by email) are updated; new ones are created.
    A column named exactly like a credential (password, pin, otp, token...)
    refuses the file; any other the import does not know, `user_password` too,
    is left out."""
    enforce_tenant(user, tenant_id)
    from app.api.uploads import read_upload_capped
    raw = (await read_upload_capped(file)).decode("utf-8-sig", errors="replace")
    # everything that touches the database - the roster lock included - runs
    # in a worker thread: waiting for the lock must never block the event loop
    return await run_in_threadpool(_import_rows, db, tenant_id, raw, user)


def _first_nul(raw: str, filled: array | None = None) -> int | None:
    """The row of the file - its column names are row 1 - where the first NUL
    character (0x00) is, or None: read through before anything is applied, in
    every cell there is - one that a second column of its name hides too (N3736).
    A file of more than MAX_ROWS rows is refused here, before it is read on. A row
    of empty cells is none, as an empty line is none: a spreadsheet saves some
    below its list (N3870). `filled` gets the numbers of the others."""
    filled = array("L") if filled is None else filled
    for number, row in enumerate(csv_lines(raw), start=1):
        if _holds_nul(row):
            return number
        if any(cell.strip() for cell in row):
            filled.append(number)
        if len(filled) > MAX_ROWS + 1:      # row 1 is the column names
            raise HTTPException(422, TOO_MANY_ROWS.format(most=MAX_ROWS))
    return None


def _import_rows(db, tenant_id: str, raw: str, user: CurrentUser) -> s.ImportResult:
    _require_tenant(db, tenant_id)
    # A NUL is the FILE's: it cannot be seen in a spreadsheet or an editor, so
    # the row of the first one is named, and the whole file refused - nothing is
    # imported (review C56b-3, N2014). Found in the file, not at the statement:
    # a known person's row is written only at a later row's flush, or at the end.
    # A file saved as UTF-16 has one after every letter - its column names say so.
    filled = array("L")
    row = _first_nul(raw, filled)
    if row is not None:
        raise HTTPException(422, NUL_IN_HEADER if row == 1 else NUL_IN_ROW.format(row=row))
    headers = set(column_names(raw))
    bad = headers & _FORBIDDEN_KEYS
    if bad:
        raise HTTPException(400, f"credential-like columns not accepted: {sorted(bad)}")
    required = {"full_name", "email", "department", "job_title"}
    if not required <= headers:
        raise HTTPException(400, f"CSV missing required columns: {sorted(required - headers)}")

    people, skipped, errors = _checked(raw, filled)
    # Only now, with every row checked, the organisation's lock - on SQLite the
    # whole database's write lock: nobody of any organisation signs in while it
    # is held (be-data-5; N3778)
    lock_roster(db, tenant_id)
    created, updated = _write_people(db, tenant_id, people)
    _audit(db, tenant_id, user.email, "import_roster",
           {"created": created, "updated": updated, "skipped": skipped})
    db.commit()
    return s.ImportResult(created=created, updated=updated, skipped=skipped, errors=errors)


def _checked(raw: str, filled: array) -> tuple[list[dict], int, list[str]]:
    """The file's rows as the people they name - those of the numbers `filled`, the others hold nothing in any
    column (_first_nul); how many were refused; what is wrong with the first ERRORS_SAID of those. Above
    MAX_REFUSED the file is refused whole."""
    people: list[dict] = []
    skipped, errors = 0, []
    numbers = (n for n in filled if n > 1)          # in the file's order; row 1 is the column names
    wanted = next(numbers, None)
    for i, row in enumerate(csv_rows(raw, _ROSTER_COLUMNS), start=2):
        if i != wanted:
            continue
        wanted = next(numbers, None)
        # Validate through the same EmployeeCreate schema the manual
        # add-employee endpoint uses, so a CSV row is held to exactly
        # the same length caps and seniority enum as a hand-typed one -
        # this used to be a hand-rolled subset of those checks (presence
        # only, no max_length) that could silently truncate at the DB
        # column limit instead of reporting a clear per-row error.
        try:
            data = s.EmployeeCreate(
                full_name=(row.get("full_name") or "").strip(),
                email=(row.get("email") or "").strip(),
                department=(row.get("department") or "").strip(),
                job_title=(row.get("job_title") or "").strip(),
                manager_email=(row.get("manager_email") or "").strip() or None,
                seniority_level=(row.get("seniority_level") or "").strip() or None,
            )
        except ValidationError as ve:
            skipped += 1
            if len(errors) < ERRORS_SAID:
                detail = "; ".join(
                    f"{'.'.join(str(p) for p in e['loc']) or 'value'}: {e['msg']}"
                    for e in ve.errors())
                errors.append(f"row {i}: {detail}")
            if skipped > MAX_REFUSED:
                raise HTTPException(422, NO_ROSTER.format(most=MAX_REFUSED, first=errors[0])) from None
            continue
        people.append({"full_name": data.full_name, "email": data.email, "department": data.department,
                       "job_title": data.job_title, "manager_email": data.manager_email,
                       "seniority_level": m.SeniorityLevel(data.seniority_level)
                       if data.seniority_level else None})
    return people, skipped, errors


def _write_people(db, tenant_id: str, people: list[dict]) -> tuple[int, int]:
    """`people` on record, in the file's order, under the organisation's lock: (how many rows made somebody,
    how many updated somebody - known, or made by an earlier row of the file). The roster is read once and
    everything is written in two statements, not one of each a row (N3778)."""
    e = m.Employee
    fields = ("full_name", "department", "job_title", "manager_email", "seniority_level")
    known = {r.email: r for r in db.query(e.id, e.email, *(getattr(e, f) for f in fields))
             .filter(e.tenant_id == tenant_id)}
    wanted: dict[str, dict] = {}
    for person in people:
        before = wanted.get(person["email"]) or known.get(person["email"])
        if person["seniority_level"] is None and before is not None:      # not said: as it is
            level = before["seniority_level"] if isinstance(before, dict) else before.seniority_level
            person = {**person, "seniority_level": level}
        wanted[person["email"]] = person
    new = [{"tenant_id": tenant_id, **person} for email, person in wanted.items() if email not in known]
    changed = [{"id": known[email].id, **{f: person[f] for f in fields}} for email, person in wanted.items()
               if email in known and any(person[f] != getattr(known[email], f) for f in fields)]
    if new:
        db.execute(insert(e), new)
    if changed:
        db.execute(update(e), changed)
    return len(new), len(people) - len(new)


# ============================================================
# CSV export (dept-scoped for departmental viewers)
# ============================================================
def _csv_safe(v):
    """Neutralise CSV/spreadsheet formula injection: a cell beginning with
    = + - @ (or a control char) is prefixed with a quote so Excel/Sheets treat
    it as text, not a formula."""
    if v is None:
        return ""
    s = str(v)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


@router.get("/export/employees.csv")
def export_employee_scores(tenant_id: str, db: Session = Depends(get_db),
                           user: CurrentUser = Depends(_ANY)):
    enforce_tenant(user, tenant_id)
    _require_tenant(db, tenant_id)
    dept = dept_filter_for(user)
    q = db.query(m.Employee).filter_by(tenant_id=tenant_id, active=True)   # M6
    if dept:
        q = q.filter(m.Employee.department == dept)
    emps = {e.id: e for e in q.all()}
    scores = {r.employee_id: r for r in
              db.query(m.EmployeeScoreRow).filter_by(tenant_id=tenant_id).all()}

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["full_name", "email", "department", "job_title", "seniority_level",
                "hrs", "hrs_band", "susceptibility_index", "org_risk", "campaigns_scored"])
    rows = []
    for eid, e in emps.items():
        sc = scores.get(eid)
        sl = (e.seniority_level.value if e.seniority_level and hasattr(e.seniority_level, "value")
              else e.seniority_level)
        rows.append((e, sc, sl))
    rows.sort(key=lambda t: (t[1].org_risk if t[1] else 0), reverse=True)
    for e, sc, sl in rows:
        w.writerow([_csv_safe(e.full_name), _csv_safe(e.email),
                    _csv_safe(e.department), _csv_safe(e.job_title), _csv_safe(sl or ""),
                    sc.hrs if sc else "", _csv_safe(sc.hrs_band if sc else ""),
                    sc.susceptibility_index if sc else "",
                    sc.org_risk if sc else "", sc.campaigns_scored if sc else 0])
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    return Response(content=buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="risk_scores_{stamp}.csv"'})
