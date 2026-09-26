"""
Regression tests for GoPhish tenant isolation (audit finding C4).

resolve_conn filled whatever part of a tenant's GoPhish connection the tenant
had not set from the server-wide GOPHISH_API_URL / GOPHISH_API_KEY. On an
install hosting several organisations that gave every tenant without its own
key the same GoPhish account, so tenant A could list, sync, complete and
delete tenant B's campaigns - and a sync copied B's recipients into A's
roster. A tenant that typed only a URL had the server-wide key sent there.
Complete/delete also acted on any GoPhish id, linked to the tenant or not.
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
from app.integrations import gophish_admin as gpa  # noqa: E402
from app.integrations import gophish_sync as gp  # noqa: E402
from app.main import app  # noqa: E402

SERVER_URL = "https://gophish.internal:3333"
SERVER_KEY = "server-wide-key"


@pytest.fixture(autouse=True)
def server_wide_gophish(monkeypatch):
    monkeypatch.setattr(settings, "GOPHISH_API_URL", SERVER_URL)
    monkeypatch.setattr(settings, "GOPHISH_API_KEY", SERVER_KEY)
    monkeypatch.setattr(settings, "GOPHISH_VERIFY_TLS", True)
    monkeypatch.setattr(settings, "INTEGRATION_HOST_ALLOWLIST", "b.example")


# --- which connection a tenant gets --------------------------------------
def _install(*tenants):
    """A fresh installation holding exactly these tenants."""
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool, future=True)
    Base.metadata.create_all(engine)
    s = Session(engine)
    s.add_all(tenants)
    s.flush()
    return s


def test_a_lone_tenant_may_use_the_server_wide_connection():
    t = m.Tenant(name="Only org")
    _install(t)
    assert gp.resolve_conn(t) == (SERVER_URL, SERVER_KEY, True)
    assert gp.connection(t).source == "server"


def test_with_several_tenants_the_server_wide_key_is_refused():
    a, b = m.Tenant(name="A"), m.Tenant(name="B")
    _install(a, b)
    with pytest.raises(gp.GoPhishNotConfigured, match="more than one organisation"):
        gp.resolve_conn(a)
    c = gp.connection(a)
    assert c.source is None and c.base_url == "" and c.api_key == ""


def test_an_own_key_works_on_any_install_and_defaults_to_the_server_url():
    # one GoPhish can host several organisations, one GoPhish user each
    a = m.Tenant(name="A", gophish_api_key="a-key")
    b = m.Tenant(name="B", gophish_api_key="b-key", gophish_base_url="https://b.example/")
    _install(a, b)
    assert gp.resolve_conn(a)[:2] == (SERVER_URL, "a-key")
    assert gp.resolve_conn(b)[:2] == ("https://b.example", "b-key")
    assert gp.connection(a).source == "tenant"


def test_the_server_wide_key_never_goes_to_a_url_the_tenant_typed():
    t = m.Tenant(name="Only org", gophish_base_url="https://elsewhere.example")
    _install(t)
    with pytest.raises(gp.GoPhishNotConfigured, match="API key"):
        gp.resolve_conn(t)
    t.gophish_base_url = SERVER_URL + "/"        # the server-wide URL itself is fine
    assert gp.resolve_conn(t)[:2] == (SERVER_URL, SERVER_KEY)


def test_no_key_anywhere_is_not_configured(monkeypatch):
    monkeypatch.setattr(settings, "GOPHISH_API_KEY", "")
    t = m.Tenant(name="Only org")
    _install(t)
    with pytest.raises(gp.GoPhishNotConfigured):
        gp.resolve_conn(t)


def test_a_refusal_cannot_confirm_a_guess_at_the_server_url():
    right = m.Tenant(name="A", gophish_base_url=SERVER_URL)
    wrong = m.Tenant(name="B", gophish_base_url="https://guess.example")
    _install(right, wrong)
    assert gp.connection(right).problem == gp.connection(wrong).problem == gp.SHARED_REFUSED
    assert gp.connection(wrong).base_url == "https://guess.example"   # only what it typed


@pytest.mark.parametrize("typed", [
    SERVER_URL + "@evil.example", "HTTPS://GOPHISH.INTERNAL:3333", SERVER_URL + " ",
    "https://gophish.internal:3334"])
def test_url_tricks_never_get_the_server_key(typed):
    t = m.Tenant(name="Only org", gophish_base_url=typed)
    _install(t)
    with pytest.raises(gp.GoPhishNotConfigured):
        gp.resolve_conn(t)


def test_only_a_tenant_row_of_this_install_gets_the_server_key():
    init_db()                    # a detached tenant is checked against the app database
    _install(m.Tenant(name="The one"))
    with pytest.raises(gp.GoPhishNotConfigured):
        gp.resolve_conn(m.Tenant(name="Not in any database"))


def test_no_server_url_is_not_configured(monkeypatch):
    monkeypatch.setattr(settings, "GOPHISH_API_URL", "")
    t = m.Tenant(name="Only org")
    _install(t)
    with pytest.raises(gp.GoPhishNotConfigured):
        gp.resolve_conn(t)


def test_over_the_server_key_a_tenant_may_only_tighten_tls(monkeypatch):
    t = m.Tenant(name="Only org", gophish_verify_tls=False)
    _install(t)
    assert gp.resolve_conn(t)[2] is True          # the operator's policy stands
    monkeypatch.setattr(settings, "GOPHISH_VERIFY_TLS", False)
    t.gophish_verify_tls = True
    assert gp.resolve_conn(t)[2] is True          # stricter is fine
    t.gophish_verify_tls = None
    assert gp.resolve_conn(t)[2] is False


# --- the API ---------------------------------------------------------------
@pytest.fixture(scope="module")
def client():
    init_db()
    return TestClient(app)


def _org(client, key=None):
    """A seeded tenant -> (tenant id, org_admin headers, operator headers)."""
    body = client.post("/api/v1/seed/synthetic",
                       json={"n_employees": 6, "n_campaigns": 1, "seed": 5}).json()
    tid = body["tenant_id"]

    def login(role):
        u = next(u for u in body["demo_users"] if u["role"] == role)
        tok = client.post("/api/v1/auth/login", data={
            "username": u["email"], "password": u["password"]}).json()["access_token"]
        return {"Authorization": f"Bearer {tok}"}

    if key:
        with Session(base.engine) as s:
            s.get(m.Tenant, tid).gophish_api_key = key
            s.commit()
    return tid, login("org_admin"), login("operator")


@pytest.fixture
def gophish(monkeypatch):
    """Fake GoPhish REST API; records (api key, method, path) of every call."""
    calls = []

    def fake(base_url, key, method, path, body=None, verify=True):
        calls.append((key, method, path))
        if path == "/api/templates/":
            return [{"id": 1, "name": "Password reset"}]
        if method == "GET" and path.endswith("/"):         # the other pickers
            return []
        if method == "POST" and path == "/api/campaigns/":
            return {"id": 4242, "status": "In progress", "results": []}
        return {"success": True}

    def fake_get(base_url, key, path, verify):
        calls.append((key, "GET", path))
        return []

    monkeypatch.setattr(gpa, "_request", fake)
    monkeypatch.setattr(gp, "_get", fake_get)
    return calls


def _m(tid):
    return f"/api/v1/tenants/{tid}/manage/integration/gophish"


def test_a_tenant_without_its_own_key_cannot_reach_the_shared_gophish(client, gophish):
    _org(client)
    tid, admin, op = _org(client)
    linked = client.post(f"/api/v1/tenants/{tid}/manage/campaigns", headers=admin, json={
        "name": "Linked", "tier": 2, "attack_vector": "credential_harvest",
        "status": "running", "external_ref": "77"})
    assert linked.status_code == 201, linked.text
    launch = {"name": "L", "template": "T", "page": "P", "smtp": "S", "group": "G",
              "url": "https://x.test", "authorized": True}
    for method, path, body in (
            ("get", "/templates", None), ("get", "/pages", None), ("get", "/smtp", None),
            ("get", "/groups", None), ("get", "/campaigns", None), ("post", "/sync", None),
            ("post", "/groups/from-roster", {"name": "All"}),
            ("post", "/campaigns/launch", launch),
            ("post", "/campaigns/77/complete", None), ("delete", "/campaigns/77", None)):
        kw = {"json": body} if body is not None else {}
        r = getattr(client, method)(_m(tid) + path, headers=admin, **kw)
        assert r.status_code == 409, (path, r.text)
        assert "more than one organisation" in r.json()["detail"]
    assert gophish == []                          # GoPhish was never contacted


def test_status_reports_the_refusal_without_revealing_the_server_url(client, gophish):
    _org(client)
    tid, admin, _ = _org(client)
    st = client.get(_m(tid) + "/status", headers=admin).json()
    assert st["configured"] is False and st["reachable"] is False
    assert st["source"] is None and st["base_url"] == ""
    assert st["api_key_set"] is False             # the server-wide key is not this tenant's
    assert "more than one organisation" in st["error"]


def test_an_own_key_is_used_and_reported(client, gophish):
    _org(client)
    tid, admin, op = _org(client, key="tenant-key")
    assert client.get(_m(tid) + "/templates", headers=op).status_code == 200
    assert gophish[-1][0] == "tenant-key"
    st = client.get(_m(tid) + "/status", headers=admin).json()
    assert st["source"] == "tenant" and st["api_key_set"] is True
    assert st["base_url"] == SERVER_URL


def test_complete_and_delete_only_touch_campaigns_linked_to_the_tenant(client, gophish):
    a, a_admin, a_op = _org(client, key="a-key")
    b, b_admin, b_op = _org(client, key="b-key")
    r = client.post(_m(a) + "/campaigns/launch", headers=a_op, json={
        "name": "Q1", "template": "T", "page": "P", "smtp": "S", "group": "G",
        "url": "https://x.test", "tier": 2, "attack_vector": "credential_harvest",
        "authorized": True})
    assert r.status_code == 200, r.text
    local_id = r.json()["local_campaign_id"]
    gophish.clear()

    # B never linked GoPhish campaign 4242: refused before GoPhish is asked
    assert client.post(_m(b) + "/campaigns/4242/complete", headers=b_op).status_code == 404
    assert client.delete(_m(b) + "/campaigns/4242", headers=b_admin).status_code == 404
    # nor an id nobody linked, nor something that is not a GoPhish id at all
    assert client.post(_m(a) + "/campaigns/999/complete", headers=a_op).status_code == 404
    assert client.post(_m(a) + "/campaigns/42a/complete", headers=a_op).status_code == 404
    assert gophish == []

    assert client.post(_m(a) + "/campaigns/4242/complete", headers=a_op).status_code == 200
    assert client.delete(_m(a) + "/campaigns/4242", headers=a_admin).status_code == 200
    assert [(k, p) for k, _, p in gophish] == [
        ("a-key", "/api/campaigns/4242/complete"), ("a-key", "/api/campaigns/4242")]

    with Session(base.engine) as s:
        audits = {r.action: r.detail for r in s.query(m.AuditLog).filter_by(tenant_id=a)}
    assert audits["gophish_complete_campaign"]["campaign_id"] == local_id
    assert audits["gophish_delete_campaign"]["campaign_id"] == local_id


# --- manual links (C4 follow-up) --------------------------------------------
def _link_all_ways(client, tid, admin, ref):
    """Link a campaign to GoPhish id `ref` by create, by PATCH and by the
    legacy link endpoint -> the three status codes."""
    mg = f"/api/v1/tenants/{tid}/manage/campaigns"
    new = client.post(mg, headers=admin, json={
        "name": f"C{ref}", "tier": 2, "attack_vector": "credential_harvest",
        "status": "running", "external_ref": ref})
    local = client.post(mg, headers=admin, json={
        "name": f"L{ref}", "tier": 2, "attack_vector": "credential_harvest",
        "status": "draft"}).json()
    patched = client.patch(f"{mg}/{local['id']}", headers=admin, json={"external_ref": ref})
    legacy = client.post(f"/api/v1/tenants/{tid}/campaigns/{local['id']}/link",
                         headers=admin, json={"external_ref": ref})
    return new.status_code, patched.status_code, legacy.status_code


def test_a_manual_link_must_name_a_campaign_the_tenants_gophish_can_see(client, monkeypatch):
    seen = []

    def fake(base_url, key, method, path, body=None, verify=True):
        seen.append(path)
        if path == "/api/campaigns/4242/summary":
            return {"id": 4242}
        raise gp.GoPhishError("GoPhish API error 404: Campaign not found", status=404)
    monkeypatch.setattr(gpa, "_request", fake)
    _org(client)
    tid, admin, _ = _org(client, key="own-key")
    assert _link_all_ways(client, tid, admin, "9999") == (422, 422, 422)
    assert _link_all_ways(client, tid, admin, "4242") == (201, 200, 200)
    assert _link_all_ways(client, tid, admin, "42a") == (422, 422, 422)
    assert set(seen) <= {"/api/campaigns/9999/summary", "/api/campaigns/4242/summary"}


def test_in_production_a_shared_install_needs_a_connection_to_link(client, monkeypatch):
    monkeypatch.setattr(gpa, "_request", lambda *a, **k: pytest.fail("GoPhish was called"))
    _org(client)
    tid, admin, _ = _org(client)
    monkeypatch.setattr(settings, "ENV", "production")
    assert _link_all_ways(client, tid, admin, "5151") == (409, 409, 409)
    monkeypatch.setattr(settings, "ENV", "development")     # dev and demos keep linking
    assert _link_all_ways(client, tid, admin, "5152") == (201, 200, 200)


# --- L4: the password-capture check must not vanish silently ----------------
def test_a_launch_says_when_it_could_not_check_the_landing_page(client, monkeypatch):
    def fake(base_url, key, method, path, body=None, verify=True):
        if path == "/api/pages/":
            raise gp.GoPhishError("GoPhish API error 500: boom", status=500)
        return {"id": 7070, "status": "In progress", "results": []}
    monkeypatch.setattr(gpa, "_request", fake)
    tid, _, op = _org(client, key="k")
    r = client.post(_m(tid) + "/campaigns/launch", headers=op, json={
        "name": "Q2", "template": "T", "page": "P", "smtp": "S", "group": "G",
        "url": "https://x.test", "authorized": True})
    assert r.status_code == 200, r.text
    assert "could not check" in r.json()["warning"].lower()
