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
    """login_verify() is the separate, human delegated-login concern: it
    POSTs email/password to the backend's /auth/verify (Phase 6a-1), which
    checks them as the console's sign-in does but starts a PORTAL admin
    session - /auth/login would start a CONSOLE session and (newest sign-in
    wins) sign the admin out of the console."""
    captured = {}

    def fake_post(url, data=None, headers=None, timeout=None, verify=None):
        captured["url"] = url
        captured["data"] = data
        return _FakeResponse(200, {"role": "operator", "tenant_id": "T-1", "user_id": "U-1",
                                   "session_token": "pas_" + "s" * 43})

    monkeypatch.setattr(httpx, "post", fake_post)

    out = pa.login_verify("https://pa.example", "admin@acme.test", "hunter2")
    assert out["role"] == "operator"
    assert captured["url"] == "https://pa.example/api/v1/auth/verify"
    assert captured["data"] == {"username": "admin@acme.test", "password": "hunter2", "code": ""}


@pytest.mark.parametrize("status,body,on_roster", [
    (404, {"detail": "employee not found"}, False),
    (404, {"detail": "tenant not found"}, True),
    (401, {"detail": "invalid or missing portal service token"}, True),
    (502, None, True),
    (422, {"detail": "No active employee with that address is on this organisation's roster.",
           "code": "not_on_roster"}, True),                    # the alerts' (review PY1): another endpoint
    (500, ["not", "an", "object"], True),
])
def test_an_error_carries_the_status_detail_and_code(monkeypatch, status, body, on_roster):
    """Phase 5c: sign-up and the sync tell "this address is on no roster
    record" from a misconfigured or unreachable PhishAwareness. The machine
    code of a refusal comes with it (the administrators' alerts read it)."""
    monkeypatch.setattr(httpx, "request",
                        lambda *a, **k: _FakeResponse(status, body, text="<html>oops"))
    conn = pa.PAConn("https://pa.example", "T-1", "tok")
    with pytest.raises(pa.PAError) as caught:
        pa._req(conn, "GET", "/api/v1/tenants/T-1/portal/employees/by-email")
    said = body if isinstance(body, dict) else {}
    assert caught.value.status == status
    assert (caught.value.detail, caught.value.code) == (said.get("detail"), said.get("code"))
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


@pytest.mark.parametrize("answer,ok,count", [
    (_FakeResponse(200), False, None), (_FakeResponse(200, {"a": 1, "b": 2}), False, None),
    (_FakeResponse(200, [{"employee_id": "x"}] * 3), True, 3),
], ids=["empty body", "an object", "a list"])
def test_the_connection_test_needs_a_list_of_employees(client, monkeypatch, answer, ok, count):
    """Final review #3 (as RR1): an empty 2xx body (a proxy, a wrong base
    URL) came back as {} and the admin saw "Connected (0 employees)"; an
    object was counted by its keys."""
    set_setting(pa_base_url="https://pa.example", pa_tenant_id="T-1", pa_service_token="tok")
    monkeypatch.setattr(httpx, "request", lambda *a, **k: answer)
    db = dbm.SessionLocal()
    try:
        out = pa.test_connection(db)
    finally:
        db.close()
    assert out["ok"] is ok and out.get("employees") == count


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



def test_a_network_error_never_carries_the_service_token(monkeypatch):
    """Re-review RR2 (security LOW): h11 refuses a header value with a line
    break and names it - "Illegal header value b'<token>" + a newline - and
    RF8 wrote that text into every PhishAwareness failure line."""
    newline = chr(10)

    def refuse(method, url, headers=None, **kw):
        raise httpx.LocalProtocolError(
            "Illegal header value " + repr(headers["X-Portal-Token"].encode()))
    monkeypatch.setattr(httpx, "request", refuse)
    conn = pa.PAConn("https://pa.example", "T-1", "secret-tok-123" + newline)
    with pytest.raises(pa.PAError) as caught:
        pa.get_by_email(conn, "a@acme.test")
    exc = caught.value
    for text in (str(exc), str(exc.detail), pa.describe(exc)):
        assert "secret-tok" not in text, text
    assert exc.__cause__ is None and exc.__suppress_context__        # no chained original
    # its name alone (the final review's po-app-4): the text names the value escaped - no search finds that
    assert "LocalProtocolError" in pa.describe(exc) and "Illegal" not in pa.describe(exc)


