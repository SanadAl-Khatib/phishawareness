"""
Regression tests for outbound calls to operator-configured services
(audit findings H8, M3).

H8: a tenant admin could point the GoPhish base URL (or the LDAP URI) at any
host and read back up to 300 bytes of the response - a server-side request
forgery probe into the operator's network. urllib also followed redirects,
re-sending the API key to wherever a server bounced it.
M3: GoPhish TLS verification was off by default, even for remote hosts.
"""
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import app.db.base as base
base.engine = create_engine(
    "sqlite://", connect_args={"check_same_thread": False},
    poolclass=StaticPool, future=True)
base.SessionLocal.configure(bind=base.engine)

from app.main import app  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import models as m  # noqa: E402
from app.db.base import init_db  # noqa: E402
from app.integrations import gophish_admin as gpa  # noqa: E402
from app.integrations import gophish_sync as gp  # noqa: E402
from app.integrations import ldap_dir  # noqa: E402
from app.integrations import outbound  # noqa: E402


@pytest.fixture(autouse=True)
def install(monkeypatch):
    monkeypatch.setattr(settings, "GOPHISH_API_URL", "https://gophish.internal:3333")
    monkeypatch.setattr(settings, "LDAP_URI", "ldaps://dc1.corp.local:636")
    monkeypatch.setattr(settings, "INTEGRATION_HOST_ALLOWLIST", "gp.partner.example,.corp.example")
    monkeypatch.setattr(settings, "GOPHISH_VERIFY_TLS", None)
    monkeypatch.setattr(outbound, "_addresses", lambda host: set())   # no DNS in tests


# --- which hosts may be called ---------------------------------------------
@pytest.mark.parametrize("url", [
    "https://127.0.0.1:3333", "https://localhost:3333", "http://[::1]:3333",
    "https://gophish.internal:3333",              # the server's own GoPhish
    "ldaps://dc1.corp.local:636",                 # the server's own LDAP
    "https://gp.partner.example", "https://GP.Partner.Example:8443",
    "https://gophish.eu.corp.example", "ldap://dc.corp.example"])
def test_allowed_hosts(url):
    assert outbound.check_url(url) == url


@pytest.mark.parametrize("url", [
    "https://169.254.169.254/latest/meta-data", "http://10.0.0.5:8080",
    "https://evil.example", "https://gophish.internal:3333@evil.example",
    "https://corp.example.evil.example", "https://xcorp.example", "file:///etc/passwd",
    "https://"])
def test_refused_hosts(url):
    with pytest.raises(outbound.HostNotAllowed):
        outbound.check_url(url)


def test_a_star_allows_public_hosts_only(monkeypatch):
    import ipaddress
    monkeypatch.setattr(settings, "INTEGRATION_HOST_ALLOWLIST", "*")
    public = {ipaddress.ip_address("93.184.216.34")}
    monkeypatch.setattr(outbound, "_addresses", lambda host: public)
    assert outbound.check_url("https://anything.example")
    assert outbound.check_url("https://8.8.8.8")
    for url in ("https://10.0.0.5", "https://169.254.169.254", "https://[fe80::1]"):
        with pytest.raises(outbound.HostNotAllowed):
            outbound.check_url(url)
    monkeypatch.setattr(outbound, "_addresses",
                        lambda host: {ipaddress.ip_address("10.1.2.3")})
    with pytest.raises(outbound.HostNotAllowed):           # a name for a private address
        outbound.check_url("https://inside.example")


def test_a_suffix_zone_cannot_point_at_cloud_metadata(monkeypatch):
    import ipaddress
    monkeypatch.setattr(outbound, "_addresses",
                        lambda host: {ipaddress.ip_address("169.254.169.254")})
    with pytest.raises(outbound.HostNotAllowed):
        outbound.check_url("https://meta.corp.example")
    monkeypatch.setattr(settings, "INTEGRATION_HOST_ALLOWLIST", "169.254.169.254")
    assert outbound.check_url("http://169.254.169.254")     # only if listed exactly


def test_configured_urls_allow_their_own_port_only():
    assert outbound.check_url("https://gophish.internal:3333")
    with pytest.raises(outbound.HostNotAllowed):
        outbound.check_url("http://gophish.internal:6379")


def test_on_a_shared_install_loopback_is_the_configured_url_only(monkeypatch):
    from sqlalchemy.orm import Session as S
    from app.db.base import Base
    monkeypatch.setattr(settings, "GOPHISH_API_URL", "https://127.0.0.1:3333")
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False},
                        poolclass=StaticPool, future=True)
    Base.metadata.create_all(eng)
    s = S(eng)
    a, b = m.Tenant(name="A"), m.Tenant(name="B")
    s.add_all([a, b])
    s.flush()
    assert outbound.check_url("https://127.0.0.1:3333", tenant=a)
    for url in ("http://127.0.0.1:6379", "http://localhost:8000"):
        with pytest.raises(outbound.HostNotAllowed):          # no port scans of the server
            outbound.check_url(url, tenant=a)
    import ipaddress
    monkeypatch.setattr(outbound, "_addresses", lambda host: {ipaddress.ip_address("127.0.0.1")})
    with pytest.raises(outbound.HostNotAllowed):          # nor through a name in a zone
        outbound.check_url("http://sneaky.corp.example:6379", tenant=a)
    s.delete(b)
    s.flush()
    assert outbound.check_url("http://127.0.0.1:6379", tenant=a)   # sole tenant


