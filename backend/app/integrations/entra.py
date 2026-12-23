"""
Microsoft Entra ID (Azure AD) directory sync.

Client-credentials OAuth2 against Microsoft Graph, then read directory users
into the employee roster. This reads directory **metadata only**
(display name, mail, department, job title, office) - it never reads or stores
any user's credentials, and it only ever creates/updates employee records.

Requires an Entra app registration with an application permission such as
User.Read.All or Directory.Read.All (admin-consented).
"""
from __future__ import annotations

import http.client
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import NamedTuple

from app.db import models as m
from app.integrations import outbound
from app.integrations.directory_sync import no_longer_used, upsert_roster_from_directory
from app.tenancy import own_or_server

GRAPH = "https://graph.microsoft.com/v1.0"
LOGIN = "https://login.microsoftonline.com"
_SELECT = "id,displayName,mail,userPrincipalName,department,jobTitle,officeLocation,accountEnabled"

# Hosts this module is ever allowed to talk to. fetch_users() paginates by
# following a `@odata.nextLink` URL taken from Graph's own response body,
# not one we constructed - validating scheme+host here (for every outbound
# call, not just pagination) means a malformed or compromised response can
# never redirect this integration to an arbitrary host/scheme. A redirect one
# of them answers with is refused (outbound.open_checked), and the directory id
# an administrator types is a part of a path and nothing else (DIRECTORY_ID):
# with these three, no other host is ever asked (N3773).
_ALLOWED_HOSTS = {"graph.microsoft.com", "login.microsoftonline.com"}

DIRECTORY_ID = re.compile(r"[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?")
NOT_A_DIRECTORY = ("The Entra directory (tenant) id is the directory's id, like "
                   "00000000-0000-0000-0000-000000000000, or one of its domain names, like contoso.com.")


class EntraError(Exception):
    pass


def _ensure_allowed_url(url: str) -> None:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname not in _ALLOWED_HOSTS:
        raise EntraError(
            f"refusing to follow untrusted URL for Microsoft Entra sync: {parsed.hostname!r}")


_FIELDS = (("tenant_id", "entra_tenant_id", "ENTRA_TENANT_ID", "directory (tenant) id"),
           ("client_id", "entra_client_id", "ENTRA_CLIENT_ID", "client id"),
           ("client_secret", "entra_client_secret", "ENTRA_CLIENT_SECRET", "client secret"))
SECRETS = ("entra_client_secret",)      # what outbound.before_call reads for this connection


class EntraConn(NamedTuple):
    tenant_id: str
    client_id: str
    client_secret: str
    source: str | None      # "tenant", "server" or None (no usable connection)
    problem: str | None
    unreadable: bool = False        # its secret is set, and this server cannot read it (N3751)


def connection(tenant) -> EntraConn:
    """The Entra app registration this tenant may use: its own, complete, or
    - on a single-tenant install only - the server's (N3, see app.tenancy).
    Never raises."""
    c = own_or_server(tenant, _FIELDS, "Entra")
    return EntraConn(**c.values, source=c.source, problem=c.problem, unreadable=c.unreadable)


def is_directory_id(value: str) -> bool:
    return DIRECTORY_ID.fullmatch(value) is not None


def _http(req: urllib.request.Request, what: str) -> dict:
    """One question to Microsoft and its answer, a JSON object. Whatever goes wrong is an EntraError, whose
    words never quote what was sent (the token, the secret)."""
    _ensure_allowed_url(req.full_url)
    try:
        with outbound.open_checked(req, timeout=25) as r:
            answer = json.loads(outbound.read_answer(r).decode() or "{}")
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = outbound.read_error(e).decode()[:300]
        except Exception:
            pass
        raise EntraError(f"{what} error {e.code}: {detail or e.reason}") from e
    except urllib.error.URLError as e:
        raise EntraError(f"cannot reach {what} ({e.reason})") from e
    except TimeoutError as e:
        raise EntraError(f"{what} did not answer in time") from e
    except (http.client.HTTPException, OSError) as e:
        raise EntraError(f"{what} broke the connection off, or sent too much ({type(e).__name__})") from e
    except ValueError as e:
        raise EntraError(f"{what}'s answer could not be read") from e
    if not isinstance(answer, dict):
        raise EntraError(f"{what}'s answer could not be read")
    return answer


