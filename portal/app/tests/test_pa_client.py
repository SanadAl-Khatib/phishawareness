"""
Tests for pa_client.py's real implementation - the fake_pa fixture used
everywhere else replaces every public function wholesale, so nothing else
in this suite exercises resolve_conn()/_req()/PAConn at all. This covers
the actual service-token header (X-Portal-Token), the token/tenant-id
"not configured" guard, and error propagation on a non-2xx response.
"""
import httpx
import pytest

import app.db as dbm
from app import models as m
from app import pa_client as pa
from app.tests.conftest import set_setting


class _FakeResponse:
    def __init__(self, status_code, json_body=None, text=""):
        self.status_code = status_code
        self._json = json_body if json_body is not None else {}
        self.text = text or ""
        self.content = b"1" if json_body is not None else b""

    def json(self):
        return self._json


def test_resolve_conn_reads_setting_token(client):
    set_setting()  # ensures the singleton row exists
    db = dbm.SessionLocal()
    try:
        s = db.query(m.Setting).filter_by(id="singleton").first()
        s.pa_base_url = "https://pa.example"
        s.pa_tenant_id = "T-123"
        s.pa_service_token = "the-service-token"
        db.commit()

        conn = pa.resolve_conn(db)
        assert conn.base_url == "https://pa.example"
        assert conn.tenant_id == "T-123"
        assert conn.token == "the-service-token"
        assert conn.portal_base == "/api/v1/tenants/T-123/portal"
    finally:
        db.close()


def test_req_sends_portal_token_header(client, monkeypatch):
    captured = {}

    def fake_request(method, url, headers=None, **kw):
        captured["method"] = method
        captured["url"] = url
        captured["headers"] = headers
        return _FakeResponse(200, {"ok": True})

    monkeypatch.setattr(httpx, "request", fake_request)

    conn = pa.PAConn("https://pa.example", "T-1", "tok-abc")
    out = pa._req(conn, "GET", "/api/v1/tenants/T-1/portal/employees")

    assert out == {"ok": True}
    assert captured["headers"]["X-Portal-Token"] == "tok-abc"
    assert captured["url"] == "https://pa.example/api/v1/tenants/T-1/portal/employees"


def test_req_raises_paerror_on_error_status(monkeypatch):
    def fake_request(method, url, headers=None, **kw):
        return _FakeResponse(401, text="invalid or missing portal service token")

    monkeypatch.setattr(httpx, "request", fake_request)

    conn = pa.PAConn("https://pa.example", "T-1", "wrong-token")
    with pytest.raises(pa.PAError):
        pa._req(conn, "GET", "/api/v1/tenants/T-1/portal/employees")


def test_req_rejects_unconfigured_connection():
    conn = pa.PAConn("https://pa.example", "", "")  # no token, no tenant_id
    with pytest.raises(pa.PAError):
        pa._req(conn, "GET", "/x")

    conn2 = pa.PAConn("https://pa.example", "T-1", "")  # token missing
    with pytest.raises(pa.PAError):
        pa._req(conn2, "GET", "/x")


def test_login_verify_unaffected_by_service_token_change(monkeypatch):
    """login_verify() is the separate, human delegated-login concern and
    must keep POSTing email/password to /auth/login regardless of the
    service-token rework."""
    captured = {}

    def fake_post(url, data=None, timeout=None, verify=None):
        captured["url"] = url
        captured["data"] = data
        return _FakeResponse(200, {"role": "operator", "tenant_id": "T-1"})

    monkeypatch.setattr(httpx, "post", fake_post)

    out = pa.login_verify("https://pa.example", "admin@acme.test", "hunter2")
    assert out["role"] == "operator"
    assert captured["url"] == "https://pa.example/api/v1/auth/login"
    assert captured["data"] == {"username": "admin@acme.test", "password": "hunter2"}


@pytest.mark.parametrize("status,body,on_roster", [
    (404, {"detail": "employee not found"}, False),
    (404, {"detail": "tenant not found"}, True),
    (401, {"detail": "invalid or missing portal service token"}, True),
    (502, None, True),
])
def test_an_error_carries_the_status_and_detail(monkeypatch, status, body, on_roster):
    """Phase 5c: sign-up and the sync tell "this address is on no roster
    record" from a misconfigured or unreachable PhishAwareness."""
    monkeypatch.setattr(httpx, "request",
                        lambda *a, **k: _FakeResponse(status, body, text="<html>oops"))
    conn = pa.PAConn("https://pa.example", "T-1", "tok")
    with pytest.raises(pa.PAError) as caught:
        pa._req(conn, "GET", "/api/v1/tenants/T-1/portal/employees/by-email")
    assert caught.value.status == status
    assert caught.value.detail == (body or {}).get("detail")
    assert pa.not_on_roster(caught.value) is not on_roster


