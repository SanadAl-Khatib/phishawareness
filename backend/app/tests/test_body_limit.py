"""How large a request may be, and whose file is taken (the final security review, critic-3, critic-4 and
po-auth-6; design calls N3766, N3767).

A body was read whole before anything of the application ran: a JSON list of 60 MB, sent by anybody to a page
that needs no sign-in, took about 500 MB and held every other request for 3 seconds; a file sent to an upload
address was written to the temporary folder to its end, and then answered 401.
"""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

import app.db.base as base
from app.accounts import service_tokens, sessions
from app.api import body_limit, ratelimit, security
from app.config import settings
from app.db import models as m
from app.main import app
from app.tests.accounts import login, make_user
from app.tests.asgi_cases import PIECE, ask

MB = 1024 * 1024
TOO_LARGE = {"detail": "This request is too large - at most 1 MB."}
JSON_TYPE = {"content-type": "application/json"}
PUBLIC = ["/api/v1/account/forgot", "/api/v1/account/link/inspect", "/api/v1/setup",
          "/api/v1/integrations/beacon/events"]


@pytest.fixture
def org(fresh_db):
    with base.SessionLocal() as s:
        tenant = m.Tenant(name="Northwind")
        s.add(tenant)
        s.commit()
        return tenant.id


@pytest.fixture
def uploads(org):
    return [f"/api/v1/tenants/{org}/events/csv", f"/api/v1/tenants/{org}/manage/employees/import"]


def multipart(size, name="file"):
    """(headers, body) of a form with one file of `size` bytes."""
    head = (f'--cut\r\nContent-Disposition: form-data; name="{name}"; filename="people.csv"\r\n'
            "Content-Type: text/csv\r\n\r\n").encode()
    return {"content-type": "multipart/form-data; boundary=cut"}, head + b"a" * size + b"\r\n--cut--\r\n"


def bearer(token):
    return {"authorization": f"Bearer {token}"}


# --- any other request: 1 MB ------------------------------------------------------------------------
@pytest.mark.parametrize("path", PUBLIC)
def test_a_large_body_that_says_so_is_refused_unread(org, path):
    r = ask(app, path, size=5 * MB, says=5 * MB, headers=JSON_TYPE, query=f"tenant_id={org}")
    assert (r.status, r.json(), r.taken) == (413, TOO_LARGE, 0)


@pytest.mark.parametrize("path", PUBLIC)
@pytest.mark.parametrize("says", [None, 10, 0], ids=["chunked", "says less", "says none"])
def test_one_that_does_not_say_so_is_refused_where_it_passes_the_limit(org, path, says):
    r = ask(app, path, size=5 * MB, says=says, headers=JSON_TYPE, query=f"tenant_id={org}")
    assert (r.status, r.json()) == (413, TOO_LARGE)
    assert MB < r.taken <= MB + PIECE                     # the rest was never taken


def test_a_form_is_held_to_it_too(org):
    r = ask(app, "/api/v1/auth/login", body=b"username=a&password=" + b"b" * 2 * MB,
            headers={"content-type": "application/x-www-form-urlencoded"})
    assert (r.status, r.json()) == (413, TOO_LARGE)


def test_the_limit_itself_is_allowed(org):
    for says in (MB, None):
        assert ask(app, PUBLIC[0], size=MB, says=says, headers=JSON_TYPE).status == 422    # read: no address
        assert ask(app, PUBLIC[0], size=MB + 1, says=says and MB + 1, headers=JSON_TYPE).status == 413


def test_the_answer_has_every_header_and_is_counted_as_a_try(org, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 2)
    ratelimit._reset()
    try:
        said = [ask(app, PUBLIC[0], size=5 * MB, says=5 * MB, headers={**JSON_TYPE,
                                                                      "origin": "http://localhost:5173"})
                for _ in range(3)]
    finally:
        ratelimit._reset()
    assert [r.status for r in said] == [413, 413, 429]
    assert said[0].headers["x-content-type-options"] == "nosniff"
    assert said[0].headers["access-control-allow-origin"] == "http://localhost:5173"


# --- an upload: only from somebody who is signed in ---------------------------------------------------
def test_nobodys_file_is_taken(uploads):
    headers, body = multipart(3 * MB)
    for path in uploads:
        for says in (len(body), None):
            r = ask(app, path, body=body, says=says, headers=headers)
            assert (r.status, r.json()["code"], r.taken) == (401, "signed_out", 0)
        for made_up in ("pas_" + "x" * 43, "junk"):
            r = ask(app, path, body=body, headers={**headers, **bearer(made_up)})
            assert (r.status, r.json()["code"], r.taken) == (401, "signed_out", 0)


def test_nor_nobodys_batch_of_events(org):
    r = ask(app, f"/api/v1/tenants/{org}/events", size=3 * MB, headers=JSON_TYPE)
    assert (r.status, r.json()["code"], r.taken) == (401, "signed_out", 0)


def test_an_ended_sign_in_is_told_why_as_before_and_its_file_not_taken(org, uploads):
    user = make_user(org, "org_admin")
    old = login(TestClient(app), user)
    login(TestClient(app), user)                          # signed in again elsewhere
    headers, body = multipart(3 * MB)
    for path in uploads:
        r = ask(app, path, body=body, headers={**headers, **bearer(old)})
        assert (r.status, r.json()["code"], r.taken) == (401, "signed_in_elsewhere", 0)
        assert r.json()["where"]["network"] is None or r.json()["where"]
        other = ask(app, path, body=body, headers={**headers, **bearer(old), "x-console-as": "bob@acme.test"})
        assert (other.status, other.json()["code"], other.taken) == (409, "other_account", 0)


