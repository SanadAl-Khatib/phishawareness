"""
Regression tests for the delegated admin login (audit findings C1, M10).

C1: the login used to take the PhishAwareness address from the request body.
Anyone could point it at a server they control, have that server answer
"super_admin", receive a portal admin token - and have their address saved as
the portal's backend, so the next sync sent the real service token to them.
The address now comes only from server-side configuration, and the portal is
locked to the one PhishAwareness tenant it serves.

M10: a failed login echoed the internal address and the raw connection error
back to the anonymous caller, turning the endpoint into a network probe.
"""
import httpx

import app.db as dbm
from app import models as m
from app import pa_client as pa
from app.config import settings
from app.tests.conftest import set_setting

LOGIN = "/api/portal/admin/auth/login"
CREDS = {"email": "admin@acme.test", "password": "x", "code": "123456"}


def _setting(field):
    db = dbm.SessionLocal()
    try:
        s = db.query(m.Setting).filter_by(id="singleton").first()
        return getattr(s, field) if s else None
    finally:
        db.close()


class _Recorder:
    """Stands in for pa.login_verify and records which backend it was asked."""

    def __init__(self, role="org_admin", tenant_id="T1"):
        self.role, self.tenant_id, self.calls = role, tenant_id, []

    def __call__(self, base, email, password, verify=True, **forwarded):
        self.calls.append(base)
        return {"role": self.role, "tenant_id": self.tenant_id, "email": email,
                "user_id": "pa-" + email, "session_token": "pas_" + "r" * 43}


class _Resp:
    def __init__(self, status_code, body=None):
        self.status_code, self._body = status_code, body

    def json(self):
        return self._body


# --- C1: the backend address is server-side configuration only ----------
def test_login_ignores_client_supplied_base_url(client, monkeypatch):
    set_setting(pa_base_url="http://pa.configured")
    rec = _Recorder()
    monkeypatch.setattr(pa, "login_verify", rec)
    r = client.post(LOGIN, json={**CREDS, "base_url": "http://attacker.example"})
    assert r.status_code == 200, r.text
    assert rec.calls == ["http://pa.configured"]
    assert _setting("pa_base_url") == "http://pa.configured"


def test_login_falls_back_to_boot_default_and_never_saves_it(client, monkeypatch):
    rec = _Recorder()
    monkeypatch.setattr(pa, "login_verify", rec)
    r = client.post(LOGIN, json={**CREDS, "base_url": "http://attacker.example"})
    assert r.status_code == 200, r.text
    assert rec.calls == [settings.PA_BASE_URL.rstrip("/")]
    assert _setting("pa_base_url") is None


# --- C1: the portal serves exactly one PhishAwareness tenant ------------
def test_first_admin_login_claims_an_unbound_portal(client, monkeypatch):
    monkeypatch.setattr(pa, "login_verify", _Recorder(tenant_id="T1"))
    assert client.post(LOGIN, json=CREDS).status_code == 200
    assert _setting("pa_tenant_id") == "T1"


def test_admin_from_another_tenant_is_refused(client, fake_pa, monkeypatch):
    set_setting(pa_tenant_id="T1")
    monkeypatch.setattr(pa, "login_verify", _Recorder(tenant_id="T2"))
    r = client.post(LOGIN, json=CREDS)
    assert r.status_code == 403 and not r.cookies
    assert _setting("pa_tenant_id") == "T1"
    assert fake_pa.logouts == ["pas_" + "r" * 43]       # its PhishAwareness session ended


def test_env_tenant_binding_is_enforced(client, fake_pa, monkeypatch):
    monkeypatch.setattr(settings, "PA_TENANT_ID", "T1")
    monkeypatch.setattr(pa, "login_verify", _Recorder(tenant_id="T2"))
    assert client.post(LOGIN, json=CREDS).status_code == 403


def test_super_admin_signs_in_without_rebinding(client, monkeypatch):
    set_setting(pa_tenant_id="T1")
    monkeypatch.setattr(pa, "login_verify",
                        _Recorder(role="super_admin", tenant_id=None))
    r = client.post(LOGIN, json=CREDS)
    assert r.status_code == 200, r.text
    assert _setting("pa_tenant_id") == "T1"


def test_non_admin_role_is_refused(client, fake_pa, monkeypatch):
    monkeypatch.setattr(pa, "login_verify", _Recorder(role="dept_viewer"))
    assert client.post(LOGIN, json=CREDS).status_code == 403


# --- M10: failures stay generic -----------------------------------------
def test_unreachable_backend_does_not_leak_internals(client, monkeypatch):
    def refuse(url, data=None, headers=None, timeout=None, verify=None):
        raise httpx.ConnectError("[Errno 111] Connection refused 10.20.30.40:8000")

    monkeypatch.setattr(httpx, "post", refuse)
    r = client.post(LOGIN, json=CREDS)
    assert r.status_code == 503
    assert "10.20.30.40" not in r.text
    assert "refused" not in r.text.lower()
    assert settings.PA_BASE_URL not in r.text


def test_wrong_password_is_a_generic_401(client, monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: _Resp(401, {"detail": "nope"}))
    r = client.post(LOGIN, json=CREDS)
    assert r.status_code == 401
    assert r.json()["detail"] == "incorrect email, password or code"


def test_malformed_backend_reply_mints_no_token(client, monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: _Resp(200, ["not", "a", "dict"]))
    r = client.post(LOGIN, json=CREDS)
    assert r.status_code == 503 and not r.cookies
