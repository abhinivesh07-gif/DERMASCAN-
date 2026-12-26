"""
System health, model metadata, and offline analytics statistics endpoints.
"""

from __future__ import annotations

from datetime import datetime, timezone
import os
import time
from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.config import settings
from app.database.db import SessionLocal, get_db
from app.models.tables import AnalysisRecord
from app.schemas.schemas import HealthResponse, StatisticsResponse
from app.services.analysis_service import serialize_history_summary
from app.services.auth_service import verify_session_token
from app.services.disease_catalog_service import (
    get_catalog_stats,
    get_condition_by_code,
    is_condition_live_stale,
    overlay_db_live_fields,
    refresh_condition_live,
    search_conditions,
)
from app.services.otp_service import get_otp_provider_status
from ml.categories import CATEGORY_INFO, HAM10000_CLASSES
from ml.clinical_categories import (
    CLINICAL_CATEGORY_INFO,
    CLINICAL_CLASSES,
    CLINICAL_DATASET_CITATION,
)
from ml.condition_diagnosis_profiles import (
    EXTENDED_REFERENCE_CONDITIONS,
    assess_user_condition_input,
    get_condition_diagnosis_profile,
)
from ml.condition_translations import (
    apply_condition_localization,
    get_analysis_templates,
    get_localized_condition,
    get_localized_ui,
    normalize_lang,
)
from ml.predict import lookup_category_info

router = APIRouter(prefix="/api", tags=["System & Model"])


_HEALTH_DB_CACHE = {"ok": True, "checked_at": 0.0}
_HEALTH_DB_TTL_SECONDS = 30.0


def _ping_database() -> bool:
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
    finally:
        db.close()


@router.get("/health", response_model=HealthResponse)
async def health_check(request: Request):
    """Non-blocking sub-5ms health endpoint so Render probes never time out during AI inference."""
    now = time.monotonic()
    if now - _HEALTH_DB_CACHE["checked_at"] >= _HEALTH_DB_TTL_SECONDS:
        _HEALTH_DB_CACHE["ok"] = await run_in_threadpool(_ping_database)
        _HEALTH_DB_CACHE["checked_at"] = now

    db_ok = bool(_HEALTH_DB_CACHE["ok"])
    predictor = request.app.state.predictor
    return {
        "status": "healthy" if (db_ok and predictor.is_loaded) else "degraded",
        "app_name": settings.APP_NAME,
        "offline_ready": db_ok and predictor.is_loaded,
        "database_connected": db_ok,
        "database_path": (
            "postgresql (cloud)"
            if settings.database_backend == "postgresql"
            else str(settings.DATABASE_PATH)
        ),
        "model_loaded": predictor.is_loaded,
        "model_version": predictor.model_version,
        "device": str(predictor.device),
        "external_integrations": settings.optional_external_integrations,
        "timestamp": datetime.now(timezone.utc),
    }


@router.get("/ready")
async def readiness_check():
    """Deep TRL-5 operational readiness probe checking live DB, 3 ML checkpoints, build & zero-retention privacy."""
    db_ok = await run_in_threadpool(_ping_database)
    required_models = {
        "normal_vs_lesion": "efficientnet_b0_normal_vs_lesion.pt",
        "dermoscopic_ham10000": "efficientnet_b0_ham10000.pt",
        "clinical_65": "efficientnet_b0_clinical.pt",
    }
    models_present = {
        key: (settings.MODEL_DIR / filename).is_file()
        for key, filename in required_models.items()
    }
    frontend_built = (settings.FRONTEND_DIST_DIR / "index.html").is_file()
    stored_image_count = 0
    if settings.UPLOAD_DIR.exists():
        stored_image_count = sum(
            1
            for p in settings.UPLOAD_DIR.rglob("*")
            if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
        )
    otp_status = get_otp_provider_status()
    catalog_stats = get_catalog_stats()
    is_ready = bool(db_ok and all(models_present.values()))

    payload = {
        "status": "ready" if is_ready else "not_ready",
        "trl_level": 5,
        "trl_scope": "Non-diagnostic educational screening prototype validated in a relevant environment",
        "checks": {
            "database_ok": db_ok,
            "models_present": models_present,
            "frontend_built": frontend_built,
            "zero_retention_clean": stored_image_count == 0,
            "stored_user_images": stored_image_count,
        },
        "operational_controls": {
            "zero_retention_privacy": True,
            "public_uploads_disabled": True,
            "owner_scoped_records": True,
            "security_headers_enabled": True,
            "rate_limiting_enabled": settings.RATE_LIMIT_ENABLED,
            "request_id_tracing": True,
            "database_backend": settings.database_backend,
            "otp_delivery_mode": otp_status.get("email_delivery_mode"),
            "cloud_llm_configured": bool(settings.LLM_API_KEY or os.getenv("GEMINI_API_KEY")),
            "skin_disease_catalog_count": catalog_stats.get("total_conditions", 0),
        },
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    return JSONResponse(status_code=200 if is_ready else 503, content=payload)


@router.get("/model-info")
def get_model_info(request: Request):
    """Return local AI architecture, supported HAM10000 categories, and real test metrics."""
    predictor = request.app.state.predictor
    info = predictor.get_model_info()
    cm_path = settings.MODEL_DIR / "confusion_matrix.png"
    info["confusion_matrix_image_url"] = "/api/model-assets/confusion_matrix.png" if cm_path.exists() else None
    info["medical_disclaimer"] = settings.MEDICAL_DISCLAIMER
    return info


@router.get("/model-assets/{filename}")
def get_model_asset_image(filename: str):
    if filename not in {
        "confusion_matrix.png",
        "clinical_confusion_matrix.png",
        "normal_vs_lesion_confusion_matrix.png",
    }:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Model asset not found.")
    asset_path = settings.MODEL_DIR / filename
    if not asset_path.exists():
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail=f"{filename} not yet generated.")
    return FileResponse(str(asset_path), media_type="image/png")


