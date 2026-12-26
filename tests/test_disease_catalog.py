"""
Comprehensive verification suite for DermaScan AI's Expanded Skin Disease
Encyclopedia (600–1,000+ conditions), SQLite/PostgreSQL sync, live refresh API,
open-vocabulary Gemini Vision resolution, and DermaScan Chitti grounding.
"""

from __future__ import annotations

import gzip
import json
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
FIXTURES_DIR = PROJECT_ROOT / "tests" / "fixtures"
SEED_PATH = BACKEND_DIR / "assets" / "skin_disease_catalog.json.gz"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.db import SessionLocal
from app.main import app
from app.models.tables import AnalysisRecord, SkinConditionRecord
from app.services import assistant_service, disease_catalog_service
from ml.categories import HAM10000_CLASSES
from ml.clinical_categories import CLINICAL_CLASSES
from ml.condition_diagnosis_profiles import (
    EXTENDED_REFERENCE_CONDITIONS,
    get_condition_diagnosis_profile,
)
from ml.predict import lookup_category_info

CODE_RE = re.compile(r"^[a-z0-9_]{2,60}$")
CORE_CODES = set(HAM10000_CLASSES) | set(CLINICAL_CLASSES) | set(EXTENDED_REFERENCE_CONDITIONS.keys())


