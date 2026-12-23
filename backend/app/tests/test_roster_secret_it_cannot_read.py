"""Phase 9c, F-a (R-e's found item: "tenancy.lock_roster loads the tenant row"; design calls N3539, N3540):
every writer that takes the organisation's lock serves an organisation whose secrets this server cannot
decrypt - saved under another ENCRYPTION_KEY - like any other. Before, the lock loaded the organisation's
whole row, which decrypts its six EncryptedSecret columns: one unreadable secret, and adding, renaming or
deleting a person by hand, a CSV import, the write of a directory sync and the portal's "allowed from more
countries" telling all answered 500 (CryptoError). It is taken by the organisation's id alone (N2985's
pattern, FX60's, F1's, N3460's); portal_allowed read the whole row for the organisation's name too, and
reads the id and the name now (N3540).

F1's set-up (test_scoring_secret_it_cannot_read.py): two organisations with the same people, one of them with
all six secrets under another key; each writer answers both alike. Not here: the syncs' own reads of the row
before they come to the lock, for the credentials they connect with (integrations/entra.py, ldap_dir.py,
gophish_sync.py and their endpoints in api/manage).
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select

import app.db.base as base
from app.db import models as m
from app.main import app
from app.tenancy import lock_roster
from app.tests import roster_lock_cases as cases
from app.tests import test_portal_allowed as allowed
from app.tests.accounts import headers_for, make_user
from app.tests.test_requests_secret_it_cannot_read import _under_another_key
from app.tests.test_scoring_secret_it_cannot_read import ANN, BO, SECRETS, orgs  # noqa: F401 (a fixture)

portal, acme, admin = allowed.portal, allowed.acme, allowed.admin          # its fixtures
NEW = {"full_name": "Cy Nash", "email": "cy@shared.test", "department": "Finance", "job_title": "Clerk"}


@pytest.fixture
def client():
    """The app as a client off its process sees it: an error is the 500 it answers."""
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def both(orgs, client):  # noqa: F811
    """[(the organisation's id, its operator's header)] - the ordinary one, the one it cannot read."""
    signed = [(tid, headers_for(client, tid, "operator")) for tid in orgs]
    _under_another_key(orgs[1], SECRETS)
    return signed


def _people(tid: str) -> dict:
    with base.SessionLocal() as s:
        e = m.Employee
        return dict(s.execute(select(e.email, e.full_name).where(e.tenant_id == tid)).all())


def _id(tid: str, email: str) -> str:
    with base.SessionLocal() as s:
        e = m.Employee
        return s.execute(select(e.id).where(e.tenant_id == tid, e.email == email)).scalar_one()


def _alike(answers: list):
    """Both organisations answered alike: that answer."""
    assert answers[0] == answers[1], answers
    return answers[0]


def test_the_six_secrets_are_the_organisations_every_one():
    secret = {c.name for c in m.Tenant.__table__.columns if type(c.type).__name__ == "EncryptedSecret"}
    assert secret == set(SECRETS) == set(cases.SECRETS)


def test_a_person_is_added_by_hand_and_an_address_only_once(client, both):
    said = []
    for tid, auth in both:
        path = f"/api/v1/tenants/{tid}/manage/employees"
        first, again = (client.post(path, headers=auth, json=NEW) for _ in range(2))
        said.append((first.status_code, again.status_code, _people(tid)))
    assert _alike(said) == (201, 409, {ANN: "Ann", BO: "Bo", "cy@shared.test": "Cy Nash"})


def test_a_persons_address_is_changed_and_not_to_a_taken_one(client, both):
    said = []
    for tid, auth in both:
        path = f"/api/v1/tenants/{tid}/manage/employees/{_id(tid, BO)}"
        renamed, taken = (client.patch(path, headers=auth, json={"email": to})
                          for to in ("bo.new@shared.test", ANN))
        said.append((renamed.status_code, taken.status_code, _people(tid)))
    assert _alike(said) == (200, 409, {ANN: "Ann", "bo.new@shared.test": "Bo"})


def test_a_person_is_deleted(client, both):
    said = []
    for tid, auth in both:
        r = client.delete(f"/api/v1/tenants/{tid}/manage/employees/{_id(tid, BO)}", headers=auth)
        said.append((r.status_code, _people(tid)))
    assert _alike(said) == (200, {ANN: "Ann"})


def test_a_csv_is_imported(client, both):
    rows = ("full_name,email,department,job_title\n"
            f"Ann Lee,{ANN},Finance,Clerk\nCy Nash,cy@shared.test,Finance,Clerk\n")
    said = []
    for tid, auth in both:
        r = client.post(f"/api/v1/tenants/{tid}/manage/employees/import", headers=auth,
                        files={"file": ("roster.csv", rows.encode(), "text/csv")})
        assert r.status_code == 200, r.text
        said.append((r.json()["created"], r.json()["updated"], _people(tid)))
    assert _alike(said) == (1, 1, {ANN: "Ann Lee", BO: "Bo", "cy@shared.test": "Cy Nash"})


def test_a_directorys_people_are_written(both):
    """The write of both directory syncs (directory_sync.upsert_roster_from_directory)."""
    people = [cases.record(ANN, "Ann Lee"), cases.record("cy@shared.test", "Cy Nash")]
    said = [(cases.synced(tid, *people), _people(tid)) for tid, _ in both]
    counts, roster = _alike(said)
    assert (counts["created"], counts["updated"]) == (1, 1)
    assert roster == {ANN: "Ann Lee", BO: "Bo", "cy@shared.test": "Cy Nash"}


def test_the_portals_wider_allowance_is_told_naming_the_organisation(portal, acme, admin):
    """The admin signed in through the portal while its token could be read; then all six secrets under
    another key: their telling is on the record and the other administrator hears of it, the organisation
    named."""
    boss, header = admin
    make_user(acme, "org_admin", email="boss2@acme.test")
    _under_another_key(acme, SECRETS)
    r = allowed._tell(TestClient(app, raise_server_exceptions=False), header, acme)
    assert (r.status_code, r.json()) == (200, {"status": "ok"}), r.text
    [(_, body)] = allowed._alerts("boss2@acme.test")
    assert "Organisation: Acme\n" in body
    assert [(tid, actor) for tid, actor, _ in allowed._records()] == [(acme, boss["email"])]


def test_the_lock_reads_the_organisations_id_and_nothing_else(orgs):  # noqa: F811
    """Its statements on SQLite: the no-op UPDATE that takes the write lock, then the id - no secret column
    is even asked for; for an organisation that is not there, the same two and no error: it says so."""
    seen = []

    def listen(conn, cursor, statement, parameters, context, executemany):
        seen.append(" ".join(statement.split()))
    event.listen(base.engine, "before_cursor_execute", listen)
    try:
        for tid, there in ((orgs[1], True), ("no-such-organisation", False)):
            with base.SessionLocal() as s:
                assert lock_roster(s, tid) is there
                assert list(s.identity_map) == []                 # nothing loaded
    finally:
        event.remove(base.engine, "before_cursor_execute", listen)
    assert seen == ["UPDATE tenants SET name=tenants.name WHERE tenants.id = ?",
                    "SELECT tenants.id FROM tenants WHERE tenants.id = ?"] * 2


@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_a_writer_waits_for_anothers_commit(fresh_db, case):
    case()
