"""Whoever was removed from the roster stays removed when GoPhish still lists them (the check of the review's
fixes, people-1; design call N3860) - shared by test_a_removed_person_stays_removed.py and test_postgres.py.

"Remove" takes a person's record, recipients and events. GoPhish keeps its campaigns, so the next "Sync now"
made them a new, active record with all their events: they were scored and could be a target again, and the
portal opened the account it had closed."""
from __future__ import annotations

import app.db.base as base
from app.db import models as m
from app.tests import directory_order_cases as directory
from app.tests.gophish_date_cases import FAILED, OLD, Org, listed, stamp

BEN = {"full_name": "Ben Ode", "email": "ben@acme.test", "department": "Sales", "job_title": "Rep"}


def people(org: Org) -> dict:
    """{address: active} of the roster."""
    with base.SessionLocal() as s:
        return {e.email: e.active for e in s.query(m.Employee).filter_by(tenant_id=org.tid)}


def remove(org: Org, email: str) -> None:
    with base.SessionLocal() as s:
        eid = s.query(m.Employee.id).filter_by(tenant_id=org.tid, email=email).scalar()
    org.ask("DELETE", f"/manage/employees/{eid}")


def events(org: Org) -> int:
    with base.SessionLocal() as s:
        return s.query(m.InteractionEvent).filter_by(tenant_id=org.tid).count()


def audited(org: Org, action: str) -> list:
    with base.SessionLocal() as s:
        return [r.detail for r in s.query(m.AuditLog).filter_by(tenant_id=org.tid, action=action)
                .order_by(m.AuditLog.created_at)]


def a_removed_person_does_not_come_back_with_the_next_sync():
    """Two campaigns of theirs, one of them launched after they were removed (its group still had them): no
    record, no event, and the answer says how many people were left out, each once."""
    org = Org(listed(1, events=FAILED))
    assert org.sync()["events_ingested"] == 4
    remove(org, "ann@acme.test")
    org.campaigns.append(listed(2, events=FAILED))
    out = org.sync()
    assert (people(org), events(org)) == ({}, 0)
    assert {k: out[k] for k in ("campaigns_synced", "employees_created", "events_ingested",
                                "recipients_not_synced", "recipients_removed")} == {
        "campaigns_synced": 2, "employees_created": 0, "events_ingested": 0, "recipients_not_synced": 0,
        "recipients_removed": 1}
    assert [d.get("recipients_removed") for d in out["details"]] == [1, 1]
    assert [d.get("recipients_removed") for d in audited(org, "sync_gophish")] == [None, 1]


def removed_after_their_address_changed():
    """GoPhish lists the address the email went to, the roster had their new one when they were removed: the
    recipient's rid names them."""
    org = Org(listed(1, events=FAILED))
    org.sync()
    with base.SessionLocal() as s:
        s.query(m.Employee).filter_by(tenant_id=org.tid).one().email = "ann.smith@acme.test"
        s.commit()
    remove(org, "ann.smith@acme.test")
    assert org.sync()["recipients_removed"] == 1
    assert people(org) == {}


def renamed_without_a_trace_and_removed_they_stay_out_of_the_campaigns_after():
    """GoPhish's group still holds the old address, so a second campaign goes to it: the rid of the first
    names them, and from there on the address does too (people-3 of the check of batch K; N3964)."""
    org = Org(listed(1, events=FAILED))
    org.sync()
    with base.SessionLocal() as s:
        s.query(m.Employee).filter_by(tenant_id=org.tid).one().email = "ann.smith@acme.test"
        s.commit()
    remove(org, "ann.smith@acme.test")
    org.campaigns.append(listed(2, events=FAILED))
    for _ in range(2):
        out = org.sync()
        assert (people(org), events(org)) == ({}, 0)
        assert (out["employees_created"], out["recipients_removed"]) == (0, 1)
    [kept] = audited(org, "gophish_address_left_out")           # once, and no address in it
    assert list(kept) == ["removed"] and "ann" not in str(kept)
    org.campaigns = org.campaigns[1:]                           # the first one deleted in GoPhish
    assert (org.sync()["recipients_removed"], people(org)) == (1, {})


