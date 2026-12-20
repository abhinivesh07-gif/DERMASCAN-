"""Regression tests guaranteeing zero contradiction between precheck, quality, and non-skin messages."""

from __future__ import annotations

import io
import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
FIXTURES_DIR = PROJECT_ROOT / "tests" / "fixtures"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app
from ml.predict import INSUFFICIENT_QUALITY_MESSAGE


def _make_jpeg_bytes(arr: np.ndarray, quality: int = 88) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(arr.astype(np.uint8)).save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def _make_beige_wall_with_green_grill() -> bytes:
    """Synthetic beige/ochre wall + green metal bar mimicking skin-colored non-skin photos."""
    arr = np.zeros((569, 569, 3), dtype=np.uint8)
    # Warm beige/ochre wall (sits inside Fitzpatrick IV-V YCbCr gamut!)
    arr[:, :360, :] = (113, 97, 69)
    # Slight plaster gradient
    for y in range(569):
        delta = int((y / 569.0) * 18) - 9
        arr[y, :360, 0] = np.clip(113 + delta, 0, 255)
        arr[y, :360, 1] = np.clip(97 + delta, 0, 255)
        arr[y, :360, 2] = np.clip(69 + delta, 0, 255)
    # Green painted metal window grill on the right
    arr[:, 360:, :] = (78, 96, 76)
    arr[120:440, 420:540, :] = (64, 82, 62)
    arr[100:120, 360:, :] = (120, 130, 118)
    return _make_jpeg_bytes(arr)


def test_precheck_and_analyze_preserve_non_skin_message_for_beige_wall():
    wall_bytes = _make_beige_wall_with_green_grill()
    with TestClient(app) as client:
        # 1. Pre-check catches non-skin before full analysis
        r_pre = client.post(
            "/api/analyze/precheck",
            files={"file": ("wall_grill.jpg", wall_bytes, "image/jpeg")},
        )
        assert r_pre.status_code == 200, r_pre.text
        pre = r_pre.json()
        assert pre["is_non_skin"] is True, pre
        assert pre["skin_verified"] is False
        assert "skin" in pre["message"].lower()
        assert "insufficient" not in pre["message"].lower()

        # 2. Full /api/analyze NEVER clobbers non-skin message with INSUFFICIENT_QUALITY_MESSAGE
        r_an = client.post(
            "/api/analyze?mode=clinical",
            files={"file": ("wall_grill.jpg", wall_bytes, "image/jpeg")},
        )
        assert r_an.status_code == 200, r_an.text
        body = r_an.json()
        try:
            assert body["prediction_status"] == "INCONCLUSIVE"
            assert body["ood_assessment"]["is_unrelated_non_skin"] is True
            msg_l = (body.get("warning_message") or "").lower()
            assert "no skin" in msg_l or "no human skin" in msg_l, body.get("warning_message")
            assert "image quality is insufficient" not in msg_l, body.get("warning_message")
        finally:
            client.delete(f"/api/history/{body['id']}")


def test_precheck_and_analyze_genuine_dark_image_reports_quality_issue():
    dark_arr = np.full((300, 300, 3), 8, dtype=np.uint8)
    dark_bytes = _make_jpeg_bytes(dark_arr)
    with TestClient(app) as client:
        r_pre = client.post(
            "/api/analyze/precheck",
            files={"file": ("dark.jpg", dark_bytes, "image/jpeg")},
        )
        assert r_pre.status_code == 200
        pre = r_pre.json()
        assert pre["quality_status"] == "unsuitable"
        assert pre["skin_verified"] is False

        r_an = client.post(
            "/api/analyze?mode=clinical",
            files={"file": ("dark.jpg", dark_bytes, "image/jpeg")},
        )
        assert r_an.status_code == 200
        body = r_an.json()
        try:
            assert body["image_quality_status"] == "unsuitable"
            # If Stage-1 flagged dark canvas as non-skin, it must give a clear non-skin message;
            # otherwise it must give INSUFFICIENT_QUALITY_MESSAGE.
            msg = body.get("warning_message") or ""
            is_non_skin = bool((body.get("ood_assessment") or {}).get("is_unrelated_non_skin"))
            if is_non_skin:
                assert "skin" in msg.lower()
            else:
                assert msg == INSUFFICIENT_QUALITY_MESSAGE
        finally:
            client.delete(f"/api/history/{body['id']}")


def test_precheck_accepts_real_skin_fixtures():
    with TestClient(app) as client:
        for fname in ("sample_normal_skin.jpg", "sample_lesion_bkl.jpg"):
            img_bytes = (FIXTURES_DIR / fname).read_bytes()
            r_pre = client.post(
                "/api/analyze/precheck",
                files={"file": (fname, img_bytes, "image/jpeg")},
            )
            assert r_pre.status_code == 200, r_pre.text
            pre = r_pre.json()
            assert pre["is_non_skin"] is False, f"{fname} falsely flagged as non-skin: {pre}"
            assert pre["skin_verified"] is True, f"{fname} failed skin_verified: {pre}"


def test_gemini_vision_non_skin_description_is_preserved():
    wall_bytes = _make_beige_wall_with_green_grill()
    mock_vision = {
        "skin_visible": False,
        "image_subject": "a beige painted wall and green metal window frame",
        "outcome": "non_skin",
        "condition_code": "non_skin",
        "confidence_pct": 98,
        "surface_marking_detected": False,
        "visual_observations": [
            "Flat beige painted wall surface visible on the left side.",
            "Green painted metal window frame visible on the right side.",
            "No human skin texture, pores, or body part is present.",
        ],
        "personalized_summary": (
            "No human skin detected — this photo shows a beige painted wall and green metal "
            "window frame rather than human skin. Please upload a clear close-up of the skin area."
        ),
        "tailored_next_steps": [
            "Take a clear close-up photo of the actual skin area in bright daylight."
        ],
    }
    with patch("ml.vision_hybrid.analyze_skin_image_with_gemini", return_value=mock_vision):
        with TestClient(app) as client:
            r_an = client.post(
                "/api/analyze?mode=clinical",
                files={"file": ("wall_grill.jpg", wall_bytes, "image/jpeg")},
            )
            assert r_an.status_code == 200, r_an.text
            body = r_an.json()
            try:
                assert body["prediction_status"] == "INCONCLUSIVE"
                assert body["ood_assessment"]["is_unrelated_non_skin"] is True
                assert "beige painted wall and green metal window frame" in body["warning_message"]
                assert "image quality is insufficient" not in body["warning_message"].lower()
            finally:
                client.delete(f"/api/history/{body['id']}")
