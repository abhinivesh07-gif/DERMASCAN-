"""
Real Email (SMTP) 6-Digit OTP Verification & Passwordless Auth Service.

Security guarantees:
- Cryptographically secure 6-digit OTPs stored strictly as HMAC-SHA256 digests
  (never stored in plaintext in SQLite and NEVER returned in HTTP responses).
- Real email delivery ONLY via SMTP (Gmail App Password, Brevo, Outlook, etc.).
- 5-minute expiration, 20-second resend cooldown, 5-attempt lockout, single-use.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
import hashlib
import hmac
import os
import re
import secrets
import smtplib
from typing import Any, Dict, Optional, Tuple

from sqlalchemy.orm import Session

from app.config import ENV_PATH, settings
from app.models.tables import OtpChallenge, User
from app.services.auth_service import hash_password

OTP_TTL_SECONDS = 300  # 5 minutes
OTP_RESEND_COOLDOWN_SECONDS = 20
OTP_MAX_ATTEMPTS = 5

_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]{2,}$")


class OtpError(ValueError):
    """Structured OTP validation/delivery/verification error with HTTP status code."""

    def __init__(self, message: str, status_code: int = 400, retry_after_seconds: int = 0):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds


def _env(name: str, default: str = "") -> str:
    if not os.getenv("PYTEST_CURRENT_TEST"):
        try:
            from dotenv import dotenv_values

            if ENV_PATH.exists():
                vals = dotenv_values(ENV_PATH)
                file_val = vals.get(name)
                if file_val:
                    return str(file_val).strip()
        except Exception:
            pass
    val = os.getenv(name)
    if val is not None:
        return val.strip()
    return str(getattr(settings, name, default) or default).strip()


def normalize_email(raw: str) -> str:
    cleaned = (raw or "").strip().lower()
    if not _EMAIL_RE.match(cleaned) or len(cleaned) > 120:
        raise OtpError("Please enter a valid email address (for example: name@example.com).", 400)
    return cleaned


def normalize_destination(channel: str, destination: str) -> Tuple[str, str]:
    ch = (channel or "email").strip().lower()
    if ch != "email":
        raise OtpError("Only Email OTP verification is supported.", 400)
    return "email", normalize_email(destination)


def mask_destination(channel: str, destination: str) -> str:
    if "@" in destination:
        local, domain = destination.split("@", 1)
        if len(local) <= 2:
            masked_local = local[0] + "*"
        else:
            masked_local = local[:2] + ("*" * min(5, len(local) - 2))
        return f"{masked_local}@{domain}"
    return destination


def _hash_otp(channel: str, destination: str, code: str) -> str:
    msg = f"{channel}:{destination}:{code}".encode("utf-8")
    return hmac.new(settings.SECRET_KEY.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def get_otp_provider_status() -> Dict[str, Any]:
    smtp_ready = bool(_env("SMTP_HOST") and _env("SMTP_USER") and _env("SMTP_PASSWORD"))
    return {
        "email_smtp_configured": smtp_ready,
        "email_delivery_mode": "smtp" if smtp_ready else "not_configured",
        "otp_ttl_seconds": OTP_TTL_SECONDS,
        "resend_cooldown_seconds": OTP_RESEND_COOLDOWN_SECONDS,
        "max_attempts": OTP_MAX_ATTEMPTS,
    }


def _send_email_smtp(to_email: str, code: str, purpose: str) -> str:
    smtp_host = _env("SMTP_HOST")
    smtp_port = int(_env("SMTP_PORT", "587") or "587")
    smtp_user = _env("SMTP_USER")
    smtp_password = _env("SMTP_PASSWORD")
    if "gmail.com" in smtp_host.lower():
        smtp_password = smtp_password.replace(" ", "")
    smtp_from = _env("SMTP_FROM_EMAIL") or smtp_user
    use_ssl = _env("SMTP_USE_SSL", "false").lower() in {"1", "true", "yes", "on"}

    if not (smtp_host and smtp_user and smtp_password):
        raise OtpError(
            "Email OTP delivery is not configured yet. Add SMTP_HOST, SMTP_PORT, SMTP_USER, "
            "and SMTP_PASSWORD in your environment variables to send real OTP emails.",
            status_code=503,
        )

    msg = EmailMessage()
    msg["Subject"] = f"DermaScan AI — Your Verification Code: {code}"
    msg["From"] = smtp_from
    msg["To"] = to_email
    msg.set_content(
        f"Your DermaScan AI {purpose} verification code is: {code}\n\n"
        f"This code expires in {OTP_TTL_SECONDS // 60} minutes. "
        "Do not share this code with anyone.\n"
    )
    msg.add_alternative(
        f"""
        <div style="font-family:Arial,sans-serif;max-width:460px;margin:auto;padding:24px;border:1px solid #1e293b;border-radius:14px;background:#0b1324;color:#f1f5f9;">
          <h2 style="color:#38bdf8;margin:0 0 8px;">DermaScan AI Verification</h2>
          <p style="color:#cbd5e1;font-size:14px;">Enter this 6-digit OTP on DermaScan AI to complete your {purpose}:</p>
          <div style="font-size:32px;font-weight:800;letter-spacing:8px;color:#38bdf8;background:#0f1d36;border:1px solid #1e3a5f;padding:16px;text-align:center;border-radius:10px;margin:16px 0;">
            {code}
          </div>
          <p style="color:#94a3b8;font-size:12px;">Valid for {OTP_TTL_SECONDS // 60} minutes. Never share this code with anyone.</p>
        </div>
        """,
        subtype="html",
    )

    try:
        if use_ssl:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=15) as server:
                server.login(smtp_user, smtp_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(smtp_user, smtp_password)
                server.send_message(msg)
    except smtplib.SMTPAuthenticationError:
        raise OtpError(
            "Email SMTP authentication failed. Check SMTP_USER and SMTP_PASSWORD (for Gmail, use a 16-character App Password).",
            status_code=502,
        )
    except Exception as exc:
        raise OtpError(f"Failed to send OTP email via SMTP: {exc}", status_code=502)

    return "smtp"


def issue_otp(
    db: Session,
    channel: str,
    destination: str,
    purpose: str = "login",
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    ch, dest = normalize_destination(channel, destination)
    clean_purpose = (purpose or "login").strip().lower()
    if clean_purpose not in {"login", "register", "verify"}:
        clean_purpose = "login"

    now = datetime.now(timezone.utc)

    latest = (
        db.query(OtpChallenge)
        .filter(
            OtpChallenge.channel == ch,
            OtpChallenge.destination == dest,
        )
        .order_by(OtpChallenge.id.desc())
        .first()
    )
    if latest is not None:
        elapsed = (now - _as_utc(latest.created_at)).total_seconds()
        if elapsed < OTP_RESEND_COOLDOWN_SECONDS:
            wait_sec = max(1, int(OTP_RESEND_COOLDOWN_SECONDS - elapsed))
            raise OtpError(
                f"Please wait {wait_sec}s before requesting another OTP.",
                status_code=429,
                retry_after_seconds=wait_sec,
            )

    code = f"{secrets.randbelow(1_000_000):06d}"
    delivery_mode = _send_email_smtp(dest, code, clean_purpose)

    # Invalidate older unused challenges only AFTER real delivery succeeds
    db.query(OtpChallenge).filter(
        OtpChallenge.channel == ch,
        OtpChallenge.destination == dest,
        OtpChallenge.used == 0,
    ).update({"used": 1})

    code_hash = _hash_otp(ch, dest, code)
    expires_at = now + timedelta(seconds=OTP_TTL_SECONDS)

    challenge = OtpChallenge(
        user_id=user_id,
        channel=ch,
        destination=dest,
        purpose=clean_purpose,
        code_hash=code_hash,
        attempts=0,
        max_attempts=OTP_MAX_ATTEMPTS,
        used=0,
        delivery_mode=delivery_mode,
        expires_at=expires_at,
        created_at=now,
    )
    db.add(challenge)
    db.commit()
    db.refresh(challenge)

    masked = mask_destination(ch, dest)
    return {
        "status": "otp_sent",
        "challenge_id": challenge.id,
        "channel": ch,
        "destination": dest,
        "masked_destination": masked,
        "purpose": clean_purpose,
        "delivery_mode": delivery_mode,
        "expires_in_seconds": OTP_TTL_SECONDS,
        "cooldown_seconds": OTP_RESEND_COOLDOWN_SECONDS,
        "message": (
            f"A 6-digit OTP has been sent to your email inbox ({masked}). "
            f"Check your email and enter the code below (valid for {OTP_TTL_SECONDS // 60} minutes)."
        ),
    }


def _generate_unique_username(db: Session, base: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_]", "_", (base or "user").strip())[:40].strip("_")
    if len(clean) < 3:
        clean = f"user_{secrets.token_hex(3)}"
    candidate = clean
    suffix = 1
    while db.query(User).filter(User.username == candidate).first() is not None:
        candidate = f"{clean[:32]}_{suffix}"
        suffix += 1
    return candidate


def verify_otp_and_resolve_user(
    db: Session,
    channel: str,
    destination: str,
    code: str,
    purpose: str = "login",
    current_user: Optional[User] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> Tuple[User, str, str]:
    ch, dest = normalize_destination(channel, destination)
    clean_code = re.sub(r"\D", "", (code or "").strip())
    if len(clean_code) != 6:
        raise OtpError("Please enter the 6-digit OTP code.", 400)

    challenge = (
        db.query(OtpChallenge)
        .filter(
            OtpChallenge.channel == ch,
            OtpChallenge.destination == dest,
            OtpChallenge.used == 0,
        )
        .order_by(OtpChallenge.id.desc())
        .first()
    )
    if challenge is None:
        raise OtpError("No active OTP found. Please request a new OTP code.", 400)

    now = datetime.now(timezone.utc)
    if now > _as_utc(challenge.expires_at):
        challenge.used = 1
        db.commit()
        raise OtpError("This OTP has expired. Please request a fresh 6-digit OTP.", 400)

    if challenge.attempts >= challenge.max_attempts:
        challenge.used = 1
        db.commit()
        raise OtpError("Too many incorrect OTP attempts. Please request a new OTP.", 429)

    expected_hash = _hash_otp(ch, dest, clean_code)
    if not hmac.compare_digest(challenge.code_hash, expected_hash):
        challenge.attempts += 1
        remaining = max(0, challenge.max_attempts - challenge.attempts)
        if remaining == 0:
            challenge.used = 1
        db.commit()
        if remaining == 0:
            raise OtpError("Incorrect OTP. Maximum attempts reached — please request a new OTP.", 400)
        raise OtpError(f"Invalid OTP code. {remaining} attempt(s) remaining.", 400)

    challenge.used = 1
    db.flush()

    clean_purpose = (purpose or challenge.purpose or "login").strip().lower()

    if clean_purpose == "verify" and current_user is not None:
        other = db.query(User).filter(User.email == dest, User.id != current_user.id).first()
        if other is not None:
            raise OtpError("This email address is already linked to another account.", 409)
        current_user.email = dest
        current_user.email_verified = 1
        db.commit()
        db.refresh(current_user)
        return current_user, ch, dest

    user = db.query(User).filter(User.email == dest).first()
    if user is not None:
        user.email_verified = 1
        db.commit()
        db.refresh(user)
        return user, ch, dest

    requested_uname = (username or "").strip()
    if requested_uname:
        if len(requested_uname) < 3:
            raise OtpError("Username must be at least 3 characters.", 400)
        if db.query(User).filter(User.username == requested_uname).first() is not None:
            raise OtpError("That username is already taken. Please choose another.", 409)
        final_username = requested_uname
    else:
        final_username = _generate_unique_username(db, dest.split("@", 1)[0])

    raw_pass = (password or "").strip()
    if raw_pass and len(raw_pass) < 6:
        raise OtpError("Password must be at least 6 characters.", 400)
    final_pass = raw_pass if raw_pass else secrets.token_urlsafe(24)

    new_user = User(
        username=final_username,
        email=dest,
        email_verified=1,
        password_hash=hash_password(final_pass),
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user, ch, dest
