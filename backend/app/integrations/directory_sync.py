"""
Shared roster-upsert logic for the directory-sync providers (Entra, LDAP).

Both providers fetch a list of raw user rows in their own shape, map them to
the common roster fields, and then need to idempotently upsert those into the
Employee table the identical way. Only the fetch + field-mapping differ
between providers; this module owns the one upsert/audit implementation both
call, so a change to that logic never needs to be made twice.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone

from app.db import models as m
from app.db.base import _holds_nul
from app.db.maintenance import normalise_email
from app.integrations import removed
from app.integrations.lengths import cut, too_long
from app.logging_config import get_logger
from app.mail.mailer import mask
from app.tenancy import lock_roster

log = get_logger(__name__)      # the backend's log stream (review S56c-5) - not Python's last-resort handler

# what a record only shows of a person: cut to its column. Their address and directory id never are (N3779)
_SHOWN = ("full_name", "department", "job_title", "office_location")


def no_longer_used(directory) -> bool:
    """Has the organisation stopped using this directory (its `connection`), so
    the other one may take its people over? No usable connection - but not one
    whose secret this server cannot read: it is still set up, and its people
    are its own when the secret is entered again (N3751)."""
    return directory.problem is not None and not directory.unreadable


def upsert_roster_from_directory(
    db, tenant_id: str, users: list[dict], map_fn: Callable[[dict], dict],
    actor: str, action: str, source: str, takeover: bool = False,
) -> dict:
    """Upsert `users` (provider-native rows from directory `source`, "entra"
    or "ldap") into the roster. `map_fn` converts one raw row into the
    common {email, full_name, department, job_title, office_location,
    seniority_level, directory_id, enabled} shape. Writes one AuditLog
    summarising the run.

    People are matched by the directory's own stable id first, then by
    email, so a changed address updates the same record and keeps its
    history (audit M6). Ids are stored as "<source>:<id>" and each directory
    only ever deactivates records it owns: anyone it listed before but no
    longer does - or whose account is now disabled - is marked inactive,
    and reactivated if they come back. A record owned by the other
    directory is left to that one - unless `takeover`: the tenant no longer
    uses that directory, so this one adopts its records. An account
    re-created under a new id
    (rehire, restore) whose old id is gone is the same person. People added
    by CSV, by hand or from GoPhish are never touched. An empty answer
    deactivates nobody: that is far likelier a failed or misfiltered query
    than everyone leaving."""
    # one sync (or recompute) per tenant at a time; locked first, before any
    # employee row, so the two can't deadlock on Postgres
    lock_roster(db, tenant_id)
    # "skipped": a record left out by design (no address; a new one whose account is disabled);
    # "not_synced": one passed over because a text of it holds a NUL, or because its address or its
    # directory id is longer than its column (N3779) - its own count, by the name the portal's sync gives
    # its own (N1827)
    counts = dict.fromkeys(("created", "updated", "skipped", "not_synced", "renamed", "reactivated",
                            "deactivated", "conflicts"), 0)
    now = datetime.now(timezone.utc)
    mine = f"{source}:"
    # the whole roster, read once and kept current below - not one lookup
    # per directory row (audit M7)
    roster = db.query(m.Employee).filter(m.Employee.tenant_id == tenant_id).all()
    by_dir = {e.directory_id: e for e in roster if e.directory_id is not None}
    by_email = {e.email: e for e in roster}
    before = []             # whose address changes, and the one they had
    rows = []
    for raw in users:
        d = map_fn(raw)
        raw_id = (d.get("directory_id") or "").strip()
        rows.append((d, mine + raw_id if raw_id else None))
    in_this_run = {did for _, did in rows if did}
    listed = {did for d, did in rows if did and d.get("enabled", True)}

    for d, did in rows:
        freed = False           # did this row free an address or a directory id that a later one may take?
        enabled = d.get("enabled", True)
        email = normalise_email(d["email"])
        if not email:
            counts["skipped"] += 1
            continue
        # a text of this record - each is stored - holds a NUL: no database is given
        # one, so this ONE record is passed over before anything of it is applied, named
        # in the log and counted as not synced; the rest is synced (N1816, review C56b-3)
        held = next((field for field, value in d.items() if _holds_nul(value)), None)
        if held:
            log.warning("directory record %s not synced in tenant %s: its %s holds a NUL character (0x00), "
                        "which cannot be stored", mask(email), tenant_id, held)
            counts["not_synced"] += 1
            continue
        # ... and so is one that names its person with a text longer than its column (N3779)
        long = {"email": too_long(email, m.Employee.email),
                "directory_id": too_long(did, m.Employee.directory_id)}
        held = next((field for field, why in long.items() if why), None)
        if held:
            log.warning("directory record %s not synced in tenant %s: its %s %s, which cannot be stored",
                        mask(email), tenant_id, held, long[held])
            counts["not_synced"] += 1
            continue
        d.update({field: cut(d[field], getattr(m.Employee, field)) for field in _SHOWN})
        emp = by_dir.get(did) if did else None
        if emp is not None and emp.email != email:
            if email in by_email:
                # masked, as every line of the sync: a person's address, and a line
                # break in it cannot forge the next line (S12's note (b))
                log.warning("directory rename of %s to %s skipped in tenant %s: "
                            "that address already belongs to another record",
                            mask(emp.email), mask(email), tenant_id)
                counts["conflicts"] += 1
            else:
                by_email.pop(emp.email, None)
                before.append((emp, emp.email))
                emp.email = email
                by_email[email] = emp
                freed = True
                counts["renamed"] += 1
        if emp is None:
            emp = by_email.get(email)
            old = emp.directory_id if emp is not None else None
            if did and old and old != did and takeover and not old.startswith(mine):
                by_dir.pop(old, None)            # the other directory is no longer used
                emp.directory_id = None
                freed = True
            elif did and old and old != did and old.startswith(mine):
                if old in in_this_run:
                    log.warning("two %s accounts claim %s in tenant %s; record left as is",
                                source, mask(email), tenant_id)
                    counts["conflicts"] += 1
                    continue
                by_dir.pop(old, None)            # re-created under a new id
                emp.directory_id = None
                freed = True
        try:
            sl = m.SeniorityLevel(d["seniority_level"])
        except ValueError:
            sl = None
        if emp is None:
            if not enabled:
                counts["skipped"] += 1           # never added only to be hidden
                continue
            emp = m.Employee(
                tenant_id=tenant_id, email=email, full_name=d["full_name"],
                department=d["department"], job_title=d["job_title"],
                office_location=d["office_location"], seniority_level=sl,
                directory_id=did, active=True)
            db.add(emp)
            by_email[email] = emp
            counts["created"] += 1
        else:
            emp.full_name = d["full_name"]
            emp.department = d["department"]
            emp.job_title = d["job_title"]
            emp.office_location = d["office_location"]
            if sl is not None:
                emp.seniority_level = sl
            if did and emp.directory_id is None:
                emp.directory_id = did
            counts["updated"] += 1
        owned = emp.directory_id is None or emp.directory_id.startswith(mine)
        if did and emp.directory_id == did:
            by_dir[did] = emp
        if enabled and owned and emp.active is False:
            emp.active, emp.deactivated_at = True, None
            counts["reactivated"] += 1
        # Written at once, with everything before it, so that the unique email and
        # directory-id indexes see a freed address or id before a later row takes
        # it: a flush writes its new rows before its changed ones. The others wait
        # for the end and are written together - one by one they held SQLite's
        # write lock 15 seconds for 20,000 people (N3865)
        if freed:
            db.flush()

    for emp, address in before:         # their rows are written by now, these together at the end
        removed.address_changed(db, tenant_id, actor, emp.id, address)

    if users:
        for did, emp in by_dir.items():
            if did.startswith(mine) and did not in listed and emp.active:
                emp.active, emp.deactivated_at = False, now
                counts["deactivated"] += 1
    else:
        log.warning("directory sync for tenant %s returned no users; "
                    "nobody was marked as departed", tenant_id)

    result = {"total": len(users), **counts}
    db.add(m.AuditLog(tenant_id=tenant_id, actor=actor, action=action, detail=result))
    db.commit()
    return result