def test_the_connection_settings_are_stripped(client, monkeypatch):
    """A secret mounted from a file usually ends with a newline."""
    from app.config import settings
    newline = chr(10)
    monkeypatch.setattr(settings, "PA_SERVICE_TOKEN", " env-tok" + newline)
    monkeypatch.setattr(settings, "PA_TENANT_ID", "T-9" + newline)
    db = dbm.SessionLocal()
    try:
        conn = pa.resolve_conn(db)
        assert (conn.token, conn.tenant_id) == ("env-tok", "T-9")
        s = db.query(m.Setting).filter_by(id="singleton").first()
        s.pa_service_token, s.pa_tenant_id = "db-tok  ", " T-2"
        db.commit()
        conn = pa.resolve_conn(db)
        assert (conn.token, conn.tenant_id) == ("db-tok", "T-2")
    finally:
        db.close()


# --- the portal admin's session at PhishAwareness (Phase 6a-2) ------------------
BASE = "https://pa.example"
PAS = "pas_" + "s" * 43


class _Answer:
    """An httpx response: JSON (or not) and a status."""

    def __init__(self, status_code, body=None, json_ok=True):
        self.status_code, self._body, self._json_ok = status_code, body, json_ok

    def json(self):
        if not self._json_ok:
            raise ValueError("not JSON")
        return self._body


def test_the_admins_address_and_browser_go_with_the_portals_proof(monkeypatch):
    """Review S5: /auth/verify learns where the ADMIN signs in from - with
    this portal's service token and organisation, which the backend checks."""
    sent = {}

    def fake_post(url, data=None, headers=None, timeout=None, verify=None):
        sent.update(headers or {})
        return _Answer(200, {"role": "org_admin", "user_id": "U-1", "session_token": PAS})
    monkeypatch.setattr(httpx, "post", fake_post)
    service = pa.PAConn(BASE, "T-1", "svc-token")
    pa.login_verify(BASE, "a@acme.test", "pw", client_ip=" 198.51.100.7 ",
                    user_agent="Firefox/131 é" + "x" * 600, service=service)
    assert sent["X-Portal-Token"] == b"svc-token" and sent["X-Portal-Tenant"] == b"T-1"
    assert sent["X-Portal-Client-IP"] == "198.51.100.7"
    assert sent["X-Portal-Client-UA"] == ("Firefox/131 é" + "x" * 499).encode("latin-1")


@pytest.mark.parametrize("service, ip", [
    (None, "198.51.100.7"),
    (pa.PAConn(BASE, "T-1", ""), "198.51.100.7"),          # no service token
    (pa.PAConn(BASE, "", "svc-token"), "198.51.100.7"),    # no organisation
    (pa.PAConn(BASE, "T-1", "svc-token"), "testclient"),   # not an address
    (pa.PAConn(BASE, "T-1", "svc-token"), None)])
def test_nothing_is_forwarded_without_proof_or_a_real_address(service, ip):
    assert pa.forwarded_client(service, ip, "Firefox") == {}


def test_a_browser_name_cut_at_a_space_can_still_be_sent():
    """Review PY-L2: the 512-character cut can end in a space - h11 refuses a
    header value with trailing whitespace, so that browser could never sign
    in as an administrator (503)."""
    import h11
    ua = "A" * 511 + " Firefox/131.0"
    headers = pa.forwarded_client(pa.PAConn(BASE, "T-1", "svc-token"), "198.51.100.7", ua)
    assert headers["X-Portal-Client-UA"] == b"A" * 511
    h11.Request(method="POST", target="/api/v1/auth/verify",
                headers=[("Host", "pa.test"), *headers.items()])     # no LocalProtocolError


def test_a_browser_name_outside_latin_1_is_still_sent(monkeypatch):
    headers = pa.forwarded_client(pa.PAConn(BASE, "T-1", "svc-token"), "198.51.100.7",
                                  "Browser \u4e2d")
    assert headers["X-Portal-Client-UA"] == b"Browser ?"


def test_the_portal_asks_with_the_sessions_own_token(monkeypatch):
    asked = {}

    def fake_get(url, headers=None, timeout=None, verify=None):
        asked.update(url=url, headers=headers)
        return _Answer(200, {"role": "operator", "tenant_id": "T-1", "email": "o@acme.test"})
    monkeypatch.setattr(httpx, "get", fake_get)
    assert pa.portal_session(BASE, PAS)["role"] == "operator"
    assert asked == {"url": f"{BASE}/api/v1/auth/portal-session",
                     "headers": {"Authorization": f"Bearer {PAS}"}}


