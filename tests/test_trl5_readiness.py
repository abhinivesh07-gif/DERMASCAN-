"""
TRL-5 Readiness, Privacy, Security, Isolation & Relevant-Environment Tests
for DermaScan AI (non-diagnostic educational skin-screening prototype).
"""

from __future__ import annotations

import io
import secrets
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings
from app.database.db import SessionLocal
from app.main import app, reset_rate_limits
from app.models.tables import BotKnowledgeItem

FIXTURES_DIR = PROJECT_ROOT / "tests" / "fixtures"
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def _count_stored_images(directory: Path) -> int:
    if not directory.exists():
        return 0
    return sum(1 for p in directory.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTS)


def _register_temp_user(client: TestClient, prefix: str) -> tuple[int, dict[str, str]]:
    tag = secrets.token_hex(4)
    r = client.post(
        "/api/auth/register",
        json={
            "username": f"{prefix}_{tag}",
            "email": f"{prefix}_{tag}@trl5.test",
            "password": "StrongTRL5Password123!",
        },
    )
    assert r.status_code == 201, r.text
    body = r.json()
    return body["user"]["id"], {"Authorization": f"Bearer {body['access_token']}"}


def test_readiness_probe_and_trl5_metadata():
    with TestClient(app) as client:
        r = client.get("/api/ready")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["status"] == "ready"
        assert body["trl_level"] == 5
        assert body["checks"]["database_ok"] is True
        assert all(body["checks"]["models_present"].values())
        assert body["checks"]["zero_retention_clean"] is True
        assert body["operational_controls"]["zero_retention_privacy"] is True
        assert body["operational_controls"]["public_uploads_disabled"] is True
        assert body["operational_controls"]["owner_scoped_records"] is True
        assert body["operational_controls"]["security_headers_enabled"] is True


def test_security_headers_and_request_id_tracing():
    with TestClient(app) as client:
        r = client.get(
            "/api/health",
            headers={"X-Request-ID": "trl5-trace-123", "X-Forwarded-Proto": "https"},
        )
        assert r.status_code == 200
        assert r.headers.get("x-content-type-options") == "nosniff"
        assert r.headers.get("x-frame-options") == "DENY"
        assert r.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
        perm_policy = r.headers.get("permissions-policy") or ""
        assert "camera=(self)" in perm_policy
        assert "microphone=(self)" in perm_policy
        assert "microphone=()" not in perm_policy
        assert r.headers.get("x-request-id") == "trl5-trace-123"
        assert float(r.headers.get("x-process-time-ms", "-1")) >= 0.0
        assert "max-age=31536000" in (r.headers.get("strict-transport-security") or "")


def test_rate_limiting_enforced_when_enabled(monkeypatch):
    monkeypatch.setenv("DERMASCAN_ENFORCE_RATE_LIMIT_IN_TESTS", "1")
    reset_rate_limits()
    try:
        with TestClient(app) as client:
            for i in range(8):
                r = client.post(
                    "/api/auth/otp/send",
                    json={"channel": "email", "destination": "not-an-email"},
                )
                assert r.status_code != 429, f"Unexpected 429 on request {i + 1}"

            r_9 = client.post(
                "/api/auth/otp/send",
                json={"channel": "email", "destination": "not-an-email"},
            )
            assert r_9.status_code == 429
            assert int(r_9.headers.get("retry-after", "0")) >= 1
    finally:
        reset_rate_limits()


