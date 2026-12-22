import logging
import smtplib
from email.message import EmailMessage
from typing import Dict, Optional

from app.config import get_settings

logger = logging.getLogger("pms.email")

# In-memory dev/test OTP log keyed by recipient email (never returned in prod)
_DEV_LAST_EMAILS: Dict[str, Dict[str, str]] = {}


def send_email(to_email: str, subject: str, body_text: str, body_html: Optional[str] = None) -> bool:
    settings = get_settings()

    if not settings.SMTP_HOST.strip():
        logger.info("[DEV EMAIL] To=%s | Subject=%s | Body=%s", to_email, subject, body_text)
        _DEV_LAST_EMAILS[to_email.lower()] = {
            "subject": subject,
            "body_text": body_text,
        }
        return True

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.SMTP_FROM_EMAIL
    msg["To"] = to_email
    msg.set_content(body_text)
    if body_html:
        msg.add_alternative(body_html, subtype="html")

    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
        if settings.SMTP_USE_TLS:
            server.starttls()
        if settings.SMTP_USER and settings.SMTP_PASSWORD:
            server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        server.send_message(msg)
    return True


def send_otp_email(to_email: str, full_name: str, otp_code: str, purpose: str) -> bool:
    action_label = "First-Time Login Verification" if purpose == "otp_first_login" else "Password Reset Verification"
    subject = f"HostLedger PMS — {action_label} Code"
    body_text = (
        f"Hello {full_name},\n\n"
        f"Your verification code for {action_label} is: {otp_code}\n\n"
        f"This code expires in 10 minutes. Do not share this code with anyone.\n\n"
        f"— HostLedger PMS"
    )
    body_html = f"""
    <div style="font-family:Inter,Arial,sans-serif;max-width:520px;margin:0 auto;padding:24px;border:1px solid #e2e8f0;border-radius:12px;">
      <h2 style="color:#0f2942;margin-top:0;">{action_label}</h2>
      <p style="color:#334155;">Hello <strong>{full_name}</strong>,</p>
      <p style="color:#334155;">Use the verification code below to complete your request:</p>
      <div style="background:#f1f5f9;border-radius:8px;padding:16px;text-align:center;font-size:28px;font-weight:700;letter-spacing:6px;color:#0f2942;">
        {otp_code}
      </div>
      <p style="color:#64748b;font-size:13px;margin-top:16px;">This code expires in 10 minutes. If you did not request this, please ignore this email.</p>
    </div>
    """
    return send_email(to_email, subject, body_text, body_html)


def get_dev_last_email(to_email: str) -> Optional[Dict[str, str]]:
    return _DEV_LAST_EMAILS.get(to_email.lower())