def _token(tid, cid, sec):
    if not (tid and cid and sec):
        raise EntraError("Azure AD connection is not configured")
    if not is_directory_id(tid):            # saved before the rule, or the server's own setting
        raise EntraError(NOT_A_DIRECTORY)
    data = urllib.parse.urlencode({
        "client_id": cid, "client_secret": sec,
        "scope": "https://graph.microsoft.com/.default",
        "grant_type": "client_credentials",
    }).encode()
    req = urllib.request.Request(
        f"{LOGIN}/{tid}/oauth2/v2.0/token", data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"})
    token = _http(req, "Microsoft login").get("access_token")
    if not token:
        raise EntraError("Microsoft login sent no access token")
    return token


def fetch_users(tenant, limit=None):
    c = connection(tenant)
    if c.problem:
        raise EntraError(c.problem)
    try:
        with outbound.a_place():
            return _read(c, limit)
    except outbound.TooManyCalls as e:
        raise EntraError(str(e)) from e


def _read(c: EntraConn, limit: int | None) -> list[dict]:
    token = _token(c.tenant_id, c.client_id, c.client_secret)
    url = f"{GRAPH}/users?$select={_SELECT}&$top=100"
    out = []
    while url:
        page = _http(urllib.request.Request(
            url, headers={"Authorization": "Bearer " + token}), "Microsoft Graph")
        for u in page.get("value", []):
            out.append(u)
            if limit and len(out) >= limit:
                return out
        url = page.get("@odata.nextLink")
    return out


def _seniority(title: str) -> str:
    # Match short abbreviations (ceo, cto, vp, ...) as WHOLE words, so a title
    # like "Director" isn't misread as Exec because it contains "cto".
    t = (title or "").lower()
    words = set(re.findall(r"[a-z]+", t))
    if ("chief" in t or "president" in t or "founder" in t
            or words & {"ceo", "cfo", "cto", "ciso", "cio", "coo", "cmo", "cpo", "vp"}):
        return "Exec"
    if "director" in t or "head of" in t:
        return "Director"
    if any(k in t for k in ("manager", "lead", "supervisor", "principal", "head,")):
        return "Manager"
    return "Staff"


def _map(u: dict) -> dict:
    email = (u.get("mail") or u.get("userPrincipalName") or "").strip().lower()
    return {
        "email": email,
        "full_name": u.get("displayName") or email,
        "department": u.get("department") or "Unassigned",
        "job_title": u.get("jobTitle") or "Employee",
        "office_location": u.get("officeLocation"),
        "seniority_level": _seniority(u.get("jobTitle")),
        "directory_id": u.get("id"),
        "enabled": u.get("accountEnabled") is not False,
    }


def preview(tenant, limit=15):
    """A sample of mapped users (no writes) so an admin can sanity-check the
    connection and field mapping before importing."""
    rows = [_map(u) for u in fetch_users(tenant, limit=limit)]
    return [r for r in rows if r["email"]]


def test_connection(tenant):
    c = connection(tenant)
    out = {"configured": c.problem is None, "tenant_id": c.tenant_id, "source": c.source}
    if c.problem:
        out["ok"] = False
        out["error"] = c.problem
        return out
    try:
        users = fetch_users(tenant, limit=1)
        out["ok"] = True
        out["sample_count"] = len(users)
    except EntraError as e:
        out["ok"] = False
        out["error"] = str(e)
    return out


def sync_users(db, tenant_id):
    """Import/refresh the roster from Entra. Idempotent by email: creates new
    employees, updates existing ones' directory fields. Audit-logged."""
    tenant = db.query(m.Tenant).filter_by(id=tenant_id).first()
    if tenant is None:
        raise EntraError("tenant not found")
    from app.integrations import ldap_dir  # (ldap_dir imports this module)
    caller = outbound.before_call(db, tenant, *SECRETS, *ldap_dir.SECRETS)
    takeover = no_longer_used(ldap_dir.connection(caller))
    return upsert_roster_from_directory(
        db, tenant_id, fetch_users(caller), _map, "entra-sync", "sync_entra", "entra", takeover=takeover)