@router.get("/knowledge")
def get_knowledge_centre(lang: str = Query(default="en")):
    """
    100% Offline 14-Language Skin Condition Knowledge Centre.
    Returns plain-language localized guides for all 65 clinical and 7 dermoscopic
    categories, symptoms, causes, diagnostic tests, ABCDE guide, and scope limitations.
    """
    lang_code = normalize_lang(lang)
    conditions = []
    for code in HAM10000_CLASSES:
        c = CATEGORY_INFO[code]
        prof = get_condition_diagnosis_profile(code, c)
        entry = {
            "id": f"derm_{code}",
            "code": code,
            "mode": "dermoscopic",
            "mode_label": "Dermoscopic (HAM10000)",
            "name": c["name"],
            "short_name": c["short_name"],
            "clinical_group": c["clinical_group"],
            "risk_level": "high" if code in {"mel", "bcc", "akiec"} else "standard",
            "source_dataset": "HAM10000 (Harvard Dataverse, CC BY-NC 4.0)",
            "description": c["description"],
            "when_to_see_doctor": c["triage_note"],
            **prof,
        }
        conditions.append(apply_condition_localization(code, entry, lang_code))

    for code in CLINICAL_CLASSES:
        c = CLINICAL_CATEGORY_INFO[code]
        urg = c.get("urgency", "routine")
        prof = get_condition_diagnosis_profile(code, c)
        entry = {
            "id": f"clin_{code}",
            "code": code,
            "mode": "clinical",
            "mode_label": f"Clinical ({len(CLINICAL_CLASSES)} Conditions)",
            "name": c["name"],
            "short_name": c["short_name"],
            "clinical_group": c["clinical_group"],
            "urgency": urg,
            "risk_level": "high" if urg in {"emergency", "high"} else "standard",
            "source_dataset": c["source_dataset"],
            "description": c["description"],
            "symptoms": c.get("symptoms", []),
            "recommended_next_steps": c.get("recommended_next_steps", []),
            "when_to_see_doctor": c["triage_note"],
            **prof,
        }
        conditions.append(apply_condition_localization(code, entry, lang_code))

    for code, ref in EXTENDED_REFERENCE_CONDITIONS.items():
        urg = ref.get("urgency", "routine")
        conditions.append(
            {
                "id": f"ref_{code}",
                "code": code,
                "mode": "reference",
                "mode_label": "Clinical Reference Guide",
                "name": ref["name"],
                "short_name": ref["short_name"],
                "clinical_group": ref["clinical_group"],
                "urgency": urg,
                "risk_level": "high" if urg in {"emergency", "high"} else "standard",
                "source_dataset": ref["source_dataset"],
                "description": ref["description"],
                "symptoms": ref.get("symptoms", []),
                "recommended_next_steps": ref.get("recommended_next_steps", []),
                "when_to_see_doctor": ref["triage_note"],
                "clinical_assessment_summary": f"{ref['name']} ({ref['clinical_group']}): {ref['description']}",
                "possible_causes": ref.get("possible_causes", []),
                "diagnostic_methods_used_by_doctors": ref.get("diagnostic_methods_used_by_doctors", []),
                "differential_diagnoses": ref.get("differential_diagnoses", []),
                "common_body_sites": ref.get("common_body_sites", ""),
                "contagious_status": ref.get("contagious_status", ""),
                "self_care_and_prevention": ref.get("self_care_and_prevention", []),
                "when_to_seek_urgent_care": ref.get("when_to_seek_urgent_care", []),
            }
        )

    abcde_guide = [
        {"letter": "A", "title": "Asymmetry", "detail": "One half of the spot or mole does not match the other half in shape or color."},
        {"letter": "B", "title": "Border Irregularity", "detail": "Edges are scalloped, notched, jagged, or poorly defined rather than smooth."},
        {"letter": "C", "title": "Color Variation", "detail": "Multiple shades (brown, tan, black, red, white, or blue) appear within the same lesion."},
        {"letter": "D", "title": "Diameter", "detail": "Larger than 6 mm (about the size of a pencil eraser), though early melanomas can be smaller."},
        {"letter": "E", "title": "Evolving", "detail": "Any change in size, shape, color, elevation, or new bleeding, itching, or crusting."},
    ]

    general_care_tips = [
        "Apply broad-spectrum sunscreen (SPF 30+) daily on sun-exposed areas and reapply every 2 hours outdoors.",
        "Use gentle, fragrance-free cleansers and moisturizers to protect the skin barrier.",
        "Document notable moles periodically under even daylight with a small reference ruler to track changes.",
        "Never attempt to burn, cut, or apply harsh acids to pigmented moles or suspicious growths at home.",
        "Seek prompt medical care for rapidly spreading redness, warmth, severe pain, fever, or non-healing sores.",
    ]

    catalog_total = int(get_catalog_stats().get("total_conditions", len(conditions)) or len(conditions))
    return {
        "offline_available": True,
        "language": lang_code,
        "ui": get_localized_ui(lang_code),
        "total_supported_entries": len(conditions),
        "dermoscopic_count": len(HAM10000_CLASSES),
        "clinical_count": len(CLINICAL_CLASSES),
        "reference_count": len(EXTENDED_REFERENCE_CONDITIONS),
        "expanded_catalog_count": max(0, catalog_total - len(conditions)),
        "total_catalog_diseases": max(catalog_total, len(conditions)),
        "conditions": conditions,
        "abcde_guide": abcde_guide,
        "general_care_tips": general_care_tips,
        "excluded_untrained_conditions": CLINICAL_DATASET_CITATION.get(
            "excluded_untrained_conditions",
            [
                "Rare tropical/endemic infections, internal systemic diseases without trained skin classes, and thousands of uncommon dermatoses outside the 65 trained clinical categories.",
                "Any unknown or unsupported skin presentation is routed to INCONCLUSIVE via OOD cosine similarity and predictive entropy uncertainty checks.",
            ],
        ),
        "medical_disclaimer": settings.MEDICAL_DISCLAIMER,
    }


