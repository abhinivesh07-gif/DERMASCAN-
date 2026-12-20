"""
Automated tests for DermaScan AI enhancements:
- WEBP image format upload, inference, observations/recommendations/precautions & PDF
- Full Auth lifecycle (register, login, bearer /me, forgot-password, reset-password, logout)
- AI Skincare Assistant (result explanation, ABCDE education, prescription safety guardrails)
- Dashboard analysis_trends series for Recharts visualization
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pandas as pd
from PIL import Image
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app
from ml.categories import HAM10000_CLASSES

MODEL_DIR = BACKEND_DIR / "saved_model"
DATA_DIR = PROJECT_ROOT / "data" / "ham10000"


def _sample_webp_bytes() -> bytes:
    img_path = PROJECT_ROOT / "tests" / "fixtures" / "sample_lesion_bkl.jpg"
    if (MODEL_DIR / "splits.csv").exists():
        splits_df = pd.read_csv(MODEL_DIR / "splits.csv")
        test_row = splits_df[splits_df["split"] == "test"].iloc[2]
        cand = DATA_DIR / "images" / f"{test_row['image_id']}.jpg"
        if cand.exists():
            img_path = cand
    pil_img = Image.open(img_path).convert("RGB")
    buf = io.BytesIO()
    pil_img.save(buf, format="WEBP", quality=90)
    return buf.getvalue()


def test_webp_upload_observations_precautions_and_trends():
    webp_bytes = _sample_webp_bytes()
    with TestClient(app) as client:
        r_reg = client.post(
            "/api/auth/register",
            json={
                "username": "enh_webp_temp",
                "email": "enh_webp_temp@dermascan.local",
                "password": "EnhTempPassword1!",
            },
        )
        assert r_reg.status_code == 201, r_reg.text
        uid = r_reg.json()["user"]["id"]
        hdr = {"Authorization": f"Bearer {r_reg.json()['access_token']}"}
        rec_id = None
        try:
            r = client.post(
                "/api/analyze",
                files={"file": ("lesion_sample.webp", webp_bytes, "image/webp")},
                headers=hdr,
            )
            assert r.status_code == 200, r.text
            data = r.json()
            rec_id = data["id"]

            assert data["predicted_category"] in HAM10000_CLASSES
            assert len(data["general_observations"]) >= 2
            assert len(data["educational_recommendations"]) >= 3
            assert len(data["precautions"]) >= 3

            # PDF report includes enhanced sections and renders valid PDF
            r_gen = client.post("/api/reports/generate", json={"analysis_id": rec_id}, headers=hdr)
            assert r_gen.status_code == 200
            assert r_gen.json()["status"] == "generated"
            assert r_gen.json()["size_bytes"] > 5000

            r_pdf = client.get(f"/api/analyses/{rec_id}/report", headers=hdr)
            assert r_pdf.status_code == 200
            assert r_pdf.content.startswith(b"%PDF")

            # Verify mobile alias GET /api/analyses and GET /api/analyses/{id}
            r_list = client.get("/api/analyses", headers=hdr)
            assert r_list.status_code == 200
            assert any(item["id"] == rec_id for item in r_list.json()["items"])
            assert client.get(f"/api/analyses/{rec_id}", headers=hdr).status_code == 200

            # Statistics includes Recharts analysis_trends series
            r_stats = client.get("/api/statistics", headers=hdr)
            assert r_stats.status_code == 200
            trends = r_stats.json()["analysis_trends"]
            assert isinstance(trends, list) and len(trends) >= 1
            assert "date" in trends[0] and "analyses" in trends[0] and "avg_confidence" in trends[0]

            # Assistant explains this exact saved analysis
            r_chat = client.post(
                "/api/assistant/chat",
                json={"message": "Explain my analysis result in plain language", "analysis_id": rec_id},
                headers=hdr,
            )
            assert r_chat.status_code == 200
            chat = r_chat.json()
            assert f"Analysis #{rec_id}" in chat["reply"]
            assert chat["referenced_analysis_id"] == rec_id
        finally:
            if rec_id is not None:
                client.delete(f"/api/history/{rec_id}", headers=hdr)
            client.delete(f"/api/users/{uid}")


def test_ai_skincare_assistant_education_and_safety_guardrails():
    with TestClient(app) as client:
        r_prompts = client.get("/api/assistant/prompts")
        assert r_prompts.status_code == 200
        assert len(r_prompts.json()["prompts"]) >= 4

        # ABCDE warning signs guidance
        r_abcde = client.post(
            "/api/assistant/chat",
            json={"message": "What are the ABCDE warning signs of melanoma?"},
        )
        assert r_abcde.status_code == 200
        assert "asymmetry" in r_abcde.json()["reply"].replace("**", "").lower()
        assert "dermatologist" in r_abcde.json()["reply"].lower()

        # Prescription refusal safety guardrail
        r_rx = client.post(
            "/api/assistant/chat",
            json={"message": "Can you prescribe a steroid cream and dosage for my spot?"},
        )
        assert r_rx.status_code == 200
        reply_lower = r_rx.json()["reply"].lower()
        assert "cannot recommend prescription" in reply_lower or "cannot provide a definitive medical diagnosis" in reply_lower


def test_full_auth_register_login_forgot_reset_and_logout(monkeypatch):
    import app.routes.users as users_mod

    # Exercise local development token fallback explicitly (Email OTP flow is covered in test_trl5_readiness.py)
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setattr(users_mod, "get_otp_provider_status", lambda: {"email_smtp_configured": False})

    with TestClient(app) as client:
        # 1. Register
        r_reg = client.post(
            "/api/auth/register",
            json={
                "username": "auth_upgrade_user",
                "email": "auth_upgrade@dermascan.local",
                "password": "InitialPassword1!",
            },
        )
        assert r_reg.status_code == 201, r_reg.text
        reg_data = r_reg.json()
        token = reg_data["access_token"]
        user_id = reg_data["user"]["id"]
        try:
            assert token and user_id

            # 2. Verify /api/auth/me with Bearer token
            r_me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
            assert r_me.status_code == 200
            assert r_me.json()["username"] == "auth_upgrade_user"

            # 3. Forgot password -> obtain 15-min local reset token
            r_forgot = client.post(
                "/api/auth/forgot-password",
                json={"email": "auth_upgrade@dermascan.local"},
            )
            assert r_forgot.status_code == 200
            reset_token = r_forgot.json()["offline_reset_token"]
            assert reset_token

            # 4. Reset password with token
            r_reset = client.post(
                "/api/auth/reset-password",
                json={"reset_token": reset_token, "new_password": "UpdatedPassword2!"},
            )
            assert r_reset.status_code == 200
            assert r_reset.json()["status"] == "password_updated"

            # 5. Old password rejected, new password accepted (also via email!)
            assert (
                client.post(
                    "/api/auth/login",
                    json={"username": "auth_upgrade_user", "password": "InitialPassword1!"},
                ).status_code
                == 401
            )
            r_login = client.post(
                "/api/auth/login",
                json={"username": "auth_upgrade@dermascan.local", "password": "UpdatedPassword2!"},
            )
            assert r_login.status_code == 200
            new_token = r_login.json()["access_token"]

            # 6. Logout revokes token
            r_logout = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {new_token}"})
            assert r_logout.status_code == 200
        finally:
            client.delete(f"/api/users/{user_id}")
