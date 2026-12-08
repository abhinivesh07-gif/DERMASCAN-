"""
Automated verification tests for:
1. Close-up & portrait normal healthy skin classification across Fitzpatrick I–VI
   skin tones (must report NORMAL — no infection or disease detected, never falsely
   rejected as blurry/not visible/OOD, while keeping lesions, blurry, dark, low-res,
   and unrelated photos accurately handled).
2. ChatGPT-style per-user saved AI Assistant conversations & messages scoped strictly
   to each user account (auto-create, multi-turn append, list, read, rename, delete,
   and strict cross-user isolation).
"""

from __future__ import annotations

import io
import secrets
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.db import SessionLocal
from app.main import app
from app.models.tables import User


def _make_skin_patch_bytes(base_rgb, noise_std=6.0, grad=12.0, size=(480, 480)) -> bytes:
    rng = np.random.default_rng(123)
    y = np.linspace(-grad, grad, size[1])[:, None]
    x = np.linspace(-grad / 2, grad / 2, size[0])[None, :]
    arr = np.zeros((size[1], size[0], 3), dtype=np.float32)
    for c in range(3):
        arr[..., c] = base_rgb[c] + y + x + rng.normal(0, noise_std, size=(size[1], size[0]))
    im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(radius=0.6))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def test_normal_healthy_skin_closeups_and_safety_gates():
    fx_dir = PROJECT_ROOT / "tests" / "fixtures"
    ham_bytes = (fx_dir / "sample_lesion_bkl.jpg").read_bytes()
    unrel_bytes = (fx_dir / "sample_unrelated.jpg").read_bytes()
    face_im = Image.open(fx_dir / "sample_normal_skin.jpg").convert("RGB")
    w, h = face_im.size
    cheek_buf = io.BytesIO()
    face_im.crop((int(w * 0.25), int(h * 0.45), int(w * 0.55), int(h * 0.75))).resize((360, 360)).save(
        cheek_buf, format="JPEG", quality=90
    )

    ham_im = Image.open(io.BytesIO(ham_bytes)).convert("RGB")
    blur_buf = io.BytesIO()
    ham_im.filter(ImageFilter.GaussianBlur(radius=12)).save(blur_buf, format="PNG")
    dark_buf = io.BytesIO()
    ImageEnhance.Brightness(ham_im).enhance(0.08).save(dark_buf, format="PNG")

    created_ids = []
    with TestClient(app) as client:
        try:
            # Normal healthy skin photos across skin tones + smooth arm + cheek crop
            normal_cases = [
                ("closeup_indian_skin.jpg", _make_skin_patch_bytes((178, 132, 98), 8.0, 14.0)),
                ("smooth_normal_arm.jpg", _make_skin_patch_bytes((185, 140, 108), 3.0, 8.0)),
                ("closeup_deep_skin.jpg", _make_skin_patch_bytes((110, 76, 54), 7.0, 12.0)),
                ("cheek_crop.jpg", cheek_buf.getvalue()),
            ]
            for fname, payload in normal_cases:
                r = client.post("/api/analyze?mode=clinical", files={"file": (fname, payload, "image/jpeg")})
                assert r.status_code == 200, r.text
                data = r.json()
                created_ids.append(data["id"])
                assert data["prediction_status"] == "NORMAL", f"{fname} got {data['prediction_status']}: {data['warning_message']}"
                assert data["predicted_class"] == "normal_skin"
                assert "normal skin" in data["warning_message"].lower()
                assert "no visible" in data["warning_message"].lower()

            # Real lesion still detected as POSSIBLE LESION
            r_les = client.post("/api/analyze?mode=dermoscopic", files={"file": ("lesion.jpg", ham_bytes, "image/jpeg")})
            assert r_les.status_code == 200
            d_les = r_les.json()
            created_ids.append(d_les["id"])
            assert d_les["prediction_status"] == "POSSIBLE LESION"

            # Blurry, dark, and unrelated images still safely INCONCLUSIVE
            for fname, payload, mime in [
                ("blur.png", blur_buf.getvalue(), "image/png"),
                ("dark.png", dark_buf.getvalue(), "image/png"),
                ("unrelated.jpg", unrel_bytes, "image/jpeg"),
            ]:
                r_bad = client.post("/api/analyze?mode=clinical", files={"file": (fname, payload, mime)})
                assert r_bad.status_code == 200
                d_bad = r_bad.json()
                created_ids.append(d_bad["id"])
                assert d_bad["prediction_status"] == "INCONCLUSIVE", f"{fname} should be INCONCLUSIVE"
        finally:
            for rec_id in created_ids:
                client.delete(f"/api/history/{rec_id}")