def test_a_service_token_that_is_revoked_sends_no_file(org, uploads):
    with base.SessionLocal() as s:
        token, row = service_tokens.issue(s, org, "import", ["events:write"], created_by="boss@acme.test")
        s.commit()
        row_id = row.id
    file = {"file": ("e.csv", b"campaign_id,employee_id,event_type\n", "text/csv")}
    assert TestClient(app).post(uploads[0], files=file, headers=bearer(token)).status_code == 200
    with base.SessionLocal() as s:
        service_tokens.revoke(s, org, row_id)
        s.commit()
    headers, body = multipart(3 * MB)
    r = ask(app, uploads[0], body=body, headers={**headers, **bearer(token)})
    assert (r.status, r.taken) == (401, 0) and r.json() == {"detail": str(service_tokens.Refused())}


def test_who_is_signed_in_meets_the_uploads_own_limit_and_words(org, uploads, monkeypatch):
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 2)
    who = bearer(login(TestClient(app), make_user(org, "org_admin")))
    said = {"detail": "file too large (max 2 MB)"}
    for path in uploads:
        headers, body = multipart(2 * MB + 1)             # past the file's limit alone: the route says it
        r = ask(app, path, body=body, says=len(body), headers={**headers, **who})
        assert (r.status, r.json(), r.taken) == (413, said, len(body))
        headers, body = multipart(9 * MB)
        r = ask(app, path, body=body, says=len(body), headers={**headers, **who})
        assert (r.status, r.json(), r.taken) == (413, said, 0)
        r = ask(app, path, body=body, headers={**headers, **who})
        assert (r.status, r.json()) == (413, said) and 3 * MB < r.taken <= 3 * MB + PIECE


def test_a_batch_of_events_may_be_as_large_as_a_file(org, monkeypatch):
    """A script's JSON batch: no limit before, the uploads' now - never the 1 MB of a form."""
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 2)
    who = bearer(login(TestClient(app), make_user(org, "org_admin")))
    path = f"/api/v1/tenants/{org}/events"
    event = {"campaign_id": "c" * 36, "employee_id": "e" * 36, "event_type": "clicked"}
    batch = json.dumps({"events": [event] * 14_000}).encode()
    assert MB < len(batch) < 2 * MB
    r = ask(app, path, body=batch, says=len(batch), headers={**JSON_TYPE, **who})
    assert (r.status, r.json()["rejected"]) == (200, 14_000)
    r = ask(app, path, size=9 * MB, says=9 * MB, headers={**JSON_TYPE, **who})
    assert (r.status, r.json(), r.taken) == (413, {"detail": "This request is too large - at most 2 MB."}, 0)


def test_a_database_that_cannot_say_who_it_is_leaves_the_answer_to_the_route(org, uploads, monkeypatch):
    who = bearer(login(TestClient(app), make_user(org, "org_admin")))
    real, asked = sessions.find, []

    def busy_once(*args, **kwargs):
        asked.append(1)
        if len(asked) == 1:
            raise OperationalError("SELECT", {}, Exception("database is locked"))
        return real(*args, **kwargs)
    monkeypatch.setattr(security.sessions, "find", busy_once)
    headers, body = multipart(10)
    r = ask(app, uploads[0], body=body, headers={**headers, **who})
    assert len(asked) == 2 and r.status == 400            # signed in after all: the file is what is wrong


# --- what keeps a rule of its own ---------------------------------------------------------------------
def test_the_gophish_webhook_keeps_its_own_limit_and_words(org):
    path = "/api/v1/integrations/gophish/webhook"
    for says in (5 * MB, None):
        r = ask(app, path, size=5 * MB, says=says, headers=JSON_TYPE, query=f"tenant_id={org}")
        assert (r.status, r.json()) == (413, {"detail": "payload too large"})


def test_a_streamed_answer_streams_and_anything_but_a_request_passes():
    order = []

    async def streaming(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        for n in range(3):
            order.append(f"made {n}")
            await send({"type": "http.response.body", "body": str(n).encode(), "more_body": n < 2})
    wrapped = body_limit.BodyLimitMiddleware(streaming, lambda scope: body_limit.SMALL)

    async def run():
        async def send(message):
            if message["type"] == "http.response.body":
                order.append(f"sent {message['body'].decode()}")
        await wrapped({"type": "http", "headers": []}, None, send)
    asyncio.run(run())
    assert order == ["made 0", "sent 0", "made 1", "sent 1", "made 2", "sent 2"]
    none = body_limit._no_body()                    # a request whose body was left out: empty, then over
    assert [asyncio.run(none())["type"] for _ in range(3)] == ["http.request"] + ["http.disconnect"] * 2
    seen = []

    async def other(scope, receive, send):
        seen.append((scope["type"], receive, send))
    asyncio.run(body_limit.BodyLimitMiddleware(other, lambda scope: 1 / 0)({"type": "lifespan"}, "r", "s"))
    assert seen == [("lifespan", "r", "s")]
