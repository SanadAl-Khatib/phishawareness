"""The Entra client asks Microsoft's two hosts and nobody else (the final security review, be-data-2; design
call N3773). The directory id an administrator types went into the address as it was, and a redirect was
followed to wherever it pointed: with an id that made Microsoft's sign-in host redirect, the server called an
internal address the host allowlist refuses, and an error's first 300 characters came back on the status
screen."""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app.db import models as m
from app.integrations import entra
from app.main import app
from app.tests.accounts import headers_for

GUID = "8b9f6d1e-2c3a-4f5b-9a7c-0d1e2f3a4b5c"
CONFIG = "/api/v1/tenants/{}/manage/integration/entra/config"
# the review's own: a path of the sign-in host that answers with a redirect; '#' cuts the rest of the address
# off
# - short enough for its column (100 characters), as the review's was
REDIRECTING = "common/oauth2/v2.0/authorize?response_type=code&prompt=none&redirect_uri=http://127.0.0.1:8000/#"


@pytest.fixture
def org(fresh_db):
    with base.SessionLocal() as s:
        t = m.Tenant(name="Acme")
        s.add(t)
        s.commit()
        return t.id


@pytest.fixture
def no_real_call(monkeypatch):
    monkeypatch.setattr(entra, "_http", lambda *a: pytest.fail("Microsoft was asked"))


@contextmanager
def _server(answer):
    """A server of the test's own that reads each question whole and then does `answer(handler)`. Gives (its
    address, the questions it had: [(method, path)])."""
    had = []

    class Handler(BaseHTTPRequestHandler):
        def _asked(self):
            had.append((self.command, self.path))
            self.rfile.read(int(self.headers.get("content-length") or 0))
            answer(self)
        do_GET = do_POST = _asked

        def log_message(self, *a):
            pass
    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{httpd.server_port}", had
    finally:
        httpd.shutdown()
        httpd.server_close()


def _says(status, body=b"", **headers):
    def answer(handler):
        handler.send_response(status)
        for name, value in {"Content-Length": str(len(body)), **headers}.items():
            handler.send_header(name, value)
        handler.end_headers()
        handler.wfile.write(body)
    return answer


@contextmanager
def _microsoft(monkeypatch, answer):
    """Microsoft's sign-in host is the test's own server. Gives the questions it had."""
    with _server(answer) as (url, had):
        monkeypatch.setattr(entra, "LOGIN", url)
        monkeypatch.setattr(entra, "_ensure_allowed_url", lambda url: None)
        yield had


@pytest.mark.parametrize("status", [301, 302, 303])
def test_a_redirect_is_refused_and_the_other_host_is_never_asked(monkeypatch, status):
    with _server(_says(403, b"internal admin panel")) as (inside, had_inside):
        with _microsoft(monkeypatch, _says(status, Location=inside + "/admin")) as had:
            with pytest.raises(entra.EntraError, match=f"error {status}: redirect refused"):
                entra._token(GUID, "client", "secret")
    assert had == [("POST", f"/{GUID}/oauth2/v2.0/token")] and had_inside == []


@pytest.mark.parametrize("typed", [REDIRECTING, "acme.test/x", "acme.test?x=1", "acme.test#", "..",
                                   "acme test", "acme.test\nx", "acme%2Ftest", "\\\\host"])
def test_only_a_directorys_id_or_its_domain_is_taken(org, no_real_call, typed):
    client = TestClient(app)
    r = client.post(CONFIG.format(org), headers=headers_for(client, org), json={"tenant_id": typed})
    assert r.status_code == 400 and "Entra" in r.json()["detail"]
    with base.SessionLocal() as s:
        assert s.get(m.Tenant, org).entra_tenant_id is None
    with pytest.raises(entra.EntraError, match="directory"):         # one saved before, or the server's own
        entra._token(typed, "client", "secret")


@pytest.mark.parametrize("typed", [GUID, f"  {GUID} ", "contoso.onmicrosoft.com", "Acme-1.example"])
def test_an_ordinary_one_is_saved_as_before(org, no_real_call, typed):
    client = TestClient(app)
    r = client.post(CONFIG.format(org), headers=headers_for(client, org), json={"tenant_id": typed})
    assert r.status_code == 200, r.text
    assert r.json()["entra_tenant_id"] == typed.strip()


def test_an_empty_one_still_clears_it(org, no_real_call):
    with base.SessionLocal() as s:
        s.get(m.Tenant, org).entra_tenant_id = GUID
        s.commit()
    client = TestClient(app)
    r = client.post(CONFIG.format(org), headers=headers_for(client, org), json={"tenant_id": " "})
    assert r.status_code == 200 and r.json()["entra_tenant_id"] == ""


@pytest.mark.parametrize("body, says", [(b'{"ok": true}', "no access token"), (b"[1]", "could not be read"),
                                        (b"<html>", "could not be read")])
def test_an_answer_that_is_no_token_is_a_sentence(monkeypatch, body, says):
    with _microsoft(monkeypatch, _says(200, body)), pytest.raises(entra.EntraError, match=says):
        entra._token(GUID, "client", "secret")


def test_a_connection_that_breaks_before_the_answer_is_a_sentence(monkeypatch):
    with (_microsoft(monkeypatch, lambda handler: handler.connection.close()),
          pytest.raises(entra.EntraError, match="Microsoft login")):
        entra._token(GUID, "client", "secret")


def test_every_answer_has_the_deadline(monkeypatch):
    from app.integrations import outbound
    monkeypatch.setattr(outbound, "ANSWER_S", 0.5)

    def drips(handler):
        _says(200, **{"Content-Length": "1000"})(handler)
        try:
            for _ in range(60):             # three seconds
                handler.wfile.write(b" ")
                time.sleep(0.05)
        except OSError:
            return                          # the client gave up
    start = time.monotonic()
    with _microsoft(monkeypatch, drips), pytest.raises(entra.EntraError, match="in time"):
        entra._token(GUID, "client", "secret")
    assert time.monotonic() - start < 2.5