# --- TLS verification default (M3) -----------------------------------------
@pytest.mark.parametrize("url,verify", [
    ("https://127.0.0.1:3333", False), ("https://localhost:3333", False),
    ("https://gp.partner.example", True), ("https://gophish.internal:3333", True)])
def test_tls_is_verified_by_default_except_on_loopback(url, verify):
    assert outbound.verify_tls_default(url) is verify


def test_an_explicit_server_setting_wins(monkeypatch):
    monkeypatch.setattr(settings, "GOPHISH_VERIFY_TLS", False)
    assert outbound.verify_tls_default("https://gp.partner.example") is False


# --- the wire: no redirects, no echoed bodies ------------------------------
class _Server:
    """A throwaway HTTP server on 127.0.0.1 answering from a handler table."""

    def __init__(self, handler):
        seen = self.seen = []

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.path, self.headers.get("Authorization")))
                handler(self)

            def log_message(self, *a):
                pass

        self.httpd = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()


def test_a_redirect_is_never_followed_with_the_api_key():
    target = _Server(lambda h: (h.send_response(200), h.end_headers(), h.wfile.write(b"[]")))

    def bounce(h):
        h.send_response(302)
        h.send_header("Location", target.url + "/stolen")
        h.end_headers()
    first = _Server(bounce)
    try:
        with pytest.raises(gp.GoPhishError, match="redirect"):
            gp._get(first.url, "secret-key", "/api/campaigns/", False)
        assert target.seen == []                   # the key never left for the new host
    finally:
        first.close()
        target.close()


def test_error_bodies_are_not_echoed():
    def fail(h):
        h.send_response(500)
        h.end_headers()
        h.wfile.write(json.dumps({"message": "Template not found", "success": False,
                                  "internal": "SECRET-INTERNAL-DATA"}).encode())
    srv = _Server(fail)

    def html(h):
        h.send_response(404)
        h.end_headers()
        h.wfile.write(b"<html>internal admin panel SECRET-INTERNAL-DATA</html>")
    other = _Server(html)
    try:
        with pytest.raises(gp.GoPhishError) as e:
            gpa._request(srv.url, "k", "GET", "/api/templates/", None, False)
        assert "Template not found" in str(e.value) and "SECRET" not in str(e.value)
        with pytest.raises(gp.GoPhishError) as e:
            gpa._request(other.url, "k", "GET", "/x", None, False)
        assert "SECRET" not in str(e.value) and "404" in str(e.value)
    finally:
        srv.close()
        other.close()


# --- the API ---------------------------------------------------------------
@pytest.fixture(scope="module")
def client():
    init_db()
    return TestClient(app)


def _admin(client):
    body = client.post("/api/v1/seed/synthetic",
                       json={"n_employees": 4, "n_campaigns": 1, "seed": 9}).json()
    u = next(u for u in body["demo_users"] if u["role"] == "org_admin")
    tok = client.post("/api/v1/auth/login", data={
        "username": u["email"], "password": u["password"]}).json()["access_token"]
    return body["tenant_id"], {"Authorization": f"Bearer {tok}"}


def test_config_refuses_a_host_off_the_allowlist(client, monkeypatch):
    monkeypatch.setattr(gp, "list_campaigns", lambda tenant: [])
    tid, h = _admin(client)
    mg = f"/api/v1/tenants/{tid}/manage/integration"
    r = client.post(f"{mg}/gophish/config", headers=h,
                    json={"base_url": "http://169.254.169.254", "api_key": "k"})
    assert r.status_code == 400 and "INTEGRATION_HOST_ALLOWLIST" in r.json()["detail"]
    r = client.post(f"{mg}/ldap/config", headers=h, json={"uri": "ldap://10.1.2.3"})
    assert r.status_code == 400 and "INTEGRATION_HOST_ALLOWLIST" in r.json()["detail"]
    assert client.post(f"{mg}/gophish/config", headers=h, json={
        "base_url": "https://gp.partner.example", "api_key": "k"}).status_code == 200


def test_a_stored_url_off_the_allowlist_is_never_called(client, monkeypatch):
    tid, h = _admin(client)
    with Session(base.engine) as s:                 # saved before the allowlist existed
        t = s.get(m.Tenant, tid)
        t.gophish_base_url, t.gophish_api_key = "http://169.254.169.254", "k"
        t.ldap_uri, t.ldap_bind_dn = "ldap://10.1.2.3", "cn=svc"
        t.ldap_bind_password, t.ldap_base_dn = "pw", "dc=x"
        s.commit()
    monkeypatch.setattr(gpa, "_request", lambda *a, **k: pytest.fail("GoPhish was called"))
    monkeypatch.setattr(ldap_dir, "_entries", lambda *a, **k: pytest.fail("LDAP was called"))
    mg = f"/api/v1/tenants/{tid}/manage/integration"
    r = client.get(f"{mg}/gophish/templates", headers=h)
    assert r.status_code == 409 and "INTEGRATION_HOST_ALLOWLIST" in r.json()["detail"]
    assert client.get(f"{mg}/ldap/preview", headers=h).status_code == 502
