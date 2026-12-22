from datetime import datetime, timedelta, timezone
from threading import Lock
import time
from types import SimpleNamespace
from typing import Callable, Optional

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.database import get_db
from app.models.auth import AuthSession, User
from app.services.security import decode_access_token

bearer_scheme = HTTPBearer(auto_error=False)

_AUTH_CACHE_TTL_SECONDS = 20.0
_LAST_ACTIVE_THROTTLE_SECONDS = 300
_auth_cache: dict[tuple[str, str], tuple[float, SimpleNamespace]] = {}
_auth_cache_lock = Lock()


def invalidate_auth_cache(user_id: Optional[str] = None, session_id: Optional[str] = None) -> None:
    """Clear cached auth snapshots for a specific user/session or all entries."""
    with _auth_cache_lock:
        if user_id is None and session_id is None:
            _auth_cache.clear()
            return
        to_delete = [
            k
            for k in _auth_cache
            if (user_id is None or k[0] == user_id) and (session_id is None or k[1] == session_id)
        ]
        for k in to_delete:
            _auth_cache.pop(k, None)


def _snapshot_user(user: User) -> SimpleNamespace:
    role_snap = (
        SimpleNamespace(name=user.role.name, display_name=user.role.display_name)
        if user.role
        else None
    )
    perms_snap = [
        SimpleNamespace(
            module=p.module,
            can_view=bool(p.can_view),
            can_create=bool(p.can_create),
            can_edit=bool(p.can_edit),
            can_delete=bool(p.can_delete),
            can_export=bool(p.can_export),
        )
        for p in (user.permissions or [])
    ]
    return SimpleNamespace(
        id=user.id,
        full_name=user.full_name,
        email=user.email,
        phone=user.phone,
        is_active=bool(user.is_active),
        is_first_login=bool(user.is_first_login),
        role=role_snap,
        permissions=perms_snap,
    )


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Access token expired.",
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
        )

    user_id = payload.get("sub")
    session_id = payload.get("sid")
    if not user_id or not session_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed token.")

    cache_key = (str(user_id), str(session_id))
    now_mono = time.monotonic()
    with _auth_cache_lock:
        cached = _auth_cache.get(cache_key)
        if cached and cached[0] > now_mono:
            request.state.session_id = session_id
            return cached[1]

    user = (
        db.query(User)
        .options(joinedload(User.role), joinedload(User.permissions))
        .filter(User.id == user_id, User.deleted_at.is_(None))
        .first()
    )
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account inactive or not found.")

    session = (
        db.query(AuthSession)
        .filter(
            AuthSession.id == session_id,
            AuthSession.user_id == user.id,
            AuthSession.session_type == "refresh",
            AuthSession.revoked_at.is_(None),
        )
        .first()
    )
    now = datetime.now(timezone.utc)
    if not session or now > _ensure_utc(session.expires_at):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired or logged out.")

    settings = get_settings()
    # 7-day inactivity / password re-auth rule
    if user.last_password_login_at:
        if (now - _ensure_utc(user.last_password_login_at)) > timedelta(days=settings.INACTIVITY_REAUTH_DAYS):
            if user.last_active_at and (now - _ensure_utc(user.last_active_at)) > timedelta(
                days=settings.INACTIVITY_REAUTH_DAYS
            ):
                session.revoked_at = now
                db.commit()
                invalidate_auth_cache(user_id=user.id, session_id=session_id)
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Session inactive for over 7 days. Please sign in with your password again.",
                )

    # Throttle activity timestamp writes to avoid a DB commit on every GET request
    last_used = _ensure_utc(session.last_used_at) if session.last_used_at else None
    if last_used is None or (now - last_used).total_seconds() >= _LAST_ACTIVE_THROTTLE_SECONDS:
        user.last_active_at = now
        session.last_used_at = now
        db.commit()

    snapshot = _snapshot_user(user)
    with _auth_cache_lock:
        _auth_cache[cache_key] = (now_mono + _AUTH_CACHE_TTL_SECONDS, snapshot)
    request.state.session_id = session_id
    return snapshot


def require_super_admin(current_user: User = Depends(get_current_user)) -> User:
    if not current_user.role or current_user.role.name != "super_admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Owner / Super Admin privileges required.",
        )
    return current_user


def has_permission(user: User, module: str, action: str = "view") -> bool:
    if user.role and user.role.name == "super_admin":
        return True
    action_col = f"can_{action}"
    for perm in user.permissions:
        if perm.module == module:
            return bool(getattr(perm, action_col, False))
    return False


def require_permission(module: str, action: str = "view") -> Callable:
    def _checker(current_user: User = Depends(get_current_user)) -> User:
        if not has_permission(current_user, module, action):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"You do not have permission to {action} {module}.",
            )
        return current_user

    return _checker
