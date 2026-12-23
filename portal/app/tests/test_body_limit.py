"""How large a request may be, and whose file is taken (the final security review, po-auth-6 and critic-3;
design calls N3766, N3767) - the portal's half.

A body was read whole before anything of the portal ran: a JSON body of 60 MB, sent by anybody to the
employees' sign-in, took about 600 MB and held every other request for 5 seconds; a file sent to the policy
upload was written to the temporary folder to its end, and then answered 401.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

import app.db as dbm
from app import middleware, security, sessions
from app import models as m
from app.config import settings
from app.main import app
from app.routes_admin import _MAX_POLICY_BYTES
from app.tests.accounts import admin_sign_in, make_employee, sign_in
from app.tests.asgi_cases import PIECE, ask

MB = 1024 * 1024
TOO_LARGE = {"detail": "This request is too large - at most 1 MB."}
JSON_TYPE = {"content-type": "application/json"}
UPLOAD = "/api/portal/admin/policies/upload"
PUBLIC = ["/api/portal/auth/login", "/api/portal/auth/register", "/api/portal/account/link/inspect",
          "/api/portal/admin/auth/login"]


def multipart(size):
    """(headers, body) of the upload's form with a policy of `size` bytes."""
    head = ('--cut\r\nContent-Disposition: form-data; name="title"\r\n\r\nClean desk\r\n'
            '--cut\r\nContent-Disposition: form-data; name="file"; filename="policy.pdf"\r\n'
            "Content-Type: application/pdf\r\n\r\n").encode()
    return {"content-type": "multipart/form-data; boundary=cut"}, head + b"a" * size + b"\r\n--cut--\r\n"


def bearer(token):
    return {"authorization": f"Bearer {token}"}


@pytest.mark.parametrize("path", PUBLIC)
def test_a_large_body_that_says_so_is_refused_unread(client, path):
    r = ask(app, path, size=5 * MB, says=5 * MB, headers=JSON_TYPE)
    assert (r.status, r.json(), r.taken) == (413, TOO_LARGE, 0)


@pytest.mark.parametrize("path", PUBLIC)
@pytest.mark.parametrize("says", [None, 10], ids=["chunked", "says less"])
def test_one_that_does_not_say_so_is_refused_where_it_passes_the_limit(client, path, says):
    r = ask(app, path, size=5 * MB, says=says, headers=JSON_TYPE)
    assert (r.status, r.json()) == (413, TOO_LARGE)
    assert MB < r.taken <= MB + PIECE                     # the rest was never taken


def test_the_longest_policy_text_still_fits(client, fake_pa):
    """100,000 characters is what a policy may hold: in any script, that is under the limit."""
    who = bearer(admin_sign_in(client)["session"])
    r = client.post("/api/portal/admin/policies", headers=who,
                    json={"title": "Clean desk", "body_html": "<p>" + chr(0x1F512) * 99_000 + "</p>"})
    assert r.status_code == 200, r.text


def test_the_answer_has_the_headers_and_is_counted_as_a_try(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 2)
    middleware._reset()
    try:
        said = [ask(app, PUBLIC[0], size=5 * MB, says=5 * MB, headers=JSON_TYPE) for _ in range(3)]
    finally:
        middleware._reset()
    assert [r.status for r in said] == [413, 413, 429]
    assert said[0].headers["x-content-type-options"] == "nosniff"
    assert said[0].headers["cache-control"] == "no-store"


def test_nobodys_file_is_taken(client, fake_pa):
    make_employee(fake_pa, "ann@acme.test")
    employee = sign_in(TestClient(app), "ann@acme.test")["session"]
    headers, body = multipart(3 * MB)
    for who in ({}, bearer("pps_" + "x" * 43), bearer(employee)):       # an employee is nobody here
        for says in (len(body), None):
            r = ask(app, UPLOAD, body=body, says=says, headers={**headers, **who})
            assert (r.status, r.json()["code"], r.taken) == (401, "signed_out", 0)


def test_an_ended_sign_in_is_told_why_as_before_and_its_file_not_taken(client, fake_pa):
    old = admin_sign_in(TestClient(app))["session"]
    admin_sign_in(TestClient(app))                        # the same administrator, signed in again elsewhere
    headers, body = multipart(3 * MB)
    r = ask(app, UPLOAD, body=body, headers={**headers, **bearer(old)})
    assert (r.status, r.json()["code"], r.taken) == (401, "signed_in_elsewhere", 0)


def test_an_administrator_meets_the_uploads_own_limit_and_words(client, fake_pa, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)                           # the uploads' folder is under the working one
    who = bearer(admin_sign_in(client)["session"])
    said = {"detail": "file too large (max 15 MB)"}
    headers, body = multipart(_MAX_POLICY_BYTES + 1)      # past the file's limit alone: the route says it
    r = ask(app, UPLOAD, body=body, says=len(body), headers={**headers, **who})
    assert (r.status, r.json(), r.taken) == (413, said, len(body))
    headers, body = multipart(20 * MB)
    r = ask(app, UPLOAD, body=body, says=len(body), headers={**headers, **who})
    assert (r.status, r.json(), r.taken) == (413, said, 0)
    r = ask(app, UPLOAD, body=body, headers={**headers, **who})
    assert (r.status, r.json()) == (413, said) and 16 * MB < r.taken <= 16 * MB + PIECE
    headers, body = multipart(_MAX_POLICY_BYTES)          # the largest policy there may be
    r = ask(app, UPLOAD, body=body, says=len(body), headers={**headers, **who})
    assert (r.status, r.json()["file_name"]) == (200, "policy.pdf")


def test_a_database_that_cannot_say_who_it_is_leaves_the_answer_to_the_route(client, fake_pa, monkeypatch):
    who = bearer(admin_sign_in(client)["session"])
    real, asked = sessions.find, []

    def busy_once(*args, **kwargs):
        asked.append(1)
        if len(asked) == 1:
            raise OperationalError("SELECT", {}, Exception("database is locked"))
        return real(*args, **kwargs)
    monkeypatch.setattr(security.sessions, "find", busy_once)
    form = b"--cut--\r\n"
    r = ask(app, UPLOAD, body=form, headers={**multipart(0)[0], **who})
    assert len(asked) == 2 and r.status == 422            # signed in after all: the form is what is wrong
    assert r.taken == len(form)                           # ... and it was read, not left out


def test_the_session_is_not_used_by_the_look(client, fake_pa):
    """The look before the file counts as no activity and asks PhishAwareness nothing: the route does both."""
    who = admin_sign_in(client)["session"]
    asked = len(fake_pa.checks)
    from starlette.requests import Request
    scope = {"type": "http", "headers": [(b"authorization", f"Bearer {who}".encode())]}
    with dbm.SessionLocal() as db:
        before = db.query(m.PortalSession.last_seen_at).filter_by(kind=sessions.ADMIN).scalar()
    assert security.may_send_a_file(Request(scope)) is True
    with dbm.SessionLocal() as db:
        assert db.query(m.PortalSession.last_seen_at).filter_by(kind=sessions.ADMIN).scalar() == before
    assert len(fake_pa.checks) == asked
