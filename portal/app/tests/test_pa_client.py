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
