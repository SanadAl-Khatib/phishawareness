"""Phase 8, E500 - the manager's call N1006, the portal: a crash's 500 carries the security headers.

Starlette's ServerErrorMiddleware answers a crash OUTSIDE every middleware, so that one answer had none of the
security headers and no `no-store` (SECURITY.md said so). Now the crash's answer is what it was - 500, the
framework's "Internal Server Error", text/plain - with the security headers every other answer at that address
gets, taken from the ONE place the security-headers middleware takes them from, and `Cache-Control: no-store`
wherever it is (the page's own address too, whose answers are otherwise `no-cache`). The traceback is logged
as before: the exception still goes on to the server after the answer (a test client raises it, as before).
Nothing of the error goes to the client.
"""
import pytest
from fastapi.testclient import TestClient

from app import main, middleware, routes_employee
from app.accounts import passwords
from app.config import settings
from app.main import app
from app.middleware import _csp

SECRET = "boom: the database password is hunter2"      # what a crash's message might hold
SECURITY = ("X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy", "Permissions-Policy",
            "Content-Security-Policy", "Strict-Transport-Security")
PATHS = ["/health", "/", "/api/portal/auth/login/state"]


def _boom(*_args, **_kwargs):
    raise RuntimeError(SECRET)


def _crash_everywhere(monkeypatch):
    monkeypatch.setattr(passwords, "status", _boom)                    # GET /health
    monkeypatch.setattr(main, "FileResponse", _boom)                   # GET / (the page)
    monkeypatch.setattr(routes_employee, "unfinished_sign_in", _boom)  # an API answer


def _security(r) -> dict:
    return {name: r.headers.get(name) for name in SECURITY}


@pytest.mark.parametrize("path", PATHS)
def test_a_crash_answers_as_before_with_the_security_headers_and_no_store(monkeypatch, path):
    usual = TestClient(app, raise_server_exceptions=False).get(path)   # the same address when nothing crashes
    assert usual.status_code != 500
    _crash_everywhere(monkeypatch)
    r = TestClient(app, raise_server_exceptions=False).get(path)
    assert r.status_code == 500
    assert r.text == "Internal Server Error"                                    # the body as before
    assert r.headers["content-type"] == "text/plain; charset=utf-8"
    assert r.headers["cache-control"] == "no-store"                             # never no-cache, never none
    assert _security(r) == _security(usual)                     # the same headers, the same values
    assert r.headers["content-security-policy"] == _csp()
    assert r.headers["x-content-type-options"] == "nosniff"


def test_the_crash_takes_its_headers_from_the_middlewares_own_list(monkeypatch):
    """The ONE list, never a copy beside it (N1006): a header put into middleware.secure() reaches every
    answer and the crash's 500 alike - a copy in either place would miss it."""
    one_list = middleware.secure

    def marked(path, headers):
        one_list(path, headers)
        headers.setdefault("X-One-List", path)

    monkeypatch.setattr(middleware, "secure", marked)
    usual = {path: TestClient(app, raise_server_exceptions=False).get(path) for path in PATHS}
    _crash_everywhere(monkeypatch)
    for path in PATHS:
        r = TestClient(app, raise_server_exceptions=False).get(path)
        assert r.status_code == 500, path
        assert usual[path].headers.get("x-one-list") == r.headers.get("x-one-list") == path


def test_in_production_the_crash_carries_strict_transport_security_too(monkeypatch):
    _crash_everywhere(monkeypatch)
    monkeypatch.setattr(settings, "ENV", "production")
    r = TestClient(app, raise_server_exceptions=False).get("/health")
    assert r.status_code == 500
    assert r.headers["strict-transport-security"] == "max-age=63072000; includeSubDomains"


def test_nothing_of_the_error_reaches_the_client(monkeypatch):
    _crash_everywhere(monkeypatch)
    for path in PATHS:
        r = TestClient(app, raise_server_exceptions=False).get(path)
        told = r.text + "".join(f"{k}: {v}" for k, v in r.headers.items())
        for part in ("hunter2", "RuntimeError", "Traceback", "boom"):
            assert part not in told, path


def test_the_crash_still_goes_on_to_the_server_which_logs_its_traceback(monkeypatch):
    """The answer does not swallow the exception: Starlette raises it on after answering, so the server logs
    the traceback as before - a test client that raises server exceptions still sees it."""
    _crash_everywhere(monkeypatch)
    with pytest.raises(RuntimeError, match="hunter2"):
        TestClient(app).get("/health")
