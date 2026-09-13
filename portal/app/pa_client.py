"""
Client for the PhishAwareness REST API (the /portal surface). Authenticates
with the stored service credentials, caches the bearer token, and refreshes
once on a 401. This is the ONLY channel between the two services.
"""
from __future__ import annotations

import threading

import httpx

from app.config import settings
from app import models as m


class PAError(Exception):
    pass


class PAConn:
    def __init__(self, base_url, tenant_id, email, password, verify_tls=True):
        self.base_url = (base_url or "").rstrip("/")
        self.tenant_id = tenant_id or ""
        self.email = email or ""
        self.password = password or ""
        self.verify_tls = verify_tls

    @property
    def portal_base(self) -> str:
        return f"/api/v1/tenants/{self.tenant_id}/portal"


def _setting(db):
    return db.query(m.Setting).filter_by(id="singleton").first()


def resolve_conn(db) -> PAConn:
    """Effective PA connection: DB Setting overrides config.py boot values."""
    s = _setting(db)
    base = (s.pa_base_url if s and s.pa_base_url else settings.PA_BASE_URL)
    tid = (s.pa_tenant_id if s and s.pa_tenant_id else settings.PA_TENANT_ID)
    email = (s.pa_service_email if s and s.pa_service_email else settings.PA_SERVICE_EMAIL)
    pw = (s.pa_service_password if s and s.pa_service_password else settings.PA_SERVICE_PASSWORD)
    return PAConn(base, tid, email, pw, settings.PA_VERIFY_TLS)


_token_cache: dict[tuple[str, str], str] = {}
_lock = threading.Lock()


def _login(conn: PAConn) -> str:
    try:
        r = httpx.post(
            f"{conn.base_url}/api/v1/auth/login",
            data={"username": conn.email, "password": conn.password},
            timeout=10.0, verify=conn.verify_tls)
    except Exception as e:
        raise PAError(f"cannot reach PhishAwareness at {conn.base_url}: {e}")
    if r.status_code != 200:
        raise PAError(f"service login failed ({r.status_code})")
    tok = r.json().get("access_token")
    with _lock:
        _token_cache[(conn.base_url, conn.email)] = tok
    return tok


def login_verify(base_url: str, email: str, password: str, verify_tls=True) -> dict:
    """Verify a human admin's PhishAwareness credentials (delegated login).
    Returns the login body (role, tenant_id, ...) or raises PAError."""
    try:
        r = httpx.post(
            f"{base_url.rstrip('/')}/api/v1/auth/login",
            data={"username": email, "password": password},
            timeout=10.0, verify=verify_tls)
    except Exception as e:
        raise PAError(f"cannot reach PhishAwareness at {base_url}: {e}")
    if r.status_code != 200:
        raise PAError("incorrect email or password")
    return r.json()


def _token(conn: PAConn) -> str:
    with _lock:
        t = _token_cache.get((conn.base_url, conn.email))
    return t or _login(conn)


def _req(conn: PAConn, method: str, path: str, **kw):
    if not (conn.email and conn.password and conn.tenant_id):
        raise PAError("PhishAwareness connection is not configured")
    url = f"{conn.base_url}{path}"
    headers = kw.pop("headers", {})
    headers["Authorization"] = f"Bearer {_token(conn)}"
    try:
        r = httpx.request(method, url, headers=headers,
                          timeout=15.0, verify=conn.verify_tls, **kw)
        if r.status_code == 401:  # token expired -> refresh once
            headers["Authorization"] = f"Bearer {_login(conn)}"
            r = httpx.request(method, url, headers=headers,
                              timeout=15.0, verify=conn.verify_tls, **kw)
    except PAError:
        raise
    except Exception as e:
        raise PAError(f"{method} {path}: {e}")
    if r.status_code >= 400:
        raise PAError(f"{method} {path} -> {r.status_code}: {r.text[:200]}")
    return r.json() if r.content else {}


# --- typed helpers over the PhishAwareness /portal endpoints -------------
def list_signals(db) -> list[dict]:
    conn = resolve_conn(db)
    return _req(conn, "GET", f"{conn.portal_base}/employees")


def get_by_email(db, email: str) -> dict:
    conn = resolve_conn(db)
    return _req(conn, "GET", f"{conn.portal_base}/employees/by-email",
                params={"email": email})


def ensure_employee(db, email, full_name, department, job_title,
                    seniority_level=None) -> dict:
    conn = resolve_conn(db)
    return _req(conn, "POST", f"{conn.portal_base}/employees/ensure",
                json={"email": email, "full_name": full_name,
                      "department": department, "job_title": job_title,
                      "seniority_level": seniority_level})


def set_risk_floor(db, pa_employee_id: str, value) -> dict:
    conn = resolve_conn(db)
    return _req(conn, "POST",
                f"{conn.portal_base}/employees/{pa_employee_id}/risk-floor",
                json={"value": value})


def set_inperson_flag(db, pa_employee_id: str, on: bool, reason=None) -> dict:
    conn = resolve_conn(db)
    return _req(conn, "POST",
                f"{conn.portal_base}/employees/{pa_employee_id}/inperson-flag",
                json={"on": on, "reason": reason})


def test_connection(db) -> dict:
    conn = resolve_conn(db)
    out = {"base_url": conn.base_url, "tenant_id": conn.tenant_id,
           "service_email": conn.email}
    try:
        data = _req(conn, "GET", f"{conn.portal_base}/employees")
        out.update(ok=True, employees=len(data))
    except PAError as e:
        out.update(ok=False, error=str(e))
    return out
