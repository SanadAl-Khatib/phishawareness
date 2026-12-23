"""
On-prem Active Directory directory sync over LDAP.

Binds with a read-only service account and searches for users, then upserts
them into the roster (idempotent by email). Reads directory METADATA only
(name, mail, department, title, office) - never anyone's password. This is the
alternative to the Entra (Azure AD) path for organizations running on-prem AD.
"""
from __future__ import annotations

import ssl
from typing import NamedTuple

from app.config import settings
from app.db import models as m
from app.integrations import entra, outbound
from app.integrations.directory_sync import no_longer_used, upsert_roster_from_directory
from app.integrations.entra import _seniority  # shared title -> seniority rule
from app.tenancy import own_or_server


class LdapError(Exception):
    pass


# AD attributes we read (metadata only).
_ATTRS = ["displayName", "mail", "userPrincipalName", "department", "title",
          "physicalDeliveryOfficeName", "sAMAccountName", "objectGUID",
          "userAccountControl"]
_ACCOUNT_DISABLED = 0x2       # userAccountControl ACCOUNTDISABLE


DEFAULT_USER_FILTER = "(&(objectClass=user)(objectCategory=person))"

_FIELDS = (("uri", "ldap_uri", "LDAP_URI", "URI"),
           ("bind_dn", "ldap_bind_dn", "LDAP_BIND_DN", "bind DN"),
           ("bind_password", "ldap_bind_password", "LDAP_BIND_PASSWORD", "bind password"),
           ("base_dn", "ldap_base_dn", "LDAP_BASE_DN", "base DN"))
SECRETS = ("ldap_bind_password",)       # what outbound.before_call reads for this connection
_READ_S = 10            # to connect, and for each read of an answer (all of them together: outbound.ANSWER_S)


class LdapConn(NamedTuple):
    uri: str
    bind_dn: str
    bind_password: str
    base_dn: str
    user_filter: str
    source: str | None      # "tenant", "server" or None (no usable connection)
    problem: str | None
    unreadable: bool = False        # its secret is set, and this server cannot read it (N3751)


def connection(tenant) -> LdapConn:
    """The LDAP connection this tenant may use: its own settings, all of
    them, or - on a single-tenant install only - the server's (N3, see
    app.tenancy). Never raises."""
    c = own_or_server(tenant, _FIELDS, "LDAP")
    # A filter is not a secret: the tenant's own applies to either connection.
    flt = (getattr(tenant, "ldap_user_filter", None)
           or (settings.LDAP_USER_FILTER if c.source == "server" else None)
           or DEFAULT_USER_FILTER)
    return LdapConn(**c.values, user_filter=flt, source=c.source, problem=c.problem, unreadable=c.unreadable)


def _entries(uri, bind_dn, bind_pw, base_dn, ufilter, limit=None):
    """Bind + paged search; returns a list of AD attribute dicts. Isolated so
    tests can patch it (no live domain controller needed). ldap3 is imported
    lazily so the module loads even before the dependency is installed."""
    import ldap3
    if not (uri and bind_dn and bind_pw and base_dn):
        raise LdapError("LDAP connection is not configured")
    use_ssl = uri.lower().startswith("ldaps://")
    # Certificates are checked like GoPhish's (all hosts but loopback), and
    # referrals are never followed: ldap3 would re-bind with this password
    # to whatever host a referral names (review of H8).
    verify = (settings.LDAP_VERIFY_TLS if settings.LDAP_VERIFY_TLS is not None
              else not outbound.is_loopback(outbound.host_of(uri)))
    tls = ldap3.Tls(validate=ssl.CERT_REQUIRED if verify else ssl.CERT_NONE,
                    ca_certs_file=settings.LDAP_CA_FILE or None)
    conn = None
    try:
        server = ldap3.Server(uri, use_ssl=use_ssl, tls=tls, get_info=ldap3.NONE,
                              connect_timeout=_READ_S)
        conn = ldap3.Connection(server, user=bind_dn, password=bind_pw,
                                auto_bind=ldap3.AUTO_BIND_NONE, auto_referrals=False)
        # connected first, then bound: every answer from the bind to the last page is read under one deadline
        # and one size (N3772)
        conn.open()
        conn.socket = outbound.BoundedSocket(conn.socket, outbound.deadline(_READ_S))
        if not conn.bind():
            raise LdapError(conn.last_error or "the bind was refused")
    except Exception as e:
        _end(conn)
        raise LdapError(f"cannot bind to LDAP ({e})") from e
    out = []
    try:
        for entry in conn.extend.standard.paged_search(
                search_base=base_dn, search_filter=ufilter,
                attributes=_ATTRS, paged_size=200, generator=True):
            if entry.get("type") != "searchResEntry":
                continue
            a = entry.get("attributes", {}) or {}
            row = {}
            for k in _ATTRS:
                v = a.get(k)
                if isinstance(v, list):
                    v = v[0] if v else None
                row[k] = v
            out.append(row)
            if limit and len(out) >= limit:
                return out
        # ldap3 ends the paged search quietly when a later page fails (time
        # or size limit, busy server); a short list would mark everyone
        # missing from it as departed (M6), so it is an error instead
        result = getattr(conn, "result", None) or {}
        if result.get("result") not in (None, 0):
            raise LdapError(f"LDAP search ended early ({result.get('description') or result})")
        return out
    except Exception as e:
        raise LdapError(f"LDAP search failed ({e})") from e
    finally:
        _end(conn)


