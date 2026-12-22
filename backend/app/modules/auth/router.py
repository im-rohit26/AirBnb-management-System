from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.database import get_db
from app.dependencies import get_current_user, invalidate_auth_cache
from app.models.auth import AuthSession, User
from app.models.base import new_uuid
from app.services.audit_service import record_audit
from app.services.email_service import get_dev_last_email
from app.services.otp_service import create_otp_challenge, verify_otp_challenge
from app.services.security import (
    create_access_token,
    generate_token,
    hash_password,
    hash_token,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1)


class VerifyOtpRequest(BaseModel):
    email: EmailStr
    otp_code: str = Field(min_length=6, max_length=6)
    challenge_id: Optional[str] = None


class ResendOtpRequest(BaseModel):
    email: EmailStr
    purpose: str = "otp_first_login"


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    email: EmailStr
    otp_code: str = Field(min_length=6, max_length=6)
    new_password: str = Field(min_length=8, max_length=128)


def _serialize_user(user: User) -> Dict[str, Any]:
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "phone": user.phone,
        "is_active": user.is_active,
        "is_first_login": user.is_first_login,
        "role": user.role.name if user.role else "staff_admin",
        "role_display_name": user.role.display_name if user.role else "Staff Admin",
        "permissions": [
            {
                "module": p.module,
                "can_view": p.can_view,
                "can_create": p.can_create,
                "can_edit": p.can_edit,
                "can_delete": p.can_delete,
                "can_export": p.can_export,
            }
            for p in (user.permissions or [])
        ],
    }


def _issue_session_tokens(
    db: Session,
    user: User,
    response: Response,
    request: Request,
) -> Dict[str, Any]:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    raw_refresh = generate_token(48)
    session_id = new_uuid()
    expires_at = now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)

    session = AuthSession(
        id=session_id,
        user_id=user.id,
        session_type="refresh",
        refresh_token_hash=hash_token(raw_refresh),
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        expires_at=expires_at,
        last_used_at=now,
    )
    db.add(session)
    user.last_active_at = now
    db.commit()

    access_token = create_access_token(
        user_id=user.id,
        role=user.role.name if user.role else "staff_admin",
        session_id=session_id,
    )

    response.set_cookie(
        key="pms_refresh_token",
        value=raw_refresh,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="lax",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path="/api/v1/auth",
    )

    return {
        "requires_otp": False,
        "access_token": access_token,
        "refresh_token": raw_refresh,
        "token_type": "bearer",
        "user": _serialize_user(user),
    }


@router.post("/login")
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    settings = get_settings()
    now = datetime.now(timezone.utc)
    email_norm = payload.email.strip().lower()

    user = (
        db.query(User)
        .options(joinedload(User.role), joinedload(User.permissions))
        .filter(User.email == email_norm, User.deleted_at.is_(None))
        .first()
    )
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account has been deactivated. Contact the property owner.",
        )

    if user.locked_until and now < _ensure_utc(user.locked_until):
        mins = int((_ensure_utc(user.locked_until) - now).total_seconds() // 60) + 1
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Account temporarily locked due to failed attempts. Try again in {mins} minute(s).",
        )

    if not verify_password(payload.password, user.password_hash):
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= settings.LOGIN_MAX_ATTEMPTS:
            user.locked_until = now + timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)
            user.failed_login_attempts = 0
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    user.failed_login_attempts = 0
    user.locked_until = None

    # First-time login requires email OTP verification
    if user.is_first_login:
        challenge, _ = create_otp_challenge(
            db,
            user,
            purpose="otp_first_login",
            ip_address=request.client.host if request.client else "",
            user_agent=request.headers.get("user-agent", ""),
        )
        db.commit()
        result: Dict[str, Any] = {
            "requires_otp": True,
            "challenge_id": challenge.id,
            "email": user.email,
            "message": "First-time login verification code sent to your registered email.",
        }
        if settings.DEBUG and not settings.SMTP_HOST.strip():
            result["dev_otp_hint"] = (get_dev_last_email(user.email) or {}).get("body_text", "")
        return result

    user.last_password_login_at = now
    record_audit(
        db,
        user.id,
        "LOGIN_SUCCESS",
        "auth",
        user.id,
        ip_address=request.client.host if request.client else None,
    )
    return _issue_session_tokens(db, user, response, request)


