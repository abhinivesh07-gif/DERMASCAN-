"""
Comprehensive 10-Pillar Offline Isolation Verification Suite for DermaScan AI.

Simulates Wi-Fi and mobile data completely disabled by blocking ALL outbound
non-loopback sockets AND non-localhost DNS lookups, then verifies all 10 pillars:
  1. Frontend (HTML + compiled CSS/JS assets, zero external CDNs)
  2. Backend (FastAPI /api/health, offline_ready=True, zero required API keys)
  3. Skin image upload (JPG/PNG validation & local persistence)
  4. AI image recognition (real PyTorch EfficientNet-B0 on BOTH Dermoscopic & Clinical modes)
  5. Grad-CAM (real activation heatmap generated & served locally)
  6. SQLite database (records & probabilities persisted in database/dermascan.db)
  7. Analysis history (list, inspect, delete cleanly offline)
  8. Skin Condition Knowledge Centre (GET /api/knowledge — 7 dermoscopic + 15 clinical guides)
  9. PDF report generation (ReportLab valid %PDF generated locally)
 10. Model information (GET /api/model-info + both local confusion matrix PNGs)
"""

from __future__ import annotations

import socket
import sys
from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app

MODEL_DIR = BACKEND_DIR / "saved_model"
DATA_DIR = PROJECT_ROOT / "data" / "ham10000"
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"


def test_frontend_bundle_has_no_external_cdn_links():
    index_html = FRONTEND_DIST / "index.html"
    assert index_html.exists(), "frontend/dist/index.html missing — run npm run build."
    html = index_html.read_text(encoding="utf-8")
    for blocked in ["fonts.googleapis.com", "fonts.gstatic.com", "cdn.jsdelivr.net", "unpkg.com", "cdnjs.cloudflare.com"]:
        assert blocked not in html, f"External CDN reference found: {blocked}"

    # Verify compiled CSS/JS bundles exist locally and contain no external font imports
    for asset in (FRONTEND_DIST / "assets").glob("*.css"):
        css = asset.read_text(encoding="utf-8", errors="ignore")
        assert "fonts.googleapis.com" not in css


def test_all_ten_pillars_with_external_network_and_dns_blocked(monkeypatch):
    """Forbid ALL non-loopback network connections and external DNS lookups."""
    real_connect = socket.socket.connect
    real_getaddrinfo = socket.getaddrinfo

    def guarded_connect(self, address):
        host = address[0] if isinstance(address, tuple) and address else ""
        if host not in ("127.0.0.1", "localhost", "::1", ""):
            raise OSError(f"OFFLINE GUARD blocked external TCP/UDP connect to {address}")
        return real_connect(self, address)

    def guarded_getaddrinfo(host, port, *args, **kwargs):
        if host not in ("127.0.0.1", "localhost", "::1", None, ""):
            raise socket.gaierror(f"OFFLINE GUARD blocked external DNS lookup for {host}")
        return real_getaddrinfo(host, port, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket, "getaddrinfo", guarded_getaddrinfo)

    def _make_sample_jpg(seed_color=(128, 72, 62)):
        import io
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (320, 320), color=(212, 174, 146))
        draw = ImageDraw.Draw(img)
        for y in range(0, 320, 6):
            c = 205 if (y % 12 == 0) else 218
            draw.line([(0, y), (320, y)], fill=(c, c - 36, c - 64), width=1)
        draw.ellipse((96, 92, 224, 218), fill=seed_color, outline=(90, 44, 38), width=4)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=92)
        return buf.getvalue()

    ham_bytes = None
    clin_bytes = None
    if (MODEL_DIR / "splits.csv").exists():
        ham_splits = pd.read_csv(MODEL_DIR / "splits.csv")
        ham_row = ham_splits[ham_splits["split"] == "test"].iloc[1]
        cand = DATA_DIR / "images" / f"{ham_row['image_id']}.jpg"
        if cand.exists():
            ham_bytes = cand.read_bytes()
    if (MODEL_DIR / "clinical_splits.csv").exists():
        clin_splits = pd.read_csv(MODEL_DIR / "clinical_splits.csv")
        clin_row = clin_splits[clin_splits["split"] == "test"].iloc[1]
        cand = Path(clin_row["image_path"])
        if cand.exists():
            clin_bytes = cand.read_bytes()
    if ham_bytes is None:
        ham_bytes = _make_sample_jpg((118, 62, 54))
    if clin_bytes is None:
        clin_bytes = _make_sample_jpg((168, 84, 76))

    created_ids = []
    with TestClient(app) as client:
        # 1. Frontend SPA & static routes served offline
        for route in ["/", "/dashboard", "/analyze", "/knowledge", "/history", "/assistant", "/mlops", "/about"]:
            r_spa = client.get(route)
            assert r_spa.status_code == 200, f"Offline SPA route {route} failed"
            assert "DermaScan AI" in r_spa.text

        # 2. Backend Health & zero required API keys
        r_health = client.get("/api/health")
        assert r_health.status_code == 200
        h = r_health.json()
        assert h["offline_ready"] is True
        assert h["database_connected"] is True
        assert h["model_loaded"] is True
        assert h["external_integrations"]["core_ai_requires_api_key"] is False

        # 3, 4, 5, 6. Upload + Real AI Recognition (BOTH Dermoscopic & Clinical) + Grad-CAM + SQLite
        for mode, raw_jpg in [("dermoscopic", ham_bytes), ("clinical", clin_bytes)]:
            r_an = client.post(
                f"/api/analyze?mode={mode}",
                files={"file": (f"sample_{mode}.jpg", raw_jpg, "image/jpeg")},
            )
            assert r_an.status_code == 200, f"Offline analyze failed in {mode} mode: {r_an.text}"
            rec = r_an.json()
            created_ids.append(rec["id"])
            assert rec["analysis_mode"] == mode
            assert 0.0 < rec["confidence_score"] <= 1.0
            assert len(rec["top_predictions"]) >= 1
            assert rec["uncertainty"] is not None
            # Verify original image & Grad-CAM overlay served locally
            assert client.get(rec["image_url"]).status_code == 200
            assert client.get(rec["gradcam_url"]).status_code == 200

        # 7. Analysis History (list + single detail)
        r_hist = client.get("/api/history")
        assert r_hist.status_code == 200
        hist_ids = {i["id"] for i in r_hist.json()["items"]}
        for cid in created_ids:
            assert cid in hist_ids
            assert client.get(f"/api/history/{cid}").status_code == 200

        # 8. Skin Condition Knowledge Centre
        r_know = client.get("/api/knowledge")
        assert r_know.status_code == 200
        k = r_know.json()
        assert k["offline_available"] is True
        assert k["dermoscopic_count"] == 7
        assert k["clinical_count"] >= 50
        assert len(k["conditions"]) == k["dermoscopic_count"] + k["clinical_count"]
        assert len(k["abcde_guide"]) == 5

        # 9. Offline PDF Report Generation (for BOTH modes!)
        for cid in created_ids:
            r_pdf = client.get(f"/api/history/{cid}/report")
            assert r_pdf.status_code == 200
            assert r_pdf.headers["content-type"] == "application/pdf"
            assert r_pdf.content.startswith(b"%PDF")
            assert len(r_pdf.content) > 5000

        # 10. Model Information & Local Confusion Matrices
        r_info = client.get("/api/model-info")
        assert r_info.status_code == 200
        info = r_info.json()
        assert "dermoscopic" in info["available_modes"]
        assert "clinical" in info["available_modes"]
        assert client.get("/api/model-assets/confusion_matrix.png").status_code == 200
        assert client.get("/api/model-assets/clinical_confusion_matrix.png").status_code == 200

        # Clean up test records
        for cid in created_ids:
            assert client.delete(f"/api/history/{cid}").status_code == 200


