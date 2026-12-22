"""One text longer than its column stops nothing but itself (the final security review, be-data-7 and py-6;
design call N3779) - shared by test_texts_longer_than_their_column.py and test_postgres.py.

Postgres refuses a text longer than its column. One manager's address of 201 characters lost a whole roster
file, one long display name every directory sync, and one long job title the campaigns after it - each a plain
500 that named nobody. SQLite keeps such a text, so it never showed there; what is done now is the same on
both.

A text that only shows (a name, a department, a title, an office) is cut to its column. One that names
somebody or something (an address, a directory's id, GoPhish's rid or campaign number) never is: that one
record is left out, counted and named in the log, as one that holds a NUL is. What a person types is refused,
its field named."""
from __future__ import annotations

import logging
import uuid
from unittest import mock

from fastapi.testclient import TestClient

import app.db.base as base
from app.db import models as m
from app.integrations import entra, gophish_admin, gophish_sync
from app.main import app
from app.tests.accounts import headers_for

EMAIL = "{}@corp.example"
LONG_EMAIL = "l" * 188 + "@corp.example"            # 201 characters
MASKED = "l***@corp.exampl"                         # a log line reads 200 of them (mailer.mask)


def _org() -> tuple:
    with base.SessionLocal() as s:
        t = m.Tenant(name=f"Long {uuid.uuid4().hex[:6]}")
        s.add(t)
        s.commit()
        tid = t.id
    client = TestClient(app, raise_server_exceptions=False)
    return tid, client, headers_for(client, tid)


def _people(tid) -> dict:
    with base.SessionLocal() as s:
        return {e.email: e for e in s.query(m.Employee).filter_by(tenant_id=tid)}


def _logged(module):
    """The module's warnings, kept."""
    lines = []

    class Keep(logging.Handler):
        def emit(self, record):
            lines.append(record.getMessage())
    keep = Keep(logging.WARNING)
    module.log.addHandler(keep)
    return lines, lambda: module.log.removeHandler(keep)


def a_roster_row_is_refused_and_the_others_imported():
    tid, client, auth = _org()
    rows = ["Ann,ann@corp.example,IT,Clerk,", f"Bo,bo@corp.example,IT,Clerk,{LONG_EMAIL}",
            f"Cy,cy@corp.example,IT,Clerk,{LONG_EMAIL[1:]}"]
    r = client.post(f"/api/v1/tenants/{tid}/manage/employees/import", headers=auth, files={"file": (
        "f.csv", "\n".join(["full_name,email,department,job_title,manager_email", *rows]), "text/csv")})
    assert r.status_code == 200, r.text
    said = r.json()
    assert (said["created"], said["skipped"]) == (2, 1)
    assert said["errors"][0].startswith("row 3: manager_email: ") and "200 characters" in said["errors"][0]
    assert set(_people(tid)) == {"ann@corp.example", "cy@corp.example"}


def a_directory_sync_cuts_what_shows_and_leaves_out_who_cannot_be_named():
    from app.integrations import directory_sync
    tid, client, auth = _org()

    def user(name, mail, **more):
        return {"displayName": name, "mail": mail, "department": "IT", "jobTitle": "Clerk", **more}
    users = [user("Ann", EMAIL.format("ann"), id="1"),
             user("B" * 256, EMAIL.format("bo"), id="2", department="D" * 121, jobTitle="T" * 161,
                  officeLocation="O" * 161),
             user("Cy", LONG_EMAIL, id="3"),
             user("Di", EMAIL.format("di"), id="x" * 95),            # with "entra:" before it: 101
             user("Ed", LONG_EMAIL[1:], id="x" * 94), user("Fay", EMAIL.format("fay"), id="6")]
    lines, done = _logged(directory_sync)
    try:
        with mock.patch.object(entra, "fetch_users", lambda tenant, limit=None: users):
            r = client.post(f"/api/v1/tenants/{tid}/manage/integration/entra/sync", headers=auth)
    finally:
        done()
    assert r.status_code == 200, r.text
    assert tuple(r.json()[k] for k in ("total", "created", "skipped", "not_synced")) == (6, 4, 0, 2)
    people = _people(tid)
    assert set(people) == {EMAIL.format(who) for who in ("ann", "bo", "fay")} | {LONG_EMAIL[1:]}
    bo = people[EMAIL.format("bo")]
    assert (bo.full_name, bo.department, bo.job_title, bo.office_location) == (
        "B" * 200, "D" * 120, "T" * 160, "O" * 160)
    assert lines == [
        f"directory record {MASKED} not synced in tenant {tid}: its email is longer than 200 "
        "characters, which cannot be stored",
        f"directory record d***@corp.example not synced in tenant {tid}: its directory_id is longer than 100 "
        "characters, which cannot be stored"]


