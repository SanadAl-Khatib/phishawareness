"""
Regression tests for portal admin roles (audit finding H6).

The portal gave a PhishAwareness `operator` full portal administration:
the connection settings (the backend URL and the portal's service token),
the ticketing webhook and its auth header, and publishing policies and
training - things the backend itself reserves for organisation admins.
"""
import pytest

from app import pa_client as pa
from app.tests.conftest import auth

ADMIN = "/api/portal/admin"


def _token(client, monkeypatch, role):
    monkeypatch.setattr(pa, "login_verify", lambda base, email, password, verify=True: {
        "role": role, "tenant_id": "T1", "email": email, "access_token": "fake"})
    r = client.post(f"{ADMIN}/auth/login", json={"email": f"{role}@acme.test", "password": "x"})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


ORG_ADMIN_ONLY = [
    ("get", "/settings", None), ("put", "/settings", {"inperson_after_days": 30}),
    ("post", "/settings/test", None),
    ("get", "/ticket-config", None), ("put", "/ticket-config", {"enabled": False}),
    ("post", "/ticket-config/test", None),
    ("post", "/policies", {"title": "P", "body": "text"}),
    ("delete", "/policies/any-id", None),
    ("post", "/modules", {"key": "k", "title": "T", "content_html": "<p>x</p>",
                          "questions": []}),
    ("delete", "/modules/any-id", None),
]


@pytest.mark.parametrize("method,path,body", ORG_ADMIN_ONLY)
def test_an_operator_cannot_change_portal_configuration_or_content(
        client, fake_pa, monkeypatch, method, path, body):
    tok = _token(client, monkeypatch, "operator")
    kw = {"json": body} if body is not None else {}
    r = getattr(client, method)(ADMIN + path, headers=auth(tok), **kw)
    assert r.status_code == 403, (path, r.text)


def test_an_operator_can_still_run_remediation(client, fake_pa, monkeypatch):
    tok = _token(client, monkeypatch, "operator")
    for path in ("/overview", "/employees", "/tickets", "/policies", "/modules"):
        assert client.get(ADMIN + path, headers=auth(tok)).status_code == 200, path
    assert client.post(ADMIN + "/sync", headers=auth(tok)).status_code == 200


@pytest.mark.parametrize("role", ["org_admin", "super_admin"])
def test_organisation_admins_keep_full_access(client, fake_pa, monkeypatch, role):
    tok = _token(client, monkeypatch, role)
    assert client.get(ADMIN + "/settings", headers=auth(tok)).status_code == 200
    assert client.get(ADMIN + "/ticket-config", headers=auth(tok)).status_code == 200
