import secrets
from datetime import datetime, timedelta, timezone
from typing import Tuple

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.auth import AuthSession, User
from app.models.base import new_uuid
from app.services.email_service import send_otp_email
from app.services.security import hash_otp, verify_otp_hash


def _ensure_utc(dt: Optional[datetime] if False else datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def create_otp_challenge(
    db: Session,
    user: User,
    purpose: str,
    ip_address: str = "",
    user_agent: str = "",
) -> Tuple[AuthSession, str]:
    """Create or resend a rate-limited OTP challenge stored as a salted HMAC-SHA256 hash."""
    settings = get_settings()
    now = datetime.now(timezone.utc)

    # Check latest active challenge for cooldown
    existing = (
        db.query(AuthSession)
        .filter(
            AuthSession.user_id == user.id,
            AuthSession.session_type == purpose,
            AuthSession.revoked_at.is_(None),
            AuthSession.otp_verified_at.is_(None),
        )
        .order_by(AuthSession.created_at.desc())
        .first()
    )

    if existing and existing.otp_last_sent_at:
        elapsed = (now - _ensure_utc(existing.otp_last_sent_at)).total_seconds()
        if elapsed < settings.OTP_RESEND_COOLDOWN_SECONDS:
            wait = int(settings.OTP_RESEND_COOLDOWN_SECONDS - elapsed)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Please wait {wait} seconds before requesting a new OTP.",
            )
        existing.revoked_at = now

    otp_code = f"{secrets.randbelow(1_000_000):06d}"
    session_id = new_uuid()
    expires_at = now + timedelta(minutes=settings.OTP_EXPIRE_MINUTES)

    challenge = AuthSession(
        id=session_id,
        user_id=user.id,
        session_type=purpose,
        otp_hash=hash_otp(otp_code, session_id),
        otp_expires_at=expires_at,
        otp_attempts=0,
        otp_last_sent_at=now,
        ip_address=ip_address,
        user_agent=user_agent,
        expires_at=expires_at,
    )
    db.add(challenge)
    db.flush()

    send_otp_email(user.email, user.full_name, otp_code, purpose)
    return challenge, otp_code


def verify_otp_challenge(
    db: Session,
    user_id: str,
    purpose: str,
    otp_code: str,
    challenge_id: str | None = None,
) -> AuthSession:
    settings = get_settings()
    now = datetime.now(timezone.utc)

    query = db.query(AuthSession).filter(
        AuthSession.user_id == user_id,
        AuthSession.session_type == purpose,
        AuthSession.revoked_at.is_(None),
        AuthSession.otp_verified_at.is_(None),
    )
    if challenge_id:
        query = query.filter(AuthSession.id == challenge_id)

    challenge = query.order_by(AuthSession.created_at.desc()).first()
    if not challenge or not challenge.otp_hash or not challenge.otp_expires_at:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active OTP request found. Please request a new code.",
        )

    if now > _ensure_utc(challenge.otp_expires_at):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OTP code has expired. Please request a new code.",
        )

    if challenge.otp_attempts >= settings.OTP_MAX_ATTEMPTS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed OTP attempts. Please request a new code.",
        )

    if not verify_otp_hash(otp_code.strip(), challenge.id, challenge.otp_hash):
        challenge.otp_attempts += 1
        db.commit()
        remaining = max(0, settings.OTP_MAX_ATTEMPTS - challenge.otp_attempts)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid OTP code. {remaining} attempt(s) remaining.",
        )

    challenge.otp_verified_at = now
    db.flush()
    return challenge
