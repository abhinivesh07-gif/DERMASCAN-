"""
User Authentication (Register, Login, Logout, Forgot Password, Password Reset,
Session Profile) + Local User Management Routes.
Works 100% locally offline with bcrypt + signed HMAC session tokens and is
structured for seamless Supabase Auth integration when configured.
"""

from __future__ import annotations

from datetime import datetime, timezone
import os
import re
import secrets
from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.database.db import get_db
from app.models.tables import (
    AnalysisRecord,
    AssistantConversation,
    AssistantMessage,
    OtpChallenge,
    User,
)
from app.schemas.schemas import UserCreateRequest, UserLoginRequest, UserResponse
from app.services.analysis_service import cleanup_record_files
from app.services.auth_service import (
    DEFAULT_LOCAL_USERNAME,
    consume_password_reset_token,
    create_password_reset_token,
    create_session_token,
    ensure_default_local_user,
    hash_password,
    resolve_user,
    revoke_session_token,
    verify_password,
    verify_session_token,
)
from app.services.firebase_auth_service import (
    FirebaseAuthError,
    get_public_firebase_config,
    verify_firebase_id_token,
)
from app.services.otp_service import (
    OtpError,
    get_otp_provider_status,
    issue_otp,
    verify_otp_and_resolve_user,
    verify_reset_otp,
)

router = APIRouter(tags=["Authentication & Local Users"])


class AuthSessionResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class ForgotPasswordRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=120)


class ResetPasswordRequest(BaseModel):
    email: str = Field(default="", max_length=120)
    code: str = Field(default="", max_length=12)
    challenge_id: Optional[int] = Field(default=None)
    reset_token: str = Field(default="", max_length=256)  # local-development fallback only
    new_password: str = Field(..., min_length=6, max_length=128)


class OtpSendRequest(BaseModel):
    channel: str = Field(default="email", description="'email'")
    destination: str = Field(..., min_length=5, max_length=160)
    purpose: str = Field(default="login", max_length=24)


class OtpVerifyRequest(BaseModel):
    channel: str = Field(default="email", description="'email'")
    destination: str = Field(..., min_length=5, max_length=160)
    code: str = Field(..., min_length=4, max_length=12)
    purpose: str = Field(default="login", max_length=24)
    challenge_id: Optional[int] = Field(default=None)
    username: Optional[str] = Field(default=None, max_length=64)
    password: Optional[str] = Field(default=None, max_length=128)


class ProfileUpdateRequest(BaseModel):
    username: Optional[str] = Field(default=None, min_length=3, max_length=64)
    email: Optional[str] = Field(default=None, min_length=5, max_length=120)


class ChangePasswordRequest(BaseModel):
    current_password: Optional[str] = Field(default=None, max_length=128)
    new_password: str = Field(..., min_length=6, max_length=128)
    otp_first_password: bool = Field(default=False)


class DeleteAccountRequest(BaseModel):
    confirm_text: str = Field(..., min_length=1, max_length=32)