def a_known_person_whose_address_became_too_long_stays_as_they_are():
    """Passed over is not gone: the directory still lists them, so nobody marks them as departed."""
    tid, client, auth = _org()
    ann = {"displayName": "Ann", "mail": EMAIL.format("ann"), "department": "IT", "jobTitle": "Clerk",
           "id": "1"}
    for users in ([ann], [{**ann, "mail": LONG_EMAIL, "displayName": "Ann Lee"}]):
        with mock.patch.object(entra, "fetch_users", lambda tenant, limit=None, users=users: users):
            r = client.post(f"/api/v1/tenants/{tid}/manage/integration/entra/sync", headers=auth)
        assert r.status_code == 200, r.text
    assert (r.json()["not_synced"], r.json()["deactivated"]) == (1, 0)
    [kept] = _people(tid).values()
    assert (kept.email, kept.full_name, kept.active) == (EMAIL.format("ann"), "Ann", True)


def a_gophish_sync_reads_every_campaign():
    tid, client, auth = _org()

    def campaign(number, name, *people):
        return {"id": number, "name": name, "results": [
            {"id": rid, "email": email, "first_name": "Pat", "position": "Clerk", **more}
            for rid, email, more in people], "timeline": [
            {"message": "Clicked Link", "email": email, "time": "2026-12-01T09:00:00Z"}
            for _, email, _ in people]}
    listed = [campaign(1, "First", ("r1", EMAIL.format("ann"), {})),
              campaign(2, "N" * 300, ("r2", EMAIL.format("bo"), {
                  "position": "T" * 200, "first_name": "F" * 300, "department": "D" * 200}),
                       ("r" * 65, EMAIL.format("cy"), {}), ("r3", LONG_EMAIL, {}),
                       ("r" * 64, EMAIL.format("di"), {})),
              campaign("9" * 121, "A number too long", ("r4", EMAIL.format("ed"), {})),
              campaign(3, "Last", ("r5", EMAIL.format("fay"), {}))]
    lines, done = _logged(gophish_sync)
    try:
        with mock.patch.object(gophish_sync, "list_campaigns", lambda tenant: listed):
            r = client.post(f"/api/v1/tenants/{tid}/manage/integration/gophish/sync", headers=auth)
    finally:
        done()
    assert r.status_code == 200, r.text
    said = r.json()
    assert {k: said[k] for k in ("campaigns_synced", "employees_created", "events_ingested",
                                 "recipients_not_synced", "campaigns_not_synced")} == {
        "campaigns_synced": 3, "employees_created": 4, "events_ingested": 4, "recipients_not_synced": 2,
        "campaigns_not_synced": 1}
    assert [d["not_synced"] for d in said["details"] if d.get("not_synced")] == [
        "Its id in GoPhish is longer than 120 characters, which cannot be stored."]
    people = _people(tid)
    assert set(people) == {EMAIL.format(who) for who in ("ann", "bo", "di", "fay")}
    bo = people[EMAIL.format("bo")]
    assert (bo.full_name, bo.department, bo.job_title) == ("F" * 200, "D" * 120, "T" * 160)
    with base.SessionLocal() as s:
        assert {c.external_ref: c.name for c in s.query(m.Campaign).filter_by(tenant_id=tid)} == {
            "1": "First", "2": "N" * 200, "3": "Last"}
        assert "r" * 64 in {t.gophish_rid for t in s.query(m.CampaignTarget).filter_by(tenant_id=tid)}
    of = f"left out of campaign 2 in tenant {tid}: their"
    end = "characters, which cannot be stored"
    assert lines == [
        f"gophish sync: recipient c***@corp.example {of} rid is longer than 64 {end}",
        f"gophish sync: recipient {MASKED} {of} address is longer than 200 {end}",
        f"gophish sync: campaign {'9' * 121} not synced in tenant {tid}: its id is longer than 120 {end}"]


