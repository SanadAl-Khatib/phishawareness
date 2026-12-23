"""
Regression tests for directory-connection isolation (finding N3, the
directory-sync twin of audit C4).

Entra and LDAP filled any field a tenant had not set from the server-wide
env values: a tenant that set only its own LDAP URI had the operator's bind
password sent there, and on an install with several organisations every
tenant without its own connection could import the operator's directory.
"""
import os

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

from app.config import settings  # noqa: E402
from app.db import models as m  # noqa: E402
from app.db.base import Base, init_db  # noqa: E402
from app.integrations import entra, ldap_dir  # noqa: E402
from app.main import app  # noqa: E402
from app.tests.accounts import login, make_user, seed_headers  # noqa: E402

SERVER_LDAP = dict(LDAP_URI="ldaps://dc1.corp.local", LDAP_BIND_DN="cn=svc,dc=corp",
                   LDAP_BIND_PASSWORD="operator-ldap-pw", LDAP_BASE_DN="dc=corp")
SERVER_ENTRA = dict(ENTRA_TENANT_ID="operator-directory", ENTRA_CLIENT_ID="operator-app",
                    ENTRA_CLIENT_SECRET="operator-entra-secret")


@pytest.fixture(autouse=True)
def server_wide_directories(monkeypatch):
    for k, v in {**SERVER_LDAP, **SERVER_ENTRA}.items():
        monkeypatch.setattr(settings, k, v)
    monkeypatch.setattr(settings, "INTEGRATION_HOST_ALLOWLIST", ".tenant.example")


def _install(*tenants):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool, future=True)
    Base.metadata.create_all(engine)
    s = Session(engine)
    s.add_all(tenants)
    s.flush()
    return s


def test_a_lone_tenant_may_use_the_server_directories():
    t = m.Tenant(name="Only org")
    _install(t)
    assert ldap_dir.connection(t).bind_password == "operator-ldap-pw"
    assert ldap_dir.connection(t).source == "server"
    assert entra.connection(t).client_secret == "operator-entra-secret"


def test_with_several_tenants_the_server_directories_are_refused():
    a, b = m.Tenant(name="A"), m.Tenant(name="B")
    _install(a, b)
    for c in (ldap_dir.connection(a), entra.connection(a)):
        assert c.source is None and "more than one organisation" in c.problem
    assert ldap_dir.connection(a).bind_password == ""
    assert entra.connection(a).client_secret == ""


def test_own_settings_are_never_completed_from_the_server():
    t = m.Tenant(name="Only org", ldap_uri="ldap://dc.tenant.example",
                 entra_tenant_id="their-directory")
    _install(t)
    ldap = ldap_dir.connection(t)
    assert ldap.bind_password == "" and "bind password" in ldap.problem
    ent = entra.connection(t)
    assert ent.client_secret == "" and "client secret" in ent.problem


def test_complete_own_settings_are_used():
    a = m.Tenant(name="A", ldap_uri="ldap://dc.tenant.example", ldap_bind_dn="cn=a",
                 ldap_bind_password="a-pw", ldap_base_dn="dc=a",
                 entra_tenant_id="a-dir", entra_client_id="a-app", entra_client_secret="a-sec")
    _install(a, m.Tenant(name="B"))
    ldap = ldap_dir.connection(a)
    assert (ldap.uri, ldap.bind_password, ldap.source) == ("ldap://dc.tenant.example", "a-pw", "tenant")
    assert ldap.user_filter == ldap_dir.DEFAULT_USER_FILTER
    assert entra.connection(a)[:3] == ("a-dir", "a-app", "a-sec")


def test_refused_connections_never_reach_the_directory(monkeypatch):
    a, b = m.Tenant(name="A"), m.Tenant(name="B")
    _install(a, b)
    monkeypatch.setattr(ldap_dir, "_entries", lambda *a, **k: pytest.fail("LDAP was called"))
    monkeypatch.setattr(entra, "_token", lambda *a, **k: pytest.fail("Entra was called"))
    with pytest.raises(ldap_dir.LdapError, match="more than one organisation"):
        ldap_dir.fetch_users(a)
    with pytest.raises(entra.EntraError, match="more than one organisation"):
        entra.fetch_users(a)


# --- the API ---------------------------------------------------------------
@pytest.fixture(scope="module")
def client():
    init_db()
    return TestClient(app)


