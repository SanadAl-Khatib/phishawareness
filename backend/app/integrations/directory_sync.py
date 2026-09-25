"""
Shared roster-upsert logic for the directory-sync providers (Entra, LDAP).

Both providers fetch a list of raw user rows in their own shape, map them to
the common roster fields, and then need to idempotently upsert those into the
Employee table the identical way. Only the fetch + field-mapping differ
between providers; this module owns the one upsert/audit implementation both
call, so a change to that logic never needs to be made twice.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timezone

from app.db import models as m
from app.db.maintenance import normalise_email

log = logging.getLogger(__name__)


def upsert_roster_from_directory(
    db, tenant_id: str, users: list[dict], map_fn: Callable[[dict], dict],
    actor: str, action: str,
) -> dict:
    """Upsert `users` (provider-native rows) into the roster. `map_fn`
    converts one raw row into the common {email, full_name, department,
    job_title, office_location, seniority_level, directory_id, enabled}
    shape. Writes one AuditLog summarising the run.

    People are matched by the directory's own stable id first, then by
    email, so a changed address updates the same record and keeps its
    history. Anyone this directory listed before but no longer does - or
    whose account is now disabled - is marked inactive (audit M6); people
    added by CSV, by hand or from GoPhish are never touched. An empty answer
    deactivates nobody: that is far likelier a failed or misfiltered query
    than everyone leaving."""
    counts = dict.fromkeys(("created", "updated", "skipped", "renamed", "reactivated",
                            "deactivated", "conflicts"), 0)
    now = datetime.now(timezone.utc)
    by_dir = {e.directory_id: e for e in db.query(m.Employee).filter(
        m.Employee.tenant_id == tenant_id, m.Employee.directory_id.isnot(None))}
    listed: set[str] = set()                 # directory ids of enabled accounts
    for raw in users:
        d = map_fn(raw)
        did = (d.get("directory_id") or "").strip() or None
        enabled = d.get("enabled", True)
        if did and enabled:
            listed.add(did)
        email = normalise_email(d["email"])
        if not email:
            counts["skipped"] += 1
            continue
        emp = by_dir.get(did) if did else None
        if emp is not None and emp.email != email:
            if db.query(m.Employee.id).filter_by(tenant_id=tenant_id, email=email).first():
                log.warning("directory rename of %s to %s skipped in tenant %s: "
                            "that address already belongs to another record",
                            emp.email, email, tenant_id)
                counts["conflicts"] += 1
            else:
                emp.email = email
                counts["renamed"] += 1
        if emp is None:
            emp = db.query(m.Employee).filter_by(tenant_id=tenant_id, email=email).first()
            if emp is not None and did and emp.directory_id not in (None, did):
                log.warning("directory id of %s changed in tenant %s; record left as is",
                            email, tenant_id)
                counts["conflicts"] += 1
                continue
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
                directory_id=did)
            db.add(emp)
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
        if did:
            by_dir[did] = emp
        if enabled and not emp.active:
            emp.active, emp.deactivated_at = True, None
            counts["reactivated"] += 1
        # sessions don't autoflush: without this, the same address later in
        # the page wouldn't see this row and would add a duplicate
        db.flush()

    if users:
        for did, emp in by_dir.items():
            if did not in listed and emp.active:
                emp.active, emp.deactivated_at = False, now
                counts["deactivated"] += 1
    else:
        log.warning("directory sync for tenant %s returned no users; "
                    "nobody was marked as departed", tenant_id)

    result = {"total": len(users), **counts}
    db.add(m.AuditLog(tenant_id=tenant_id, actor=actor, action=action, detail=result))
    db.commit()
    return result