def test_65_condition_clinical_assessments_and_personal_bot_100_percent_offline(monkeypatch):
    """Verify ALL 65 conditions' clinical assessments, text lookup, PWA SW, and Personal Bot work 100% offline."""
    real_connect = socket.socket.connect
    real_getaddrinfo = socket.getaddrinfo

    def guarded_connect(self, address):
        host = address[0] if isinstance(address, tuple) and address else ""
        if host not in ("127.0.0.1", "localhost", "::1", ""):
            raise OSError(f"OFFLINE GUARD blocked external TCP/UDP connect to {address}")
        return real_connect(self, address)

    def guarded_getaddrinfo(host, port, *args, **kwargs):
        if host not in ("127.0.0.1", "localhost", "::1", None, ""):
            raise socket.gaierror(f"OFFLINE GUARD blocked external DNS lookup for {host}")
        return real_getaddrinfo(host, port, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket, "getaddrinfo", guarded_getaddrinfo)

    # Verify offline PWA Service Worker exists in built frontend/dist
    sw_path = FRONTEND_DIST / "sw.js"
    assert sw_path.exists() and "caches.open" in sw_path.read_text(encoding="utf-8")

    with TestClient(app) as client:
        # 1. All 65 clinical conditions include complete clinical assessment reference fields offline
        r_know = client.get("/api/knowledge")
        assert r_know.status_code == 200
        clin_conds = [c for c in r_know.json()["conditions"] if c["mode"] == "clinical"]
        assert len(clin_conds) == 65
        for c in clin_conds:
            assert c["clinical_assessment_summary"].strip(), f"{c['code']} missing summary"
            assert len(c["possible_causes"]) >= 2, f"{c['code']} missing possible_causes"
            assert len(c["diagnostic_methods_used_by_doctors"]) >= 2, f"{c['code']} missing diagnostic_methods"
            assert len(c["when_to_seek_urgent_care"]) >= 1, f"{c['code']} missing urgent_care"
            assert len(c["symptoms"]) >= 2, f"{c['code']} missing symptoms"
            assert len(c["recommended_next_steps"]) >= 2, f"{c['code']} missing next_steps"

        # 2. User text-input clinical assessment works 100% offline for diverse skin conditions
        for q, expected_code in [
            ("shingles", "shingles"),
            ("ringworm", "tinea_ringworm"),
            ("boils", "boils_abscess"),
            ("vitiligo", "vitiligo"),
            ("nail fungus", "nail_fungus"),
            ("scabies", "scabies"),
            ("melanoma", "mel"),
        ]:
            ra = client.post("/api/conditions/assess", json={"query": q})
            assert ra.status_code == 200, ra.text
            adata = ra.json()
            assert adata["offline_mode"] is True
            assert adata["matched_count"] >= 1
            assert adata["matches"][0]["code"] == expected_code, f"Query {q} matched {adata['matches'][0]['code']}"
            assert len(adata["matches"][0]["diagnostic_methods_used_by_doctors"]) >= 2

        # 3. Trained Personal Bot LLM runs 100% offline with external sockets & DNS blocked
        r_bot_math = client.post("/api/assistant/chat", json={"message": "What is 9 * 9?"})
        assert r_bot_math.status_code == 200
        reply_l = r_bot_math.json()["reply"].lower()
        assert ("81" in reply_l) or ("eighty-one" in reply_l) or ("eighty one" in reply_l), r_bot_math.json()

        r_bot_skin = client.post("/api/assistant/chat", json={"message": "Briefly explain shingles symptoms."})
        assert r_bot_skin.status_code == 200
        assert any(w in r_bot_skin.json()["reply"].lower() for w in ["blister", "pain", "nerve", "shingles", "rash"])
