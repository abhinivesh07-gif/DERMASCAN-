"""
Comprehensive verification tests for:
1. Complete 14-language offline locale files (key parity & native Unicode scripts)
2. Multilingual HarfBuzz-shaped Unicode PDF generation across ALL 14 languages
3. Hybrid Online + Offline architecture (status, updates, explicit-consent sync queue, offline resilience)
4. Model invariance (predictions & probabilities unchanged across language switches)
"""

from __future__ import annotations

import io
import json
import re
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
LOCALES_DIR = PROJECT_ROOT / "frontend" / "src" / "locales"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402

ALL_14_LANGUAGES = [
    "en", "ta", "hi", "te", "ml", "kn", "bn", "mr", "gu", "pa", "or", "as", "ur", "ks"
]

SCRIPT_REGEX = {
    "ta": r"[\u0b80-\u0bff]",
    "hi": r"[\u0900-\u097f]",
    "te": r"[\u0c00-\u0c7f]",
    "ml": r"[\u0d00-\u0d7f]",
    "kn": r"[\u0c80-\u0cff]",
    "bn": r"[\u0980-\u09ff]",
    "mr": r"[\u0900-\u097f]",
    "gu": r"[\u0a80-\u0aff]",
    "pa": r"[\u0a00-\u0a7f]",
    "or": r"[\u0b00-\u0b7f]",
    "as": r"[\u0980-\u09ff]",
    "ur": r"[\u0600-\u06ff]",
    "ks": r"[\u0900-\u097f]",
}


def _collect_leaf_keys(obj, prefix=""):
    keys = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            full = f"{prefix}.{k}" if prefix else k
            keys.extend(_collect_leaf_keys(v, full))
    elif isinstance(obj, list):
        keys.append(prefix)
    else:
        keys.append(prefix)
    return keys


def _sample_skin_image_bytes() -> bytes:
    import pandas as pd

    splits_path = PROJECT_ROOT / "backend" / "saved_model" / "splits.csv"
    ham_images = PROJECT_ROOT / "data" / "ham10000" / "images"
    if splits_path.exists():
        df = pd.read_csv(splits_path)
        test_row = df[df["split"] == "test"].iloc[0]
        p = ham_images / f"{test_row['image_id']}.jpg"
        if p.exists():
            return p.read_bytes()
    fx = PROJECT_ROOT / "tests" / "fixtures" / "sample_lesion_bkl.jpg"
    if fx.exists():
        return fx.read_bytes()

    img = Image.new("RGB", (320, 320), color=(218, 174, 152))
    for y in range(110, 210):
        for x in range(110, 210):
            dx = x - 160
            dy = y - 160
            if dx * dx + dy * dy <= 42 * 42:
                img.putpixel((x, y), (92, 54, 42))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def test_all_14_locale_files_complete_and_native_scripts():
    en_path = LOCALES_DIR / "en.json"
    assert en_path.exists(), "en.json missing"
    en_data = json.loads(en_path.read_text(encoding="utf-8"))
    en_keys = set(_collect_leaf_keys(en_data))
    assert len(en_keys) > 200, f"Expected comprehensive translation keys, found {len(en_keys)}"

    for code in ALL_14_LANGUAGES:
        p = LOCALES_DIR / f"{code}.json"
        assert p.exists(), f"Locale file missing for {code}"
        data = json.loads(p.read_text(encoding="utf-8"))
        assert data["meta"]["code"] == code
        keys = set(_collect_leaf_keys(data))
        missing = en_keys - keys
        assert not missing, f"Locale {code} missing keys: {sorted(list(missing))[:10]}"

        # Verify uniform LTR layout direction metadata for all languages including Urdu
        if code == "ur":
            assert data["meta"]["dir"] == "ltr"

        # Verify native Unicode script presence in disclaimer, nav, and PDF keys
        if code in SCRIPT_REGEX:
            pattern = SCRIPT_REGEX[code]
            assert re.search(pattern, data["disclaimer"]["body"]), f"{code} disclaimer not in native script"
            assert re.search(pattern, data["nav"]["analyze"]), f"{code} nav.analyze not in native script"
            assert re.search(pattern, data["pdf"]["sec1"]), f"{code} pdf.sec1 not in native script"
            assert re.search(pattern, data["categories"]["mel"]["name"]), f"{code} melanoma name not in native script"