def _admin(client):
    body = client.post("/api/v1/seed/synthetic", headers=seed_headers(),
                       json={"n_employees": 4, "n_campaigns": 1, "seed": 21}).json()
    u = make_user(body["tenant_id"], "org_admin")
    tok = login(client, u)
    return body["tenant_id"], {"Authorization": f"Bearer {tok}"}


def test_status_does_not_show_another_organisations_directory(client):
    _admin(client)
    tid, h = _admin(client)
    mg = f"/api/v1/tenants/{tid}/manage/integration"
    ldap = client.get(f"{mg}/ldap/status", headers=h).json()
    assert ldap["ldap_uri"] == "" and ldap["bind_password_set"] is False
    assert "more than one organisation" in ldap["error"]
    ent = client.get(f"{mg}/entra/status", headers=h).json()
    assert ent["entra_tenant_id"] == "" and ent["client_secret_set"] is False
    assert "more than one organisation" in ent["error"]


# --- review follow-ups: the LDAP connection itself --------------------------
def _fake_ldap3(monkeypatch, last_result):
    import ssl
    import sys
    import types
    made = {}

    class Tls:
        def __init__(self, **kw):
            made["tls"] = kw

    class Server:
        def __init__(self, uri, **kw):
            made["server"] = kw

    class Connection:
        def __init__(self, server, **kw):
            made["connection"] = kw
            self.result, self.socket = {"result": 0}, None
            self.extend = types.SimpleNamespace(
                standard=types.SimpleNamespace(paged_search=self._search))

        def _search(self, **kw):
            yield {"type": "searchResEntry", "attributes": {"mail": ["a@corp.local"]}}
            self.result = last_result          # what the server said about the next page

        def open(self):
            pass

        def bind(self):
            return True

        def unbind(self):
            pass

    monkeypatch.setitem(sys.modules, "ldap3", types.SimpleNamespace(
        Tls=Tls, Server=Server, Connection=Connection, NONE="NONE", AUTO_BIND_NONE="NONE"))
    return made, ssl


def test_a_failed_ldap_page_is_an_error_not_a_short_list(monkeypatch):
    # a short list would mark everyone missing from it as departed (M6)
    _fake_ldap3(monkeypatch, {"result": 3, "description": "timeLimitExceeded"})
    with pytest.raises(ldap_dir.LdapError, match="timeLimitExceeded"):
        ldap_dir._entries("ldaps://dc.tenant.example", "cn=a", "pw", "dc=a", "(f)")


def test_ldap_never_follows_referrals_and_checks_certificates(monkeypatch):
    made, ssl = _fake_ldap3(monkeypatch, {"result": 0})
    assert len(ldap_dir._entries("ldaps://dc.tenant.example", "cn=a", "pw", "dc=a", "(f)")) == 1
    assert made["connection"]["auto_referrals"] is False     # bind password stays here
    assert made["tls"]["validate"] == ssl.CERT_REQUIRED
    ldap_dir._entries("ldaps://127.0.0.1:636", "cn=a", "pw", "dc=a", "(f)")
    assert made["tls"]["validate"] == ssl.CERT_NONE          # loopback, like GoPhish


def test_a_saved_filter_applies_to_the_server_connection_too():
    t = m.Tenant(name="Only org", ldap_user_filter="(department=Sales)")
    _install(t)
    c = ldap_dir.connection(t)
    assert c.source == "server" and c.user_filter == "(department=Sales)"



def test_ldap_tls_follows_the_ldap_settings(monkeypatch):
    # on-prem AD usually has its own company CA (review follow-up)
    made, ssl = _fake_ldap3(monkeypatch, {"result": 0})
    monkeypatch.setattr(settings, "LDAP_CA_FILE", "/etc/ssl/corp-ca.pem")
    ldap_dir._entries("ldaps://dc.tenant.example", "cn=a", "pw", "dc=a", "(f)")
    assert made["tls"]["ca_certs_file"] == "/etc/ssl/corp-ca.pem"
    monkeypatch.setattr(settings, "LDAP_VERIFY_TLS", False)
    ldap_dir._entries("ldaps://dc.tenant.example", "cn=a", "pw", "dc=a", "(f)")
    assert made["tls"]["validate"] == ssl.CERT_NONE