def test_a_success_that_is_not_json_is_a_paerror(monkeypatch):
    """Review SF-1: a proxy / captive-portal page answering 200 with HTML
    escaped every `except PAError` as a JSONDecodeError."""
    monkeypatch.setattr(httpx, "request",
                        lambda *a, **k: _FakeResponse(200, None, text="<html>login</html>"))
    resp = _FakeResponse(200, None, text="<html>login</html>")
    resp.content = b"<html>login</html>"
    resp.json = lambda: (_ for _ in ()).throw(ValueError("not JSON"))
    monkeypatch.setattr(httpx, "request", lambda *a, **k: resp)
    conn = pa.PAConn("https://pa.example", "T-1", "tok")
    with pytest.raises(pa.PAError) as caught:
        pa._req(conn, "GET", "/api/v1/tenants/T-1/portal/employees/by-email")
    assert caught.value.status == 200


@pytest.mark.parametrize("helper,args", [
    ("get_by_email", ("a@acme.test",)), ("set_risk_floor", ("pid", 35)),
    ("set_inperson_flag", ("pid", True))])
def test_an_answer_that_is_not_one_record_is_a_paerror(monkeypatch, helper, args):
    monkeypatch.setattr(httpx, "request", lambda *a, **k: _FakeResponse(200, ["a", "list"]))
    conn = pa.PAConn("https://pa.example", "T-1", "tok")
    with pytest.raises(pa.PAError):
        getattr(pa, helper)(conn, *args)


@pytest.mark.parametrize("answer", [
    _FakeResponse(200), _FakeResponse(204), _FakeResponse(200, {}),
    _FakeResponse(200, {"employee_id": "", "active": True}),
    _FakeResponse(200, {"employee_id": "pa-1"}),
    _FakeResponse(200, {"employee_id": "pa-1", "active": "yes"}),
], ids=["200 empty", "204", "{}", "no id", "no active", "active not a bool"])
@pytest.mark.parametrize("helper,args", [
    ("get_by_email", ("a@acme.test",)), ("set_risk_floor", ("pid", 35)),
    ("set_inperson_flag", ("pid", True))])
def test_an_empty_or_incomplete_answer_is_not_a_record(monkeypatch, helper, args, answer):
    """Re-review RR1 (security MEDIUM): an empty 2xx body (a proxy, a wrong
    base URL) came back as {} and was read as an active person at 0 / Low -
    the sync cleared the in-person flag and later re-assigned remediation."""
    monkeypatch.setattr(httpx, "request", lambda *a, **k: answer)
    conn = pa.PAConn("https://pa.example", "T-1", "tok")
    with pytest.raises(pa.PAError) as caught:
        getattr(pa, helper)(conn, *args)
    assert caught.value.kind == "answer"


def test_a_complete_record_is_accepted(monkeypatch):
    record = {"employee_id": "pa-1", "active": False, "hrs": 12.0}
    monkeypatch.setattr(httpx, "request", lambda *a, **k: _FakeResponse(200, record))
    assert pa.get_by_email(pa.PAConn("https://pa.example", "T-1", "tok"), "a@acme.test") == record


class _NotJson(_FakeResponse):
    def json(self):
        raise ValueError("not JSON")


@pytest.mark.parametrize("case,kind,says", [
    ("no token", "not_configured", "not configured: no service token or tenant id"),
    ("no answer", "network", "no answer: ConnectError: connection refused"),
    ("bad token", "http", "HTTP 401: invalid or missing portal service token"),
    ("no tenant", "http", "HTTP 404: tenant not found"),
    ("no detail", "http", "HTTP 502"),
    ("not json", "answer", "unusable answer: the answer is not JSON"),
    ("not a record", "answer", "unusable answer: by-email: not one record"),
])
def test_a_failure_says_what_kind_it_is(monkeypatch, case, kind, says):
    """RF8 (review SF-2): a missing token, a wrong tenant and a bad token were
    all logged as "unreachable" - an operator went looking for an outage."""
    def answer(method, url, headers=None, **kw):
        if case == "no answer":
            raise httpx.ConnectError("connection refused")
        return {"bad token": _FakeResponse(401, {"detail": "invalid or missing portal service token"}),
                "no tenant": _FakeResponse(404, {"detail": "tenant not found"}),
                "no detail": _FakeResponse(502, text="<html>bad gateway"),
                "not json": _NotJson(200, {"x": 1}),
                "not a record": _FakeResponse(200, [{"a": 1}])}[case]
    monkeypatch.setattr(httpx, "request", answer)
    conn = pa.PAConn("https://pa.example", "T-1", "" if case == "no token" else "tok")
    with pytest.raises(pa.PAError) as caught:
        pa.get_by_email(conn, "ann@acme.test")
    assert caught.value.kind == kind
    assert pa.describe(caught.value) == says
    assert "ann@" not in pa.describe(caught.value)       # never the address asked about


def test_a_description_is_one_printable_line():
    """The detail is PhishAwareness's text: it must not forge log lines."""
    exc = pa.PAError("x", status=500, detail="boom\r\n2026-09-29 WARNING forged" + "y" * 300)
    text = pa.describe(exc)
    assert text.startswith("HTTP 500: boom??2026") and len(text) <= 200
    assert all(c.isprintable() for c in text)


def test_an_unknown_kind_is_a_bug():
    with pytest.raises(ValueError):
        pa.PAError("x", kind="other")