def test_the_session_check_waits_only_a_few_seconds(monkeypatch):
    """Review CR-M3 / SEC-M1: an admin request waits for this answer - a
    PhishAwareness that never answers must not hold it for 10 s."""
    asked = {}

    def fake_get(url, headers=None, timeout=None, verify=None):
        asked["timeout"] = timeout
        return _Answer(200, {"role": "operator"})
    monkeypatch.setattr(httpx, "get", fake_get)
    pa.portal_session(BASE, PAS)
    assert asked["timeout"] is not None and 0 < asked["timeout"] <= 3


@pytest.mark.parametrize("answer, code, where", [
    (_Answer(401, {"detail": "x", "code": "idle"}), "idle", None),
    (_Answer(401, {"code": "signed_in_elsewhere", "where": {"browser": "Edge"}}),
     "signed_in_elsewhere", {"browser": "Edge"}),
    (_Answer(401, {"code": 42, "where": "here"}), "signed_out", None),
    (_Answer(401, ["not", "an", "object"]), "signed_out", None),
    (_Answer(401, json_ok=False), "signed_out", None)])
def test_an_ended_session_says_why(monkeypatch, answer, code, where):
    monkeypatch.setattr(httpx, "get", lambda *a, **k: answer)
    with pytest.raises(pa.PASessionEnded) as ended:
        pa.portal_session(BASE, PAS)
    assert (ended.value.code, ended.value.where) == (code, where)


@pytest.mark.parametrize("answer", [
    _Answer(503, {"detail": "busy"}), _Answer(500), _Answer(200, json_ok=False),
    _Answer(200, {"no": "role"}), _Answer(200, ["a", "list"])])
def test_no_usable_answer_is_unavailable(monkeypatch, answer):
    monkeypatch.setattr(httpx, "get", lambda *a, **k: answer)
    with pytest.raises(pa.PAUnavailable):
        pa.portal_session(BASE, PAS)


def test_no_answer_is_unavailable_and_the_token_is_never_logged(monkeypatch, caplog):
    def refuse(url, headers=None, timeout=None, verify=None):
        raise httpx.ConnectError(f"refused while sending {headers}")
    monkeypatch.setattr(httpx, "get", refuse)
    with caplog.at_level("DEBUG"), pytest.raises(pa.PAUnavailable) as caught:
        pa.portal_session(BASE, PAS)
    assert PAS not in caplog.text and PAS not in str(caught.value)
    assert caught.value.__cause__ is None and caught.value.__suppress_context__


def test_the_portal_signs_its_admin_out_at_phishawareness(monkeypatch):
    asked = {}

    def fake_post(url, data=None, headers=None, timeout=None, verify=None):
        asked.update(url=url, headers=headers)
        return _Answer(200, {"status": "logged_out"})
    monkeypatch.setattr(httpx, "post", fake_post)
    assert pa.portal_logout(BASE, PAS) is None
    assert asked == {"url": f"{BASE}/api/v1/auth/portal-session/logout",
                     "headers": {"Authorization": f"Bearer {PAS}"}}


@pytest.mark.parametrize("status", [500, 503])
def test_a_sign_out_phishawareness_refused_is_logged_with_its_status(monkeypatch, status):
    """Review CR-L4: an error answer was logged as "no answer: HTTP 500"."""
    monkeypatch.setattr(httpx, "post", lambda *a, **k: _Answer(status))
    with pytest.raises(pa.PAUnavailable) as caught:
        pa.portal_logout(BASE, PAS)
    assert caught.value.status == status and pa.describe(caught.value) == f"HTTP {status}"


@pytest.mark.parametrize("trouble", ["busy", "no answer"])
def test_a_sign_out_phishawareness_did_not_hear_is_reported(monkeypatch, trouble):
    def fake_post(url, data=None, headers=None, timeout=None, verify=None):
        if trouble == "no answer":
            raise httpx.ConnectError(f"refused {headers}")
        return _Answer(503)
    monkeypatch.setattr(httpx, "post", fake_post)
    with pytest.raises(pa.PAUnavailable) as caught:
        pa.portal_logout(BASE, PAS)
    assert PAS not in str(caught.value)


# --- Phase 9b, chat 65 (the Python review's S2): may PhishAwareness have done what a failed call asked? -----
# Its floor write stores the floor before it recomputes the whole organisation (routes_portal.py: the commit,
# then the scores), so a write whose answer is lost may be stored all the same - the portal then says so
# (remediation: "may have been stored - the next sync looks"), never "not pushed".
FLOOR_WRITE = "/api/v1/tenants/T-1/portal/employees/e-1/risk-floor"


