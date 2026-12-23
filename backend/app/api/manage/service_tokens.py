"""Service tokens for the organisation's scripts (Phase 6a-1; Gate 1 Q4).

An organisation admin makes one for named scopes - the token is shown ONCE
(only its SHA-256 is kept) - sees them all (never the token), and revokes
them. Making one needs a code of the admin's own authenticator: a stolen
session would otherwise leave with a token for a year. Making and revoking are
audit-logged. app/accounts/service_tokens.py
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.accounts import service_tokens
from app.api import schemas as s
from app.api import two_step
from app.api.manage.common import _ADMIN, _audit, _require_tenant
from app.api.security import CurrentUser, enforce_tenant
from app.db.base import get_db
from app.timeutil import as_utc

router = APIRouter()


@router.get("/service-tokens", response_model=list[s.ServiceTokenOut],
            responses=s.refusals(401, 403, 404))
def list_service_tokens(tenant_id: str, db: Session = Depends(get_db),
                        user: CurrentUser = Depends(_ADMIN)):
    enforce_tenant(user, tenant_id)
    _require_tenant(db, tenant_id)
    return [s.ServiceTokenOut(id=t.id, name=t.name, scopes=t.scopes, created_by=t.created_by,
                              created_at=t.created_at, expires_at=t.expires_at,
                              last_used_at=t.last_used_at, revoked_at=t.revoked_at,
                              status=service_tokens.status(t))     # the server's clock (FX16)
            for t in service_tokens.listing(db, tenant_id)]


@router.post("/service-tokens", response_model=s.ServiceTokenMade, status_code=201,
             responses=s.own_code_refusals(404))
def make_service_token(tenant_id: str, body: s.ServiceTokenIn, db: Session = Depends(get_db),
                       user: CurrentUser = Depends(_ADMIN)):
    """The token is in this answer and nowhere else - copy it now. `code`: the
    code YOUR authenticator shows now (a wrong one counts on your account)."""
    enforce_tenant(user, tenant_id)
    _require_tenant(db, tenant_id)
    with two_step.own_code(db, user) as ask:                     # it commits
        ask(body.code, "create_service_token", organisation=tenant_id, name=body.name)
        token, row = service_tokens.issue(db, tenant_id, body.name, body.scopes,
                                          created_by=user.email, days=body.expires_in_days)
        _audit(db, tenant_id, user.email, "create_service_token",
               {"id": row.id, "name": row.name, "scopes": row.scopes,
                "expires_at": as_utc(row.expires_at).isoformat()})
    return s.ServiceTokenMade(id=row.id, name=row.name, scopes=row.scopes,
                              expires_at=row.expires_at, token=token)


@router.delete("/service-tokens/{token_id}", responses=s.refusals(401, 403, 404))
def revoke_service_token(tenant_id: str, token_id: str, db: Session = Depends(get_db),
                         user: CurrentUser = Depends(_ADMIN)):
    """Stops the token at once. Revoking it again changes nothing."""
    enforce_tenant(user, tenant_id)
    row, now_revoked = service_tokens.revoke(db, tenant_id, token_id)
    if row is None:
        raise HTTPException(404, "service token not found")
    if now_revoked:
        _audit(db, tenant_id, user.email, "revoke_service_token", {"id": row.id, "name": row.name})
    db.commit()
    return {"revoked": row.id}
