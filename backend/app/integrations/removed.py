"""
Who was removed from the roster, so that a GoPhish sync does not bring them back (N3860).

"Remove" (manage/roster.delete_employee) leaves nothing of a person but its audit row. GoPhish still lists
them in its campaigns, and a sync makes a roster record for every recipient it does not know: they were back
at the next one, active and with every event. So that audit row keeps marks of them - of their address, and
of the rid each GoPhish campaign knows them by, which holds when their address had changed since - and the
sync leaves out whoever is not on the roster and has one.

Nothing takes a mark away, and nothing has to: once somebody adds them to the roster again, by hand, by a
file or from the directory, they are on it and no mark is asked for.

A mark is an HMAC under the organisation's id. Not under one of the server's keys: a change of that key would
bring everybody back who was ever removed.
"""
from __future__ import annotations

import hashlib
import hmac

from app.db import models as m
from app.db.narrowed import of_tenant

REMOVED = "delete_employee"         # that audit row's action


def mark(tenant_id: str, text: str) -> str:
    return hmac.new(tenant_id.encode(), text.encode("utf-8", "surrogatepass"), hashlib.sha256).hexdigest()


def marks_of(db, tenant_id: str, employee_id: str) -> list[str]:
    """The marks of a person about to be removed, read under the organisation's lock."""
    e, t = m.Employee, m.CampaignTarget
    names = [r.email for r in db.query(e.email).filter_by(tenant_id=tenant_id, id=employee_id)]
    names += [r.gophish_rid for r in db.query(t.gophish_rid).filter(
        of_tenant(t.tenant_id, tenant_id), t.employee_id == employee_id, t.gophish_rid.is_not(None))]
    return [mark(tenant_id, name) for name in names]


def among(db, tenant_id: str, unknown: dict[str, str | None]) -> set[str]:
    """Who of `unknown` - {address: rid, if GoPhish named one}, none of them on the roster - was removed from
    it. Somebody removed before the marks were kept is not known."""
    if not unknown:
        return set()
    a = m.AuditLog
    rows = db.query(a.detail).filter(a.tenant_id == tenant_id, a.action == REMOVED)
    marks = {one for (detail,) in rows for one in (detail or {}).get("removed", ())}
    return {em for em, rid in unknown.items()
            if mark(tenant_id, em) in marks or (rid and mark(tenant_id, rid) in marks)}