_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _require_authenticated_user(
    db: Session,
    authorization: Optional[str],
) -> tuple[User, str]:
    """Strictly require a valid signed Bearer token for account mutations & data export."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=401,
            detail="Please sign in to your account to manage settings or privacy controls.",
        )
    token = authorization.split(" ", 1)[1].strip()
    payload = verify_session_token(token)
    if not payload or "uid" not in payload:
        raise HTTPException(
            status_code=401,
            detail="Your session has expired or is invalid. Please sign in again.",
        )
    user = db.query(User).filter(User.id == int(payload["uid"])).first()
    if user is None:
        raise HTTPException(status_code=401, detail="Account no longer exists.")
    if user.username == DEFAULT_LOCAL_USERNAME:
        raise HTTPException(
            status_code=403,
            detail="Please sign in with a personal account to edit profile or privacy settings.",
        )
    return user, token


# --- Complete Authentication Endpoints (/api/auth/*) ---

@router.post("/api/auth/register", response_model=AuthSessionResponse, status_code=201)
def auth_register(payload: UserCreateRequest, db: Session = Depends(get_db)):
    clean_username = payload.username.strip()
    clean_email = payload.email.strip().lower()
    if clean_username.lower() == DEFAULT_LOCAL_USERNAME:
        raise HTTPException(status_code=400, detail="That username is reserved.")
    existing = (
        db.query(User)
        .filter(
            (func.lower(User.username) == clean_username.lower())
            | (func.lower(User.email) == clean_email)
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="An account with that username or email already exists.")

    user = User(
        username=clean_username,
        email=clean_email,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {
        "access_token": create_session_token(user),
        "token_type": "bearer",
        "user": user,
    }


@router.post("/api/auth/login", response_model=AuthSessionResponse)
def auth_login(payload: UserLoginRequest, db: Session = Depends(get_db)):
    ident = (payload.username or "").strip()
    raw_password = payload.password or ""
    if not ident or not raw_password:
        raise HTTPException(status_code=401, detail="Invalid username/email or password.")
    user = (
        db.query(User)
        .filter(
            (func.lower(User.username) == ident.lower())
            | (func.lower(User.email) == ident.lower())
        )
        .first()
    )
    if (
        not user
        or user.username == DEFAULT_LOCAL_USERNAME
        or not user.password_hash
        or not verify_password(raw_password, user.password_hash)
    ):
        raise HTTPException(status_code=401, detail="Invalid username/email or password.")
    return {
        "access_token": create_session_token(user),
        "token_type": "bearer",
        "user": user,
    }


@router.post("/api/auth/logout")
def auth_logout(authorization: Optional[str] = Header(default=None)):
    if authorization and authorization.lower().startswith("bearer "):
        revoke_session_token(authorization.split(" ", 1)[1].strip())
    return {"status": "logged_out", "message": "Session closed successfully."}


@router.get("/api/auth/me", response_model=UserResponse)
def auth_me(
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
):
    if authorization and authorization.strip():
        if not authorization.lower().startswith("bearer "):
            raise HTTPException(status_code=401, detail="Invalid session token. Please sign in again.")
        token = authorization.split(" ", 1)[1].strip()
        payload = verify_session_token(token)
        if not payload or "uid" not in payload:
            raise HTTPException(status_code=401, detail="Your session has expired or is invalid. Please sign in again.")
        user = db.query(User).filter(User.id == int(payload["uid"])).first()
        if user is None:
            raise HTTPException(status_code=401, detail="Account no longer exists.")
        return user
    return resolve_user(db, user_id=x_user_id, authorization=None)


_RESET_GENERIC_MESSAGE = (
    "If an account exists for that email, a 6-digit password reset code has been sent to it. "
    "Check your inbox (and spam folder) — the code is valid for 5 minutes."
)


@router.post("/api/auth/forgot-password")
def auth_forgot_password(payload: ForgotPasswordRequest, db: Session = Depends(get_db)):
    """
    Start a password reset by e-mailing a 6-digit OTP to the registered address.
    The response never reveals whether the e-mail is registered, and no secret is ever
    returned over HTTP in production.
    """
    email = payload.email.strip().lower()
    if not _EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    is_prod = os.getenv("APP_ENV", settings.APP_ENV).strip().lower() in {"production", "prod"}
    email_ready = bool(get_otp_provider_status().get("email_smtp_configured"))
    user = db.query(User).filter(User.email == email).first()

    if email_ready:
        if user is None:
            return {
                "status": "otp_sent",
                "message": _RESET_GENERIC_MESSAGE,
                "delivery": "email_otp",
                "expires_in_seconds": 300,
                "cooldown_seconds": 20,
                "offline_reset_token": None,
            }
        try:
            res = issue_otp(db=db, channel="email", destination=email, purpose="reset", user_id=user.id)
        except OtpError as exc:
            if exc.status_code == 429:
                raise HTTPException(status_code=429, detail=exc.message)
            raise HTTPException(status_code=exc.status_code, detail=exc.message)
        return {
            "status": "otp_sent",
            "message": _RESET_GENERIC_MESSAGE,
            "delivery": "email_otp",
            "expires_in_seconds": res.get("expires_in_seconds", 300),
            "cooldown_seconds": res.get("cooldown_seconds", 20),
            "offline_reset_token": None,
        }

    if is_prod:
        raise HTTPException(
            status_code=503,
            detail=(
                "Password-reset email delivery is not configured on this server yet. "
                "Please contact support to reset your password."
            ),
        )

    # Local development without any mail provider: keep the on-screen 15-minute token flow.
    if user is None:
        return {
            "status": "requested",
            "message": "If an account with that email exists locally, a password reset token has been prepared.",
            "delivery": "local_token",
            "offline_reset_token": None,
        }
    token = create_password_reset_token(user)
    return {
        "status": "token_issued",
        "message": (
            "Local development reset token generated (valid for 15 minutes) because no email provider "
            "is configured. Use the token below to set a new password."
        ),
        "delivery": "local_token",
        "offline_reset_token": token,
    }


@router.post("/api/auth/reset-password")
def auth_reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
    user: Optional[User] = None
    if payload.email.strip() and payload.code.strip():
        try:
            user = verify_reset_otp(db, payload.email, payload.code, challenge_id=payload.challenge_id)
        except OtpError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.message)
        user.password_hash = hash_password(payload.new_password)
        db.commit()
        db.refresh(user)
    elif payload.reset_token.strip():
        user = consume_password_reset_token(db, payload.reset_token.strip(), payload.new_password)
        if user is None:
            raise HTTPException(status_code=400, detail="Invalid or expired password reset token.")
    else:
        raise HTTPException(
            status_code=400,
            detail="Enter the email address and the 6-digit reset code that was sent to it.",
        )
    return {
        "status": "password_updated",
        "username": user.username,
        "message": "Password updated securely with bcrypt. You can now log in with your new password.",
    }


# --- Email & Mobile Number OTP Verification / Passwordless Auth Endpoints ---

@router.get("/api/auth/otp/config")
def auth_otp_config():
    return get_otp_provider_status()


@router.post("/api/auth/otp/send")
def auth_otp_send(
    payload: OtpSendRequest,
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
):
    current_uid: Optional[int] = None
    if payload.purpose.strip().lower() == "verify":
        user = resolve_user(db, user_id=x_user_id, authorization=authorization)
        current_uid = user.id
    try:
        return issue_otp(
            db=db,
            channel=payload.channel,
            destination=payload.destination,
            purpose=payload.purpose,
            user_id=current_uid,
        )
    except OtpError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


@router.post("/api/auth/otp/verify")
def auth_otp_verify(
    payload: OtpVerifyRequest,
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
):
    current_user: Optional[User] = None
    if payload.purpose.strip().lower() == "verify":
        current_user = resolve_user(db, user_id=x_user_id, authorization=authorization)
    try:
        user, ch, dest = verify_otp_and_resolve_user(
            db=db,
            channel=payload.channel,
            destination=payload.destination,
            code=payload.code,
            purpose=payload.purpose,
            current_user=current_user,
            username=payload.username,
            password=payload.password,
            challenge_id=payload.challenge_id,
        )
    except OtpError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    return {
        "status": "verified",
        "verified_channel": ch,
        "verified_destination": dest,
        "access_token": create_session_token(user),
        "token_type": "bearer",
        "user": UserResponse.model_validate(user, from_attributes=True),
        "message": f"Email verified successfully! Signed in as {user.username}.",
    }


class GoogleAuthRequest(BaseModel):
    id_token: str = Field(..., min_length=20, max_length=4096)


def _derive_unique_username(db: Session, display_name: str, email: str) -> str:
    raw = (display_name or email.split("@", 1)[0] or "user").strip()
    cleaned = re.sub(r"[^a-zA-Z0-9_.\- ]+", "", raw).strip().replace(" ", "_")
    cleaned = cleaned[:48]
    if len(cleaned) < 3 or cleaned.lower() == DEFAULT_LOCAL_USERNAME:
        cleaned = "dermascan_user"
    candidate = cleaned
    idx = 2
    while (
        candidate.lower() == DEFAULT_LOCAL_USERNAME
        or db.query(User).filter(func.lower(User.username) == candidate.lower()).first() is not None
    ):
        suffix = f"_{idx}"
        candidate = f"{cleaned[: 64 - len(suffix)]}{suffix}"
        idx += 1
    return candidate


# --- Optional Firebase Google Sign-In & Account Linking Endpoints ---

@router.get("/api/auth/firebase-config")
def auth_firebase_config():
    return get_public_firebase_config()


@router.post("/api/auth/google")
def auth_google_sign_in(payload: GoogleAuthRequest, db: Session = Depends(get_db)):
    try:
        g_info = verify_firebase_id_token(payload.id_token)
    except FirebaseAuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    uid = g_info["uid"]
    email = g_info["email"]
    display_name = g_info["display_name"]

    linked_existing = False
    is_new_user = False

    user = db.query(User).filter(User.firebase_uid == uid).first()
    if user is None:
        existing_by_email = (
            db.query(User)
            .filter(func.lower(User.email) == email, User.username != DEFAULT_LOCAL_USERNAME)
            .first()
        )
        if existing_by_email is not None:
            user = existing_by_email
            user.firebase_uid = uid
            user.google_email = email
            user.email_verified = 1
            if user.auth_provider == "password":
                user.auth_provider = "password+google"
            db.commit()
            db.refresh(user)
            linked_existing = True
        else:
            username = _derive_unique_username(db, display_name, email)
            user = User(
                username=username,
                email=email,
                google_email=email,
                firebase_uid=uid,
                email_verified=1,
                auth_provider="google",
                password_hash=hash_password(secrets.token_urlsafe(32)),
            )
            db.add(user)
            db.commit()
            db.refresh(user)
            is_new_user = True
    else:
        changed = False
        if not user.email_verified:
            user.email_verified = 1
            changed = True
        if user.google_email != email:
            user.google_email = email
            changed = True
        if changed:
            db.commit()
            db.refresh(user)

    return {
        "access_token": create_session_token(user),
        "token_type": "bearer",
        "user": UserResponse.model_validate(user, from_attributes=True),
        "linked_existing": linked_existing,
        "is_new_user": is_new_user,
    }


@router.post("/api/auth/google/link")
def auth_google_link(
    payload: GoogleAuthRequest,
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    user, _ = _require_authenticated_user(db, authorization)
    try:
        g_info = verify_firebase_id_token(payload.id_token)
    except FirebaseAuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    uid = g_info["uid"]
    email = g_info["email"]

    conflict = db.query(User).filter(User.firebase_uid == uid, User.id != user.id).first()
    if conflict is not None:
        raise HTTPException(
            status_code=409,
            detail="That Google account is already linked to another DermaScan account.",
        )

    user.firebase_uid = uid
    user.google_email = email
    if (user.email or "").lower() == email:
        user.email_verified = 1
    if user.auth_provider == "password":
        user.auth_provider = "password+google"
    elif not user.auth_provider:
        user.auth_provider = "google"
    db.commit()
    db.refresh(user)
    return {
        "status": "linked",
        "user": UserResponse.model_validate(user, from_attributes=True),
        "message": f"Google account ({email}) linked successfully to {user.username}.",
    }


@router.post("/api/auth/google/unlink")
def auth_google_unlink(
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    user, _ = _require_authenticated_user(db, authorization)
    if not user.firebase_uid:
        return {
            "status": "unchanged",
            "user": UserResponse.model_validate(user, from_attributes=True),
            "message": "No Google account is currently linked.",
        }
    if user.auth_provider == "google":
        raise HTTPException(
            status_code=400,
            detail="Please set a password in the Password tab before unlinking Google so you don't lock yourself out.",
        )
    user.firebase_uid = None
    user.google_email = None
    user.auth_provider = "password"
    db.commit()
    db.refresh(user)
    return {
        "status": "unlinked",
        "user": UserResponse.model_validate(user, from_attributes=True),
        "message": "Google account unlinked. You can continue signing in with your username and password.",
    }


# --- Account Settings & Privacy Controls (/api/auth/profile, change-password, export, account) ---

@router.patch("/api/auth/profile")
def auth_update_profile(
    payload: ProfileUpdateRequest,
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    user, old_token = _require_authenticated_user(db, authorization)

    changed_fields: list[str] = []

    if payload.username is not None:
        new_username = payload.username.strip()
        if len(new_username) < 3:
            raise HTTPException(status_code=400, detail="Username must be at least 3 characters.")
        if new_username.lower() == DEFAULT_LOCAL_USERNAME:
            raise HTTPException(status_code=400, detail="That username is reserved.")
        if new_username != user.username:
            conflict = (
                db.query(User)
                .filter(User.username == new_username, User.id != user.id)
                .first()
            )
            if conflict:
                raise HTTPException(
                    status_code=409,
                    detail="That username is already taken. Please choose another.",
                )
            user.username = new_username
            changed_fields.append("username")

    if payload.email is not None:
        new_email = payload.email.strip().lower()
        if not _EMAIL_RE.match(new_email):
            raise HTTPException(status_code=400, detail="Please enter a valid email address.")
        if new_email != (user.email or "").lower():
            conflict = (
                db.query(User)
                .filter(User.email == new_email, User.id != user.id)
                .first()
            )
            if conflict:
                raise HTTPException(
                    status_code=409,
                    detail="An account with that email address already exists.",
                )
            user.email = new_email
            user.email_verified = 0
            changed_fields.append("email")

    if not changed_fields:
        return {
            "status": "unchanged",
            "access_token": old_token,
            "token_type": "bearer",
            "user": UserResponse.model_validate(user, from_attributes=True),
            "message": "No profile changes were needed.",
        }

    db.commit()
    db.refresh(user)
    new_token = create_session_token(user)
    revoke_session_token(old_token)

    msg = "Profile updated successfully."
    if "email" in changed_fields:
        msg = "Profile updated. Please verify your new email address via Email OTP."

    return {
        "status": "updated",
        "changed_fields": changed_fields,
        "access_token": new_token,
        "token_type": "bearer",
        "user": UserResponse.model_validate(user, from_attributes=True),
        "message": msg,
    }


@router.post("/api/auth/change-password")
def auth_change_password(
    payload: ChangePasswordRequest,
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    user, _ = _require_authenticated_user(db, authorization)

    new_pw = payload.new_password
    if len(new_pw) < 6:
        raise HTTPException(status_code=400, detail="New password must be at least 6 characters.")

    cur_pw = (payload.current_password or "").strip()
    if payload.otp_first_password:
        if not user.email_verified and user.auth_provider != "google":
            raise HTTPException(
                status_code=403,
                detail="Verify your email via OTP first, or enter your current password.",
            )
    else:
        if not cur_pw:
            raise HTTPException(status_code=400, detail="Please enter your current password.")
        if not verify_password(cur_pw, user.password_hash):
            raise HTTPException(status_code=400, detail="Current password is incorrect.")
        if cur_pw == new_pw:
            raise HTTPException(
                status_code=400,
                detail="New password must be different from your current password.",
            )

    user.password_hash = hash_password(new_pw)
    if user.auth_provider == "google":
        user.auth_provider = "password+google"
    db.commit()
    return {
        "status": "password_changed",
        "message": "Your password has been updated securely.",
    }


@router.get("/api/auth/export")
def auth_export_my_data(
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    user, _ = _require_authenticated_user(db, authorization)

    analyses = (
        db.query(AnalysisRecord)
        .filter(AnalysisRecord.user_id == user.id)
        .order_by(AnalysisRecord.analysis_date.desc())
        .all()
    )
    conversations = (
        db.query(AssistantConversation)
        .filter(AssistantConversation.user_id == user.id)
        .order_by(AssistantConversation.updated_at.desc())
        .all()
    )

    exported_analyses = []
    for rec in analyses:
        exported_analyses.append(
            {
                "id": rec.id,
                "original_filename": rec.original_filename,
                "predicted_category": rec.predicted_category,
                "confidence_score": round(float(rec.confidence_score), 4),
                "analysis_date": rec.analysis_date.isoformat() if rec.analysis_date else None,
                "model_version": rec.model_version,
                "image_quality_status": rec.image_quality_status,
                "predictions": [
                    {
                        "category": p.category,
                        "probability": round(float(p.probability), 4),
                    }
                    for p in (rec.prediction_details or [])
                ],
            }
        )

    exported_conversations = []
    total_messages = 0
    for conv in conversations:
        msgs = [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "mode": m.mode,
                "language": m.language,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in (conv.messages or [])
        ]
        total_messages += len(msgs)
        exported_conversations.append(
            {
                "id": conv.id,
                "title": conv.title,
                "language": conv.language,
                "analysis_id": conv.analysis_id,
                "created_at": conv.created_at.isoformat() if conv.created_at else None,
                "updated_at": conv.updated_at.isoformat() if conv.updated_at else None,
                "messages": msgs,
            }
        )

    safe_slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", user.username or "user").strip("_") or "user"
    date_tag = datetime.now(timezone.utc).strftime("%Y%m%d")
    filename = f"dermascan-data-{safe_slug}-{date_tag}.json"

    export_payload = {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "platform": "DermaScan AI",
        "profile": {
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "email_verified": bool(user.email_verified),
            "created_at": user.created_at.isoformat() if user.created_at else None,
        },
        "summary": {
            "total_analyses": len(exported_analyses),
            "total_conversations": len(exported_conversations),
            "total_messages": total_messages,
        },
        "analyses": exported_analyses,
        "assistant_conversations": exported_conversations,
    }

    return JSONResponse(
        content=export_payload,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.delete("/api/auth/account")
def auth_delete_my_account(
    payload: DeleteAccountRequest,
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    user, token = _require_authenticated_user(db, authorization)

    if payload.confirm_text.strip().upper() != "DELETE":
        raise HTTPException(
            status_code=400,
            detail='Please type "DELETE" to permanently confirm account deletion.',
        )

    records = db.query(AnalysisRecord).filter(AnalysisRecord.user_id == user.id).all()
    for rec in records:
        cleanup_record_files(rec)

    conv_count = (
        db.query(AssistantConversation)
        .filter(AssistantConversation.user_id == user.id)
        .count()
    )

    # Explicitly clear any OTP challenges associated with this account or email
    db.query(OtpChallenge).filter(
        (OtpChallenge.user_id == user.id) | (OtpChallenge.destination == (user.email or "").lower())
    ).delete(synchronize_session=False)

    # Clear assistant messages & conversations explicitly in case SQLite FK pragma is off
    db.query(AssistantMessage).filter(AssistantMessage.user_id == user.id).delete(
        synchronize_session=False
    )
    db.query(AssistantConversation).filter(AssistantConversation.user_id == user.id).delete(
        synchronize_session=False
    )

    deleted_analyses = len(records)
    deleted_user_id = user.id
    deleted_username = user.username

    db.delete(user)
    db.commit()
    revoke_session_token(token)

    return {
        "status": "account_deleted",
        "deleted_user_id": deleted_user_id,
        "deleted_username": deleted_username,
        "deleted_analyses": deleted_analyses,
        "deleted_conversations": conv_count,
        "message": (
            f"Account '{deleted_username}' along with {deleted_analyses} scan record(s) "
            f"and {conv_count} saved assistant chat(s) has been permanently deleted."
        ),
    }


# --- Preserved Backward-Compatible Local User Endpoints (/api/users/*) ---

@router.get("/api/users/current", response_model=UserResponse)
def get_default_user(
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
):
    return resolve_user(db, user_id=x_user_id, authorization=authorization)


@router.post("/api/users/register", response_model=UserResponse, status_code=201)
def register_local_user(payload: UserCreateRequest, db: Session = Depends(get_db)):
    existing = (
        db.query(User)
        .filter((User.username == payload.username) | (User.email == payload.email))
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="Username or email already exists locally.")

    user = User(
        username=payload.username.strip(),
        email=payload.email,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.post("/api/users/login", response_model=UserResponse)
def login_local_user(payload: UserLoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == payload.username.strip()).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    return user


@router.delete("/api/users/{user_id}")
def delete_user_and_records(user_id: int, db: Session = Depends(get_db)):
    """Delete a local user along with all their analysis records and stored skin images."""
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")

    records = db.query(AnalysisRecord).filter(AnalysisRecord.user_id == user.id).all()
    for rec in records:
        cleanup_record_files(rec)

    if user.username == DEFAULT_LOCAL_USERNAME:
        for rec in records:
            db.delete(rec)
        db.commit()
        return {
            "status": "cleared",
            "deleted_records": len(records),
            "message": "All analysis records and associated images cleared for local offline profile.",
        }

    db.delete(user)
    db.commit()
    return {
        "status": "deleted",
        "deleted_user_id": user_id,
        "deleted_records": len(records),
        "message": "User profile, analysis records, and associated image files permanently deleted.",
    }