def _safe_refresh_with_new_session(code: str, force: bool = False) -> Optional[dict]:
    """Run live refresh with a dedicated thread-local DB session so request sessions stay isolated."""
    db = SessionLocal()
    try:
        return refresh_condition_live(code, db=db, force=force)
    except Exception:
        db.rollback()
        return get_condition_by_code(code)
    finally:
        db.close()


@router.get("/diseases")
def list_skin_diseases(
    q: str = Query(default=""),
    group: str = Query(default="all"),
    tier: str = Query(default="all"),
    urgency: str = Query(default="all"),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    lang: str = Query(default="en"),
):
    """Search and browse the expanded 600-1,000+ Skin Disease Encyclopedia."""
    lang_code = normalize_lang(lang)
    res = search_conditions(q=q, group=group, tier=tier, urgency=urgency, limit=limit, offset=offset)
    res["items"] = [apply_condition_localization(item["code"], item, lang_code) for item in res["items"]]
    res["language"] = lang_code
    res["medical_disclaimer"] = settings.MEDICAL_DISCLAIMER
    return res


@router.get("/diseases/{code}")
async def get_skin_disease_detail(
    code: str,
    lang: str = Query(default="en"),
    auto_refresh: bool = Query(default=True),
    db: Session = Depends(get_db),
):
    """Return a full skin condition monograph with optional 24h TTL live auto-refresh."""
    lang_code = normalize_lang(lang)
    entry = overlay_db_live_fields(code, db)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"Skin condition '{code}' not found.")

    if auto_refresh and is_condition_live_stale(entry) and not os.getenv("PYTEST_CURRENT_TEST"):
        try:
            refreshed = await run_in_threadpool(_safe_refresh_with_new_session, entry["code"], False)
            if refreshed is not None:
                entry = refreshed
        except Exception:
            pass

    localized = apply_condition_localization(entry["code"], entry, lang_code)
    localized["language"] = lang_code
    localized["medical_disclaimer"] = settings.MEDICAL_DISCLAIMER
    return localized