@router.post("/verify-otp")
def verify_first_login_otp(
    payload: VerifyOtpRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    email_norm = payload.email.strip().lower()
    user = (
        db.query(User)
        .options(joinedload(User.role), joinedload(User.permissions))
        .filter(User.email == email_norm, User.deleted_at.is_(None))
        .first()
    )
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Account not found or inactive.")

    verify_otp_challenge(
        db,
        user_id=user.id,
        purpose="otp_first_login",
        otp_code=payload.otp_code,
        challenge_id=payload.challenge_id,
    )

    now = datetime.now(timezone.utc)
    user.is_first_login = False
    user.email_verified_at = now
    user.last_password_login_at = now
    record_audit(
        db,
        user.id,
        "FIRST_LOGIN_OTP_VERIFIED",
        "auth",
        user.id,
        ip_address=request.client.host if request.client else None,
    )
    return _issue_session_tokens(db, user, response, request)


@router.post("/resend-otp")
def resend_otp(
    payload: ResendOtpRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    settings = get_settings()
    if payload.purpose not in {"otp_first_login", "otp_password_reset"}:
        raise HTTPException(status_code=400, detail="Invalid OTP purpose.")

    user = (
        db.query(User)
        .filter(User.email == payload.email.strip().lower(), User.deleted_at.is_(None))
        .first()
    )
    if not user or not user.is_active:
        return {"message": "If an active account exists, a new verification code has been sent."}

    challenge, _ = create_otp_challenge(
        db,
        user,
        purpose=payload.purpose,
        ip_address=request.client.host if request.client else "",
        user_agent=request.headers.get("user-agent", ""),
    )
    db.commit()
    res: Dict[str, Any] = {
        "challenge_id": challenge.id,
        "message": "A new verification code has been sent to your email.",
    }
    if settings.DEBUG and not settings.SMTP_HOST.strip():
        res["dev_otp_hint"] = (get_dev_last_email(user.email) or {}).get("body_text", "")
    return res


@router.post("/refresh")
def refresh_access_token(
    request: Request,
    response: Response,
    pms_refresh_token: Optional[str] = Cookie(default=None),
    body_token: Optional[Dict[str, str]] = None,
    db: Session = Depends(get_db),
):
    settings = get_settings()
    raw_token = pms_refresh_token or (body_token.get("refresh_token") if body_token else None)
    if not raw_token:
        raise HTTPException(status_code=401, detail="Refresh token missing.")

    token_hash = hash_token(raw_token)
    session = (
        db.query(AuthSession)
        .filter(
            AuthSession.refresh_token_hash == token_hash,
            AuthSession.session_type == "refresh",
            AuthSession.revoked_at.is_(None),
        )
        .first()
    )
    now = datetime.now(timezone.utc)
    if not session or now > _ensure_utc(session.expires_at):
        raise HTTPException(status_code=401, detail="Session expired. Please sign in again.")

    user = (
        db.query(User)
        .options(joinedload(User.role), joinedload(User.permissions))
        .filter(User.id == session.user_id, User.deleted_at.is_(None))
        .first()
    )
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Account inactive or not found.")

    # Enforce 7-day inactivity password re-authentication
    last_check = user.last_active_at or user.last_password_login_at
    if last_check and (now - _ensure_utc(last_check)) > timedelta(days=settings.INACTIVITY_REAUTH_DAYS):
        session.revoked_at = now
        db.commit()
        raise HTTPException(
            status_code=401,
            detail="You have not logged in for 7 days. Please enter your password again.",
        )

    # Rotate refresh token
    new_raw = generate_token(48)
    session.refresh_token_hash = hash_token(new_raw)
    session.last_used_at = now
    session.expires_at = now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    user.last_active_at = now
    db.commit()

    access_token = create_access_token(
        user_id=user.id,
        role=user.role.name if user.role else "staff_admin",
        session_id=session.id,
    )
    response.set_cookie(
        key="pms_refresh_token",
        value=new_raw,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="lax",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path="/api/v1/auth",
    )
    return {
        "access_token": access_token,
        "refresh_token": new_raw,
        "token_type": "bearer",
        "user": _serialize_user(user),
    }


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sid = getattr(request.state, "session_id", None)
    if sid:
        session = db.query(AuthSession).filter(AuthSession.id == sid).first()
        if session:
            session.revoked_at = datetime.now(timezone.utc)
    record_audit(db, current_user.id, "LOGOUT", "auth", current_user.id)
    db.commit()
    invalidate_auth_cache(user_id=current_user.id, session_id=sid)
    response.delete_cookie("pms_refresh_token", path="/api/v1/auth")
    return {"message": "Logged out successfully."}


@router.post("/forgot-password")
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    settings = get_settings()
    user = (
        db.query(User)
        .filter(User.email == payload.email.strip().lower(), User.deleted_at.is_(None))
        .first()
    )
    res: Dict[str, Any] = {
        "message": "If an account with that email exists, a password reset OTP has been sent."
    }
    if user and user.is_active:
        challenge, _ = create_otp_challenge(
            db,
            user,
            purpose="otp_password_reset",
            ip_address=request.client.host if request.client else "",
            user_agent=request.headers.get("user-agent", ""),
        )
        db.commit()
        res["challenge_id"] = challenge.id
        if settings.DEBUG and not settings.SMTP_HOST.strip():
            res["dev_otp_hint"] = (get_dev_last_email(user.email) or {}).get("body_text", "")
    return res


@router.post("/reset-password")
def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    user = (
        db.query(User)
        .filter(User.email == payload.email.strip().lower(), User.deleted_at.is_(None))
        .first()
    )
    if not user or not user.is_active:
        raise HTTPException(status_code=400, detail="Invalid reset request.")

    verify_otp_challenge(
        db,
        user_id=user.id,
        purpose="otp_password_reset",
        otp_code=payload.otp_code,
    )

    now = datetime.now(timezone.utc)
    user.password_hash = hash_password(payload.new_password)
    user.is_first_login = False
    user.email_verified_at = user.email_verified_at or now
    user.failed_login_attempts = 0
    user.locked_until = None

    # Revoke all existing active sessions after password reset
    db.query(AuthSession).filter(
        AuthSession.user_id == user.id,
        AuthSession.session_type == "refresh",
        AuthSession.revoked_at.is_(None),
    ).update({"revoked_at": now})

    record_audit(
        db,
        user.id,
        "PASSWORD_RESET",
        "auth",
        user.id,
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    invalidate_auth_cache(user_id=user.id)
    return {"message": "Password updated successfully. Please sign in with your new password."}


@router.get("/me")
def get_me(current_user: User = Depends(get_current_user)):
    return _serialize_user(current_user)
