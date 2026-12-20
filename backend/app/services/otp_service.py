"""
Real Email (HTTPS API Relay + SMTP) 6-Digit OTP Verification & Passwordless Auth Service.

Security guarantees:
- Cryptographically secure 6-digit OTPs stored strictly as HMAC-SHA256 digests
  (never stored in plaintext in the database and NEVER returned in HTTP responses).
- Multi-transport delivery:
  1. HTTPS Port 443 Transactional Relays (works reliably on Render Free Tier where
     outbound SMTP ports 25/465/587 are blocked):
     - EMAIL_WEBHOOK_URL (Google Apps Script / custom HTTPS mail relay)
     - BREVO_API_KEY (Brevo Transactional Email API)
     - RESEND_API_KEY (Resend Email API)
  2. IPv4-first SMTP (Gmail App Password, Brevo SMTP, Outlook) for local/VPS hosts,
     with automatic 587 STARTTLS -> 465 SSL fallback.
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
import socket
import ssl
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
    webhook_ready = bool(_env("EMAIL_WEBHOOK_URL"))
    brevo_ready = bool(_env("BREVO_API_KEY"))
    resend_ready = bool(_env("RESEND_API_KEY"))
    smtp_ready = bool(_env("SMTP_HOST") and _env("SMTP_USER") and _env("SMTP_PASSWORD"))
    any_ready = webhook_ready or brevo_ready or resend_ready or smtp_ready
    mode = (
        "https_webhook"
        if webhook_ready
        else "brevo_api"
        if brevo_ready
        else "resend_api"
        if resend_ready
        else "smtp"
        if smtp_ready
        else "not_configured"
    )
    return {
        "email_smtp_configured": any_ready,
        "email_delivery_mode": mode,
        "otp_ttl_seconds": OTP_TTL_SECONDS,
        "resend_cooldown_seconds": OTP_RESEND_COOLDOWN_SECONDS,
        "max_attempts": OTP_MAX_ATTEMPTS,
    }


def _build_otp_bodies(code: str, purpose: str) -> Tuple[str, str, str]:
    is_reset = purpose == "reset"
    subject = (
        f"DermaScan AI — Password Reset Code: {code}"
        if is_reset
        else f"DermaScan AI — Your Verification Code: {code}"
    )
    purpose_label = "password reset" if is_reset else purpose
    heading = "Password Reset Code" if is_reset else "Account Verification Code"
    intro = (
        "Enter this 6-digit code on the DermaScan AI reset screen to choose a new password:"
        if is_reset
        else f"Enter this 6-digit verification code to confirm your {purpose}:"
    )
    ignore_note = (
        "If you did not request a password reset, you can safely ignore this email — your password will not change."
        if is_reset
        else "Never share it with anyone."
    )
    text_body = (
        f"Your DermaScan AI {purpose_label} code is: {code}\n\n"
        f"This code expires in {OTP_TTL_SECONDS // 60} minutes. "
        "Any previously sent OTP code is now invalid — always enter this latest 6-digit code. "
        "Do not share this code with anyone.\n"
        + ("If you did not request this, ignore this email.\n" if is_reset else "")
    )
    html_body = (
        f"""
        <div style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;max-width:460px;margin:auto;padding:28px;border:1px solid #27272a;border-radius:12px;background:#111216;color:#f4f4f5;">
          <p style="font-size:12px;font-weight:600;letter-spacing:0.08em;text-transform:uppercase;color:#a1a1aa;margin:0 0 8px;">DermaScan AI</p>
          <h2 style="color:#f4f4f5;font-size:20px;font-weight:600;margin:0 0 10px;">{heading}</h2>
          <p style="color:#a1a1aa;font-size:14px;line-height:1.5;margin:0 0 18px;">{intro}</p>
          <div style="font-size:32px;font-weight:700;letter-spacing:10px;color:#ffffff;background:#181a1f;border:1px solid #2e3138;padding:16px;text-align:center;border-radius:8px;margin:0 0 18px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;">
            {code}
          </div>
          <p style="color:#71717a;font-size:12px;margin:0;">This code expires in {OTP_TTL_SECONDS // 60} minutes. Any previously sent OTP code is now invalid — always enter this latest 6-digit code. {ignore_note}</p>
        </div>
        """.strip()
    )
    return subject, text_body, html_body


def _send_via_webhook(
    webhook_url: str, to_email: str, subject: str, text_body: str, html_body: str
) -> str:
    import httpx

    secret = _env("EMAIL_WEBHOOK_SECRET")
    payload = {
        "secret": secret,
        "to": to_email,
        "subject": subject,
        "text": text_body,
        "html": html_body,
    }
    resp = httpx.post(webhook_url, json=payload, timeout=18.0, follow_redirects=True)
    if resp.status_code >= 400:
        raise OtpError(f"Email relay returned HTTP {resp.status_code}.", status_code=502)
    try:
        body = resp.json()
        if isinstance(body, dict) and body.get("ok") is False:
            raise OtpError(f"Email relay rejected request: {body.get('error', 'unknown')}", status_code=502)
    except ValueError:
        pass
    return "https_webhook"


def _send_via_brevo(
    api_key: str, from_email: str, to_email: str, subject: str, text_body: str, html_body: str
) -> str:
    import httpx

    resp = httpx.post(
        "https://api.brevo.com/v3/smtp/email",
        headers={"api-key": api_key, "Content-Type": "application/json", "Accept": "application/json"},
        json={
            "sender": {"name": "DermaScan AI", "email": from_email},
            "to": [{"email": to_email}],
            "subject": subject,
            "htmlContent": html_body,
            "textContent": text_body,
        },
        timeout=15.0,
    )
    if resp.status_code >= 400:
        raise OtpError(f"Brevo email API failed (HTTP {resp.status_code}).", status_code=502)
    return "brevo_api"


def _send_via_resend(
    api_key: str, from_email: str, to_email: str, subject: str, text_body: str, html_body: str
) -> str:
    import httpx

    sender = from_email if "@" in from_email and "gmail.com" not in from_email.lower() else "DermaScan AI <onboarding@resend.dev>"
    resp = httpx.post(
        "https://api.resend.com/emails",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={
            "from": sender,
            "to": [to_email],
            "subject": subject,
            "html": html_body,
            "text": text_body,
        },
        timeout=15.0,
    )
    if resp.status_code >= 400:
        raise OtpError(f"Resend email API failed (HTTP {resp.status_code}).", status_code=502)
    return "resend_api"


def _resolve_ipv4_host(host: str, port: int) -> str:
    """Resolve IPv4 explicitly so hosts without IPv6 routing never raise Errno 101."""
    try:
        infos = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
        if infos:
            return infos[0][4][0]
    except Exception:
        pass
    return host


def _send_email_smtp(to_email: str, code: str, purpose: str) -> str:
    subject, text_body, html_body = _build_otp_bodies(code, purpose)

    # 1. Prefer HTTPS (Port 443) delivery relays when configured (required on Render Free Tier)
    webhook_url = _env("EMAIL_WEBHOOK_URL")
    brevo_key = _env("BREVO_API_KEY")
    resend_key = _env("RESEND_API_KEY")

    smtp_host = _env("SMTP_HOST").strip()
    smtp_port = int(_env("SMTP_PORT", "587") or "587")
    smtp_user = _env("SMTP_USER").strip()
    smtp_password = _env("SMTP_PASSWORD").strip().strip('"').strip("'")
    if "gmail.com" in smtp_host.lower():
        smtp_password = smtp_password.replace(" ", "")
    smtp_from = _env("SMTP_FROM_EMAIL") or smtp_user or "noreply@dermascan.ai"
    use_ssl = _env("SMTP_USE_SSL", "false").lower() in {"1", "true", "yes", "on"}

    if webhook_url:
        return _send_via_webhook(webhook_url, to_email, subject, text_body, html_body)
    if brevo_key:
        return _send_via_brevo(brevo_key, smtp_from, to_email, subject, text_body, html_body)
    if resend_key:
        return _send_via_resend(resend_key, smtp_from, to_email, subject, text_body, html_body)

    if not (smtp_host and smtp_user and smtp_password):
        raise OtpError(
            "Email OTP delivery is not configured yet. Set EMAIL_WEBHOOK_URL (recommended for cloud), "
            "BREVO_API_KEY, or SMTP_HOST/SMTP_USER/SMTP_PASSWORD in environment variables.",
            status_code=503,
        )

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = smtp_from
    msg["To"] = to_email
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    # 2. Connect using the real DNS hostname with verified SSL context so SNI / TLS
    # certificate validation always succeeds (avoiding raw-IP TLS hostname mismatch).
    # Automatically tries configured mode first, then falls back between 587 STARTTLS and 465 SSL.
    tls_context = ssl.create_default_context()
    last_exc: Optional[Exception] = None
    attempts = []
    if smtp_port == 465 or use_ssl:
        attempts.append((smtp_host, 465 if smtp_port == 587 else smtp_port, True))
        attempts.append((smtp_host, 587, False))
    else:
        attempts.append((smtp_host, smtp_port, False))
        attempts.append((smtp_host, 465, True))

    for host_addr, port_num, ssl_mode in attempts:
        try:
            if ssl_mode:
                with smtplib.SMTP_SSL(host_addr, port_num, timeout=15, context=tls_context) as server:
                    server.ehlo()
                    server.login(smtp_user, smtp_password)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(host_addr, port_num, timeout=15) as server:
                    server.ehlo()
                    try:
                        server.starttls(context=tls_context)
                    except TypeError:
                        server.starttls()
                    server.ehlo()
                    server.login(smtp_user, smtp_password)
                    server.send_message(msg)
            return "smtp"
        except smtplib.SMTPAuthenticationError:
            raise OtpError(
                "Email SMTP authentication failed. Check SMTP_USER and SMTP_PASSWORD (for Gmail, use a 16-character App Password).",
                status_code=502,
            )
        except Exception as exc:
            last_exc = exc

    err_text = str(last_exc or "Connection failed")
    if "101" in err_text or "unreachable" in err_text.lower() or "timed out" in err_text.lower() or "refused" in err_text.lower():
        raise OtpError(
            "Outbound SMTP ports (465/587) are blocked on this cloud host. Configure an HTTPS Email Relay (EMAIL_WEBHOOK_URL, BREVO_API_KEY, or RESEND_API_KEY) to send Email OTPs over Port 443.",
            status_code=502,
        )
    raise OtpError(f"Failed to send OTP email via SMTP: {err_text}", status_code=502)


def issue_otp(
    db: Session,
    channel: str,
    destination: str,
    purpose: str = "login",
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    ch, dest = normalize_destination(channel, destination)
    clean_purpose = (purpose or "login").strip().lower()
    if clean_purpose not in {"login", "register", "verify", "reset"}:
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

    if not get_otp_provider_status().get("email_smtp_configured"):
        raise OtpError(
            "Email OTP delivery is not configured yet. Set EMAIL_WEBHOOK_URL (recommended for cloud), "
            "BREVO_API_KEY, or SMTP_HOST/SMTP_USER/SMTP_PASSWORD in environment variables.",
            status_code=503,
        )

    prev_hash = latest.code_hash if latest is not None else None
    code = f"{secrets.randbelow(1_000_000):06d}"
    new_hash = _hash_otp(ch, dest, code)
    # Never reissue the exact same 6-digit code back-to-back on resend
    while prev_hash is not None and hmac.compare_digest(new_hash, prev_hash):
        code = f"{secrets.randbelow(1_000_000):06d}"
        new_hash = _hash_otp(ch, dest, code)

    # STRICT SECURITY: immediately invalidate ALL prior unused OTPs BEFORE sending the new email
    # and commit immediately so an old OTP can never survive even while email delivery is in flight.
    db.query(OtpChallenge).filter(
        OtpChallenge.channel == ch,
        OtpChallenge.destination == dest,
        OtpChallenge.used == 0,
    ).update({"used": 1}, synchronize_session=False)
    db.commit()

    delivery_mode = _send_email_smtp(dest, code, clean_purpose)

    # Invalidate again in case of any concurrent resend before inserting the new single active OTP
    db.query(OtpChallenge).filter(
        OtpChallenge.channel == ch,
        OtpChallenge.destination == dest,
        OtpChallenge.used == 0,
    ).update({"used": 1}, synchronize_session=False)

    code_hash = new_hash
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


def _consume_valid_challenge(
    db: Session,
    ch: str,
    dest: str,
    code: str,
    challenge_id: Optional[int] = None,
) -> OtpChallenge:
    """Strictly validate ONLY the single latest OTP challenge for `dest` (any resent OTP replaces older codes)."""
    clean_code = re.sub(r"\D", "", (code or "").strip())
    if len(clean_code) != 6:
        raise OtpError("Please enter the 6-digit OTP code.", 400)

    challenge = (
        db.query(OtpChallenge)
        .filter(
            OtpChallenge.channel == ch,
            OtpChallenge.destination == dest,
        )
        .order_by(OtpChallenge.id.desc())
        .first()
    )
    if challenge is None or challenge.used != 0:
        raise OtpError("No active OTP found. Please request a new OTP code.", 400)

    if challenge_id is not None and challenge.id != int(challenge_id):
        raise OtpError(
            "This OTP has been replaced by a newer code. Please enter the latest 6-digit OTP from your email.",
            400,
        )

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

    # Mark all challenges for this destination used so no older/parallel code can ever replay
    db.query(OtpChallenge).filter(
        OtpChallenge.channel == ch,
        OtpChallenge.destination == dest,
        OtpChallenge.used == 0,
    ).update({"used": 1}, synchronize_session=False)
    db.flush()
    return challenge


def verify_reset_otp(
    db: Session,
    email: str,
    code: str,
    challenge_id: Optional[int] = None,
) -> User:
    """Verify a password-reset OTP for `email` and return the matching account (never creates users)."""
    ch, dest = normalize_destination("email", email)
    user = db.query(User).filter(User.email == dest).first()
    if user is None:
        raise OtpError("Invalid or expired reset code. Please request a new code.", 400)
    challenge = _consume_valid_challenge(db, ch, dest, code, challenge_id=challenge_id)
    if (challenge.purpose or "") != "reset":
        db.rollback()
        raise OtpError("Invalid or expired reset code. Please request a new code.", 400)
    db.commit()
    return user


def verify_otp_and_resolve_user(
    db: Session,
    channel: str,
    destination: str,
    code: str,
    purpose: str = "login",
    current_user: Optional[User] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
    challenge_id: Optional[int] = None,
) -> Tuple[User, str, str]:
    ch, dest = normalize_destination(channel, destination)
    challenge = _consume_valid_challenge(db, ch, dest, code, challenge_id=challenge_id)
    if (challenge.purpose or "") == "reset":
        # Password-reset codes must never double as a sign-in / verification code.
        db.rollback()
        raise OtpError("No active OTP found. Please request a new OTP code.", 400)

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
