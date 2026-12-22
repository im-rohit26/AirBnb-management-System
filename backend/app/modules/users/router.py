from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies import get_current_user, invalidate_auth_cache, require_super_admin
from app.models.auth import AuthSession, User, UserPermission, UserRole
from app.services.audit_service import record_audit
from app.services.security import hash_password

router = APIRouter(prefix="/users", tags=["User Management"])

ALL_MODULES = [
    "dashboard",
    "bookings",
    "calendar",
    "guests",
    "properties",
    "rooms",
    "invoices",
    "payments",
    "staff",
    "attendance",
    "staff_payments",
    "expenses",
    "reports",
    "settings",
]


class PermissionItem(BaseModel):
    module: str
    can_view: bool = False
    can_create: bool = False
    can_edit: bool = False
    can_delete: bool = False
    can_export: bool = False


class CreateUserRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    phone: Optional[str] = None
    role_name: str = "staff_admin"
    require_first_login_otp: bool = True
    permissions: List[PermissionItem] = []


class UpdateUserRequest(BaseModel):
    full_name: Optional[str] = None
    phone: Optional[str] = None
    is_active: Optional[bool] = None
    role_name: Optional[str] = None
    password: Optional[str] = Field(default=None, min_length=8, max_length=128)


def _format_user(u: User) -> dict:
    return {
        "id": u.id,
        "full_name": u.full_name,
        "email": u.email,
        "phone": u.phone,
        "is_active": u.is_active,
        "is_first_login": u.is_first_login,
        "last_password_login_at": u.last_password_login_at.isoformat() if u.last_password_login_at else None,
        "last_active_at": u.last_active_at.isoformat() if u.last_active_at else None,
        "role": u.role.name if u.role else "staff_admin",
        "role_display_name": u.role.display_name if u.role else "Staff Admin",
        "permissions": [
            {
                "module": p.module,
                "can_view": p.can_view,
                "can_create": p.can_create,
                "can_edit": p.can_edit,
                "can_delete": p.can_delete,
                "can_export": p.can_export,
            }
            for p in (u.permissions or [])
        ],
    }


@router.get("/roles")
def list_roles(
    current_user: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    roles = db.query(UserRole).all()
    return {
        "roles": [{"id": r.id, "name": r.name, "display_name": r.display_name, "description": r.description} for r in roles],
        "modules": ALL_MODULES,
    }


@router.get("")
def list_users(
    current_user: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    users = (
        db.query(User)
        .options(joinedload(User.role), joinedload(User.permissions))
        .filter(User.deleted_at.is_(None))
        .order_by(User.created_at.asc())
        .all()
    )
    return [_format_user(u) for u in users]


@router.post("", status_code=201)
def create_user(
    payload: CreateUserRequest,
    current_user: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    email_norm = payload.email.strip().lower()
    if db.query(User).filter(User.email == email_norm).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    role = db.query(UserRole).filter(UserRole.name == payload.role_name).first()
    if not role:
        raise HTTPException(status_code=400, detail="Invalid role specified.")

    user = User(
        role_id=role.id,
        full_name=payload.full_name.strip(),
        email=email_norm,
        password_hash=hash_password(payload.password),
        phone=payload.phone,
        is_active=True,
        is_first_login=payload.require_first_login_otp,
    )
    db.add(user)
    db.flush()

    perm_map = {p.module: p for p in payload.permissions}
    for mod in ALL_MODULES:
        p = perm_map.get(mod)
        db.add(
            UserPermission(
                user_id=user.id,
                module=mod,
                can_view=p.can_view if p else (mod in {"dashboard", "bookings", "calendar", "guests", "rooms"}),
                can_create=p.can_create if p else False,
                can_edit=p.can_edit if p else False,
                can_delete=p.can_delete if p else False,
                can_export=p.can_export if p else False,
            )
        )

    record_audit(db, current_user.id, "CREATE_USER", "user", user.id, new_values={"email": email_norm, "role": role.name})
    db.commit()
    db.refresh(user)
    return _format_user(user)


@router.patch("/{user_id}")
def update_user(
    user_id: str,
    payload: UpdateUserRequest,
    current_user: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    user = (
        db.query(User)
        .options(joinedload(User.role), joinedload(User.permissions))
        .filter(User.id == user_id, User.deleted_at.is_(None))
        .first()
    )
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    if user.id == current_user.id and payload.is_active is False:
        raise HTTPException(status_code=400, detail="You cannot deactivate your own owner account.")

    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.phone is not None:
        user.phone = payload.phone
    if payload.is_active is not None:
        user.is_active = payload.is_active
        if not payload.is_active:
            db.query(AuthSession).filter(
                AuthSession.user_id == user.id,
                AuthSession.revoked_at.is_(None),
            ).update({"revoked_at": datetime.now(timezone.utc)})
    if payload.role_name is not None:
        role = db.query(UserRole).filter(UserRole.name == payload.role_name).first()
        if not role:
            raise HTTPException(status_code=400, detail="Invalid role.")
        user.role_id = role.id
    if payload.password:
        user.password_hash = hash_password(payload.password)

    record_audit(db, current_user.id, "UPDATE_USER", "user", user.id, new_values={"is_active": user.is_active})
    db.commit()
    db.refresh(user)
    invalidate_auth_cache(user_id=user.id)
    return _format_user(user)


@router.put("/{user_id}/permissions")
def update_permissions(
    user_id: str,
    permissions: List[PermissionItem],
    current_user: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.id == user_id, User.deleted_at.is_(None)).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    db.query(UserPermission).filter(UserPermission.user_id == user.id).delete()
    for p in permissions:
        if p.module in ALL_MODULES:
            db.add(
                UserPermission(
                    user_id=user.id,
                    module=p.module,
                    can_view=p.can_view,
                    can_create=p.can_create,
                    can_edit=p.can_edit,
                    can_delete=p.can_delete,
                    can_export=p.can_export,
                )
            )
    record_audit(db, current_user.id, "UPDATE_PERMISSIONS", "user", user.id)
    db.commit()
    db.refresh(user)
    invalidate_auth_cache(user_id=user.id)
    return _format_user(user)


@router.delete("/{user_id}")
def delete_user(
    user_id: str,
    current_user: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    if user_id == current_user.id:
        raise HTTPException(status_code=400, detail="Cannot delete your own account.")
    user = db.query(User).filter(User.id == user_id, User.deleted_at.is_(None)).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    now = datetime.now(timezone.utc)
    user.is_active = False
    user.deleted_at = now
    db.query(AuthSession).filter(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)).update(
        {"revoked_at": now}
    )
    record_audit(db, current_user.id, "DELETE_USER", "user", user.id)
    db.commit()
    invalidate_auth_cache(user_id=user.id)
    return {"message": "User deactivated and archived."}
