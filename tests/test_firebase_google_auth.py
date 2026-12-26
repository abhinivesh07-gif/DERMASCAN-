"""Tests for optional Firebase Google Sign-In, auto-linking, and account link/unlink."""

from __future__ import annotations

import base64
import json
import secrets
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app
from app.services.firebase_auth_service import FirebaseAuthError, verify_firebase_id_token


def _fake_jwt(payload: dict) -> str:
    hdr = base64.urlsafe_b64encode(b'{"alg":"RS256"}').decode("ascii").rstrip("=")
    bdy = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("ascii").rstrip("=")
    return f"{hdr}.{bdy}.fakesig"


def test_firebase_config_endpoint(monkeypatch):
    from app.config import settings

    monkeypatch.delenv("FIREBASE_API_KEY", raising=False)
    monkeypatch.delenv("FIREBASE_AUTH_DOMAIN", raising=False)
    monkeypatch.delenv("FIREBASE_PROJECT_ID", raising=False)
    monkeypatch.delenv("FIREBASE_APP_ID", raising=False)
    monkeypatch.setattr(settings, "FIREBASE_API_KEY", "")
    monkeypatch.setattr(settings, "FIREBASE_AUTH_DOMAIN", "")
    monkeypatch.setattr(settings, "FIREBASE_PROJECT_ID", "")
    monkeypatch.setattr(settings, "FIREBASE_APP_ID", "")
    with TestClient(app) as client:
        r_off = client.get("/api/auth/firebase-config")
        assert r_off.status_code == 200
        assert r_off.json()["enabled"] is False

        monkeypatch.setenv("FIREBASE_API_KEY", "test-key")
        monkeypatch.setenv("FIREBASE_AUTH_DOMAIN", "dermascan-test.firebaseapp.com")
        monkeypatch.setenv("FIREBASE_PROJECT_ID", "dermascan-test")
        monkeypatch.setenv("FIREBASE_APP_ID", "1:123:web:abc")
        r_on = client.get("/api/auth/firebase-config")
        assert r_on.status_code == 200
        data = r_on.json()
        assert data["enabled"] is True
        assert data["projectId"] == "dermascan-test"
        assert data["authDomain"] == "dermascan-test.firebaseapp.com"


def test_verify_firebase_id_token_rejects_bad_claims_and_unverified_email(monkeypatch):
    monkeypatch.setenv("FIREBASE_API_KEY", "test-key")
    monkeypatch.setenv("FIREBASE_AUTH_DOMAIN", "dermascan-test.firebaseapp.com")
    monkeypatch.setenv("FIREBASE_PROJECT_ID", "dermascan-test")

    bad_aud = _fake_jwt({
        "aud": "wrong-project",
        "iss": "https://securetoken.google.com/dermascan-test",
        "exp": int(time.time()) + 3600,
        "sub": "uid-1",
    })
    with pytest.raises(FirebaseAuthError):
        verify_firebase_id_token(bad_aud)

    expired = _fake_jwt({
        "aud": "dermascan-test",
        "iss": "https://securetoken.google.com/dermascan-test",
        "exp": int(time.time()) - 300,
        "sub": "uid-1",
    })
    with pytest.raises(FirebaseAuthError):
        verify_firebase_id_token(expired)

    good_jwt = _fake_jwt({
        "aud": "dermascan-test",
        "iss": "https://securetoken.google.com/dermascan-test",
        "exp": int(time.time()) + 3600,
        "sub": "uid-1",
    })
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "users": [{"localId": "uid-1", "email": "unv@gmail.com", "emailVerified": False}]
    }
    with patch("app.services.firebase_auth_service.httpx.post", return_value=mock_resp):
        with pytest.raises(FirebaseAuthError) as exc_info:
            verify_firebase_id_token(good_jwt)
        assert exc_info.value.status_code == 403


def test_google_sign_in_auto_link_and_unlink_lifecycle():
    suffix = secrets.token_hex(4)
    g_uid = f"fb_uid_{suffix}"
    g_email = f"guser_{suffix}@gmail.com"
    pw_email = f"pwuser_{suffix}@example.com"
    pw_uid = f"fb_pw_{suffix}"
    pw_username = f"pw_{suffix}"

    with TestClient(app) as client:
        created_tokens = []
        try:
            # 1. New Google-only user creation (auto-verified, skips OTP)
            with patch(
                "app.routes.users.verify_firebase_id_token",
                return_value={
                    "uid": g_uid,
                    "email": g_email,
                    "display_name": f"Google User {suffix}",
                    "email_verified": True,
                },
            ):
                r_new = client.post("/api/auth/google", json={"id_token": "x" * 40})
                assert r_new.status_code == 200, r_new.text
                s1 = r_new.json()
                created_tokens.append(s1["access_token"])
                assert s1["is_new_user"] is True
                assert s1["user"]["email_verified"] is True
                assert s1["user"]["google_linked"] is True
                assert s1["user"]["auth_provider"] == "google"

            hdr_g = {"Authorization": f"Bearer {s1['access_token']}"}
            assert client.get("/api/auth/me", headers=hdr_g).status_code == 200

            # 2. Cannot unlink Google-only account before setting password
            r_blk = client.post("/api/auth/google/unlink", headers=hdr_g)
            assert r_blk.status_code == 400

            # 3. Set initial password -> upgrades provider to password+google -> unlink allowed
            r_pw = client.post(
                "/api/auth/change-password",
                json={"new_password": "NewPassword123!", "otp_first_password": True},
                headers=hdr_g,
            )
            assert r_pw.status_code == 200, r_pw.text
            r_unl = client.post("/api/auth/google/unlink", headers=hdr_g)
            assert r_unl.status_code == 200, r_unl.text
            assert r_unl.json()["user"]["google_linked"] is False
            assert r_unl.json()["user"]["auth_provider"] == "password"

            # 4. Existing password user auto-links when signing in with matching verified Google email
            r_reg = client.post(
                "/api/auth/register",
                json={"username": pw_username, "email": pw_email, "password": "StrongPassword123!"},
            )
            assert r_reg.status_code == 201, r_reg.text
            reg_user_id = r_reg.json()["user"]["id"]
            reg_token = r_reg.json()["access_token"]
            created_tokens.append(reg_token)

            with patch(
                "app.routes.users.verify_firebase_id_token",
                return_value={
                    "uid": pw_uid,
                    "email": pw_email,
                    "display_name": "Existing PW User",
                    "email_verified": True,
                },
            ):
                r_auto = client.post("/api/auth/google", json={"id_token": "y" * 40})
                assert r_auto.status_code == 200, r_auto.text
                auto = r_auto.json()
                assert auto["linked_existing"] is True
                assert auto["user"]["id"] == reg_user_id
                assert auto["user"]["email_verified"] is True
                assert auto["user"]["auth_provider"] == "password+google"

                # 5. Cannot link same firebase_uid to a different DermaScan account (409)
                r_conf = client.post(
                    "/api/auth/google/link",
                    json={"id_token": "z" * 40},
                    headers=hdr_g,
                )
                assert r_conf.status_code == 409
        finally:
            for tok in created_tokens:
                client.post(
                    "/api/auth/account/delete",
                    json={"confirm_text": "DELETE"},
                    headers={"Authorization": f"Bearer {tok}"},
                )
