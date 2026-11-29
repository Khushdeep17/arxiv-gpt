"""Email dispatch service using the Resend API.

Gracefully degrades to console logging when RESEND_API_KEY is absent (local dev).
"""
import html
import logging
from typing import Optional

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

RESEND_API_URL = "https://api.resend.com/emails"


def _build_reset_html(reset_link: str) -> str:
    safe_link = html.escape(reset_link, quote=True)
    return f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"></head>
<body style="font-family:sans-serif;background:#0f1117;color:#e2e8f0;padding:40px;">
  <div style="max-width:520px;margin:auto;background:#1a1d2e;border-radius:12px;padding:40px;border:1px solid #2d3148;">
    <h1 style="color:#818cf8;font-size:24px;margin-bottom:8px;">Reset your password</h1>
    <p style="color:#94a3b8;margin-bottom:24px;">
      We received a request to reset the password for your arXiv-GPT account.
      Click the button below to set a new password. This link expires in 15 minutes.
    </p>
    <a href="{safe_link}"
       style="display:inline-block;background:#4f46e5;color:#fff;text-decoration:none;
              padding:12px 28px;border-radius:8px;font-weight:600;font-size:15px;">
      Reset Password
    </a>
    <p style="color:#64748b;font-size:13px;margin-top:28px;">
      If you did not request a password reset, you can safely ignore this email.
      Your password will remain unchanged.
    </p>
    <p style="color:#64748b;font-size:12px;margin-top:4px;">
      Or copy this link: <a href="{safe_link}" style="color:#818cf8;">{safe_link}</a>
    </p>
  </div>
</body>
</html>"""


async def send_password_reset_email(to_email: str, reset_token: str) -> bool:
    """Send a password-reset email via Resend.

    Returns True on success, False on any failure.
    Falls back to console logging when RESEND_API_KEY is not configured.
    """
    reset_link = f"{settings.FRONTEND_URL.rstrip('/')}/reset-password?token={reset_token}"

    if not settings.RESEND_API_KEY:
        if not settings.RENDER:
            # Dev fallback — log the link so developers can test locally without an API key
            logger.warning(
                "RESEND_API_KEY not configured. Password reset link (dev only): %s",
                reset_link,
            )
            return True  # Treat as success so local dev testing stays convenient
        logger.error(
            "RESEND_API_KEY not configured in production; password reset email skipped for %s.",
            to_email,
        )
        return False

    payload = {
        "from": settings.RESEND_FROM_EMAIL,
        "to": [to_email],
        "subject": "Reset your arXiv-GPT password",
        "html": _build_reset_html(reset_link),
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                RESEND_API_URL,
                json=payload,
                headers={
                    "Authorization": f"Bearer {settings.RESEND_API_KEY}",
                    "Content-Type": "application/json",
                },
            )
            if response.status_code in (200, 201):
                logger.info("Password reset email sent to %s", to_email)
                return True
            else:
                logger.error(
                    "Resend API returned %s for %s: %s",
                    response.status_code,
                    to_email,
                    response.text[:200],
                )
                if not settings.RENDER:
                    logger.warning(
                        "Resend delivery failed in local dev. Fallback password reset link: %s",
                        reset_link,
                    )
                return False
    except Exception as exc:
        logger.exception("Failed to send password reset email to %s: %s", to_email, exc)
        if not settings.RENDER:
            logger.warning(
                "Resend request errored in local dev. Fallback password reset link: %s",
                reset_link,
            )
        return False
