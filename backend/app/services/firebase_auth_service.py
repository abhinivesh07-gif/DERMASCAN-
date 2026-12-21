"""
Lightweight Firebase Google ID Token verification service (zero extra backend deps).

Uses existing `httpx` to verify Firebase ID tokens cryptographically directly
against Google Identity Toolkit (`accounts:lookup`) alongside strict local JWT
claim checks (`aud`, `iss`, `exp`, `sub`, `email_verified`).
"""

from __future__ import annotations

import base64
import json
import os
import time
from typing import Any, Dict

import httpx

from app.config import settings


class FirebaseAuthError(Exception):
    def __init__(self, message: str, status_code: int = 401):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _env_or_setting(key: str) -> str:
    return (os.getenv(key) or getattr(settings, key, "") or "").strip()


def get_public_firebase_config() -> Dict[str, Any]:
    """Return ONLY public Firebase Web App config keys (never secret credentials)."""
    api_key = _env_or_setting("FIREBASE_API_KEY")
    auth_domain = _env_or_setting("FIREBASE_AUTH_DOMAIN")
    project_id = _env_or_setting("FIREBASE_PROJECT_ID")
    app_id = _env_or_setting("FIREBASE_APP_ID")
    enabled = bool(api_key and auth_domain and project_id)
    return {
        "enabled": enabled,
        "apiKey": api_key if enabled else "",
        "authDomain": auth_domain if enabled else "",
        "projectId": project_id if enabled else "",
        "appId": app_id if enabled else "",
    }


def _decode_jwt_payload(id_token: str) -> Dict[str, Any]:
    parts = (id_token or "").strip().split(".")
    if len(parts) != 3:
        raise FirebaseAuthError("Malformed Firebase ID token.", 401)
    try:
        padded = parts[1] + "=" * (-len(parts[1]) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("JWT payload is not an object")
        return payload
    except Exception as exc:
        raise FirebaseAuthError("Could not decode Firebase ID token payload.", 401) from exc


def verify_firebase_id_token(id_token: str) -> Dict[str, Any]:
    """
    Validate JWT claims AND cryptographically verify signature/revocation via
    Google Identity Toolkit `accounts:lookup`.
    """
    cfg = get_public_firebase_config()
    if not cfg["enabled"]:
        raise FirebaseAuthError(
            "Google Sign-In (Firebase) is not configured on this server yet.",
            503,
        )

    token = (id_token or "").strip()
    if not token:
        raise FirebaseAuthError("Missing Google ID token.", 400)

    project_id = cfg["projectId"]
    api_key = cfg["apiKey"]

    claims = _decode_jwt_payload(token)
    now = time.time()
    expected_iss = f"https://securetoken.google.com/{project_id}"
    if claims.get("aud") != project_id:
        raise FirebaseAuthError("Firebase token audience does not match this project.", 401)
    if claims.get("iss") != expected_iss:
        raise FirebaseAuthError("Firebase token issuer is invalid.", 401)
    exp = float(claims.get("exp") or 0)
    if exp <= now - 30:
        raise FirebaseAuthError("Firebase sign-in token has expired. Please try again.", 401)
    sub = str(claims.get("sub") or "").strip()
    if not sub:
        raise FirebaseAuthError("Firebase token is missing subject identifier.", 401)

    lookup_url = f"https://identitytoolkit.googleapis.com/v1/accounts:lookup?key={api_key}"
    try:
        resp = httpx.post(lookup_url, json={"idToken": token}, timeout=10.0)
    except Exception as exc:
        raise FirebaseAuthError(
            "Could not reach Google authentication service. Please check your connection and try again.",
            502,
        ) from exc

    if resp.status_code != 200:
        raise FirebaseAuthError("Google sign-in token could not be verified. Please try again.", 401)

    try:
        body = resp.json()
    except Exception as exc:
        raise FirebaseAuthError("Invalid response from Google authentication service.", 502) from exc

    users = body.get("users") or []
    if not users or not isinstance(users[0], dict):
        raise FirebaseAuthError("Google account not found or token revoked.", 401)

    info = users[0]
    local_id = str(info.get("localId") or "").strip()
    if not local_id or local_id != sub:
        raise FirebaseAuthError("Firebase account identifier mismatch.", 401)

    email = str(info.get("email") or "").strip().lower()
    if not email:
        raise FirebaseAuthError("Your Google account did not share an email address.", 400)

    if not bool(info.get("emailVerified", False)):
        raise FirebaseAuthError(
            "Please verify your email address with Google before signing in.",
            403,
        )

    display_name = str(info.get("displayName") or "").strip()
    return {
        "uid": local_id,
        "email": email,
        "display_name": display_name,
        "email_verified": True,
    }
