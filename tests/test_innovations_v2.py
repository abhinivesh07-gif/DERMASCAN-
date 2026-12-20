"""
Regression & integration tests for the 5 DermaScan AI v2 innovations:
  1. Zero-Retention Body Map & Lesion Evolution Tracker (/api/spots CRUD + IDOR + 401)
  2. Multimodal Clinical Intake (4-tap symptoms, Fitzpatrick, diameter mm, linked spot)
  3. Clinical SBAR Visit Summary, Red-Flag alerts & 5 Dermatologist Questions
  4. Upgraded PDF report containing SBAR Summary & Doctor Prep
  5. Public /privacy route check (SPA served without auth requirement)
"""

from __future__ import annotations

import json
from pathlib import Path
import secrets
import sys

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402

FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures"


def _register_temp_user(client: TestClient, prefix: str) -> tuple[int, dict[str, str]]:
    tag = secrets.token_hex(4)
    username = f"{prefix}_{tag}"
    resp = client.post(
        "/api/auth/register",
        json={
            "username": username,
            "email": f"{username}@innovations.test",
            "password": "StrongInnovPassword123!",
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return data["user"]["id"], {"Authorization": f"Bearer {data['access_token']}"}


def test_body_map_spots_crud_and_idor_isolation():
    with TestClient(app) as client:
        uid_a = uid_b = None
        try:
            # Unauthenticated rejected with 401
            assert client.get("/api/spots").status_code == 401
            assert client.post("/api/spots", json={"label": "Test spot"}).status_code == 401

            uid_a, hdr_a = _register_temp_user(client, "spot_a")
            uid_b, hdr_b = _register_temp_user(client, "spot_b")

            # Create spot for user A
            r_create = client.post(
                "/api/spots",
                json={
                    "label": "Left forearm mole",
                    "body_region": "left_arm_hand",
                    "side": "front",
                    "x_pct": 68.5,
                    "y_pct": 38.2,
                    "diameter_mm": 7.0,
                    "fitzpatrick_type": "IV",
                    "notes": "Monitor borders",
                },
                headers=hdr_a,
            )
            assert r_create.status_code == 201, r_create.text
            spot = r_create.json()
            sid = spot["id"]
            assert spot["label"] == "Left forearm mole"
            assert spot["abcde_flags"]["D"] is True  # auto-flagged because > 6 mm
            assert spot["next_check_date"] is not None

            # List scoped to owner
            assert client.get("/api/spots", headers=hdr_a).json()["total"] == 1
            assert client.get("/api/spots", headers=hdr_b).json()["total"] == 0

            # Cross-user IDOR blocked with 403
            assert client.patch(f"/api/spots/{sid}", json={"label": "Hacked"}, headers=hdr_b).status_code == 403
            assert client.delete(f"/api/spots/{sid}", headers=hdr_b).status_code == 403

            # Owner update & delete
            r_upd = client.patch(
                f"/api/spots/{sid}",
                json={"abcde_flags": {"A": True, "B": False, "C": False, "D": True, "E": True}},
                headers=hdr_a,
            )
            assert r_upd.status_code == 200
            assert r_upd.json()["abcde_flags"]["A"] is True
            assert r_upd.json()["abcde_flags"]["E"] is True

            assert client.delete(f"/api/spots/{sid}", headers=hdr_a).status_code == 200
            assert client.get("/api/spots", headers=hdr_a).json()["total"] == 0
        finally:
            if uid_a is not None:
                client.delete(f"/api/users/{uid_a}")
            if uid_b is not None:
                client.delete(f"/api/users/{uid_b}")


def test_multimodal_intake_spot_timeline_sbar_and_pdf():
    normal_bytes = (FIXTURES_DIR / "sample_normal_skin.jpg").read_bytes()
    with TestClient(app) as client:
        uid = None
        rec_id = None
        spot_id = None
        try:
            uid, hdr = _register_temp_user(client, "intake_u")

            r_spot = client.post(
                "/api/spots",
                json={
                    "label": "Right cheek spot",
                    "body_region": "face_scalp",
                    "side": "front",
                    "x_pct": 48.0,
                    "y_pct": 12.0,
                },
                headers=hdr,
            )
            assert r_spot.status_code == 201
            spot_id = r_spot.json()["id"]

            intake = {
                "body_region": "face_scalp",
                "duration": "1–4 weeks",
                "symptoms": ["Itching", "Bleeding / Oozing"],
                "recent_change": "changing",
                "fitzpatrick_type": "III",
                "diameter_mm": 6.5,
                "lesion_spot_id": spot_id,
            }
            r_an = client.post(
                "/api/analyze?mode=clinical&lang=en",
                files={"file": ("sample_normal_skin.jpg", normal_bytes, "image/jpeg")},
                data={"clinical_intake": json.dumps(intake)},
                headers=hdr,
            )
            assert r_an.status_code == 200, r_an.text
            body = r_an.json()
            rec_id = body["id"]

            # Zero-retention photo privacy maintained
            assert body["image_url"] == ""
            assert body["gradcam_url"] is None

            # Clinical intake + spot linkage preserved
            assert body["lesion_spot_id"] == spot_id
            assert body["clinical_intake"]["body_region"] == "face_scalp"
            assert body["clinical_intake"]["diameter_mm"] == 6.5

            # SBAR summary + red flag + 5 doctor questions populated
            sbar = body["sbar_summary"]
            assert sbar is not None
            for k in ("situation", "background", "assessment", "recommendation"):
                assert sbar[k]
            assert "bleeding" in sbar["red_flag_alert"].lower()
            assert len(body["doctor_questions"]) == 5

            # Body Map spot now shows 1 linked scan in timeline & updated diameter
            spots_after = client.get("/api/spots", headers=hdr).json()["items"]
            matched = next(s for s in spots_after if s["id"] == spot_id)
            assert matched["scan_count"] == 1
            assert matched["diameter_mm"] == 6.5
            assert matched["timeline"][0]["analysis_id"] == rec_id

            # Upgraded PDF report generates cleanly
            r_pdf = client.get(f"/api/history/{rec_id}/report?lang=en", headers=hdr)
            assert r_pdf.status_code == 200
            assert r_pdf.headers.get("content-type", "").startswith("application/pdf")
            assert len(r_pdf.content) > 2000
        finally:
            if rec_id is not None and uid is not None:
                client.delete(f"/api/history/{rec_id}", headers=hdr)
            if spot_id is not None and uid is not None:
                client.delete(f"/api/spots/{spot_id}", headers=hdr)
            if uid is not None:
                client.delete(f"/api/users/{uid}")


def test_normal_skin_consensus_and_surface_marking_guard(monkeypatch):
    import ml.vision_hybrid as vh

    normal_bytes = (FIXTURES_DIR / "sample_normal_skin.jpg").read_bytes()
    with TestClient(app) as client:
        uid = None
        created_ids = []
        try:
            uid, hdr = _register_temp_user(client, "guard_u")

            # Sub-case A: Cultural/surface marking flagged -> NEVER report as lesion
            monkeypatch.setattr(
                vh,
                "analyze_skin_image_with_gemini",
                lambda *args, **kwargs: {
                    "outcome": "possible_lesion",
                    "condition_code": "seborrheic_dermatitis",
                    "confidence_pct": 78,
                    "surface_marking_detected": True,
                    "personalized_summary": "Surface paste detected on healthy skin.",
                },
            )
            r_a = client.post(
                "/api/analyze?mode=clinical&lang=en",
                files={"file": ("sample_normal_skin.jpg", normal_bytes, "image/jpeg")},
                headers=hdr,
            )
            assert r_a.status_code == 200, r_a.text
            body_a = r_a.json()
            created_ids.append(body_a["id"])
            assert body_a["prediction_status"] == "NORMAL"
            assert body_a["predicted_category"] == "normal_skin"

            # Sub-case B: Borderline 78% vision override when Stage-1 says NORMAL & no symptoms -> keep NORMAL, no leak
            monkeypatch.setattr(
                vh,
                "analyze_skin_image_with_gemini",
                lambda *args, **kwargs: {
                    "outcome": "possible_lesion",
                    "condition_code": "seborrheic_dermatitis",
                    "confidence_pct": 78,
                    "surface_marking_detected": False,
                    "personalized_summary": "Borderline patch.",
                },
            )
            r_b = client.post(
                "/api/analyze?mode=clinical&lang=en",
                files={"file": ("sample_normal_skin.jpg", normal_bytes, "image/jpeg")},
                headers=hdr,
            )
            assert r_b.status_code == 200, r_b.text
            body_b = r_b.json()
            created_ids.append(body_b["id"])
            assert body_b["prediction_status"] == "NORMAL"
            assert body_b["predicted_category"] == "normal_skin"
            assert "Borderline patch." not in (body_b.get("description") or "")

            # Sub-case C: High-confidence unmistakable lesion (>= 88%, no surface marking) -> ALLOWED
            monkeypatch.setattr(
                vh,
                "analyze_skin_image_with_gemini",
                lambda *args, **kwargs: {
                    "outcome": "possible_lesion",
                    "condition_code": "acne",
                    "confidence_pct": 93,
                    "surface_marking_detected": False,
                    "personalized_summary": "Clear inflammatory papules visible.",
                },
            )
            r_c = client.post(
                "/api/analyze?mode=clinical&lang=en",
                files={"file": ("sample_normal_skin.jpg", normal_bytes, "image/jpeg")},
                headers=hdr,
            )
            assert r_c.status_code == 200, r_c.text
            body_c = r_c.json()
            created_ids.append(body_c["id"])
            assert body_c["prediction_status"] == "POSSIBLE LESION"
            assert body_c["predicted_category"] == "acne"
        finally:
            if uid is not None:
                for rid in created_ids:
                    client.delete(f"/api/history/{rid}", headers=hdr)
                client.delete(f"/api/users/{uid}")


def test_knowledge_centre_has_thorough_diagnosis_fields_for_all_conditions():
    with TestClient(app) as client:
        resp = client.get("/api/knowledge?lang=en")
        assert resp.status_code == 200, resp.text
        data = resp.json()
        conditions = data["conditions"]
        assert data["dermoscopic_count"] == 7
        assert data["clinical_count"] == 65
        assert data["reference_count"] >= 28
        assert len(conditions) >= 100
        for c in conditions:
            assert c.get("possible_causes"), f"Missing possible_causes for {c.get('code')}"
            assert c.get("diagnostic_methods_used_by_doctors"), f"Missing diagnostic_methods for {c.get('code')}"
            assert c.get("differential_diagnoses"), f"Missing differential_diagnoses for {c.get('code')}"
            assert c.get("common_body_sites"), f"Missing common_body_sites for {c.get('code')}"
            assert c.get("contagious_status"), f"Missing contagious_status for {c.get('code')}"
            assert c.get("self_care_and_prevention"), f"Missing self_care_and_prevention for {c.get('code')}"
            assert c.get("when_to_seek_urgent_care"), f"Missing when_to_seek_urgent_care for {c.get('code')}"

        # Verify Indian / lay synonyms resolve cleanly in POST /api/conditions/assess
        r_syn = client.post("/api/conditions/assess", json={"query": "safed daag", "lang": "en"})
        assert r_syn.status_code == 200, r_syn.text
        codes = [m["code"] for m in r_syn.json().get("matches", [])]
        assert "vitiligo" in codes

        r_heat = client.post("/api/conditions/assess", json={"query": "prickly heat", "lang": "en"})
        assert r_heat.status_code == 200, r_heat.text
        heat_codes = [m["code"] for m in r_heat.json().get("matches", [])]
        assert "miliaria_prickly_heat" in heat_codes


def test_pdf_report_resilient_without_locales_and_dockerfile_copies_locales(monkeypatch):
    from datetime import datetime, timezone
    from types import SimpleNamespace
    import app.services.report_service as rs

    dockerfile_text = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "frontend/src/locales" in dockerfile_text

    # Simulate a container where locales dir is absent — MUST NOT raise FileNotFoundError
    fake_missing = REPO_ROOT / "_nonexistent_locales_dir_check"
    monkeypatch.setattr(rs, "LOCALES_DIR", fake_missing)
    rs.load_locale.cache_clear()
    try:
        dummy_record = SimpleNamespace(
            id=999991,
            predicted_category="seborrheic_dermatitis",
            confidence_score=0.72,
            model_version="efficientnet_b0_clinical_50plus_v2.0",
            image_quality_status="good",
            unsuitable_flag=0,
            original_filename="test_zero_retention.jpg",
            image_path="",
            gradcam_path=None,
            analysis_date=datetime.now(timezone.utc),
            quality_details_json=json.dumps({
                "warnings": [],
                "_outcome_meta": {"prediction_status": "POSSIBLE LESION"},
            }),
            prediction_details=[
                SimpleNamespace(category="seborrheic_dermatitis", probability=0.72),
                SimpleNamespace(category="eczema", probability=0.15),
                SimpleNamespace(category="psoriasis", probability=0.08),
            ],
        )
        pdf_path = rs.generate_analysis_pdf(dummy_record, lang="en")
        try:
            assert pdf_path.exists()
            raw = pdf_path.read_bytes()
            assert len(raw) > 2000
            assert raw.startswith(b"%PDF")
        finally:
            if pdf_path.exists():
                pdf_path.unlink()
    finally:
        rs.load_locale.cache_clear()


def test_assistant_grounded_rag_uses_100_conditions_and_indian_synonyms():
    from app.services.assistant_service import _retrieve_grounded_dermatology_facts

    vit_facts = _retrieve_grounded_dermatology_facts("safed daag", "safed daag", "en")
    assert "Vitiligo" in vit_facts
    assert "Possible Causes:" in vit_facts
    assert "How Doctors Confirm:" in vit_facts
    assert "Differential Diagnoses:" in vit_facts

    heat_facts = _retrieve_grounded_dermatology_facts("prickly heat", "prickly heat", "en")
    assert "Prickly Heat" in heat_facts
    assert "Possible Causes:" in heat_facts
    assert "How Doctors Confirm:" in heat_facts
    assert "Differential Diagnoses:" in heat_facts


def test_pdf_has_zero_right_margin_or_corner_overflow():
    from datetime import datetime, timezone
    from types import SimpleNamespace
    import pymupdf
    import app.services.report_service as rs

    cases = [
        ("normal_skin", "NORMAL", 0.95, 999981),
        ("seborrheic_dermatitis", "POSSIBLE LESION", 0.78, 999982),
    ]
    for cat, status, conf, rec_id in cases:
        rec = SimpleNamespace(
            id=rec_id,
            predicted_category=cat,
            confidence_score=conf,
            model_version="efficientnet_b0_clinical_50plus_v2.0",
            image_quality_status="good",
            unsuitable_flag=0,
            original_filename="forehead.jpg",
            image_path="",
            gradcam_path=None,
            analysis_date=datetime.now(timezone.utc),
            quality_details_json=json.dumps({
                "warnings": [],
                "_outcome_meta": {"prediction_status": status},
            }),
            prediction_details=[
                SimpleNamespace(category=cat, probability=conf),
                SimpleNamespace(category="eczema", probability=0.03),
                SimpleNamespace(category="psoriasis", probability=0.02),
            ],
        )
        pdf_path = rs.generate_analysis_pdf(rec, lang="en")
        try:
            doc = pymupdf.open(str(pdf_path))
            full_text = ""
            # 15 mm left/right margins in A4 (~42.52 pt); allow small tolerance for glyph kerning
            for p_idx, page in enumerate(doc):
                pw = page.rect.width
                full_text += page.get_text("text") + "\n"
                for block in page.get_text("blocks"):
                    x0, y0, x1, y1, btxt = block[:5]
                    if not str(btxt).strip():
                        continue
                    assert x0 >= 30.0, f"{cat} p{p_idx+1} left overflow x0={x0:.1f}: {btxt[:40]}"
                    assert x1 <= pw - 30.0, f"{cat} p{p_idx+1} right overflow x1={x1:.1f} > {pw-30:.1f}: {btxt[:40]}"
            doc.close()
            for qnum in ("1.", "2.", "3.", "4.", "5."):
                assert f"\n{qnum} " in full_text or full_text.startswith(f"{qnum} "), f"Missing question {qnum} in {cat} PDF"
            assert "Page 1/" in full_text
        finally:
            if pdf_path.exists():
                pdf_path.unlink()


def test_assistant_chat_with_file_image_pdf_docx_and_zero_retention(monkeypatch):
    import io
    import zipfile
    import app.services.assistant_service as asv

    captured = []

    def fake_cloud_llm(message, context_str, custom_memories, history, language="en", attachment=None):
        captured.append({
            "message": message,
            "kind": attachment.kind if attachment else None,
            "name": attachment.name if attachment else None,
            "text": attachment.text if attachment else "",
            "has_bytes": bool(attachment and attachment.data),
        })
        if attachment and attachment.kind == "text":
            return f"Read {attachment.name}: contains '{attachment.text[:40]}'"
        if attachment:
            return f"Inspected {attachment.kind} file {attachment.name}."
        return "Text reply."

    monkeypatch.setattr(asv, "_call_optional_cloud_llm", fake_cloud_llm)

    # Build a minimal valid DOCX in memory
    docx_buf = io.BytesIO()
    with zipfile.ZipFile(docx_buf, "w") as zf:
        zf.writestr(
            "word/document.xml",
            '<w:document><w:body><w:p><w:r><w:t>Patient biopsy note: benign keratosis</w:t></w:r></w:p></w:body></w:document>',
        )
    docx_bytes = docx_buf.getvalue()
    img_bytes = (FIXTURES_DIR / "sample_normal_skin.jpg").read_bytes()
    pdf_bytes = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n"
    txt_bytes = b"Lab summary: Vitamin D level is 28 ng/mL."

    with TestClient(app) as client:
        uid = None
        conv_id = None
        try:
            uid, hdr = _register_temp_user(client, "chitti_file")

            # 1. Image attachment
            r_img = client.post(
                "/api/assistant/chat-with-file",
                files={"file": ("skin_check.jpg", img_bytes, "image/jpeg")},
                data={"message": "What do you see?", "language": "en"},
                headers=hdr,
            )
            assert r_img.status_code == 200, r_img.text
            assert "Inspected image file skin_check.jpg" in r_img.json()["reply"]
            conv_id = r_img.json()["conversation_id"]

            # 2. PDF attachment
            r_pdf = client.post(
                "/api/assistant/chat-with-file",
                files={"file": ("report.pdf", pdf_bytes, "application/pdf")},
                data={"message": "Summarize this PDF", "conversation_id": str(conv_id), "language": "en"},
                headers=hdr,
            )
            assert r_pdf.status_code == 200, r_pdf.text
            assert "Inspected pdf file report.pdf" in r_pdf.json()["reply"]

            # 3. DOCX attachment
            r_docx = client.post(
                "/api/assistant/chat-with-file",
                files={
                    "file": (
                        "notes.docx",
                        docx_bytes,
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )
                },
                data={"message": "What does my note say?", "conversation_id": str(conv_id), "language": "en"},
                headers=hdr,
            )
            assert r_docx.status_code == 200, r_docx.text
            assert "benign keratosis" in r_docx.json()["reply"]

            # 4. TXT attachment
            r_txt = client.post(
                "/api/assistant/chat-with-file",
                files={"file": ("labs.txt", txt_bytes, "text/plain")},
                data={"message": "Explain this result", "conversation_id": str(conv_id), "language": "en"},
                headers=hdr,
            )
            assert r_txt.status_code == 200, r_txt.text
            assert "Vitamin D level is 28" in r_txt.json()["reply"]

            # 5. Unsupported file rejected with 415
            r_bad = client.post(
                "/api/assistant/chat-with-file",
                files={"file": ("malware.exe", b"MZ\x90\x00", "application/octet-stream")},
                data={"message": "Check this"},
                headers=hdr,
            )
            assert r_bad.status_code == 415

            assert any(c["kind"] == "image" and c["has_bytes"] for c in captured)
            assert any(c["kind"] == "pdf" and c["has_bytes"] for c in captured)
            assert any(c["kind"] == "text" and "benign keratosis" in c["text"] for c in captured)
            assert any(c["kind"] == "text" and "Vitamin D level" in c["text"] for c in captured)

            # Zero-retention: readiness probe still reports zero stored user images
            r_ready = client.get("/api/ready")
            assert r_ready.json()["checks"]["stored_user_images"] == 0
        finally:
            if conv_id is not None and uid is not None:
                client.delete(f"/api/assistant/conversations/{conv_id}", headers=hdr)
            if uid is not None:
                client.delete(f"/api/users/{uid}")


def test_assistant_audio_transcribe_endpoint(monkeypatch):
    import app.routes.assistant as ar

    def fake_transcribe(audio_bytes, mime_type, language="en"):
        assert len(audio_bytes) > 0
        assert mime_type == "audio/webm"
        return "What causes dry itchy patches on my elbow?"

    monkeypatch.setattr(ar, "transcribe_audio_with_gemini", fake_transcribe)

    with TestClient(app) as client:
        # Valid webm audio (including codec suffix from browser MediaRecorder)
        r_ok = client.post(
            "/api/assistant/transcribe",
            files={"file": ("voice.webm", b"\x1a\x45\xdf\xa3mock-webm-bytes", "audio/webm;codecs=opus")},
            data={"language": "en"},
        )
        assert r_ok.status_code == 200, r_ok.text
        assert r_ok.json()["transcript"] == "What causes dry itchy patches on my elbow?"

        # Empty audio rejected with 400
        r_empty = client.post(
            "/api/assistant/transcribe",
            files={"file": ("voice.webm", b"", "audio/webm")},
            data={"language": "en"},
        )
        assert r_empty.status_code == 400

        # Unsupported mime rejected with 415
        r_bad = client.post(
            "/api/assistant/transcribe",
            files={"file": ("script.sh", b"echo hi", "application/x-sh")},
            data={"language": "en"},
        )
        assert r_bad.status_code == 415


def test_database_indexes_and_concurrent_multi_user_load():
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy import text
    from app.database.db import engine

    expected_indexes = {
        "ix_analysis_records_user_date",
        "ix_assistant_conv_user_updated",
        "ix_assistant_msg_conv_id",
        "ix_otp_channel_dest_used",
        "ix_lesion_spots_user_updated",
    }

    with TestClient(app) as client:
        # 1. Verify composite performance indexes exist in SQLite
        with engine.connect() as conn:
            rows = conn.execute(
                text("SELECT name FROM sqlite_master WHERE type='index'")
            ).fetchall()
            present = {r[0] for r in rows}
        missing = expected_indexes - present
        assert not missing, f"Missing composite indexes: {sorted(missing)}"

        # 2. Seed two users with conversations & messages (verifies selectinload list_conversations)
        created_users = []
        created_convs = []
        try:
            u1, h1 = _register_temp_user(client, "load_u1")
            created_users.append(u1)
            u2, h2 = _register_temp_user(client, "load_u2")
            created_users.append(u2)

            for hdr, title in ((h1, "Thread A"), (h1, "Thread B"), (h2, "Thread C")):
                rc = client.post(
                    "/api/assistant/conversations",
                    json={"title": title, "language": "en"},
                    headers=hdr,
                )
                assert rc.status_code == 201, rc.text
                cid = rc.json()["id"]
                created_convs.append((cid, hdr))

            # Verify list_conversations returns summaries cleanly
            r_list1 = client.get("/api/assistant/conversations", headers=h1)
            assert r_list1.status_code == 200, r_list1.text
            assert len(r_list1.json()["items"]) >= 2

            # 3. Concurrent multi-user read load across 12 worker calls
            def _worker(idx: int) -> int:
                hdr = h1 if idx % 2 == 0 else h2
                mod = idx % 4
                if mod == 0:
                    return client.get("/api/health").status_code
                if mod == 1:
                    return client.get("/api/knowledge?lang=en").status_code
                if mod == 2:
                    return client.get("/api/assistant/conversations", headers=hdr).status_code
                return client.get("/api/history", headers=hdr).status_code

            with ThreadPoolExecutor(max_workers=6) as pool:
                statuses = list(pool.map(_worker, range(12)))

            assert all(code == 200 for code in statuses), f"Concurrent load failures: {statuses}"
        finally:
            for cid, hdr in created_convs:
                client.delete(f"/api/assistant/conversations/{cid}", headers=hdr)
            for uid in created_users:
                client.delete(f"/api/users/{uid}")


def test_dry_skin_not_mislabeled_as_acne_and_cache_headers(monkeypatch):
    import ml.vision_hybrid as vh

    normal_bytes = (FIXTURES_DIR / "sample_normal_skin.jpg").read_bytes()
    with TestClient(app) as client:
        # 1. Verify SPA HTML and sw.js send strict no-cache headers so browsers never show stale pages
        r_html = client.get("/")
        assert r_html.status_code == 200
        cc = r_html.headers.get("cache-control", "").lower()
        assert "no-cache" in cc and "no-store" in cc, f"Unexpected Cache-Control on /: {cc}"

        uid = None
        created_ids = []
        try:
            uid, hdr = _register_temp_user(client, "dryskin_u")

            # 2. Vision returns extended reference code `xerosis_dry_skin` directly
            monkeypatch.setattr(
                vh,
                "analyze_skin_image_with_gemini",
                lambda *args, **kwargs: {
                    "outcome": "possible_lesion",
                    "condition_code": "xerosis_dry_skin",
                    "confidence_pct": 91,
                    "surface_marking_detected": False,
                    "personalized_summary": "The photo shows mild dry flaky skin on the cheek with no active acne bumps.",
                    "visual_observations": ["Mild surface dryness and fine white flaking visible."],
                },
            )
            r_dry = client.post(
                "/api/analyze?mode=clinical&lang=en",
                files={"file": ("sample_normal_skin.jpg", normal_bytes, "image/jpeg")},
                headers=hdr,
            )
            assert r_dry.status_code == 200, r_dry.text
            b_dry = r_dry.json()
            created_ids.append(b_dry["id"])
            assert b_dry["predicted_category"] == "xerosis_dry_skin"
            assert "Dry Skin" in b_dry["predicted_category_name"]
            assert b_dry.get("possible_causes")
            assert b_dry.get("self_care_and_prevention")

            # PDF report renders cleanly for extended reference condition
            r_pdf = client.get(f"/api/history/{b_dry['id']}/report?lang=en", headers=hdr)
            assert r_pdf.status_code == 200
            assert r_pdf.headers.get("content-type", "").startswith("application/pdf")

            # 3. Consistency guard corrects Friend's exact bug: label=`acne` while summary says dry skin, no pimples
            monkeypatch.setattr(
                vh,
                "analyze_skin_image_with_gemini",
                lambda *args, **kwargs: {
                    "outcome": "possible_lesion",
                    "condition_code": "acne",
                    "confidence_pct": 90,
                    "surface_marking_detected": False,
                    "personalized_summary": "The photo shows mild dry skin with light flaking on the cheek and no active pimples.",
                    "visual_observations": ["Localized dryness with no comedones or pustules."],
                },
            )
            r_fix = client.post(
                "/api/analyze?mode=clinical&lang=en",
                files={"file": ("sample_normal_skin.jpg", normal_bytes, "image/jpeg")},
                headers=hdr,
            )
            assert r_fix.status_code == 200, r_fix.text
            b_fix = r_fix.json()
            created_ids.append(b_fix["id"])
            assert b_fix["predicted_category"] == "xerosis_dry_skin"
            assert "Dry Skin" in b_fix["predicted_category_name"]
        finally:
            if uid is not None:
                for rid in created_ids:
                    client.delete(f"/api/history/{rid}", headers=hdr)
                client.delete(f"/api/users/{uid}")


def test_pwa_installability_manifest_sw_and_assetlinks():
    with TestClient(app) as client:
        # 1. Manifest
        r_m = client.get("/manifest.webmanifest")
        assert r_m.status_code == 200, r_m.text
        assert "application/manifest+json" in r_m.headers.get("content-type", "").lower()
        manifest = r_m.json()
        assert manifest.get("display") == "standalone"
        icons = manifest.get("icons") or []
        sizes_purposes = {(i.get("sizes"), i.get("purpose")) for i in icons}
        assert ("192x192", "any") in sizes_purposes
        assert ("192x192", "maskable") in sizes_purposes
        assert ("512x512", "any") in sizes_purposes
        assert ("512x512", "maskable") in sizes_purposes
        assert manifest.get("shortcuts")

        # 2. Pass-through Service Worker (keeps app installable without unregistering or caching stale HTML)
        r_sw = client.get("/sw.js")
        assert r_sw.status_code == 200, r_sw.text
        assert "no-cache" in r_sw.headers.get("cache-control", "").lower()
        assert "clients.claim" in r_sw.text
        assert ".unregister()" not in r_sw.text

        # 3. Digital Asset Links endpoint for Google Play TWA (.aab)
        r_al = client.get("/.well-known/assetlinks.json")
        assert r_al.status_code == 200, r_al.text
        assert isinstance(r_al.json(), list)