def _failed_call(monkeypatch, outcome) -> pa.PAError:
    """The floor write through _req, PhishAwareness's network faked: `outcome` is what httpx raises, or the
    answer it gives. The PAError it ends in."""
    def request(method, url, headers=None, **kw):
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome
    monkeypatch.setattr(httpx, "request", request)
    with pytest.raises(pa.PAError) as caught:
        pa._req(pa.PAConn("https://pa.example", "T-1", "tok"), "POST", FLOOR_WRITE, json={"value": 60.0})
    return caught.value


@pytest.mark.parametrize("failure,done", [
    # the request went out whole and no usable answer came back: it may have been done
    (httpx.ReadTimeout("timed out"), True),
    (httpx.ReadError("[Errno 104] Connection reset by peer"), True),
    (httpx.RemoteProtocolError("Server disconnected without sending a response."), True),
    (httpx.DecodingError("Error -3 while decompressing data"), True),
    (httpx.CloseError("connection closed"), True),
    # nothing reached PhishAwareness whole - no connection, a request httpx could not send, a write cut short:
    # not done (it reads the whole request before its route runs)
    (httpx.ConnectError("[Errno 111] Connection refused"), False),
    (httpx.ConnectTimeout("timed out"), False),
    (httpx.PoolTimeout("timed out"), False),
    (httpx.ProxyError("407 Proxy Authentication Required"), False),
    (httpx.UnsupportedProtocol("Request URL has an unsupported protocol 'ftp://'."), False),
    (httpx.LocalProtocolError("Illegal header value b'tok '"), False),
    (httpx.WriteError("[Errno 32] Broken pipe"), False),
    (httpx.WriteTimeout("timed out"), False),
    (httpx.InvalidURL("Invalid non-printable ASCII character in URL"), False),       # not an httpx.HTTPError
    (TypeError("Object of type set is not JSON serializable"), False),               # the request never built
])
def test_a_call_whose_answer_was_lost_may_have_been_done(monkeypatch, failure, done):
    """A call that got no answer (kind "network") may have been done only when httpx failed after the
    request went out whole (PAError.sent)."""
    caught = _failed_call(monkeypatch, failure)
    assert (caught.kind, caught.sent, pa.may_have_been_done(caught)) == ("network", done, done)


@pytest.mark.parametrize("status,done", [
    # a server's failure - the route's own after its commit (its 500), a gateway's while PhishAwareness works
    # on or after it broke off (502, 504; a 503 after an upstream reset): it may have been done
    (500, True), (502, True), (503, True), (504, True),
    # its refusal - the token, the person, the value, too many calls - before anything was done: not done
    (400, False), (401, False), (404, False), (422, False), (429, False),
])
def test_an_error_answer_may_have_been_done_only_when_the_server_failed(monkeypatch, status, done):
    caught = _failed_call(monkeypatch, _FakeResponse(status, {"detail": "said"}))
    assert (caught.kind, caught.status, pa.may_have_been_done(caught)) == ("http", status, done)


def test_a_2xx_that_is_not_its_answer_may_have_been_done(monkeypatch):
    """A 2xx that is not JSON - from PhishAwareness it did the write - and one record that is not one (the
    floor write's own check, _record): may have been done. A call never made - no token or organisation: not
    done."""
    page = _FakeResponse(200, None, text="<html>login</html>")
    page.content = b"<html>login</html>"
    page.json = lambda: (_ for _ in ()).throw(ValueError("not JSON"))
    caught = _failed_call(monkeypatch, page)
    assert (caught.kind, pa.may_have_been_done(caught)) == ("answer", True)
    monkeypatch.setattr(httpx, "request", lambda *a, **k: _FakeResponse(200, {"status": "ok"}))
    with pytest.raises(pa.PAError) as caught:
        pa.set_risk_floor(pa.PAConn("https://pa.example", "T-1", "tok"), "e-1", 60.0)
    assert (caught.value.kind, pa.may_have_been_done(caught.value)) == ("answer", True)
    with pytest.raises(pa.PAError) as caught:
        pa._req(pa.PAConn("https://pa.example", "", ""), "POST", FLOOR_WRITE, json={"value": 60.0})
    assert (caught.value.kind, pa.may_have_been_done(caught.value)) == ("not_configured", False)
