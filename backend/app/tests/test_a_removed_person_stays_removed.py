"""Whoever was removed from the roster does not come back through GoPhish (people-1): the cases on SQLite and
Postgres are in removed_person_cases.py, the rest is here."""
from __future__ import annotations

import json

import pytest
from sqlalchemy import event

pytest.register_assert_rewrite("app.tests.removed_person_cases")

import app.db.base as base  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import models as m  # noqa: E402
from app.tests import removed_person_cases as cases  # noqa: E402
from app.tests.accounts import headers_for  # noqa: E402
from app.tests.gophish_date_cases import FAILED, NOW, Org, listed, stamp  # noqa: E402


@pytest.fixture(autouse=True)
def _own_database(fresh_db):
    pass


@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_a_removed_person_and_the_sync(case):
    case()


def test_a_webhook_does_not_bring_them_back():
    org = Org(listed(1, events=FAILED))
    org.sync()
    cases.remove(org, "ann@acme.test")
    said = org.client.post(f"/api/v1/integrations/gophish/webhook?tenant_id={org.tid}", json={
        "campaign_id": 1, "email": "ann@acme.test", "time": stamp(NOW), "message": "Clicked Link",
        "details": json.dumps({"payload": {"rid": ["r1-1"]}})}).json()
    assert said == {"status": "unmapped", "reasons": ["employee_not_found"]}
    assert (cases.people(org), cases.events(org)) == ({}, 0)


def test_what_is_kept_of_a_removed_person_is_no_address():
    """The audit row of the delete keeps marks to know them by, and neither their address nor GoPhish's rid.
    Another organisation's marks of the same address are others."""
    org, beside = Org(listed(1, events=FAILED)), Org(listed(1, events=FAILED))
    for one in (org, beside):
        one.sync()
        cases.remove(one, "ann@acme.test")
    [ours], [theirs] = (cases.audited(one, "delete_employee") for one in (org, beside))
    assert set(ours) == {"id", "removed"} and len(ours["removed"]) == 2
    assert not {"ann", "r1-1"} & {text for text in ("ann", "r1-1") if text in json.dumps(ours)}
    assert not set(ours["removed"]) & set(theirs["removed"])


def test_a_new_key_of_the_server_forgets_nobody(monkeypatch):
    org = Org(listed(1, events=FAILED))
    org.sync()
    cases.remove(org, "ann@acme.test")
    monkeypatch.setattr(settings, "ENCRYPTION_KEY", "8xj3cZr0Vb1u0o3m2n4p5q6r7s8t9uAvBwCxDyEzF0g=")
    monkeypatch.setattr(settings, "SECRET_KEY", "another-" * 5)
    org.auth = headers_for(org.client, org.tid)
    with base.SessionLocal() as s:              # the connection's own key, entered again under the new one
        s.get(m.Tenant, org.tid).gophish_api_key = "k"
        s.commit()
    assert org.sync()["recipients_removed"] == 1
    assert cases.people(org) == {}


def test_the_marks_are_read_once_a_campaign():
    """The organisation's lock is held meanwhile, and there may be years of removals (edges-9 of the check of
    the mends): twice as soon as somebody was left out."""
    org = Org(listed(1, events=FAILED))
    org.sync()
    cases.remove(org, "ann@acme.test")
    org.campaigns.append(listed(2, events=FAILED))
    asked = []

    def hook(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().startswith("SELECT audit_log.detail"):
            asked.append(statement)
    event.listen(base.engine, "before_cursor_execute", hook)
    try:
        assert org.sync()["recipients_removed"] == 1
    finally:
        event.remove(base.engine, "before_cursor_execute", hook)
    assert len(asked) == 2


def test_a_removal_of_before_the_marks_is_read_without_a_fault():
    """Rows from before this rule hold the id alone: such a person comes back once, as before."""
    org = Org(listed(1, events=FAILED))
    org.sync()
    cases.remove(org, "ann@acme.test")
    with base.SessionLocal() as s:
        for row in s.query(m.AuditLog).filter_by(tenant_id=org.tid, action="delete_employee"):
            row.detail = {"id": row.detail["id"]}
        s.add(m.AuditLog(tenant_id=org.tid, actor="x", action="delete_employee", detail=None))
        s.commit()
    assert org.sync()["employees_created"] == 1