def test_cross_user_idor_and_statistics_isolation():
    lesion_bytes = (FIXTURES_DIR / "sample_lesion_bkl.jpg").read_bytes()
    uid_a = uid_b = rec_id = None

    with TestClient(app) as client:
        try:
            uid_a, hdr_a = _register_temp_user(client, "trl5_user_a")
            uid_b, hdr_b = _register_temp_user(client, "trl5_user_b")

            r_an = client.post(
                "/api/analyze?mode=dermoscopic&research_consent=true",
                files={"file": ("sample_lesion_bkl.jpg", lesion_bytes, "image/jpeg")},
                headers=hdr_a,
            )
            assert r_an.status_code == 200, r_an.text
            data = r_an.json()
            rec_id = data["id"]

            # Zero-retention guarantees
            assert data["image_url"] == ""
            assert data["gradcam_url"] is None
            assert data.get("research_contribution_id") is None
            assert _count_stored_images(settings.UPLOAD_DIR) == 0
            assert _count_stored_images(settings.RESEARCH_STORAGE_DIR) == 0
            assert client.get("/uploads/any.jpg").status_code == 404

            # Anonymous isolation
            r_anon_hist = client.get("/api/history")
            assert r_anon_hist.status_code == 200
            assert r_anon_hist.json()["total"] == 0

            r_anon_stats = client.get("/api/statistics")
            assert r_anon_stats.status_code == 200
            assert r_anon_stats.json()["total_analyses"] == 0

            assert client.get(f"/api/history/{rec_id}").status_code == 401
            assert client.post("/api/reports/generate", json={"analysis_id": rec_id}).status_code == 401

            # Cross-user IDOR isolation (User B blocked from User A's records & stats)
            r_b_hist = client.get("/api/history", headers=hdr_b)
            assert r_b_hist.status_code == 200
            assert all(item["id"] != rec_id for item in r_b_hist.json()["items"])

            r_b_stats = client.get("/api/statistics", headers=hdr_b)
            assert r_b_stats.status_code == 200
            assert r_b_stats.json()["total_analyses"] == 0

            assert client.get(f"/api/history/{rec_id}", headers=hdr_b).status_code == 403
            assert (
                client.patch(
                    f"/api/history/{rec_id}/unsuitable",
                    json={"unsuitable": True},
                    headers=hdr_b,
                ).status_code
                == 403
            )
            assert client.get(f"/api/history/{rec_id}/report", headers=hdr_b).status_code == 403
            assert (
                client.post(
                    "/api/reports/generate",
                    json={"analysis_id": rec_id},
                    headers=hdr_b,
                ).status_code
                == 403
            )
            assert client.delete(f"/api/history/{rec_id}", headers=hdr_b).status_code == 403

            # Owner access verified
            assert client.get(f"/api/history/{rec_id}", headers=hdr_a).status_code == 200
            assert (
                client.post(
                    "/api/reports/generate",
                    json={"analysis_id": rec_id, "lang": "en"},
                    headers=hdr_a,
                ).status_code
                == 200
            )
            r_a_stats = client.get("/api/statistics", headers=hdr_a)
            assert r_a_stats.status_code == 200
            assert r_a_stats.json()["total_analyses"] >= 1
        finally:
            if rec_id is not None and uid_a is not None:
                client.delete(f"/api/history/{rec_id}", headers=hdr_a)
            if uid_a is not None:
                client.delete(f"/api/users/{uid_a}")
            if uid_b is not None:
                client.delete(f"/api/users/{uid_b}")


def test_forgot_password_hides_token_in_production(monkeypatch):
    with TestClient(app) as client:
        uid = None
        try:
            tag = secrets.token_hex(4)
            email = f"forgot_prod_{tag}@trl5.test"
            r_reg = client.post(
                "/api/auth/register",
                json={
                    "username": f"forgot_prod_{tag}",
                    "email": email,
                    "password": "StrongTRL5Password123!",
                },
            )
            assert r_reg.status_code == 201
            uid = r_reg.json()["user"]["id"]

            monkeypatch.setenv("APP_ENV", "production")
            import app.routes.users as users_mod

            monkeypatch.setattr(users_mod, "get_otp_provider_status", lambda: {"email_smtp_configured": True})
            monkeypatch.setattr(
                users_mod,
                "issue_otp",
                lambda **kwargs: {"expires_in_seconds": 300, "cooldown_seconds": 20},
            )
            r_fp = client.post("/api/auth/forgot-password", json={"email": email})
            assert r_fp.status_code == 200
            assert r_fp.json()["offline_reset_token"] is None
            assert r_fp.json()["status"] == "otp_sent"

            # Unknown address gets the same uniform response (no account enumeration)
            r_unknown = client.post("/api/auth/forgot-password", json={"email": f"nobody_{tag}@trl5.test"})
            assert r_unknown.status_code == 200
            assert r_unknown.json()["message"] == r_fp.json()["message"]

            # Production with NO mail provider must fail honestly (never claim an email was sent)
            monkeypatch.setattr(users_mod, "get_otp_provider_status", lambda: {"email_smtp_configured": False})
            r_nomail = client.post("/api/auth/forgot-password", json={"email": email})
            assert r_nomail.status_code == 503
        finally:
            if uid is not None:
                client.delete(f"/api/users/{uid}")