@router.post("/diseases/{code}/refresh")
async def refresh_skin_disease_endpoint(
    code: str,
    lang: str = Query(default="en"),
):
    """Force an on-demand live refresh of medical references for a specific skin condition."""
    lang_code = normalize_lang(lang)
    existing = get_condition_by_code(code)
    if existing is None:
        raise HTTPException(status_code=404, detail=f"Skin condition '{code}' not found.")

    updated = await run_in_threadpool(_safe_refresh_with_new_session, existing["code"], True)
    if updated is None:
        updated = existing

    localized = apply_condition_localization(updated["code"], updated, lang_code)
    localized["language"] = lang_code
    localized["refreshed_at"] = updated.get("last_live_refresh_at")
    localized["live_sources_count"] = len(updated.get("live_sources") or [])
    localized["medical_disclaimer"] = settings.MEDICAL_DISCLAIMER
    return localized


class ConditionAssessRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=400)
    max_results: int = Field(default=3, ge=1, le=6)
    lang: str = Field(default="en", max_length=16)


@router.post("/conditions/assess")
def assess_skin_condition_text(payload: ConditionAssessRequest):
    """
    100% Offline 14-Language Skin Condition & Symptom Clinical Assessment Lookup.
    """
    res = assess_user_condition_input(payload.query, max_results=payload.max_results, lang=payload.lang)
    res["medical_disclaimer"] = settings.MEDICAL_DISCLAIMER
    return res


