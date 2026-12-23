"""Manage -> Integration -> Directory: roster import from Microsoft Entra
ID or on-prem Active Directory (LDAP)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.manage.common import _ADMIN, _MANAGE, _allowed_host, _audit, _secrets_set
from app.api.security import CurrentUser, enforce_tenant
from app.db import models as m
from app.db.base import get_db
from app.integrations import entra as _entra
from app.integrations import ldap_dir as _ldap
from app.integrations import outbound
from app.tenancy import lock_roster

router = APIRouter()


# ============================================================
# Directory sync - Microsoft Entra ID (Azure AD)
# ============================================================
# Reads directory user METADATA over Microsoft Graph and upserts it into the
# roster. No user credentials are ever read or stored. Config is admin-only;
# status/preview/sync are operator+admin. All writes are audit-logged.
class EntraConfigIn(BaseModel):
    tenant_id: str | None = Field(default=None, max_length=100)
    client_id: str | None = Field(default=None, max_length=100)
    client_secret: str | None = None


def _entra_status_dict(db, t) -> dict:
    """The tenant's own settings - or the server's, only while it may use
    them (N3): never another organisation's directory details. Its own secret:
    whether its column holds one, never the value (N3752)."""
    c = _entra.connection(t)
    shown = (c.tenant_id, c.client_id, c.client_secret) if c.source == "server" else (
        t.entra_tenant_id, t.entra_client_id, *_secrets_set(db, t.id, m.Tenant.entra_client_secret))
    return {
        "entra_tenant_id": shown[0] or "",
        "client_id_set": bool(shown[1]),
        "client_secret_set": bool(shown[2]),
        "source": c.source,
    }


@router.post("/integration/entra/config")
def set_entra_config(tenant_id: str, body: EntraConfigIn,
                     db: Session = Depends(get_db),
                     user: CurrentUser = Depends(_ADMIN)):
    """Set the tenant's Entra connection (tenant id, client id, client secret
    - write-only). Admins only."""
    enforce_tenant(user, tenant_id)
    t = db.query(m.Tenant).filter_by(id=tenant_id).first()
    if t is None:
        raise HTTPException(404, "tenant not found")
    if body.tenant_id is not None:
        directory = body.tenant_id.strip()
        if directory and not _entra.is_directory_id(directory):
            raise HTTPException(400, _entra.NOT_A_DIRECTORY)
    # the row as it is now, held until the commit: only what differs from the row is written, so of two saves
    # at once one's directory stood with the other's client and secret (N4043)
    lock_roster(db, tenant_id)
    db.refresh(t)
    if body.tenant_id is not None:
        t.entra_tenant_id = directory or None
    if body.client_id is not None:
        t.entra_client_id = body.client_id.strip() or None
    if body.client_secret is not None:
        t.entra_client_secret = body.client_secret.strip() or None
    db.flush()          # written: whether a secret is set is read from its column, never decrypted (N3752)
    [secret_set] = _secrets_set(db, tenant_id, m.Tenant.entra_client_secret)
    _audit(db, tenant_id, user.email, "set_entra_config",
           {"tenant_id": t.entra_tenant_id, "client_id_set": bool(t.entra_client_id),
            "secret_set": secret_set})
    db.commit()
    db.refresh(t)
    return _entra_status_dict(db, t)


@router.get("/integration/entra/status")
def entra_status(tenant_id: str, db: Session = Depends(get_db),
                 user: CurrentUser = Depends(_MANAGE)):
    """Test the Entra connection (token + one user) and report config state."""
    enforce_tenant(user, tenant_id)
    t = db.query(m.Tenant).filter_by(id=tenant_id).first()
    if t is None:
        raise HTTPException(404, "tenant not found")
    shown = _entra_status_dict(db, t)
    return {**_entra.test_connection(outbound.before_call(db, t, *_entra.SECRETS)), **shown}


@router.get("/integration/entra/preview")
def entra_preview(tenant_id: str, db: Session = Depends(get_db),
                  user: CurrentUser = Depends(_MANAGE)):
    """A sample of directory users mapped to roster fields (no writes)."""
    enforce_tenant(user, tenant_id)
    t = db.query(m.Tenant).filter_by(id=tenant_id).first()
    if t is None:
        raise HTTPException(404, "tenant not found")
    try:
        return {"users": _entra.preview(outbound.before_call(db, t, *_entra.SECRETS), limit=15)}
    except _entra.EntraError as e:
        raise HTTPException(502, f"Entra: {e}") from e


@router.post("/integration/entra/sync")
def entra_sync(tenant_id: str, db: Session = Depends(get_db),
               user: CurrentUser = Depends(_MANAGE)):
    """Import/refresh the roster from Entra (idempotent by email). Recompute
    afterwards to score any newly added employees."""
    enforce_tenant(user, tenant_id)
    if not db.query(m.Tenant).filter_by(id=tenant_id).first():
        raise HTTPException(404, "tenant not found")
    try:
        return _entra.sync_users(db, tenant_id)
    except _entra.EntraError as e:
        raise HTTPException(502, f"Entra: {e}") from e


# ============================================================
# Directory sync - on-prem Active Directory (LDAP)
# ============================================================
# Alternative to Entra for orgs running on-prem AD. Binds with a read-only
# service account and searches for users. Metadata only; bind password is
# write-only. Config is admin-only; status/preview/sync are operator+admin.
class LdapConfigIn(BaseModel):
    uri: str | None = Field(default=None, max_length=200)
    bind_dn: str | None = Field(default=None, max_length=300)
    bind_password: str | None = None
    base_dn: str | None = Field(default=None, max_length=300)
    user_filter: str | None = Field(default=None, max_length=400)


PASSWORD_DROPPED = ("Enter the bind password again: the saved one was for the address before this one, and "
                    "is gone.")


def _ldap_status_dict(db, t) -> dict:
    """The tenant's own settings - or the server's, only while it may use
    them (N3): never another organisation's directory details. Its own password:
    whether its column holds one, never the value (N3752)."""
    c = _ldap.connection(t)
    if c.source == "server":
        uri, base_dn, bind_dn, pw = c.uri, c.base_dn, c.bind_dn, c.bind_password
    else:
        uri, base_dn, bind_dn = t.ldap_uri, t.ldap_base_dn, t.ldap_bind_dn
        [pw] = _secrets_set(db, t.id, m.Tenant.ldap_bind_password)
    return {
        "ldap_uri": uri or "",
        "ldap_base_dn": base_dn or "",
        "ldap_bind_dn": bind_dn or "",
        "ldap_user_filter": c.user_filter,
        "bind_password_set": bool(pw),
        "source": c.source,
    }


@router.post("/integration/ldap/config")
def set_ldap_config(tenant_id: str, body: LdapConfigIn,
                    db: Session = Depends(get_db),
                    user: CurrentUser = Depends(_ADMIN)):
    """Set the tenant's on-prem AD (LDAP) connection. Admins only. bind
    password is write-only. An address that leads elsewhere and comes without
    a password drops the saved one, as the GoPhish key's does (N3782): a bind
    would send it there, by ldap:// in clear."""
    enforce_tenant(user, tenant_id)
    t = db.query(m.Tenant).filter_by(id=tenant_id).first()
    if t is None:
        raise HTTPException(404, "tenant not found")
    dropped = False
    if body.uri is not None:
        u = body.uri.strip()
        if u and not u.lower().startswith(("ldap://", "ldaps://")):
            raise HTTPException(400, "LDAP uri must start with ldap:// or ldaps://")
        if u:           # its name is looked up: no connection is held meanwhile (N3868)
            _allowed_host(u, outbound.before_call(db, t))
        # another save may have ended meanwhile: what follows is decided on the row as it is now, held until
        # the commit; none of its secrets is read (N3983)
        lock_roster(db, tenant_id)
        db.refresh(t)
        if body.bind_password is None and outbound.origin(u) != outbound.origin(t.ldap_uri):
            [dropped] = _secrets_set(db, tenant_id, m.Tenant.ldap_bind_password)
            t.ldap_bind_password = None
        t.ldap_uri = u or None
    if body.bind_dn is not None:
        t.ldap_bind_dn = body.bind_dn.strip() or None
    if body.bind_password is not None:
        t.ldap_bind_password = body.bind_password.strip() or None
    if body.base_dn is not None:
        t.ldap_base_dn = body.base_dn.strip() or None
    if body.user_filter is not None:
        t.ldap_user_filter = body.user_filter.strip() or None
    db.flush()          # written: whether a password is set is read from its column, never decrypted (N3752)
    [password_set] = _secrets_set(db, tenant_id, m.Tenant.ldap_bind_password)
    _audit(db, tenant_id, user.email, "set_ldap_config",
           {"uri": t.ldap_uri, "base_dn": t.ldap_base_dn,
            "bind_dn": t.ldap_bind_dn, "password_set": password_set,
            **({"password_dropped": True} if dropped else {})})
    db.commit()
    db.refresh(t)
    return {**_ldap_status_dict(db, t), **({"error": PASSWORD_DROPPED} if dropped else {})}


