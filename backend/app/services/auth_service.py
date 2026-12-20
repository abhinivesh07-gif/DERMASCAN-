"""
Authentication, bcrypt password hashing, HMAC session tokens, and password
reset token management for DermaScan AI (works 100% locally offline and is
compatible with optional Supabase Auth).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any, Dict, Optional, Tuple

import bcrypt
from sqlalchemy.orm import Session

from app.config import settings
from app.models.tables import User

DEFAULT_LOCAL_USERNAME = "local_user"
DEFAULT_LOCAL_EMAIL = "local@dermascan.offline"
SESSION_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days
RESET_TTL_SECONDS = 60 * 15  # 15 minutes

# In-memory bounded revoked token & reset token maps (scoped to local session lifecycle)
_REVOKED_TOKENS: Dict[str, float] = {}  # token -> expiry_epoch
_RESET_TOKENS: Dict[str, Tuple[int, float]] = {}  # token -> (user_id, expires_at)
_MAX_REVOKED_TOKENS = 10000
_MAX_RESET_TOKENS = 2000


def hash_password(plain_password: str) -> str:
    salt = bcrypt.gensalt(rounds=12)
    hashed = bcrypt.hashpw(plain_password.encode("utf-8"), salt)
    return hashed.decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    if not plain_password or not password_hash:
        return False
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def create_session_token(user: User) -> str:
    payload = {
        "uid": user.id,
        "sub": user.username,
        "email": user.email,
        "exp": int(time.time()) + SESSION_TTL_SECONDS,
        "jti": secrets.token_hex(8),
    }
    raw = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8")).decode("ascii")
    sig = hmac.new(settings.SECRET_KEY.encode("utf-8"), raw.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"


def verify_session_token(token: str) -> Optional[Dict[str, Any]]:
    if not token or "." not in token:
        return None
    revoked_exp = _REVOKED_TOKENS.get(token)
    if revoked_exp is not None:
        if revoked_exp >= time.time():
            return None
        _REVOKED_TOKENS.pop(token, None)
    try:
        raw, sig = token.split(".", 1)
        expected = hmac.new(settings.SECRET_KEY.encode("utf-8"), raw.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        padded = raw + "=" * (-len(raw) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


def revoke_session_token(token: str) -> None:
    if not token:
        return
    now = time.time()
    if len(_REVOKED_TOKENS) > 1000:
        for k in [tk for tk, exp in _REVOKED_TOKENS.items() if exp < now]:
            _REVOKED_TOKENS.pop(k, None)
    if len(_REVOKED_TOKENS) >= _MAX_REVOKED_TOKENS:
        overflow = len(_REVOKED_TOKENS) - _MAX_REVOKED_TOKENS + 100
        for k in list(_REVOKED_TOKENS.keys())[:overflow]:
            _REVOKED_TOKENS.pop(k, None)
    exp = now + SESSION_TTL_SECONDS
    if "." in token:
        try:
            raw, _ = token.split(".", 1)
            padded = raw + "=" * (-len(raw) % 4)
            payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
            exp = float(payload.get("exp", exp))
        except Exception:
            pass
    _REVOKED_TOKENS[token] = exp


def create_password_reset_token(user: User) -> str:
    # Prune expired tokens and enforce upper bound
    now = time.time()
    for k in [tk for tk, (_, exp) in _RESET_TOKENS.items() if exp < now]:
        _RESET_TOKENS.pop(k, None)
    if len(_RESET_TOKENS) >= _MAX_RESET_TOKENS:
        overflow = len(_RESET_TOKENS) - _MAX_RESET_TOKENS + 100
        for k in list(_RESET_TOKENS.keys())[:overflow]:
            _RESET_TOKENS.pop(k, None)

    token = secrets.token_urlsafe(20)
    _RESET_TOKENS[token] = (user.id, now + RESET_TTL_SECONDS)
    return token


def consume_password_reset_token(db: Session, token: str, new_password: str) -> Optional[User]:
    entry = _RESET_TOKENS.get(token)
    if not entry:
        return None
    user_id, expires_at = entry
    if time.time() > expires_at:
        _RESET_TOKENS.pop(token, None)
        return None

    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        return None

    user.password_hash = hash_password(new_password)
    db.commit()
    db.refresh(user)
    _RESET_TOKENS.pop(token, None)
    return user


def ensure_default_local_user(db: Session) -> User:
    user = db.query(User).filter(User.username == DEFAULT_LOCAL_USERNAME).first()
    if user is None:
        user = User(
            username=DEFAULT_LOCAL_USERNAME,
            email=DEFAULT_LOCAL_EMAIL,
            password_hash=hash_password(secrets.token_urlsafe(24)),
        )
        db.add(user)
        db.commit()
        db.refresh(user)
    return user


def resolve_user(
    db: Session,
    user_id: int | None = None,
    authorization: str | None = None,
) -> User:
    if authorization and authorization.strip():
        if authorization.lower().startswith("bearer "):
            token = authorization.split(" ", 1)[1].strip()
            payload = verify_session_token(token)
            if payload and "uid" in payload:
                user = db.query(User).filter(User.id == int(payload["uid"])).first()
                if user is not None:
                    return user
        # Never fall back to caller-supplied X-User-Id when an explicit Authorization header is invalid
        return ensure_default_local_user(db)

    if user_id is not None:
        user = db.query(User).filter(User.id == user_id).first()
        if user is not None:
            return user
    return ensure_default_local_user(db)
