"""
User Authentication (Register, Login, Logout, Forgot Password, Password Reset,
Session Profile) + Local User Management Routes.
Works 100% locally offline with bcrypt + signed HMAC session tokens and is
structured for seamless Supabase Auth integration when configured.
"""

from __future__ import annotations

from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.db import get_db
from app.models.tables import AnalysisRecord, User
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
)
from app.services.otp_service import (
    OtpError,
    get_otp_provider_status,
    issue_otp,
    verify_otp_and_resolve_user,
)

router = APIRouter(tags=["Authentication & Local Users"])


class AuthSessionResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class ForgotPasswordRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=120)


class ResetPasswordRequest(BaseModel):
    reset_token: str = Field(..., min_length=8, max_length=256)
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
    username: Optional[str] = Field(default=None, max_length=64)
    password: Optional[str] = Field(default=None, max_length=128)


# --- Complete Authentication Endpoints (/api/auth/*) ---

@router.post("/api/auth/register", response_model=AuthSessionResponse, status_code=201)
def auth_register(payload: UserCreateRequest, db: Session = Depends(get_db)):
    existing = (
        db.query(User)
        .filter((User.username == payload.username.strip()) | (User.email == payload.email))
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="An account with that username or email already exists.")

    user = User(
        username=payload.username.strip(),
        email=payload.email,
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
    ident = payload.username.strip()
    user = (
        db.query(User)
        .filter((User.username == ident) | (User.email == ident.lower()))
        .first()
    )
    if not user or not verify_password(payload.password, user.password_hash):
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
    return resolve_user(db, user_id=x_user_id, authorization=authorization)


@router.post("/api/auth/forgot-password")
def auth_forgot_password(payload: ForgotPasswordRequest, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    if not user:
        # Do not leak account existence in standard message while keeping local UX clear
        return {
            "status": "requested",
            "message": "If an account with that email exists locally, a password reset token has been prepared.",
            "offline_reset_token": None,
        }
    token = create_password_reset_token(user)
    return {
        "status": "token_issued",
        "message": (
            "Local offline password reset token generated (valid for 15 minutes). "
            "Use this token below to set a new password without requiring an external email server."
        ),
        "offline_reset_token": token,
    }


@router.post("/api/auth/reset-password")
def auth_reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
    user = consume_password_reset_token(db, payload.reset_token.strip(), payload.new_password)
    if user is None:
        raise HTTPException(status_code=400, detail="Invalid or expired password reset token.")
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
