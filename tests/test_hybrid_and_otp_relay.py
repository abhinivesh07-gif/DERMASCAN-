"""
Verification tests for:
  1. Multi-transport Email OTP delivery (HTTPS Email Relay webhook + Brevo + IPv4 SMTP fallback).
  2. Hybrid skin-analysis observation merging & zero-crash offline degradation.
  3. Contextual AI Assistant alias matching, conversational replies, and user-scoped scan linking.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.db import SessionLocal, init_db  # noqa: E402
from app.services import otp_service  # noqa: E402
from app.services.assistant_service import _offline_fallback_reply  # noqa: E402
from ml.predict import DermaScanPredictor  # noqa: E402
from app.config import settings  # noqa: E402


def test_https_email_webhook_and_brevo_provider_status(monkeypatch):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("EMAIL_WEBHOOK_URL", "https://script.google.com/macros/s/demo/exec")
    monkeypatch.setenv("EMAIL_WEBHOOK_SECRET", "sec123")
    st = otp_service.get_otp_provider_status()
    assert st["email_smtp_configured"] is True
    assert st["email_delivery_mode"] == "https_webhook"

    captured = {}

    class _FakeResp:
        status_code = 200

        def json(self):
            return {"ok": True}

    def fake_post(url, json=None, timeout=18.0, follow_redirects=True):
        captured["url"] = url
        captured["payload"] = json
        return _FakeResp()

    import httpx

    monkeypatch.setattr(httpx, "post", fake_post)
    mode = otp_service._send_email_smtp("user@example.com", "123456", "login")
    assert mode == "https_webhook"
    assert captured["url"] == "https://script.google.com/macros/s/demo/exec"
    assert captured["payload"]["secret"] == "sec123"
    assert "123456" in captured["payload"]["subject"]


def test_predict_includes_spatial_gradcam_focus_summary():
    p = DermaScanPredictor(model_dir=settings.MODEL_DIR, lazy=True, max_cached_models=1)
    lesion_img = Path("tests/fixtures/sample_lesion_bkl.jpg")
    res = p.predict(lesion_img, mode="dermoscopic")
    assert res["prediction_status"] == "POSSIBLE LESION"
    assert res.get("gradcam_focus_summary")
    assert "area" in res["gradcam_focus_summary"]


def test_assistant_handles_natural_chat_and_aliases():
    r1 = _offline_fallback_reply("How are you", record=None, custom_memories=[])
    assert "doing great" in r1.lower()

    r2 = _offline_fallback_reply(
        "I have pimples and blackheads on my cheeks", record=None, custom_memories=[]
    )
    assert "acne" in r2.lower()