@router.get("/integration/ldap/status")
def ldap_status(tenant_id: str, db: Session = Depends(get_db),
                user: CurrentUser = Depends(_MANAGE)):
    """Test the LDAP bind + a one-user search, and report config state."""
    enforce_tenant(user, tenant_id)
    t = db.query(m.Tenant).filter_by(id=tenant_id).first()
    if t is None:
        raise HTTPException(404, "tenant not found")
    shown = _ldap_status_dict(db, t)
    return {**_ldap.test_connection(outbound.before_call(db, t, *_ldap.SECRETS)), **shown}


@router.get("/integration/ldap/preview")
def ldap_preview(tenant_id: str, db: Session = Depends(get_db),
                 user: CurrentUser = Depends(_MANAGE)):
    """A sample of AD users mapped to roster fields (no writes)."""
    enforce_tenant(user, tenant_id)
    t = db.query(m.Tenant).filter_by(id=tenant_id).first()
    if t is None:
        raise HTTPException(404, "tenant not found")
    try:
        return {"users": _ldap.preview(outbound.before_call(db, t, *_ldap.SECRETS), limit=15)}
    except _ldap.LdapError as e:
        raise HTTPException(502, f"LDAP: {e}") from e


@router.post("/integration/ldap/sync")
def ldap_sync(tenant_id: str, db: Session = Depends(get_db),
              user: CurrentUser = Depends(_MANAGE)):
    """Import/refresh the roster from on-prem AD (idempotent by email)."""
    enforce_tenant(user, tenant_id)
    if not db.query(m.Tenant).filter_by(id=tenant_id).first():
        raise HTTPException(404, "tenant not found")
    try:
        return _ldap.sync_users(db, tenant_id)
    except _ldap.LdapError as e:
        raise HTTPException(502, f"LDAP: {e}") from e