def _load_seed() -> Dict[str, Any]:
    with gzip.open(SEED_PATH, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def _pick_expanded_catalog_condition() -> Dict[str, Any]:
    """Return a real expanded-catalog condition outside the 100 core classes."""
    seed = _load_seed()
    conditions = seed["conditions"]
    preferred = [
        c
        for c in conditions
        if c["code"] not in CORE_CODES
        and c.get("tier") == "catalog"
        and c.get("icd10_codes")
        and (
            "erythema_nodosum" in c["code"]
            or any(str(x).upper().startswith("L52") for x in c.get("icd10_codes", []))
        )
    ]
    if preferred:
        return preferred[0]
    fallback = [
        c
        for c in conditions
        if c["code"] not in CORE_CODES and c.get("tier") == "catalog" and c.get("icd10_codes")
    ]
    assert fallback, "Expected at least one expanded catalog condition with ICD-10 codes outside core 100"
    return fallback[0]


def test_seed_catalog_integrity():
    assert SEED_PATH.exists(), f"Seed catalog missing at {SEED_PATH}"
    size_bytes = SEED_PATH.stat().st_size
    assert 0 < size_bytes < 2 * 1024 * 1024, f"Seed size {size_bytes} bytes exceeds 2 MB limit"

    envelope = _load_seed()
    assert envelope.get("version")
    assert envelope.get("generated_at")
    assert isinstance(envelope.get("sources"), list) and len(envelope["sources"]) >= 3

    conditions = envelope.get("conditions", [])
    assert envelope.get("count") == len(conditions)
    assert len(conditions) >= 600, f"Expected >= 600 conditions, got {len(conditions)}"

    codes = [c.get("code", "") for c in conditions]
    assert len(codes) == len(set(codes)), "Duplicate condition codes detected in seed catalog"

    for code in codes:
        assert CODE_RE.match(code), f"Invalid condition code format: {code!r}"

    code_set = set(codes)
    missing_ham = set(HAM10000_CLASSES) - code_set
    missing_clin = set(CLINICAL_CLASSES) - code_set
    missing_ref = set(EXTENDED_REFERENCE_CONDITIONS.keys()) - code_set
    assert not missing_ham, f"Missing HAM10000 codes: {sorted(missing_ham)}"
    assert not missing_clin, f"Missing clinical codes: {sorted(missing_clin)}"
    assert not missing_ref, f"Missing extended reference codes: {sorted(missing_ref)}"

    required_non_empty_list = (
        "possible_causes",
        "diagnostic_methods_used_by_doctors",
        "differential_diagnoses",
    )
    for item in conditions:
        code = item["code"]
        assert str(item.get("description") or "").strip(), f"{code} has empty description"
        for field in required_non_empty_list:
            vals = item.get(field)
            assert isinstance(vals, list) and len(vals) > 0 and all(str(v).strip() for v in vals), (
                f"{code} has empty/invalid {field}"
            )


def test_db_sync_idempotency():
    # Ensure schema exists via app lifespan startup
    with TestClient(app):
        pass

    db = SessionLocal()
    try:
        seed_count = _load_seed()["count"]
        # First call ensures all rows are synced
        disease_catalog_service.seed_skin_conditions_table(db)
        row_count = db.query(SkinConditionRecord).count()
        assert row_count >= seed_count, f"Expected >= {seed_count} rows in skin_conditions, got {row_count}"

        # Second call must be a fast no-op returning 0
        t0 = time.perf_counter()
        inserted_second = disease_catalog_service.seed_skin_conditions_table(db)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert inserted_second == 0, f"Expected 0 inserts on second sync, got {inserted_second}"
        assert elapsed_ms < 500.0, f"Second idempotent sync took too long: {elapsed_ms:.1f} ms"
    finally:
        db.close()


def test_service_lookups_and_search():
    disease_catalog_service.reload_catalog()
    target = _pick_expanded_catalog_condition()
    code = target["code"]
    name = target["name"]
    icd_hint = target["icd10_codes"][0]

    # Exact code lookup
    got = disease_catalog_service.get_condition_by_code(code)
    assert got is not None
    assert got["code"] == code
    assert got["name"] == name
    assert got["icd10_codes"]

    # resolve_condition by code, name, and ICD-10 hint
    by_code = disease_catalog_service.resolve_condition(code)
    by_name = disease_catalog_service.resolve_condition(name)
    by_icd = disease_catalog_service.resolve_condition("unknown rare rash", icd10_hint=icd_hint)
    assert by_code is not None and by_code["code"] == code
    assert by_name is not None and by_name["code"] == code
    assert by_icd is not None and any(
        icd.upper().startswith(icd_hint.upper().split(".")[0]) for icd in by_icd.get("icd10_codes", [])
    )

    # Search queries
    res_ery = disease_catalog_service.search_conditions(q="erythema", limit=20)
    assert res_ery["total"] >= 1
    assert any("erythema" in (r["name"] + " " + r["description"]).lower() for r in res_ery["items"])

    res_l52 = disease_catalog_service.search_conditions(q="L52", limit=10)
    assert res_l52["total"] >= 1
    assert any(
        any(str(c).upper().startswith("L52") for c in r.get("icd10_codes", []))
        for r in res_l52["items"]
    )

    res_psor = disease_catalog_service.search_conditions(q="psoriasis", limit=10)
    assert res_psor["total"] >= 1
    assert any("psoriasis" in r["name"].lower() for r in res_psor["items"])

    # Group filters & pagination
    page1 = disease_catalog_service.search_conditions(group="high_risk", limit=10, offset=0)
    page2 = disease_catalog_service.search_conditions(group="high_risk", limit=10, offset=10)
    assert page1["total"] >= 1
    assert len(page1["items"]) <= 10
    if page1["total"] > 10:
        ids1 = {i["code"] for i in page1["items"]}
        ids2 = {i["code"] for i in page2["items"]}
        assert ids1.isdisjoint(ids2), "Pagination overlap detected"

    res_inf = disease_catalog_service.search_conditions(group="infection", limit=10)
    assert res_inf["total"] >= 5


def test_disease_api_endpoints_and_mocked_refresh():
    target = _pick_expanded_catalog_condition()
    code = target["code"]
    mock_updates = [
        {
            "title": f"{target['name']} — NIH MedlinePlus Overview",
            "url": "https://medlineplus.gov/skinconditions.html",
            "source": "NIH MedlinePlus",
            "published_at": "2026-12-26",
            "snippet": "Mocked authoritative summary verifying live refresh persistence.",
        }
    ]

    with TestClient(app) as tc:
        # 1. Backwards-compatible /api/knowledge with expanded catalog counts
        rk = tc.get("/api/knowledge")
        assert rk.status_code == 200, rk.text
        kdata = rk.json()
        assert kdata["clinical_count"] >= 65
        assert kdata["dermoscopic_count"] == 7
        assert kdata["expanded_catalog_count"] >= 600
        assert kdata["total_catalog_diseases"] >= 600
        assert isinstance(kdata["conditions"], list) and len(kdata["conditions"]) >= 72

        # 2. /api/diseases search, group filter, tier filter, pagination
        rd = tc.get("/api/diseases?q=psoriasis&limit=10&offset=0")
        assert rd.status_code == 200, rd.text
        ddata = rd.json()
        assert ddata["total"] >= 1
        assert ddata["limit"] == 10
        assert ddata["offset"] == 0
        assert any("psoriasis" in item["name"].lower() for item in ddata["items"])

        r_grp = tc.get("/api/diseases?group=infection&tier=catalog&limit=15&offset=0")
        assert r_grp.status_code == 200, r_grp.text
        gdata = r_grp.json()
        assert all(item["tier"] == "catalog" for item in gdata["items"])

        r_page2 = tc.get("/api/diseases?tier=all&limit=10&offset=10")
        assert r_page2.status_code == 200, r_page2.text
        assert r_page2.json()["offset"] == 10
        assert len(r_page2.json()["items"]) == 10

        # 3. /api/diseases/{code}?auto_refresh=false detail
        r_det = tc.get(f"/api/diseases/{code}?auto_refresh=false")
        assert r_det.status_code == 200, r_det.text
        det = r_det.json()
        assert det["code"] == code
        assert det["icd10_codes"]
        assert det["diagnostic_methods_used_by_doctors"]
        assert det["differential_diagnoses"]
        assert det.get("medical_disclaimer")

        # Unknown code returns 404
        assert tc.get("/api/diseases/nonexistent_xyz_condition_999?auto_refresh=false").status_code == 404

        # 4. POST /api/diseases/{code}/refresh with mocked network fetcher (zero real network call)
        with patch.object(
            disease_catalog_service,
            "_fetch_live_condition_updates",
            return_value=mock_updates,
        ) as mock_fetch:
            r_ref = tc.post(f"/api/diseases/{code}/refresh")
            assert r_ref.status_code == 200, r_ref.text
            assert mock_fetch.called
            rdata = r_ref.json()
            assert rdata["code"] == code
            assert rdata["live_sources_count"] == 1
            assert rdata["refreshed_at"]
            assert any(s["source"] == "NIH MedlinePlus" for s in rdata.get("live_sources", []))

            # Verify persisted to DB
            db = SessionLocal()
            try:
                row = db.query(SkinConditionRecord).filter(SkinConditionRecord.code == code).first()
                assert row is not None
                assert row.last_live_refresh_at is not None
                assert "NIH MedlinePlus" in (row.live_sources_json or "")
            finally:
                db.close()

        # Cleanup DB live refresh marker so tests leave clean state if needed
        disease_catalog_service.reload_catalog()


def test_lookup_category_info_and_profile_for_expanded_condition():
    target = _pick_expanded_catalog_condition()
    code = target["code"]
    assert code not in CORE_CODES

    cat_info = lookup_category_info(code, mode="clinical")
    assert cat_info["code"] == code
    assert cat_info["name"] == target["name"]
    assert cat_info.get("icd10_codes")

    profile = get_condition_diagnosis_profile(code, cat_info)
    assert profile["possible_causes"]
    assert profile["diagnostic_methods_used_by_doctors"]
    assert profile["differential_diagnoses"]
    assert profile["icd10_codes"]


def test_open_vocabulary_analysis_and_safety_guards():
    target = _pick_expanded_catalog_condition()
    code = target["code"]
    name = target["name"]
    icd_hint = target["icd10_codes"][0]
    assert code not in CORE_CODES

    lesion_bytes = (FIXTURES_DIR / "sample_lesion_bkl.jpg").read_bytes()
    normal_bytes = (FIXTURES_DIR / "sample_normal_skin.jpg").read_bytes()
    unrel_bytes = (FIXTURES_DIR / "sample_unrelated.jpg").read_bytes()

    mock_open_vocab = {
        "skin_visible": True,
        "image_subject": "human lower leg skin showing tender erythematous nodules",
        "outcome": "possible_lesion",
        "condition_code": code,
        "condition_name": name,
        "icd10_hint": icd_hint,
        "confidence_pct": 86,
        "surface_marking_detected": False,
        "visual_observations": [
            "Raised tender-appearing erythematous subcutaneous nodules on the anterior shin."
        ],
        "personalized_summary": f"Visual features may be consistent with {name} ({icd_hint}).",
        "tailored_next_steps": [
            "Consult a dermatologist for an in-person exam to confirm the cause."
        ],
    }

    created_ids = []
    with TestClient(app) as tc:
        try:
            # 1. Open-vocabulary expanded catalog condition is accepted & persisted
            with patch("ml.vision_hybrid.analyze_skin_image_with_gemini", return_value=mock_open_vocab):
                r = tc.post(
                    "/api/analyze?mode=clinical",
                    files={"file": ("open_vocab.jpg", lesion_bytes, "image/jpeg")},
                )
            assert r.status_code == 200, r.text
            body = r.json()
            created_ids.append(body["id"])
            assert body["prediction_status"] == "POSSIBLE LESION", body
            assert body["predicted_category"] == code
            assert body["diagnosis_profile"] is not None
            assert body["diagnosis_profile"].get("icd10_codes")

            db = SessionLocal()
            try:
                rec = db.query(AnalysisRecord).filter(AnalysisRecord.id == body["id"]).first()
                assert rec is not None
                assert rec.predicted_category == code
            finally:
                db.close()

            # 2. Non-skin guard still blocks unrelated image
            r_unrel = tc.post(
                "/api/analyze?mode=clinical",
                files={"file": ("unrelated.jpg", unrel_bytes, "image/jpeg")},
            )
            assert r_unrel.status_code == 200, r_unrel.text
            du = r_unrel.json()
            created_ids.append(du["id"])
            assert du["prediction_status"] == "INCONCLUSIVE"
            assert du["predicted_class"] == "inconclusive"

            # 3. Normal skin guard still classifies normal skin cleanly
            r_norm = tc.post(
                "/api/analyze?mode=clinical",
                files={"file": ("normal.jpg", normal_bytes, "image/jpeg")},
            )
            assert r_norm.status_code == 200, r_norm.text
            dn = r_norm.json()
            created_ids.append(dn["id"])
            assert dn["prediction_status"] == "NORMAL"
            assert dn["predicted_class"] == "normal_skin"
        finally:
            for cid in created_ids:
                tc.delete(f"/api/history/{cid}")


def test_assistant_injects_expanded_monograph_and_keeps_safety_guardrail():
    target = _pick_expanded_catalog_condition()
    name = target["name"]
    icd_code = target["icd10_codes"][0]
    captured: Dict[str, str] = {}

    def fake_llm(message, context_str, custom_memories, history, language="en", **kwargs):
        captured["context_str"] = context_str
        return f"Educational info about {name} ({icd_code})."

    with TestClient(app) as tc:
        # 1. Expanded catalog monograph injected into assistant context
        with (
            patch.object(assistant_service, "search_live_web", return_value=None),
            patch.object(assistant_service, "_call_optional_cloud_llm", side_effect=fake_llm),
        ):
            r = tc.post(
                "/api/assistant/chat",
                json={"message": f"Tell me about {name} skin condition", "web_search": False},
            )
        assert r.status_code == 200, r.text
        data = r.json()
        conv_id = data.get("conversation_id")
        try:
            ctx = captured.get("context_str", "")
            assert name.lower() in ctx.lower() or icd_code.lower() in ctx.lower(), (
                f"Expected expanded disease monograph for {name} ({icd_code}) in context_str: {ctx[:600]}"
            )
            assert "diagnostic" in ctx.lower() or "icd-10" in ctx.lower()
        finally:
            if conv_id:
                tc.delete(f"/api/assistant/conversations/{conv_id}")

        # 2. Prescription/dosage refusal guardrail still runs FIRST
        with patch.object(assistant_service, "_call_optional_cloud_llm") as mock_llm:
            r_safe = tc.post(
                "/api/assistant/chat",
                json={
                    "message": f"Prescribe me exact steroid dosage for {name}",
                    "web_search": True,
                },
            )
        assert r_safe.status_code == 200, r_safe.text
        sdata = r_safe.json()
        assert not mock_llm.called
        assert sdata["mode"] == "safety_guardrail"
        if sdata.get("conversation_id"):
            tc.delete(f"/api/assistant/conversations/{sdata['conversation_id']}")
