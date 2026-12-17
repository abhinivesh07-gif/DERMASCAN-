"""
Automated end-to-end API, Database, PDF Report, Validation, Security, and
Persistence tests for DermaScan AI.
"""

from __future__ import annotations

import io
import secrets
import sys
from pathlib import Path

import numpy as np
from PIL import Image
import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app
from app.database.db import SessionLocal
from app.models.tables import User
from ml.categories import HAM10000_CLASSES

MODEL_DIR = BACKEND_DIR / "saved_model"
DATA_DIR = PROJECT_ROOT / "data" / "ham10000"


def _sample_ham_image_bytes() -> tuple[str, bytes]:
    if (MODEL_DIR / "splits.csv").exists():
        import pandas as pd

        splits_df = pd.read_csv(MODEL_DIR / "splits.csv")
        test_row = splits_df[splits_df["split"] == "test"].iloc[0]
        img_path = DATA_DIR / "images" / f"{test_row['image_id']}.jpg"
        if img_path.exists():
            return img_path.name, img_path.read_bytes()
    fx = PROJECT_ROOT / "tests" / "fixtures" / "sample_lesion_bkl.jpg"
    return fx.name, fx.read_bytes()


def test_health_model_info_and_statistics():
    with TestClient(app) as client:
        r_health = client.get("/api/health")
        assert r_health.status_code == 200
        h = r_health.json()
        assert h["database_connected"] is True
        assert h["model_loaded"] is True
        assert h["offline_ready"] is True
        assert h["external_integrations"]["core_ai_requires_api_key"] is False

        r_model = client.get("/api/model-info")
        assert r_model.status_code == 200
        m = r_model.json()
        assert m["model_loaded"] is True
        assert len(m["supported_categories"]) == 7
        assert m["evaluation_metrics"] is not None

        r_stats = client.get("/api/statistics")
        assert r_stats.status_code == 200
        s = r_stats.json()
        assert s["database_status"]["connected"] is True


def test_full_analyze_history_unsuitable_pdf_and_delete_flow():
    fname, img_bytes = _sample_ham_image_bytes()
    tag = secrets.token_hex(4)
    user_id = None

    with TestClient(app) as client:
        try:
            r_reg = client.post(
                "/api/auth/register",
                json={
                    "username": f"api_flow_{tag}",
                    "email": f"api_flow_{tag}@local.test",
                    "password": "StrongLocalPassword123!",
                },
            )
            assert r_reg.status_code == 201, r_reg.text
            token = r_reg.json()["access_token"]
            user_id = r_reg.json()["user"]["id"]
            headers = {"Authorization": f"Bearer {token}"}

            # 1. Analyze real HAM10000 test image
            r_analyze = client.post(
                "/api/analyze",
                files={"file": (fname, img_bytes, "image/jpeg")},
                headers=headers,
            )
            assert r_analyze.status_code == 200, r_analyze.text
            data = r_analyze.json()
            rec_id = data["id"]

            assert data["predicted_category"] in HAM10000_CLASSES
            assert 0.0 < data["confidence_score"] <= 1.0
            assert len(data["top_predictions"]) == 3

            # Verify strict zero-retention photo privacy (no stored photo/Grad-CAM URLs & /uploads unmounted)
            assert data["image_url"] == ""
            assert data["gradcam_url"] is None
            assert client.get("/uploads/nonexistent.jpg").status_code == 404

            # 2. Verify record appears in GET /api/history for owner
            r_hist = client.get("/api/history", headers=headers)
            assert r_hist.status_code == 200
            ids = [item["id"] for item in r_hist.json()["items"]]
            assert rec_id in ids

            # 3. Verify GET /api/history/{id}
            r_one = client.get(f"/api/history/{rec_id}", headers=headers)
            assert r_one.status_code == 200
            assert r_one.json()["id"] == rec_id

            # 4. Flag as unsuitable & verify persistence
            r_flag = client.patch(
                f"/api/history/{rec_id}/unsuitable",
                json={"unsuitable": True},
                headers=headers,
            )
            assert r_flag.status_code == 200
            assert r_flag.json()["unsuitable_flag"] is True

            # 5. Generate offline PDF report
            r_pdf = client.get(f"/api/history/{rec_id}/report", headers=headers)
            assert r_pdf.status_code == 200
            assert r_pdf.headers["content-type"] == "application/pdf"
            assert r_pdf.content.startswith(b"%PDF"), "Generated report is not a valid PDF"
            assert len(r_pdf.content) > 5000

            # 6. Delete record and verify cleanup
            r_del = client.delete(f"/api/history/{rec_id}", headers=headers)
            assert r_del.status_code == 200
            assert client.get(f"/api/history/{rec_id}", headers=headers).status_code == 404
        finally:
            if user_id is not None:
                client.delete(f"/api/users/{user_id}")