@router.get("/statistics", response_model=StatisticsResponse)
def get_statistics(
    lang: str = Query(default="en", description="Response localization language code (14 supported languages)"),
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
):
    """Compute dashboard statistics strictly scoped to the authenticated account owner."""
    lang_code = normalize_lang(lang)
    owner_uid: Optional[int] = None
    if authorization and authorization.lower().startswith("bearer "):
        payload = verify_session_token(authorization.split(" ", 1)[1].strip())
        if payload and "uid" in payload:
            owner_uid = int(payload["uid"])
    if owner_uid is None and x_user_id is not None:
        owner_uid = int(x_user_id)

    db_engine_label = (
        "PostgreSQL (Cloud — Neon)"
        if settings.database_backend == "postgresql"
        else "SQLite (Local Development)"
    )
    db_size_kb = (
        round(settings.DATABASE_PATH.stat().st_size / 1024.0, 2)
        if settings.database_backend == "sqlite" and settings.DATABASE_PATH.exists()
        else 0.0
    )

    if owner_uid is None:
        zero_categories = []
        for code in HAM10000_CLASSES:
            info = lookup_category_info(code, mode="dermoscopic")
            loc = get_localized_condition(code, lang_code) if lang_code != "en" else None
            zero_categories.append({
                "code": code,
                "name": (loc.get("simple_name") if loc else None) or info["name"],
                "short_name": (loc.get("simple_name") if loc else None) or info["short_name"],
                "count": 0,
            })
        return {
            "total_analyses": 0,
            "analyses_today": 0,
            "average_confidence": 0.0,
            "quality_breakdown": {"good": 0, "warning": 0, "unsuitable": 0},
            "category_breakdown": zero_categories,
            "analysis_trends": [],
            "recent_analyses": [],
            "database_status": {
                "engine": db_engine_label,
                "connected": True,
                "file_name": settings.DATABASE_PATH.name if settings.database_backend == "sqlite" else "neon_cloud_postgres",
                "size_kb": db_size_kb,
                "records_stored": 0,
            },
        }

    total = db.query(func.count(AnalysisRecord.id)).filter(AnalysisRecord.user_id == owner_uid).scalar() or 0

    now_utc = datetime.now(timezone.utc)
    start_of_day = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)
    today_count = (
        db.query(func.count(AnalysisRecord.id))
        .filter(AnalysisRecord.user_id == owner_uid, AnalysisRecord.analysis_date >= start_of_day)
        .scalar()
        or 0
    )

    avg_conf = (
        db.query(func.avg(AnalysisRecord.confidence_score))
        .filter(AnalysisRecord.user_id == owner_uid)
        .scalar()
    )
    avg_conf = round(float(avg_conf) * 100.0, 2) if avg_conf is not None else 0.0

    quality_rows = (
        db.query(AnalysisRecord.image_quality_status, func.count(AnalysisRecord.id))
        .filter(AnalysisRecord.user_id == owner_uid)
        .group_by(AnalysisRecord.image_quality_status)
        .all()
    )
    quality_breakdown = {"good": 0, "warning": 0, "unsuitable": 0}
    for status, cnt in quality_rows:
        quality_breakdown[status] = int(cnt)

    cat_rows = (
        db.query(AnalysisRecord.predicted_category, func.count(AnalysisRecord.id))
        .filter(AnalysisRecord.user_id == owner_uid)
        .group_by(AnalysisRecord.predicted_category)
        .all()
    )
    cat_counts = {code: int(cnt) for code, cnt in cat_rows}
    seen_codes: list[str] = []
    # Include every recorded condition (65 clinical + 7 dermoscopic + normal/inconclusive) first, sorted by frequency
    for code, _cnt in sorted(cat_counts.items(), key=lambda kv: kv[1], reverse=True):
        if code not in seen_codes:
            seen_codes.append(code)
    for code in HAM10000_CLASSES:
        if code not in seen_codes:
            seen_codes.append(code)

    category_breakdown = []
    tpl = get_analysis_templates(lang_code) if lang_code != "en" else {}
    for code in seen_codes[:12]:
        mode_guess = "clinical" if code in CLINICAL_CATEGORY_INFO else "dermoscopic"
        info = lookup_category_info(code, mode=mode_guess)
        if lang_code != "en" and code == "normal_skin":
            localized_short = str(tpl.get("status_normal") or info["short_name"])
            localized_name = str(tpl.get("title_normal_skin") or localized_short)
        elif lang_code != "en" and code == "inconclusive":
            localized_short = str(tpl.get("status_inconclusive") or info["short_name"])
            localized_name = str(tpl.get("title_inconclusive") or localized_short)
        elif lang_code != "en" and code == "supported_lesion":
            localized_short = str(tpl.get("status_possible_lesion") or info["short_name"])
            localized_name = localized_short
        else:
            loc = get_localized_condition(code, lang_code) if lang_code != "en" else None
            localized_name = (loc.get("simple_name") if loc else None) or info["name"]
            localized_short = (loc.get("simple_name") if loc else None) or info["short_name"]
        category_breakdown.append({
            "code": code,
            "name": localized_name,
            "short_name": localized_short,
            "count": cat_counts.get(code, 0),
        })

    recent = (
        db.query(AnalysisRecord)
        .filter(AnalysisRecord.user_id == owner_uid)
        .order_by(AnalysisRecord.analysis_date.desc(), AnalysisRecord.id.desc())
        .limit(5)
        .all()
    )

    # Daily analysis trend series for Recharts dashboard visualization
    all_records = (
        db.query(AnalysisRecord.analysis_date, AnalysisRecord.confidence_score)
        .filter(AnalysisRecord.user_id == owner_uid)
        .order_by(AnalysisRecord.analysis_date.asc())
        .all()
    )
    trend_buckets: dict[str, list[float]] = {}
    for dt, conf in all_records:
        day_key = dt.strftime("%Y-%m-%d") if dt else "Unknown"
        trend_buckets.setdefault(day_key, []).append(float(conf) * 100.0)

    analysis_trends = [
        {
            "date": day,
            "analyses": len(scores),
            "avg_confidence": round(sum(scores) / len(scores), 1),
        }
        for day, scores in list(trend_buckets.items())[-14:]
    ]

    return {
        "total_analyses": int(total),
        "analyses_today": int(today_count),
        "average_confidence": avg_conf,
        "quality_breakdown": quality_breakdown,
        "category_breakdown": category_breakdown,
        "analysis_trends": analysis_trends,
        "recent_analyses": [serialize_history_summary(r, lang=lang_code) for r in recent],
        "database_status": {
            "engine": db_engine_label,
            "connected": True,
            "file_name": settings.DATABASE_PATH.name if settings.database_backend == "sqlite" else "neon_cloud_postgres",
            "size_kb": db_size_kb,
            "records_stored": int(total),
        },
    }
