"""A higher role needs the code of the administrator's own authenticator (N4000): two administrators at the
same moment. The cases the SQLite tests (test_own_code_for_a_higher_role.py) and test_postgres.py run alike.

Whether a role is higher is judged on the account's role under its row, not as the request found it: the
first change holds the row (SQLite: the write lock; Postgres: FOR UPDATE) and is not committed yet when the
second comes. The second waits, reads the account again, and is judged on what the first one left.
"""
from __future__ import annotations

from types import SimpleNamespace

from app.accounts import mfa
from app.db import base
from app.db import models as m
from app.tests.accounts import make_user, own_code
from app.tests.campaign_alerts_seen_cases import MOVE_RIGHTS, _both, signed_in
from app.tests.test_department_viewer_campaigns import _tenant


def _two_administrators(role: str) -> SimpleNamespace:
    """An account of `role`, and two administrators of its organisation, each on a client of their own:
    `change(who, **body)` is the request of the first (0) or the second (1)."""
    tid = _tenant()
    admins = [signed_in(tid), signed_in(tid)]
    person = make_user(tid, role)

    def change(who: int, **body):
        client, headers, _ = admins[who]
        return client.patch(f"/api/v1/tenants/{tid}/manage/users/{person['id']}", headers=headers, json=body)

    def stored() -> str:
        with base.SessionLocal() as db:
            return db.get(m.User, person["id"]).role.value
    return SimpleNamespace(change=change, stored=stored, headers=[headers for _, headers, _ in admins],
                           ids=[account["id"] for _, _, account in admins],
                           names=[account["email"] for _, _, account in admins], person=person)


def _at_once(first, second):
    """Both answers. The second came while the first held the row, and waited for it."""
    seen: dict = {}
    said = _both(first, MOVE_RIGHTS, second, seen)
    assert seen["waited"] is True, "the second change did not wait for the first"
    return said


def a_role_lowered_meanwhile_is_raised_with_a_code_alone() -> None:
    """The second administrator saves "operator" for an operator: no higher role, no code. The first one
    has just made the account a viewer: now it is one, and without a code it stays a viewer."""
    at = _two_administrators("operator")
    lowered, raised = _at_once(lambda: at.change(0, role="dept_viewer", department_scope="Finance"),
                               lambda: at.change(1, role="operator"))
    assert (lowered.status_code, raised.status_code) == (200, 422), raised.text
    assert at.stored() == "dept_viewer"


def raised_by_two_at_once_uses_one_code() -> None:
    """Both raise the same viewer, each with a code of their own. The second finds an operator: the same
    role, so its code is not looked at and is still good."""
    at = _two_administrators("dept_viewer")
    codes = [own_code(headers) for headers in at.headers]
    said = _at_once(*[lambda n=n: at.change(n, role="operator", code=codes[n]) for n in (0, 1)])
    assert [answer.status_code for answer in said] == [200, 200] and at.stored() == "operator"
    with base.SessionLocal() as db:
        changes = [(row.actor, row.detail.get("role")) for row in db.query(m.AuditLog).filter_by(
            action="update_user") if row.detail["id"] == at.person["id"]]
        # whose change it was, not which row comes first: Postgres promises no order
        first, second = at.names
        assert len(changes) == 2, changes
        assert dict(changes) == {first: ["dept_viewer", "operator"], second: None}, changes
        assert mfa.check(db, at.ids[1], codes[1]) == mfa.BY_APP


CASES = (a_role_lowered_meanwhile_is_raised_with_a_code_alone, raised_by_two_at_once_uses_one_code)
