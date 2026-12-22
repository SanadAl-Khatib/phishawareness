"""Phase 8, RS4 (the security review): every answer the portal makes carries the security headers,
and none that holds a person's data or a live link is stored. Starlette makes the LAST middleware
added the OUTERMOST: the rate limiter and CORS were added after the headers middleware, so the
limiter's 429 and CORS's own answers went out with no `nosniff`, no policy and no `no-store`; and the
development outbox's pages and JSON under `/dev/` - live activation and reset links - carried no
`Cache-Control` at all. Now the headers middleware is the outermost (as the backend's, review FA-L6)
and `/dev/` is never stored either. (A crash's 500 is made outside every middleware; it gets the same
headers from the same list - test_crash_answer_headers.py, N1006.)"""
import pytest
from fastapi.testclient import TestClient

from app import middleware
from app.config import settings
from app.mail import templates
from app.mail.mailer import send
from app.main import app

HEADERS = {"x-content-type-options": "nosniff", "x-frame-options": "DENY", "referrer-policy": "no-referrer"}


@pytest.fixture(autouse=True)
def _fresh_budget():
    middleware._reset()
    yield
    middleware._reset()


def _secured(r):
    for name, value in HEADERS.items():
        assert r.headers.get(name) == value, (r.status_code, name)
    assert r.headers.get("permissions-policy"), r.status_code
    assert r.headers.get("content-security-policy"), r.status_code


def test_the_headers_middleware_is_the_outermost():
    # the last added is the first in this list - every answer passes it on its way out
    assert [m.cls.__name__ for m in app.user_middleware] == [
        "SecurityHeadersMiddleware", "CORSMiddleware", "RateLimitMiddleware", "BodyLimitMiddleware"]


def test_the_rate_limiters_429_carries_the_headers_and_is_never_stored(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 1)
    login = {"email": "x@y.z", "password": "n"}
    answers = [client.post("/api/portal/auth/login", json=login) for _ in range(2)]
    assert [r.status_code for r in answers] == [401, 429]
    assert answers[1].json() == {"detail": "rate limit exceeded - try again shortly"}     # the limiter's own
    for r in answers:
        _secured(r)
        assert r.headers.get("cache-control") == "no-store", r.status_code


def test_an_answer_cors_makes_itself_carries_them_too(client):
    preflight = {"Origin": "https://elsewhere.example", "Access-Control-Request-Method": "POST"}
    r = client.options("/api/portal/auth/login", headers=preflight)
    assert r.text == "OK" or r.text.startswith("Disallowed CORS")        # a preflight's answer, CORS's own
    _secured(r)
    assert r.headers.get("cache-control") == "no-store"


def _local():
    """A browser on this machine: loopback client, local Host header (as test_mail.py's)."""
    return TestClient(app, client=("127.0.0.1", 50000), base_url="http://localhost:8100")


def test_the_development_outbox_is_never_stored(monkeypatch, tmp_path):
    for name, value in (("ENV", "development"), ("SMTP_HOST", ""), ("SMTP_PORT", None),
                        ("SMTP_TLS", "starttls"), ("SMTP_USER", ""), ("SMTP_PASSWORD", ""), ("SMTP_FROM", ""),
                        ("MAIL_OUTBOX_DIR", str(tmp_path / "outbox")), ("DEV_OUTBOX_VIEWER", True),
                        ("PORTAL_URL", "https://portal.example.test")):
        monkeypatch.setattr(settings, name, value)
    link = "https://portal.example.test/#link=AbC123-_xyz"
    mid = send(templates.activation("new.person@corp.test", link=link, expires_hours=72))
    c = _local()
    for path in ("/dev/api/outbox", f"/dev/api/outbox/{mid}", "/dev/outbox", f"/dev/outbox/{mid}"):
        r = c.get(path)
        assert r.status_code == 200, path
        assert r.headers.get("cache-control") == "no-store", path
        assert r.headers.get("x-content-type-options") == "nosniff", path
    # switched off it answers 404, as an unknown address does - never stored either
    monkeypatch.setattr(settings, "DEV_OUTBOX_VIEWER", False)
    off = c.get(f"/dev/outbox/{mid}")
    assert [off.status_code, off.headers.get("cache-control")] == [404, "no-store"]