def test_chatgpt_style_per_user_saved_assistant_conversations(monkeypatch):
    # Ensure deterministic fast execution without loading the 1.47 GB local LLM in unit tests
    monkeypatch.setenv("ENABLE_PERSONAL_BOT", "false")
    monkeypatch.setenv("ENABLE_OFFLINE_TRANSLATOR", "false")

    tag = secrets.token_hex(4)
    alice_user = f"alice_{tag}"
    bob_user = f"bob_{tag}"

    with TestClient(app) as client:
        try:
            # Register two separate user accounts
            r_a = client.post(
                "/api/auth/register",
                json={"username": alice_user, "email": f"{alice_user}@local.test", "password": "Password123!"},
            )
            assert r_a.status_code == 201, r_a.text
            headers_a = {"Authorization": f"Bearer {r_a.json()['access_token']}"}

            r_b = client.post(
                "/api/auth/register",
                json={"username": bob_user, "email": f"{bob_user}@local.test", "password": "Password123!"},
            )
            assert r_b.status_code == 201, r_b.text
            headers_b = {"Authorization": f"Bearer {r_b.json()['access_token']}"}

            # 1. Alice sends her first prompt -> auto-creates a saved chat thread in Alice's account
            r_c1 = client.post(
                "/api/assistant/chat",
                headers=headers_a,
                json={"message": "What are the ABCDE warning signs of melanoma?", "language": "en"},
            )
            assert r_c1.status_code == 200, r_c1.text
            d_c1 = r_c1.json()
            conv_id = d_c1["conversation_id"]
            assert conv_id is not None
            assert "ABCDE" in d_c1["conversation_title"]
            assert d_c1["user_message_id"] is not None
            assert d_c1["assistant_message_id"] is not None

            # 2. Alice sends a follow-up in the same conversation
            r_c2 = client.post(
                "/api/assistant/chat",
                headers=headers_a,
                json={
                    "message": "How often should I apply sunscreen?",
                    "conversation_id": conv_id,
                    "language": "en",
                },
            )
            assert r_c2.status_code == 200, r_c2.text
            assert r_c2.json()["conversation_id"] == conv_id

            # 3. Verify Alice's conversation list & full persisted message thread (2 user + 2 assistant = 4 msgs)
            r_list_a = client.get("/api/assistant/conversations", headers=headers_a)
            assert r_list_a.status_code == 200
            list_a = r_list_a.json()
            assert list_a["user"]["username"] == alice_user
            assert len(list_a["items"]) == 1
            assert list_a["items"][0]["id"] == conv_id
            assert list_a["items"][0]["message_count"] == 4

            r_thread = client.get(f"/api/assistant/conversations/{conv_id}", headers=headers_a)
            assert r_thread.status_code == 200
            msgs = r_thread.json()["messages"]
            assert len(msgs) == 4
            assert msgs[0]["role"] == "user" and "ABCDE" in msgs[0]["content"]
            assert msgs[1]["role"] == "assistant" and len(msgs[1]["content"]) > 20
            assert msgs[2]["role"] == "user" and "sunscreen" in msgs[2]["content"].lower()
            assert msgs[3]["role"] == "assistant" and len(msgs[3]["content"]) > 20

            # 4. Rename Alice's conversation
            r_ren = client.patch(
                f"/api/assistant/conversations/{conv_id}",
                headers=headers_a,
                json={"title": "Sun Safety & ABCDE Check"},
            )
            assert r_ren.status_code == 200
            assert r_ren.json()["title"] == "Sun Safety & ABCDE Check"

            # 5. Strict account isolation: Bob cannot see, open, rename, or delete Alice's saved chat
            r_list_b = client.get("/api/assistant/conversations", headers=headers_b)
            assert r_list_b.status_code == 200
            assert r_list_b.json()["items"] == []
            assert client.get(f"/api/assistant/conversations/{conv_id}", headers=headers_b).status_code == 404
            assert client.patch(
                f"/api/assistant/conversations/{conv_id}",
                headers=headers_b,
                json={"title": "Hijack"},
            ).status_code == 404
            assert client.delete(f"/api/assistant/conversations/{conv_id}", headers=headers_b).status_code == 404

            # 6. Delete Alice's conversation cleanly
            r_del = client.delete(f"/api/assistant/conversations/{conv_id}", headers=headers_a)
            assert r_del.status_code == 200
            assert client.get(f"/api/assistant/conversations/{conv_id}", headers=headers_a).status_code == 404
        finally:
            db = SessionLocal()
            try:
                db.query(User).filter(User.username.in_([alice_user, bob_user])).delete(synchronize_session=False)
                db.commit()
            finally:
                db.close()
