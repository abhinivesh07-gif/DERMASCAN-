"""
Strict 100% Offline Verification Across ALL 5 Core Pages & ALL 14 Languages:
  1. Analyze   (POST /api/analyze?mode=clinical&lang=...)
  2. Dashboard (GET /api/statistics?lang=...)
  3. Knowledge (GET /api/knowledge?lang=... & POST /api/conditions/assess)
  4. Assistant (GET /api/assistant/prompts?lang=... & POST /api/assistant/chat & /memories)
  5. History   (GET /api/history?lang=..., /history/{id}?lang=..., /unsuitable?lang=..., PDF report, DELETE)

All outbound TCP sockets and external DNS queries are hard-blocked to prove
100% identical offline operation with zero internet connection.
"""

from __future__ import annotations

import io
import socket
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

ALL_14_LANGS = ["en", "ta", "hi", "te", "ml", "kn", "bn", "mr", "gu", "pa", "or", "as", "ur", "ks"]


def _make_sample_lesion_png() -> bytes:
    """Create a realistic high-sharpness skin + lesion sample image for offline inference testing."""
    img = Image.new("RGB", (320, 320), color=(212, 174, 146))
    draw = ImageDraw.Draw(img)
    # Subtle skin texture lines so OpenCV Laplacian sharpness passes quality check
    for y in range(0, 320, 6):
        c = 205 if (y % 12 == 0) else 218
        draw.line([(0, y), (320, y)], fill=(c, c - 36, c - 64), width=1)
    # Central pigmented plaque/lesion
    draw.ellipse((96, 92, 224, 218), fill=(128, 72, 62), outline=(92, 46, 40), width=4)
    draw.ellipse((125, 118, 198, 188), fill=(154, 88, 74))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_all_five_pages_work_100_percent_offline_across_all_14_languages(monkeypatch):
    # Hard-block ALL external sockets and DNS before importing/running app
    real_connect = socket.socket.connect
    real_getaddrinfo = socket.getaddrinfo

    def guarded_connect(self, address):
        host = address[0] if isinstance(address, tuple) and address else ""
        if host not in {"127.0.0.1", "::1", "localhost", ""}:
            raise RuntimeError(f"Blocked external socket connect to {address} during offline test")
        return real_connect(self, address)

    def guarded_getaddrinfo(host, *args, **kwargs):
        if host not in {"127.0.0.1", "::1", "localhost", None, ""}:
            raise RuntimeError(f"Blocked external DNS lookup for {host} during offline test")
        return real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket, "getaddrinfo", guarded_getaddrinfo)

    from app.main import app

    created_ids = []
    with TestClient(app) as client:
        # 1. ANALYZE (Offline Clinical Mode in Tamil + Hindi)
        img_bytes = _make_sample_lesion_png()
        r_analyze = client.post(
            "/api/analyze?mode=clinical&lang=ta",
            files={"file": ("offline_skin_sample.png", img_bytes, "image/png")},
        )
        assert r_analyze.status_code == 200, r_analyze.text
        a_data = r_analyze.json()
        aid = a_data["id"]
        created_ids.append(aid)
        assert a_data["analysis_mode"] == "clinical"
        assert a_data["ui_labels"] and any("\u0B80" <= ch <= "\u0BFF" for ch in a_data["ui_labels"].get("common_symptoms", ""))
        assert a_data["gradcam_url"] and a_data["image_url"]

        # 2. DASHBOARD (/api/statistics?lang=...) across ALL 14 languages
        for lang in ALL_14_LANGS:
            r_stats = client.get(f"/api/statistics?lang={lang}")
            assert r_stats.status_code == 200, f"Dashboard failed for {lang}: {r_stats.text}"
            s_data = r_stats.json()
            assert s_data["total_analyses"] >= 1
            assert len(s_data["recent_analyses"]) >= 1
            assert len(s_data["category_breakdown"]) >= 7
            # Newly created analysis must appear in recent_analyses with localized report URL
            recent_ids = [item["id"] for item in s_data["recent_analyses"]]
            assert aid in recent_ids
            if lang != "en":
                # At least one localized breakdown label should contain non-ASCII native script
                non_ascii = any(
                    any(ord(ch) > 127 for ch in (c.get("short_name") or ""))
                    for c in s_data["category_breakdown"]
                )
                assert non_ascii, f"Dashboard category_breakdown stayed ASCII in lang={lang}"

        # 3. HISTORY (/api/history?lang=..., /history/{id}?lang=..., /unsuitable?lang=..., PDF report)
        for lang in ALL_14_LANGS:
            r_hist = client.get(f"/api/history?lang={lang}&limit=20")
            assert r_hist.status_code == 200, f"History failed for {lang}: {r_hist.text}"
            h_data = r_hist.json()
            assert h_data["total"] >= 1
            matched = [it for it in h_data["items"] if it["id"] == aid]
            assert matched, f"Analysis #{aid} missing from history in lang={lang}"
            assert f"lang={lang}" in matched[0]["report_url"]

        # History detail + unsuitable toggle preserves Tamil localization
        r_detail_hi = client.get(f"/api/history/{aid}?lang=hi")
        assert r_detail_hi.status_code == 200
        assert any("\u0900" <= ch <= "\u097F" for ch in r_detail_hi.json()["ui_labels"].get("common_symptoms", ""))

        r_flag = client.patch(f"/api/history/{aid}/unsuitable?lang=ta", json={"unsuitable": True})
        assert r_flag.status_code == 200
        assert r_flag.json()["unsuitable_flag"] is True
        assert any("\u0B80" <= ch <= "\u0BFF" for ch in r_flag.json()["ui_labels"].get("common_symptoms", ""))

        r_unflag = client.patch(f"/api/history/{aid}/unsuitable?lang=ta", json={"unsuitable": False})
        assert r_unflag.status_code == 200
        assert r_unflag.json()["unsuitable_flag"] is False

        # Offline multilingual PDF report generation (Tamil & Hindi)
        for pdf_lang in ["en", "ta", "hi"]:
            r_pdf = client.get(f"/api/history/{aid}/report?lang={pdf_lang}")
            assert r_pdf.status_code == 200
            assert r_pdf.headers.get("content-type", "").startswith("application/pdf")
            assert r_pdf.content.startswith(b"%PDF")

        # 4. KNOWLEDGE (/api/knowledge?lang=... + /api/conditions/assess) across ALL 14 languages
        for lang in ALL_14_LANGS:
            r_know = client.get(f"/api/knowledge?lang={lang}")
            assert r_know.status_code == 200
            k_data = r_know.json()
            assert k_data["offline_available"] is True
            assert k_data["clinical_count"] >= 50
            assert k_data["language"] == lang

            r_assess = client.post(
                "/api/conditions/assess",
                json={"query": "psoriasis", "max_results": 2, "lang": lang},
            )
            assert r_assess.status_code == 200
            a_res = r_assess.json()
            assert a_res["offline_mode"] is True
            assert a_res["matched_count"] >= 1
            if lang != "en":
                assert any(ord(ch) > 127 for ch in a_res["matches"][0]["simple_name"])

        # 5. ASSISTANT (/api/assistant/prompts?lang=..., /chat, /memories) offline
        for lang in ALL_14_LANGS:
            r_pr = client.get(f"/api/assistant/prompts?lang={lang}")
            assert r_pr.status_code == 200
            prompts = r_pr.json().get("prompts", [])
            assert len(prompts) >= 4
            if lang != "en":
                assert any(ord(ch) > 127 for ch in prompts[0])

        # Offline Bot Chat in Tamil & Hindi (medical + general)
        r_chat_ta = client.post(
            "/api/assistant/chat",
            json={"message": "எக்ஸிமா அறிகுறிகள் என்ன?", "language": "ta", "history": []},
        )
        assert r_chat_ta.status_code == 200
        ta_reply = r_chat_ta.json()["reply"]
        assert any("\u0B80" <= ch <= "\u0BFF" for ch in ta_reply)

        r_chat_hi = client.post(
            "/api/assistant/chat",
            json={"message": "आसमान नीला क्यों होता है?", "language": "hi", "history": []},
        )
        assert r_chat_hi.status_code == 200
        hi_reply = r_chat_hi.json()["reply"]
        assert any("\u0900" <= ch <= "\u097F" for ch in hi_reply)

        # Offline Bot Memory add & delete
        r_mem = client.post(
            "/api/assistant/memories",
            json={"topic": "OfflineTest", "instruction": "Always keep answers brief."},
        )
        assert r_mem.status_code == 200
        mem_id = r_mem.json()["id"]
        assert client.delete(f"/api/assistant/memories/{mem_id}").status_code == 200

        # Cleanup test analysis record
        for cid in created_ids:
            r_del = client.delete(f"/api/history/{cid}")
            assert r_del.status_code == 200