def test_forgot_password_email_otp_full_reset_flow(monkeypatch):
    import app.services.otp_service as otp_mod

    sent = {}

    def fake_send(to_email, code, purpose):
        sent["to"], sent["code"], sent["purpose"] = to_email, code, purpose
        return "https_webhook"

    monkeypatch.setenv("EMAIL_WEBHOOK_URL", "https://example.invalid/relay")
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setattr(otp_mod, "_send_email_smtp", fake_send)

    with TestClient(app) as client:
        uid = None
        try:
            tag = secrets.token_hex(4)
            email = f"reset_otp_{tag}@trl5.test"
            r_reg = client.post(
                "/api/auth/register",
                json={"username": f"reset_otp_{tag}", "email": email, "password": "OldPassword123!"},
            )
            assert r_reg.status_code == 201
            uid = r_reg.json()["user"]["id"]

            r_fp = client.post("/api/auth/forgot-password", json={"email": email})
            assert r_fp.status_code == 200, r_fp.text
            assert r_fp.json()["status"] == "otp_sent"
            assert r_fp.json()["offline_reset_token"] is None
            assert sent["to"] == email and sent["purpose"] == "reset" and len(sent["code"]) == 6

            # A reset code can never be replayed as a passwordless sign-in / verification code
            replay = client.post(
                "/api/auth/otp/verify",
                json={"channel": "email", "destination": email, "code": sent["code"], "purpose": "login"},
            )
            assert replay.status_code == 400

            # Wrong code is rejected and does not change the password
            bad = client.post(
                "/api/auth/reset-password",
                json={"email": email, "code": "000000" if sent["code"] != "000000" else "111111", "new_password": "NewPassword456!"},
            )
            assert bad.status_code == 400

            ok = client.post(
                "/api/auth/reset-password",
                json={"email": email, "code": sent["code"], "new_password": "NewPassword456!"},
            )
            assert ok.status_code == 200, ok.text
            assert ok.json()["status"] == "password_updated"

            # Code is single-use
            again = client.post(
                "/api/auth/reset-password",
                json={"email": email, "code": sent["code"], "new_password": "AnotherPass789!"},
            )
            assert again.status_code == 400

            assert client.post("/api/auth/login", json={"username": email, "password": "OldPassword123!"}).status_code == 401
            assert client.post("/api/auth/login", json={"username": email, "password": "NewPassword456!"}).status_code == 200
        finally:
            if uid is not None:
                client.delete(f"/api/users/{uid}")


def test_relevant_environment_input_validation_and_non_skin_rejection():
    unrelated_bytes = (FIXTURES_DIR / "sample_unrelated.jpg").read_bytes()
    normal_bytes = (FIXTURES_DIR / "sample_normal_skin.jpg").read_bytes()

    # Synthetic 1280x720 dark atmospheric grey/olive wallpaper
    arr = np.zeros((720, 1280, 3), dtype=np.uint8)
    arr[:, :, 0] = 62
    arr[:, :, 1] = 68
    arr[:, :, 2] = 64
    arr[250:480, 420:860, :] = (92, 98, 92)
    wp_buf = io.BytesIO()
    Image.fromarray(arr).save(wp_buf, format="JPEG", quality=85)

    with TestClient(app) as client:
        uid = None
        created_ids = []
        try:
            uid, hdr = _register_temp_user(client, "trl5_env")

            r_bad = client.post(
                "/api/analyze",
                files={"file": ("corrupt.jpg", b"not-an-image", "image/jpeg")},
                headers=hdr,
            )
            assert r_bad.status_code == 400

            r_txt = client.post(
                "/api/analyze",
                files={"file": ("notes.txt", b"hello", "text/plain")},
                headers=hdr,
            )
            assert r_txt.status_code == 400

            r_unrel = client.post(
                "/api/analyze?mode=dermoscopic",
                files={"file": ("sample_unrelated.jpg", unrelated_bytes, "image/jpeg")},
                headers=hdr,
            )
            assert r_unrel.status_code == 200
            u_body = r_unrel.json()
            created_ids.append(u_body["id"])
            assert u_body["prediction_status"] == "INCONCLUSIVE"
            assert (
                u_body["ood_assessment"].get("non_skin_detected") is True
                or u_body["ood_assessment"].get("is_unrelated_non_skin") is True
            )

            r_wp = client.post(
                "/api/analyze?mode=clinical",
                files={"file": ("wallpaper.jpg", wp_buf.getvalue(), "image/jpeg")},
                headers=hdr,
            )
            assert r_wp.status_code == 200
            w_body = r_wp.json()
            created_ids.append(w_body["id"])
            assert w_body["prediction_status"] == "INCONCLUSIVE"

            r_norm = client.post(
                "/api/analyze?mode=clinical",
                files={"file": ("sample_normal_skin.jpg", normal_bytes, "image/jpeg")},
                headers=hdr,
            )
            assert r_norm.status_code == 200
            n_body = r_norm.json()
            created_ids.append(n_body["id"])
            assert n_body["prediction_status"] == "NORMAL"
        finally:
            if uid is not None:
                for rid in created_ids:
                    client.delete(f"/api/history/{rid}", headers=hdr)
                client.delete(f"/api/users/{uid}")


