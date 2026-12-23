"""The final security review's po-app-7: an uploaded policy can be opened - and
one that cannot be is never agreed to.

An administrator uploaded "Data Handling.pdf"; every employee was asked to press
"I have read and agree" under its name alone: no route gave the file to anybody,
so the record of agreement was of a document nobody could read. An employee
downloads it now, and an agreement to a document that is not there is refused.
"""
import os

import pytest

import app.db as dbm
from app import models as m
from app import routes_employee
from app.tests.accounts import admin_sign_in, employee
from app.tests.conftest import auth

# not text: nothing on its way may read or change it
DOCUMENT = b"%PDF-1.7\r\n" + bytes(range(256)) * 40 + b"\n%%EOF"


@pytest.fixture
def started_here(tmp_path, monkeypatch):
    """The portal's own folder for this test: data/policies lies in it."""
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def admin(client, fake_pa, started_here):
    return auth(admin_sign_in(client, "op@acme.test")["session"])


@pytest.fixture
def ann(client, fake_pa):
    return auth(employee(client, fake_pa, "ann@acme.test", full_name="Ann A")["session"])


def _upload(client, admin, name="Data Handling.pdf", content=DOCUMENT):
    r = client.post("/api/portal/admin/policies/upload", headers=admin, files={"file": (name, content)},
                    data={"title": "Data handling", "triggers_remediation": "false"})
    assert r.status_code == 200, r.text
    return r.json()


def _published(client, pid, headers) -> dict | None:
    """The policy as the list shows it (the seed publishes one of its own)."""
    listed = client.get("/api/portal/policies", headers=headers).json()
    return next((p for p in listed if p["id"] == pid), None)


def _file(client, pid, headers=None):
    return client.get(f"/api/portal/policies/{pid}/file", headers=headers or {})


def _ack(client, pid, headers):
    return client.post(f"/api/portal/policies/{pid}/ack", headers=headers)


def _stored(pid) -> str:
    with dbm.SessionLocal() as db:
        return db.get(m.Policy, pid).file_path


def _set_path(pid, path):
    with dbm.SessionLocal() as db:
        db.get(m.Policy, pid).file_path = str(path)
        db.commit()


def _acks(pid):
    with dbm.SessionLocal() as db:
        return db.query(m.PolicyAck).filter_by(policy_id=pid).count()


def test_an_employee_downloads_the_document_as_it_was_uploaded(client, admin, ann):
    pid = _upload(client, admin)["id"]
    shown = _published(client, pid, ann)
    assert (shown["file_name"], shown["file_available"]) == ("Data_Handling.pdf", True)
    r = _file(client, pid, ann)
    assert (r.status_code, r.content) == (200, DOCUMENT)
    # a file to save, whatever it holds: never a page of the portal's own address
    assert r.headers["content-disposition"] == 'attachment; filename="Data_Handling.pdf"'
    assert r.headers["content-type"] == "application/octet-stream"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "no-store"
    assert _ack(client, pid, ann).status_code == 200


def test_a_slow_download_holds_no_database_connection(file_db, client, admin, ann, monkeypatch):
    """The answer is sent before the request's session closes: 15 MB on a slow
    line would hold one of the few connections everybody shares."""
    pid, held = _upload(client, admin)["id"], []
    real = routes_employee.FileResponse

    def answered(*args, **kwargs):
        held.append(file_db.pool.checkedout())
        return real(*args, **kwargs)
    monkeypatch.setattr(routes_employee, "FileResponse", answered)
    assert _file(client, pid, ann).content == DOCUMENT
    assert held == [0]


def test_an_uploaded_page_is_handed_out_as_a_file(client, admin, ann):
    pid = _upload(client, admin, "rules.html", b"<script>alert(1)</script>")["id"]
    r = _file(client, pid, ann)
    assert r.headers["content-type"] == "application/octet-stream"
    assert r.headers["content-disposition"].startswith("attachment")


def test_a_document_is_for_the_signed_in_alone(client, admin, ann):
    pid = _upload(client, admin)["id"]
    client.cookies.clear()
    r = _file(client, pid)
    assert (r.status_code, r.json()["code"]) == (401, "signed_out")


def test_a_retired_policy_and_one_without_a_document_have_no_file(client, admin, ann):
    pid = _upload(client, admin)["id"]
    text = client.post("/api/portal/admin/policies", headers=admin, json={
        "title": "Text", "body_html": "<p>T</p>", "triggers_remediation": False}).json()["id"]
    assert client.delete(f"/api/portal/admin/policies/{pid}", headers=admin).status_code == 200
    for other in (pid, text, "no-such-policy"):
        assert _file(client, other, ann).status_code == 404
    assert _published(client, pid, ann) is None
    assert _published(client, text, ann)["file_available"] is None
    assert _ack(client, text, ann).status_code == 200              # its text is all there is to read


def test_a_document_that_is_gone_is_said_and_cannot_be_agreed_to(client, admin, ann, started_here):
    """Taken away by hand, or a portal started from another folder than the one
    it was uploaded to (the stored path is relative to it)."""
    pid = _upload(client, admin)["id"]
    os.remove(started_here / _stored(pid))
    assert _published(client, pid, ann)["file_available"] is False
    r = _file(client, pid, ann)
    assert (r.status_code, r.json()["detail"]) == (404, "The document of this policy is not on the server.")
    r = _ack(client, pid, ann)
    assert (r.status_code, r.json()["detail"]) == (
        409, "The document of this policy cannot be opened, so it cannot be agreed to yet - tell your "
             "administrator.")
    assert _acks(pid) == 0
    rows = client.get("/api/portal/admin/policies", headers=admin).json()
    assert [p["file_available"] for p in rows if p["id"] == pid] == [False]


def test_an_agreement_given_before_the_document_went_stays(client, admin, ann, started_here):
    pid = _upload(client, admin)["id"]
    assert _ack(client, pid, ann).status_code == 200
    os.remove(started_here / _stored(pid))
    assert _ack(client, pid, ann).status_code == 200
    assert _acks(pid) == 1


@pytest.mark.parametrize("where", ["secret.txt", os.path.join("data", "policies", "..", "..", "secret.txt"),
                                   os.path.join("data", "policies-of-others", "secret.txt"),
                                   os.path.join("data", "policies"), "absolute"])
def test_only_a_file_of_the_policy_folder_is_handed_out(client, admin, ann, started_here, where):
    pid = _upload(client, admin)["id"]
    (started_here / "data" / "policies-of-others").mkdir()
    for at in (started_here, started_here / "data" / "policies-of-others"):
        (at / "secret.txt").write_text("not a policy")
    _set_path(pid, started_here / "secret.txt" if where == "absolute" else where)
    r = _file(client, pid, ann)
    assert (r.status_code, "not a policy" in r.text) == (404, False)
    assert _ack(client, pid, ann).status_code == 409


def test_the_administrators_list_says_a_document_is_there(client, admin):
    pid = _upload(client, admin)
    assert pid["file_available"] is True