def a_webhooks_rid_that_is_none_is_left_away_and_the_event_kept():
    """GoPhish's rids have seven characters. One that is no text or too long for its column names nobody: the
    event is its address's, and no 500 makes GoPhish send it again."""
    tid, client, auth = _org()
    with base.SessionLocal() as s:
        s.add_all([m.Campaign(tenant_id=tid, name="C", tier=1, external_ref="5",
                              attack_vector=m.AttackVector.link_only),
                   m.Employee(tenant_id=tid, full_name="Ann", email=EMAIL.format("ann"), department="IT",
                              job_title="Clerk")])
        s.commit()
    for at, rid in enumerate(("r" * 65, {"a": 1}, 7, ["r" * 65])):
        r = client.post(f"/api/v1/integrations/gophish/webhook?tenant_id={tid}", json={
            "campaign_id": 5, "email": EMAIL.format("ann"), "message": "Clicked Link",
            "time": f"2026-12-01T09:00:0{at}Z", "details": {"payload": {"rid": rid}}})
        assert (r.status_code, r.json().get("status")) == (200, "recorded"), (rid, r.text)
    with base.SessionLocal() as s:
        assert [t.gophish_rid for t in s.query(m.CampaignTarget).filter_by(tenant_id=tid)] == [None]


def what_a_person_types_is_refused_with_its_field():
    tid, client, auth = _org()
    of = f"/api/v1/tenants/{tid}"
    person = {"full_name": "Ann", "email": EMAIL.format("ann"), "department": "IT", "job_title": "Clerk"}
    ann = client.post(f"{of}/manage/employees", headers=auth, json=person).json()["id"]
    campaign = {"name": "C", "tier": 1, "attack_vector": "link_only"}
    cid = client.post(f"{of}/manage/campaigns", headers=auth, json=campaign).json()["id"]
    launch = {"template": "T", "page": "P", "smtp": "S", "group": "G", "url": "https://x.test",
              "authorized": True}
    integration = f"{of}/manage/integration"
    too_long = [
        *(("POST", f"{of}/manage/employees", {**person, "email": "b@corp.example"}, f, n) for f, n in PERSON),
        *(("PATCH", f"{of}/manage/employees/{ann}", {}, f, n) for f, n in PERSON),
        ("POST", f"{of}/manage/campaigns", campaign, "external_ref", 120),
        ("PATCH", f"{of}/manage/campaigns/{cid}", {}, "external_ref", 120),
        ("POST", f"{of}/campaigns/{cid}/link", {}, "external_ref", 120),
        ("POST", f"{integration}/gophish/campaigns/launch", launch, "name", 200),
        ("POST", f"{integration}/gophish/config", {}, "base_url", 300),
        ("POST", f"{integration}/entra/config", {}, "tenant_id", 100),
        ("POST", f"{integration}/entra/config", {}, "client_id", 100),
        ("POST", f"{integration}/ldap/config", {}, "uri", 200),
        ("POST", f"{integration}/ldap/config", {}, "bind_dn", 300),
        ("POST", f"{integration}/ldap/config", {}, "base_dn", 300),
        ("POST", f"{integration}/ldap/config", {}, "user_filter", 400)]
    with mock.patch.object(gophish_admin, "create_campaign", mock.Mock(side_effect=AssertionError("asked"))):
        for method, path, body, field, most in too_long:
            r = client.request(method, path, headers=auth, json={**body, field: "x" * (most + 1)})
            assert r.status_code == 422, (method, path, field, r.status_code, r.text)
            assert [e["loc"][-1] for e in r.json()["detail"]] == [field] and str(most) in r.text
    assert len(_people(tid)) == 1


PERSON = [("manager_email", 200), ("office_location", 160), ("primary_tools", 300)]
CASES = [a_roster_row_is_refused_and_the_others_imported,
         a_directory_sync_cuts_what_shows_and_leaves_out_who_cannot_be_named,
         a_known_person_whose_address_became_too_long_stays_as_they_are, a_gophish_sync_reads_every_campaign,
         a_webhooks_rid_that_is_none_is_left_away_and_the_event_kept,
         what_a_person_types_is_refused_with_its_field]