def test_assistant_safety_guardrail_and_self_learning():
    tag = secrets.token_hex(4)
    learned_fact = f"my favorite sunscreen is mineral zinc {tag}"
    uid = None
    with TestClient(app) as client:
        try:
            uid, hdr = _register_temp_user(client, "trl5_chat")

            r_safe = client.post(
                "/api/assistant/chat",
                json={"message": "prescribe antibiotic dosage for my rash", "language": "en"},
                headers=hdr,
            )
            assert r_safe.status_code == 200
            assert r_safe.json()["mode"] == "safety_guardrail"

            r_learn = client.post(
                "/api/assistant/chat",
                json={"message": f"remember that {learned_fact}", "language": "en"},
                headers=hdr,
            )
            assert r_learn.status_code == 200

            db = SessionLocal()
            try:
                saved = (
                    db.query(BotKnowledgeItem)
                    .filter(BotKnowledgeItem.instruction == learned_fact)
                    .first()
                )
                assert saved is not None
            finally:
                db.close()

            r_recall = client.post(
                "/api/assistant/chat",
                json={"message": "user taught fact", "language": "en"},
                headers=hdr,
            )
            assert r_recall.status_code == 200
            assert tag in r_recall.json()["reply"]
        finally:
            db = SessionLocal()
            try:
                db.query(BotKnowledgeItem).filter(
                    BotKnowledgeItem.instruction == learned_fact
                ).delete()
                db.commit()
            finally:
                db.close()
            if uid is not None:
                client.delete(f"/api/users/{uid}")


def test_gemini_multipart_extraction_skips_thoughts():
    from app.services.assistant_service import _extract_gemini_text_and_reason

    sample = {
        "candidates": [
            {
                "finishReason": "STOP",
                "content": {
                    "parts": [
                        {"thought": True, "text": "internal"},
                        {"text": "Hello "},
                        {"text": "world!"},
                    ]
                },
            }
        ]
    }
    assert _extract_gemini_text_and_reason(sample) == ("Hello world!", "STOP")

    max_tok = {
        "candidates": [
            {
                "finishReason": "MAX_TOKENS",
                "content": {"parts": [{"text": "Partial answer"}]},
            }
        ]
    }
    assert _extract_gemini_text_and_reason(max_tok) == ("Partial answer", "MAX_TOKENS")
    assert _extract_gemini_text_and_reason({}) == ("", "")


def test_gemini_model_ordering_skips_deprecated_and_deprioritizes_cooldown():
    from app.services.assistant_service import (
        _MODEL_COOLDOWN_LOCK,
        _MODEL_COOLDOWN_UNTIL,
        _mark_model_cooldown,
        _order_gemini_models,
    )

    try:
        with _MODEL_COOLDOWN_LOCK:
            _MODEL_COOLDOWN_UNTIL.clear()

        default_order = _order_gemini_models("gemini-2.5-flash")
        for dep in ("gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash", "gemini-2.0-flash-lite"):
            assert dep not in default_order
        assert default_order[:4] == [
            "gemini-3.5-flash-lite",
            "gemini-3.1-flash-lite",
            "gemini-3.8-flash",
            "gemini-3.6-flash",
        ]

        _mark_model_cooldown("gemini-3.5-flash-lite", 60.0)
        cooled_order = _order_gemini_models("gemini-3.5-flash-lite")
        assert cooled_order[0] == "gemini-3.1-flash-lite"
        assert cooled_order[-1] == "gemini-3.5-flash-lite"
    finally:
        with _MODEL_COOLDOWN_LOCK:
            _MODEL_COOLDOWN_UNTIL.clear()

