"""Phase 8, E500 - the manager's call N1006, the backend: a crash's 500 carries the security headers.

Starlette's ServerErrorMiddleware answers a crash OUTSIDE every middleware, so that one answer had none of the
security headers and no `no-store` (SECURITY.md said so). Now the crash's answer is what it was - 500, the
framework's "Internal Server Error", text/plain - with the security headers every other answer at that address
gets, taken from the ONE place the security-headers middleware takes them from, and `Cache-Control: no-store`.
The traceback is logged as before: the exception still goes on to the server after the answer (a test client
raises it, as before). Nothing of the error goes to the client.
"""
import pytest
from fastapi.testclient import TestClient

from app.accounts import passwords, setup
from app.config import settings
from app.main import app

SECRET = "boom: the database password is hunter2"      # what a crash's message might hold
SECURITY = ("X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy", "Permissions-Policy",
            "Cross-Origin-Opener-Policy", "Cross-Origin-Resource-Policy", "Content-Security-Policy",
            "Strict-Transport-Security")


def _boom(*_args, **_kwargs):
    raise RuntimeError(SECRET)


@pytest.fixture
def crashing(fresh_db, monkeypatch):
    """GET /health and GET /api/v1/setup/status crash; the client sees the answer, as a browser would."""
    monkeypatch.setattr(passwords, "status", _boom)
    monkeypatch.setattr(setup, "is_needed", _boom)
    return TestClient(app, raise_server_exceptions=False)


def _security(r) -> dict:
    return {name: r.headers.get(name) for name in SECURITY}


@pytest.mark.parametrize("path", ["/health", "/api/v1/setup/status"])
def test_a_crash_answers_as_before_with_the_security_headers_and_no_store(fresh_db, monkeypatch, path):
    usual = TestClient(app).get(path)                    # the same address when nothing crashes
    assert usual.status_code == 200
    monkeypatch.setattr(passwords, "status", _boom)
    monkeypatch.setattr(setup, "is_needed", _boom)
    r = TestClient(app, raise_server_exceptions=False).get(path)
    assert r.status_code == 500
    assert r.text == "Internal Server Error"                                    # the body as before
    assert r.headers["content-type"] == "text/plain; charset=utf-8"
    assert r.headers["cache-control"] == "no-store"
    assert _security(r) == _security(usual)                     # the same headers, the same values
    assert r.headers["content-security-policy"] == \
        "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    assert r.headers["x-content-type-options"] == "nosniff"


def test_a_crash_at_a_docs_address_is_never_stored_either(fresh_db, monkeypatch):
    """The API's description (development only) is exempt from the strict policy and from `no-store` - its
    pages load scripts; a crash there is still never stored, with that address's own headers."""
    usual = TestClient(app).get("/openapi.json")
    assert usual.status_code == 200 and "cache-control" not in usual.headers
    monkeypatch.setattr(app, "openapi", _boom)
    r = TestClient(app, raise_server_exceptions=False).get("/openapi.json")
    assert (r.status_code, r.text) == (500, "Internal Server Error")
    assert r.headers["cache-control"] == "no-store"
    assert _security(r) == _security(usual)


def test_in_production_the_crash_carries_strict_transport_security_too(crashing, monkeypatch):
    monkeypatch.setattr(settings, "ENV", "production")
    r = crashing.get("/health")
    assert r.status_code == 500
    assert r.headers["strict-transport-security"] == "max-age=63072000; includeSubDomains"


def test_nothing_of_the_error_reaches_the_client(crashing):
    r = crashing.get("/api/v1/setup/status")
    told = r.text + "".join(f"{k}: {v}" for k, v in r.headers.items())
    for part in ("hunter2", "RuntimeError", "Traceback", "boom"):
        assert part not in told


def test_the_crash_still_goes_on_to_the_server_which_logs_its_traceback(fresh_db, monkeypatch):
    """The answer does not swallow the exception: Starlette raises it on after answering, so the server logs
    the traceback as before - a test client that raises server exceptions still sees it."""
    monkeypatch.setattr(setup, "is_needed", _boom)
    with pytest.raises(RuntimeError, match="hunter2"):
        TestClient(app).get("/api/v1/setup/status")
