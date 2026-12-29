"""Pluggable transactional email adapter (Resend API, SMTP TLS, or dev log sink)."""

import logging
import smtplib
from email.message import EmailMessage

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


def send_email(*, to_email: str, subject: str, text_body: str) -> bool:
    """Send a transactional email via configured provider. Never logs credentials/tokens."""
    settings = get_settings()

    if settings.resend_api_key:
        try:
            response = httpx.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {settings.resend_api_key}"},
                json={
                    "from": settings.email_from,
                    "to": [to_email],
                    "subject": subject,
                    "text": text_body,
                },
                timeout=10.0,
            )
            response.raise_for_status()
            return True
        except httpx.HTTPError as exc:
            logger.error("Resend email delivery failed", extra={"extra_data": {"err": str(exc)}})
            return False

    if settings.smtp_host:
        try:
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = settings.email_from
            msg["To"] = to_email
            msg.set_content(text_body)
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
                smtp.starttls()
                if settings.smtp_user:
                    smtp.login(settings.smtp_user, settings.smtp_password)
                smtp.send_message(msg)
            return True
        except OSError as exc:
            logger.error("SMTP email delivery failed", extra={"extra_data": {"err": str(exc)}})
            return False

    # Development/test fallback: log dispatch event WITHOUT exposing token URLs in logs.
    logger.info(
        "Email queued via dev console sink (configure SMTP or RESEND_API_KEY for real delivery)",
        extra={"extra_data": {"subject": subject, "recipient_domain": to_email.split("@")[-1]}},
    )
    return True


def send_verification_email(*, to_email: str, full_name: str, token: str) -> bool:
    base_url = get_settings().frontend_base_url.rstrip("/")
    link = f"{base_url}/verify-email?token={token}"
    body = (
        f"Hello {full_name},\n\n"
        f"Verify your SyllabusSync email address using the link below:\n{link}\n\n"
        "This link expires in 24 hours. If you did not create an account, ignore this email."
    )
    return send_email(to_email=to_email, subject="Verify your SyllabusSync email", text_body=body)


def send_password_reset_email(*, to_email: str, full_name: str, token: str) -> bool:
    base_url = get_settings().frontend_base_url.rstrip("/")
    link = f"{base_url}/reset-password?token={token}"
    body = (
        f"Hello {full_name},\n\n"
        f"Reset your SyllabusSync password using the link below:\n{link}\n\n"
        "This link expires in 30 minutes. If you did not request a reset, ignore this email."
    )
    return send_email(to_email=to_email, subject="Reset your SyllabusSync password", text_body=body)