def test_multilingual_pdfs_all_14_languages_and_hybrid_sync():
    img_bytes = _sample_skin_image_bytes()
    created_id = None
    created_sync_id = None

    with TestClient(app) as client:
        # 1. Hybrid status check
        st = client.get("/api/hybrid/status")
        assert st.status_code == 200
        st_data = st.json()
        assert st_data["offline_ai_ready"] is True
        assert st_data["auto_upload_enabled"] is False
        assert st_data["supported_languages_count"] == 14

        # 2. Offline update check works without external network
        upd = client.get("/api/hybrid/updates?online=false")
        assert upd.status_code == 200
        upd_data = upd.json()
        assert upd_data["application"]["installed_version"] == "2.0.0"
        assert upd_data["internet_reachable"] is False

        # 3. Run real local AI analysis
        res = client.post(
            "/api/analyze?mode=dermoscopic",
            files={"file": ("multilingual_test.jpg", img_bytes, "image/jpeg")},
        )
        assert res.status_code == 200, res.text
        analysis = res.json()
        created_id = analysis["id"]
        orig_cat = analysis["predicted_category"]
        orig_conf = analysis["confidence_score"]
        assert orig_cat in {"akiec", "bcc", "bkl", "df", "mel", "nv", "vasc"}
        assert 0.0 < orig_conf <= 1.0

        # 4. Generate & verify Unicode PDF report in ALL 14 languages
        for lang in ALL_14_LANGUAGES:
            pdf_res = client.get(f"/api/history/{created_id}/report?lang={lang}")
            assert pdf_res.status_code == 200, f"PDF failed for lang={lang}: {pdf_res.text}"
            assert pdf_res.headers["content-type"] == "application/pdf"
            assert pdf_res.content.startswith(b"%PDF-"), f"Invalid PDF header for {lang}"
            assert len(pdf_res.content) > 15000, f"PDF unexpectedly small for {lang}: {len(pdf_res.content)} bytes"

        # 5. Verify underlying prediction & confidence remained identical
        refetch = client.get(f"/api/history/{created_id}")
        assert refetch.status_code == 200
        assert refetch.json()["predicted_category"] == orig_cat
        assert refetch.json()["confidence_score"] == orig_conf

        # 6. Verify explicit consent enforcement for Hybrid Sync
        reject = client.post(
            "/api/hybrid/sync/queue",
            json={"analysis_id": created_id, "explicit_consent": False, "include_image": False},
        )
        assert reject.status_code == 400

        # Queue with explicit consent -> pending_sync_count increments
        queued = client.post(
            "/api/hybrid/sync/queue",
            json={"analysis_id": created_id, "explicit_consent": True, "include_image": False},
        )
        assert queued.status_code == 200
        created_sync_id = queued.json()["id"]
        assert queued.json()["sync_status"] == "pending"

        # Running sync while offline keeps record pending safely
        offline_sync = client.post("/api/hybrid/sync/run", json={"is_online": False})
        assert offline_sync.status_code == 200
        assert offline_sync.json()["synced_count"] == 0
        assert offline_sync.json()["pending_count"] >= 1

        # Running sync when online completes backup
        online_sync = client.post("/api/hybrid/sync/run", json={"is_online": True})
        assert online_sync.status_code == 200
        assert online_sync.json()["synced_count"] >= 1
        assert online_sync.json()["pending_count"] == 0

        # Clean up sync record and test analysis record
        if created_sync_id:
            del_sync = client.delete(f"/api/hybrid/sync/queue/{created_sync_id}")
            assert del_sync.status_code == 200
        if created_id:
            del_rec = client.delete(f"/api/history/{created_id}")
            assert del_rec.status_code == 200
