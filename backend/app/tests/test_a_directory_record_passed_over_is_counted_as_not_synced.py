"""A directory sync's answer counts a record it passed over because one of its texts holds a NUL
character (0x00) under `not_synced` - a count of its own, by the name the portal's sync gives its own
(Phase 8, the manager's call N1827; N1816: such a record is named where the sync's result is shown -
the log names it). Before, it was counted under "skipped", with nothing to tell it from a record the
sync leaves out by design; "skipped" counts those again: a record with no address, and a new one
whose account is disabled (never added only to be hidden). The organisation's audit row keeps the
same counts. Both directories (Entra, on-prem AD) share the one upsert."""
from unittest.mock import patch

import pytest

import app.db.base as base
from app.db import models as m
from app.integrations import entra, ldap_dir
from app.tests.nul_cases import _org

NUL = "\x00"

# each directory's raw rows: two new people, one with no address and one new whose account is disabled
# (both skipped, as ever), and one whose department holds a NUL (not synced)
ROWS = {
    "entra": (entra, [
        {"displayName": "Ada New", "mail": "ada.nul@corp.example", "department": "IT",
         "jobTitle": "Engineer"},
        {"displayName": "Ben New", "mail": "ben.nul@corp.example", "department": "IT",
         "jobTitle": "Engineer"},
        {"displayName": "No Address", "mail": None, "department": "IT", "jobTitle": "Engineer"},
        {"displayName": "Off Account", "mail": "off.nul@corp.example", "department": "IT",
         "jobTitle": "Engineer", "accountEnabled": False},
        {"displayName": "Cy Nul", "mail": "cy.nul@corp.example", "department": "I" + NUL + "T",
         "jobTitle": "Engineer"}]),
    "ldap": (ldap_dir, [
        {"displayName": "Ada New", "mail": "ada.nul@corp.example", "department": "IT", "title": "Engineer"},
        {"displayName": "Ben New", "mail": "ben.nul@corp.example", "department": "IT", "title": "Engineer"},
        {"displayName": "No Address", "mail": None, "userPrincipalName": None, "department": "IT",
         "title": "Engineer"},
        {"displayName": "Off Account", "mail": "off.nul@corp.example", "department": "IT",
         "title": "Engineer", "userAccountControl": 0x2},
        {"displayName": "Cy Nul", "mail": "cy.nul@corp.example", "department": "I" + NUL + "T",
         "title": "Engineer"}]),
}


@pytest.mark.parametrize("directory", sorted(ROWS))
def test_a_record_passed_over_for_a_nul_is_counted_as_not_synced(fresh_db, dev_mail, directory):
    module, rows = ROWS[directory]
    tid, headers, client = _org()
    with patch.object(module, "fetch_users", lambda tenant, limit=None: rows):
        r = client.post(f"/api/v1/tenants/{tid}/manage/integration/{directory}/sync", headers=headers)
    assert r.status_code == 200, r.text
    answer = r.json()
    assert {k: answer[k] for k in ("total", "created", "updated", "skipped", "not_synced")} == {
        "total": 5, "created": 2, "updated": 0, "skipped": 2, "not_synced": 1}
    with base.SessionLocal() as s:
        assert s.query(m.AuditLog).filter_by(tenant_id=tid, action=f"sync_{directory}").one().detail == answer
        emails = {e.email for e in s.query(m.Employee).filter_by(tenant_id=tid)}
    assert {"ada.nul@corp.example", "ben.nul@corp.example"} <= emails
    assert not {"off.nul@corp.example", "cy.nul@corp.example"} & emails


def test_nothing_passed_over_is_counted_as_none_not_synced(fresh_db, dev_mail):
    """The count is there when nothing was passed over: 0 - an answer always has it (a page reads it as
    a number)."""
    module, rows = ROWS["entra"]
    tid, headers, client = _org()
    with patch.object(module, "fetch_users", lambda tenant, limit=None: rows[:2]):
        r = client.post(f"/api/v1/tenants/{tid}/manage/integration/entra/sync", headers=headers)
    assert r.status_code == 200, r.text
    assert (r.json()["skipped"], r.json()["not_synced"]) == (0, 0)
