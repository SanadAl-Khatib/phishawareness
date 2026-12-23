"""
Who was removed from the roster, so that a GoPhish sync does not bring them back (N3860).

"Remove" (manage/roster.delete_employee) leaves nothing of a person but its audit row. GoPhish still lists
them in its campaigns, and a sync makes a roster record for every recipient it does not know: they were back
at the next one, active and with every event. So that audit row keeps marks of them - of their address, of
those they had before (address_changed), and of the rid each GoPhish campaign knows them by - and the sync
leaves out whoever is not on the roster and has one.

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

REMOVED = "delete_employee"                 # that audit row's action
CHANGED = "change_employee_address"         # a person's id, and the mark of the address they had before
LEFT_OUT = "gophish_address_left_out"       # a sync's: more marks of people removed (left_out)


def mark(tenant_id: str, text: str) -> str:
    return hmac.new(tenant_id.encode(), text.encode("utf-8", "surrogatepass"), hashlib.sha256).hexdigest()


def address_changed(db, tenant_id: str, actor: str, employee_id: str, before: str) -> None:
    """A person gets another address: a mark of the one before stays, for the day they are removed - GoPhish
    goes on sending to it while a group of its own holds it (N3964). Under the organisation's lock, as the
    change."""
    db.add(m.AuditLog(tenant_id=tenant_id, actor=actor, action=CHANGED,
                      detail={"id": employee_id, "before": mark(tenant_id, before)}))


def marks_of(db, tenant_id: str, employee_id: str) -> list[str]:
    """The marks of a person about to be removed, read under the organisation's lock."""
    e, t = m.Employee, m.CampaignTarget
    names = [r.email for r in db.query(e.email).filter_by(tenant_id=tenant_id, id=employee_id)]
    names += [r.gophish_rid for r in db.query(t.gophish_rid).filter(
        of_tenant(t.tenant_id, tenant_id), t.employee_id == employee_id, t.gophish_rid.is_not(None))]
    a = m.AuditLog
    before = [r.detail["before"] for r in db.query(a.detail).filter(
        a.tenant_id == tenant_id, a.action == CHANGED, a.detail["id"].as_string() == employee_id)]
    return [mark(tenant_id, name) for name in names] + before


def _all_marks(db, tenant_id: str) -> set[str]:
    a = m.AuditLog
    rows = db.query(a.detail).filter(a.tenant_id == tenant_id, a.action.in_((REMOVED, LEFT_OUT)))
    return {one for (detail,) in rows for one in (detail or {}).get("removed", ())}


def among(db, tenant_id: str, unknown: dict[str, str | None], marks: set[str] | None = None) -> set[str]:
    """Who of `unknown` - {address: rid, if GoPhish named one}, none of them on the roster - was removed from
    it. Somebody removed before the marks were kept is not known. `marks`: all of the organisation's, when
    they are read already."""
    if not unknown:
        return set()
    if marks is None:
        marks = _all_marks(db, tenant_id)
    return {em for em, rid in unknown.items()
            if mark(tenant_id, em) in marks or (rid and mark(tenant_id, rid) in marks)}


def left_out(db, tenant_id: str, unknown: dict[str, str | None]) -> set[str]:
    """`among`, for a sync that leaves them out. An address known by its rid alone is marked too: a rid is one
    campaign's, and the next campaign to that address has another (N3964)."""
    if not unknown:
        return set()
    marks = _all_marks(db, tenant_id)
    gone = among(db, tenant_id, unknown, marks)
    if new := gone - among(db, tenant_id, dict.fromkeys(gone), marks):
        db.add(m.AuditLog(tenant_id=tenant_id, actor="gophish-sync", action=LEFT_OUT,
                          detail={"removed": [mark(tenant_id, em) for em in sorted(new)]}))
    return gone