def _end(conn) -> None:
    """The connection ended now, a refused one too - not when Python's collector next runs (N3869)."""
    try:
        if conn is not None:
            conn.unbind()
    except Exception:
        pass


def fetch_users(tenant, limit=None):
    c = connection(tenant)
    if c.problem:
        raise LdapError(c.problem)
    try:
        outbound.check_url(c.uri, tenant)      # saved before the allowlist existed (H8)
    except outbound.HostNotAllowed as e:
        raise LdapError(str(e)) from e
    try:
        with outbound.a_place():
            return _entries(c.uri, c.bind_dn, c.bind_password, c.base_dn, c.user_filter, limit=limit)
    except outbound.TooManyCalls as e:
        raise LdapError(str(e)) from e


def _map(e: dict) -> dict:
    email = (e.get("mail") or e.get("userPrincipalName") or "").strip().lower()
    return {
        "email": email,
        "full_name": e.get("displayName") or email,
        "department": e.get("department") or "Unassigned",
        "job_title": e.get("title") or "Employee",
        "office_location": e.get("physicalDeliveryOfficeName"),
        "seniority_level": _seniority(e.get("title")),
        "directory_id": _guid(e.get("objectGUID")),
        "enabled": not (_int(e.get("userAccountControl")) & _ACCOUNT_DISABLED),
    }


def _guid(v) -> str | None:
    """objectGUID arrives as raw bytes, or already formatted as text."""
    if isinstance(v, (bytes, bytearray)):
        return v.hex() or None
    return str(v) if v else None


def _int(v) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def preview(tenant, limit=15):
    rows = [_map(e) for e in fetch_users(tenant, limit=limit)]
    return [r for r in rows if r["email"]]


def test_connection(tenant):
    c = connection(tenant)
    out = {"configured": c.problem is None, "uri": c.uri, "source": c.source}
    if c.problem:
        out["ok"] = False
        out["error"] = c.problem
        return out
    try:
        users = fetch_users(tenant, limit=1)
        out["ok"] = True
        out["sample_count"] = len(users)
    except LdapError as e:
        out["ok"] = False
        out["error"] = str(e)
    return out


def sync_users(db, tenant_id):
    """Import/refresh the roster from on-prem AD. Idempotent by email: creates
    new employees, updates existing ones' directory fields. Audit-logged."""
    tenant = db.query(m.Tenant).filter_by(id=tenant_id).first()
    if tenant is None:
        raise LdapError("tenant not found")
    caller = outbound.before_call(db, tenant, *SECRETS, *entra.SECRETS)
    takeover = no_longer_used(entra.connection(caller))
    return upsert_roster_from_directory(
        db, tenant_id, fetch_users(caller), _map, "ldap-sync", "sync_ldap", "ldap", takeover=takeover)
