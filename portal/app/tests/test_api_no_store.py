"""Phase 8, item 1c: the portal's own API answers are never stored - every answer under /api/ says
`Cache-Control: no-store`, as the backend's API has since its security pass: a person's training,
sign-ins and the employees' list stay off the disk of a shared computer and of any cache on the
way. A route's own header would win (setdefault). The page's own files keep item 1's no-cache;
the health check gets nothing."""
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.responses import JSONResponse

from app.middleware import SecurityHeadersMiddleware
from app.tests.accounts import admin_sign_in
from app.tests.conftest import auth


def test_a_json_answer_is_never_stored(client, fake_pa):
    token = admin_sign_in(client, "a@acme.test")["session"]
    r = client.get("/api/portal/admin/modules", headers=auth(token))
    assert r.status_code == 200
    assert r.headers.get("cache-control") == "no-store"


def test_a_refusal_is_never_stored_either(client):
    signed_out = client.get("/api/portal/auth/session")
    missing = client.get("/api/portal/no-such-thing")
    bad_body = client.post("/api/portal/auth/forgot", json={})
    assert [signed_out.status_code, missing.status_code, bad_body.status_code] == [401, 404, 422]
    for r in (signed_out, missing, bad_body):
        assert r.headers.get("cache-control") == "no-store", r.status_code


def test_an_empty_answer_is_never_stored(client):
    r = client.post("/api/portal/auth/logout")          # no session, not this page: 204, nothing touched
    assert r.status_code == 204
    assert r.headers.get("cache-control") == "no-store"


def test_the_page_keeps_no_cache_and_the_health_check_gets_nothing(client):
    assert client.get("/").headers.get("cache-control") == "no-cache"
    assert "cache-control" not in client.get("/health").headers


def test_a_route_that_says_its_own_keeps_it():
    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware)

    @app.get("/api/own")
    def own():
        return JSONResponse({}, headers={"Cache-Control": "private, max-age=5"})

    assert TestClient(app).get("/api/own").headers["cache-control"] == "private, max-age=5"