def a_change_of_address_leaves_what_a_removal_needs():
    """Changed by hand, or by the directory. GoPhish knows them by the webhook's send alone, which names no
    rid, or by a campaign that no sync has read yet: nothing but the old address leads to them."""
    for by in ("by hand", "the directory"):
        for known in ("a send alone", "nothing"):
            org = Org(listed(1, events=FAILED))
            before = "ann@acme.test"
            if by == "the directory":
                directory.sync(org.tid, directory.person("1", before, "Ann"))
            if known == "a send alone":
                org.campaign("1")
                said = org.client.post(f"/api/v1/integrations/gophish/webhook?tenant_id={org.tid}", json={
                    "campaign_id": 1, "email": before, "time": stamp(OLD), "message": "Email Sent",
                    "details": ""})
                assert said.json()["status"] == "recorded"
            for after in ("ann.smith@acme.test", "ann.jones@acme.test"):        # twice: each leaves its own
                if by == "the directory":
                    assert directory.sync(org.tid, directory.person("1", after, "Ann"))["renamed"] == 1
                else:
                    with base.SessionLocal() as s:
                        eid = s.query(m.Employee.id).filter_by(tenant_id=org.tid).scalar()
                    org.ask("PATCH", f"/manage/employees/{eid}", {"email": after})
            trail = audited(org, "change_employee_address")
            assert [sorted(d) for d in trail] == [["before", "id"]] * 2 and "acme" not in str(trail)
            remove(org, "ann.jones@acme.test")
            org.campaigns.append(listed(2, events=FAILED, rid="r2", email="ann.smith@acme.test"))
            out = org.sync()
            assert (people(org), events(org)) == ({}, 0), (by, known)
            assert (out["employees_created"], out["recipients_removed"]) == (0, 2), (by, known)


def an_address_of_before_is_no_mark_while_its_person_is_there():
    """Ann has another address now, and GoPhish lists somebody at the one before: they are made as before,
    also when a colleague of Ann's was removed."""
    org = Org(listed(1, events=FAILED))
    with base.SessionLocal() as s:
        eid = s.query(m.Employee.id).filter_by(tenant_id=org.tid).scalar()
    org.ask("PATCH", f"/manage/employees/{eid}", {"email": "ann.smith@acme.test"})
    org.ask("POST", "/manage/employees", BEN, 201)
    remove(org, BEN["email"])
    out = org.sync()
    assert (out["employees_created"], out["recipients_removed"]) == (1, 0)
    assert people(org) == {"ann.smith@acme.test": True, "ann@acme.test": True}


def somebody_never_removed_is_made_as_before():
    """The mark is one person's: a colleague GoPhish lists and the roster does not know gets their record."""
    org = Org(listed(1, events=FAILED))
    org.sync()
    remove(org, "ann@acme.test")
    org.campaigns.append(listed(2, events=FAILED, rid="r2", email="ben@acme.test"))
    out = org.sync()
    assert people(org) == {"ben@acme.test": True}
    assert (out["employees_created"], out["events_ingested"], out["recipients_removed"]) == (1, 4, 1)


def added_again_they_are_synced_as_anybody():
    """Removed by mistake and added again: their history comes back with the next sync, nothing to unmark."""
    org = Org(listed(1, events=FAILED))
    org.sync()
    remove(org, "ann@acme.test")
    org.sync()
    org.ask("POST", "/manage/employees", {**BEN, "full_name": "Ann", "email": "Ann@acme.test"}, 201)
    out = org.sync()
    assert people(org) == {"ann@acme.test": True}
    assert (events(org), out["employees_created"], out["recipients_removed"]) == (4, 0, 0)


CASES = [a_removed_person_does_not_come_back_with_the_next_sync, removed_after_their_address_changed,
         renamed_without_a_trace_and_removed_they_stay_out_of_the_campaigns_after,
         a_change_of_address_leaves_what_a_removal_needs,
         an_address_of_before_is_no_mark_while_its_person_is_there,
         somebody_never_removed_is_made_as_before, added_again_they_are_synced_as_anybody]
