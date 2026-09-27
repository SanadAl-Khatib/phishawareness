"""Manage -> Users: console accounts. Admins only."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api import schemas as s
from app.api.manage.common import _ADMIN, _audit, _require_tenant
from app.api.security import (
    CurrentUser,
    enforce_tenant,
    generate_temp_password,
    hash_password,
)
from app.db import models as m
from app.db.base import get_db

router = APIRouter()


# ============================================================
# Users (console accounts)
# ============================================================
def _user_out(u) -> s.UserOut:
    return s.UserOut(id=u.id, email=u.email,
                     role=u.role.value if hasattr(u.role, "value") else u.role,
                     department_scope=u.department_scope, created_at=u.created_at)


@router.get("/users", response_model=list[s.UserOut])
def list_users(tenant_id: str, db: Session = Depends(get_db),
               user: CurrentUser = Depends(_ADMIN)):
    enforce_tenant(user, tenant_id)
    _require_tenant(db, tenant_id)
    users = db.query(m.User).filter_by(tenant_id=tenant_id).order_by(m.User.email).all()
    return [_user_out(u) for u in users]


@router.post("/users", response_model=s.UserCreated, status_code=201)
def create_user(tenant_id: str, body: s.UserCreate,
                db: Session = Depends(get_db), user: CurrentUser = Depends(_ADMIN)):
    enforce_tenant(user, tenant_id)
    _require_tenant(db, tenant_id)
    if db.query(m.User).filter_by(email=body.email).first():
        raise HTTPException(409, f"a user with email {body.email} already exists")
    if body.role == "super_admin":
        raise HTTPException(403, "super_admin accounts cannot be created via this endpoint")
    if body.role == "dept_viewer" and not body.department_scope:
        raise HTTPException(422, "dept_viewer requires a department_scope")
    pw = body.password or generate_temp_password()
    u = m.User(tenant_id=tenant_id, email=body.email, password_hash=hash_password(pw),
               role=m.UserRole(body.role), department_scope=body.department_scope,
               status=m.UserStatus.active)
    db.add(u)
    _audit(db, tenant_id, user.email, "create_user", {"email": body.email, "role": body.role})
    db.commit()
    db.refresh(u)
    out = s.UserCreated(**_user_out(u).model_dump())
    out.initial_password = pw if not body.password else None
    return out


@router.patch("/users/{user_id}", response_model=s.UserOut)
def update_user(tenant_id: str, user_id: str, body: s.UserUpdate,
                db: Session = Depends(get_db), user: CurrentUser = Depends(_ADMIN)):
    enforce_tenant(user, tenant_id)
    u = db.query(m.User).filter_by(tenant_id=tenant_id, id=user_id).first()
    if not u:
        raise HTTPException(404, "user not found")
    if body.role is not None:
        if body.role == "super_admin":
            raise HTTPException(403, "cannot elevate to super_admin here")
        u.role = m.UserRole(body.role)
    if body.department_scope is not None:
        u.department_scope = body.department_scope
    _audit(db, tenant_id, user.email, "update_user", {"id": user_id})
    db.commit()
    db.refresh(u)
    return _user_out(u)


@router.delete("/users/{user_id}")
def delete_user(tenant_id: str, user_id: str,
                db: Session = Depends(get_db), user: CurrentUser = Depends(_ADMIN)):
    enforce_tenant(user, tenant_id)
    u = db.query(m.User).filter_by(tenant_id=tenant_id, id=user_id).first()
    if not u:
        raise HTTPException(404, "user not found")
    if u.id == user.id:
        raise HTTPException(400, "you cannot delete your own account")
    db.delete(u)
    _audit(db, tenant_id, user.email, "delete_user", {"id": user_id})
    db.commit()
    return {"deleted": user_id}


@router.post("/users/{user_id}/reset-password", response_model=s.PasswordResetResult)
def reset_password(tenant_id: str, user_id: str,
                   db: Session = Depends(get_db), user: CurrentUser = Depends(_ADMIN)):
    enforce_tenant(user, tenant_id)
    u = db.query(m.User).filter_by(tenant_id=tenant_id, id=user_id).first()
    if not u:
        raise HTTPException(404, "user not found")
    pw = generate_temp_password()
    u.password_hash = hash_password(pw)
    _audit(db, tenant_id, user.email, "reset_password", {"id": user_id})
    db.commit()
    return s.PasswordResetResult(id=u.id, email=u.email, initial_password=pw)