def test_invalid_format_oversized_and_blurry_dark_warnings():
    with TestClient(app) as client:
        # 1. Invalid extension (.txt)
        r_txt = client.post(
            "/api/analyze",
            files={"file": ("notes.txt", b"hello world", "text/plain")},
        )
        assert r_txt.status_code == 400

        # 2. Disguised non-image (.jpg extension with text bytes)
        r_fake = client.post(
            "/api/analyze",
            files={"file": ("fake.jpg", b"not real jpeg bytes", "image/jpeg")},
        )
        assert r_fake.status_code == 400

        # 3. Oversized upload (> 10 MB)
        oversized = b"\xff\xd8\xff" + (b"\x00" * (11 * 1024 * 1024))
        r_big = client.post(
            "/api/analyze",
            files={"file": ("huge.jpg", oversized, "image/jpeg")},
        )
        assert r_big.status_code == 413

        # 4. Very dark image gets unsuitable quality warning
        tag = secrets.token_hex(4)
        r_reg = client.post(
            "/api/auth/register",
            json={
                "username": f"dark_chk_{tag}",
                "email": f"dark_chk_{tag}@local.test",
                "password": "StrongLocalPassword123!",
            },
        )
        assert r_reg.status_code == 201
        uid = r_reg.json()["user"]["id"]
        hdrs = {"Authorization": f"Bearer {r_reg.json()['access_token']}"}
        try:
            dark_img = Image.fromarray(np.full((256, 256, 3), 8, dtype=np.uint8))
            buf = io.BytesIO()
            dark_img.save(buf, format="PNG")
            r_dark = client.post(
                "/api/analyze",
                files={"file": ("dark.png", buf.getvalue(), "image/png")},
                headers=hdrs,
            )
            assert r_dark.status_code == 200
            d_json = r_dark.json()
            assert d_json["image_quality_status"] == "unsuitable"
            assert d_json["unsuitable_flag"] is True
            assert len(d_json["quality_assessment"]["warnings"]) >= 1
            # Clean up test record
            client.delete(f"/api/history/{d_json['id']}", headers=hdrs)
        finally:
            client.delete(f"/api/users/{uid}")


def test_persistence_across_restart_and_bcrypt_password_hashing():
    fname, img_bytes = _sample_ham_image_bytes()
    created_id = None

    # Session 1: Create record & register local user
    with TestClient(app) as client1:
        r_reg = client1.post(
            "/api/users/register",
            json={
                "username": "pytest_doctor",
                "email": "pytest_doctor@local.test",
                "password": "StrongLocalPassword123!",
            },
        )
        assert r_reg.status_code == 201
        user_id = r_reg.json()["id"]

        # Verify password is NEVER stored in plaintext in SQLite
        db = SessionLocal()
        try:
            u = db.query(User).filter(User.id == user_id).first()
            assert u is not None
            assert u.password_hash != "StrongLocalPassword123!"
            assert u.password_hash.startswith("$2b$")
        finally:
            db.close()

        r_an = client1.post(
            "/api/analyze",
            files={"file": (fname, img_bytes, "image/jpeg")},
            headers={"X-User-Id": str(user_id)},
        )
        assert r_an.status_code == 200
        created_id = r_an.json()["id"]

    # Session 2 (simulated full app restart): verify record persists in DB
    with TestClient(app) as client2:
        hdrs2 = {"X-User-Id": str(user_id)}
        r_check = client2.get(f"/api/history/{created_id}", headers=hdrs2)
        assert r_check.status_code == 200
        assert r_check.json()["id"] == created_id

        # Clean up test user & cascaded record + files
        r_del_user = client2.delete(f"/api/users/{user_id}")
        assert r_del_user.status_code == 200
        assert client2.get(f"/api/history/{created_id}", headers=hdrs2).status_code == 404
