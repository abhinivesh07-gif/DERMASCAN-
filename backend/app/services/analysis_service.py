"""
Core analysis orchestration service connecting image validation, local ML
inference, Grad-CAM generation, SQLite persistence, and local file management.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.models.tables import AnalysisRecord, PredictionDetail
from app.services.auth_service import resolve_user
from ml.categories import MODEL_LIMITATIONS as DERM_LIMITATIONS
from ml.clinical_categories import CLINICAL_MODEL_LIMITATIONS
from ml.condition_diagnosis_profiles import get_condition_diagnosis_profile
from ml.condition_translations import (
    apply_condition_localization,
    get_localized_condition,
    get_localized_ui,
    normalize_lang,
)
from ml.predict import (
    INSUFFICIENT_QUALITY_MESSAGE,
    DermaScanPredictor,
    ModelNotReadyError,
    compute_uncertainty,
    lookup_category_info,
)


def _to_upload_url(file_path: Optional[str]) -> Optional[str]:
    if not file_path:
        return None
    p = Path(file_path)
    return f"/uploads/{p.name}"


def _infer_mode_from_version(model_version: Optional[str]) -> str:
    if model_version and "clinical" in model_version.lower():
        return "clinical"
    return "dermoscopic"


def build_clinical_report_guidance(
    cat_code: str,
    confidence: float,
    all_preds: List[Dict[str, Any]],
    quality_data: Dict[str, Any],
    unsuitable_flag: bool,
    mode: str = "dermoscopic",
) -> Dict[str, List[str]]:
    """Generate non-diagnostic, transparent educational observations, recommendations, and precautions."""
    cat_info = lookup_category_info(cat_code, mode=mode)
    conf_pct = confidence * 100.0
    runner_up = all_preds[1] if len(all_preds) > 1 else None

    observations = [
        f"Top model category ({mode} mode): {cat_info.get('name', cat_code)} ({cat_code.upper()}) with {conf_pct:.2f}% calibrated softmax probability.",
    ]
    if runner_up:
        margin = conf_pct - float(runner_up.get("percentage", 0.0))
        observations.append(
            f"Second-ranked category: {runner_up['category_name']} ({runner_up['category'].upper()}) at {runner_up['percentage']:.2f}% "
            f"(probability margin: {margin:.1f} percentage points)."
        )
    if unsuitable_flag or quality_data.get("status") != "good":
        observations.append(
            f"Image quality check status is '{quality_data.get('status', 'warning').upper()}'; lighting, focus, or contrast artifacts may reduce model reliability."
        )
    else:
        metrics = quality_data.get("metrics") or {}
        observations.append(
            f"Local OpenCV quality inspection passed (resolution {metrics.get('width', '?')}x{metrics.get('height', '?')}px, "
            f"sharpness {metrics.get('sharpness_laplacian_var', '?')}, brightness {metrics.get('brightness_mean', '?')}/255)."
        )

    recommendations = [
        "Share this educational summary and the original high-resolution photograph with a qualified dermatologist if you have any concern about the lesion or rash.",
        "Track the skin area periodically under consistent, diffused daylight with a small reference scale to monitor any change in size, border, color, or spread.",
        "Practice daily broad-spectrum sun protection (SPF 30+), gentle fragrance-free skin care, and avoid scratching or applying unverified home remedies.",
        "Review the Grad-CAM heatmap to verify that the AI focused on the affected skin region rather than background hair, glare, or clothing.",
    ]

    high_risk = cat_code in {"mel", "bcc", "scc", "akiec", "ack"}
    precautions = [
        (
            "Priority precaution: The top predicted category falls under a malignant or pre-malignant clinical grouping. Arrange prompt in-person dermatological evaluation."
            if high_risk
            else "Even when an AI outputs a benign or common inflammatory category, automated models cannot guarantee safety or rule out skin cancer or serious infection."
        ),
        "Watch for ABCDE warning signs (Asymmetry, Border irregularity, Color variation, Diameter > 6 mm, Evolving appearance) as well as spreading warmth, severe pain, fever, or bleeding.",
        "Do not self-diagnose, delay professional medical care, or start prescription treatments based on an AI classification score.",
    ]

    return {
        "general_observations": observations,
        "educational_recommendations": recommendations,
        "precautions": precautions,
    }


def _extract_stored_outcome_meta(record: AnalysisRecord) -> Dict[str, Any]:
    """Read persisted prediction_status / warning_message / screening / OOD metadata cleanly."""
    quality_data = {
        "status": record.image_quality_status,
        "is_suitable": record.image_quality_status != "unsuitable",
        "warnings": [],
        "metrics": {},
    }
    meta = {}
    if record.quality_details_json:
        try:
            raw = json.loads(record.quality_details_json)
            if isinstance(raw, dict):
                meta = raw.get("_outcome_meta") or {}
                quality_data = {
                    "status": raw.get("status", record.image_quality_status),
                    "is_suitable": raw.get("is_suitable", record.image_quality_status != "unsuitable"),
                    "warnings": raw.get("warnings", []),
                    "metrics": raw.get("metrics", {}),
                }
        except Exception:
            pass

    cat_code = record.predicted_category
    default_status = (
        "NORMAL"
        if cat_code == "normal_skin"
        else "INCONCLUSIVE"
        if (cat_code == "inconclusive" or bool(record.unsuitable_flag) or record.image_quality_status == "unsuitable")
        else "POSSIBLE LESION"
    )
    prediction_status = str(meta.get("prediction_status") or default_status)
    if bool(record.unsuitable_flag) or record.image_quality_status == "unsuitable":
        prediction_status = "INCONCLUSIVE"

    default_warning = (
        INSUFFICIENT_QUALITY_MESSAGE
        if (bool(record.unsuitable_flag) or record.image_quality_status == "unsuitable")
        else (
            "No supported visible skin lesion detected. Automated screening cannot guarantee the absence of skin disease."
            if prediction_status == "NORMAL"
            else "Educational AI screening result only — not a medical diagnosis. Consult a qualified dermatologist."
        )
    )
    warning_message = str(meta.get("warning_message") or default_warning)
    if bool(record.unsuitable_flag) or record.image_quality_status == "unsuitable":
        warning_message = INSUFFICIENT_QUALITY_MESSAGE

    return {
        "quality_data": quality_data,
        "prediction_status": prediction_status,
        "warning_message": warning_message,
        "screening_assessment": meta.get("screening_assessment"),
        "ood_assessment": meta.get("ood_assessment"),
        "ai_visual_observations": meta.get("ai_visual_observations"),
        "ai_personalized_summary": meta.get("ai_personalized_summary"),
        "ai_tailored_next_steps": meta.get("ai_tailored_next_steps"),
        "gradcam_focus_summary": meta.get("gradcam_focus_summary"),
    }


def serialize_analysis_record(record: AnalysisRecord, lang: str = "en") -> Dict[str, Any]:
    lang_code = normalize_lang(lang)
    mode = _infer_mode_from_version(record.model_version)
    cat_code = record.predicted_category
    cat_info = lookup_category_info(cat_code, mode=mode)

    sorted_details = sorted(record.prediction_details, key=lambda d: d.probability, reverse=True)
    all_preds = []
    probs_list = []
    for d in sorted_details:
        d_info = lookup_category_info(d.category, mode=mode)
        d_loc = get_localized_condition(d.category, lang_code) if lang_code != "en" else None
        prob_val = float(d.probability)
        probs_list.append(prob_val)
        all_preds.append({
            "category": d.category,
            "category_name": (d_loc.get("simple_name") if d_loc else None) or d_info["name"],
            "short_name": (d_loc.get("simple_name") if d_loc else None) or d_info["short_name"],
            "clinical_group": (d_loc.get("clinical_group") if d_loc else None) or d_info["clinical_group"],
            "probability": round(prob_val, 6),
            "percentage": round(prob_val * 100.0, 2),
        })

    uncertainty = compute_uncertainty(probs_list, mode=mode) if probs_list else None
    extracted = _extract_stored_outcome_meta(record)
    quality_data = extracted["quality_data"]
    prediction_status = extracted["prediction_status"]
    warning_message = extracted["warning_message"]

    if uncertainty is not None and prediction_status == "INCONCLUSIVE":
        uncertainty["level"] = "high"
        uncertainty["is_uncertain"] = True
        uncertainty["message"] = warning_message

    guidance = build_clinical_report_guidance(
        cat_code=cat_code,
        confidence=float(record.confidence_score),
        all_preds=all_preds,
        quality_data=quality_data,
        unsuitable_flag=bool(record.unsuitable_flag),
        mode=mode,
    )
    if extracted.get("gradcam_focus_summary"):
        guidance["general_observations"].append(
            f"Spatial Grad-CAM attention peak in this uploaded photo: {extracted['gradcam_focus_summary']}."
        )
    if extracted.get("ai_visual_observations"):
        guidance["general_observations"] = list(extracted["ai_visual_observations"]) + guidance["general_observations"][:2]
    if extracted.get("ai_tailored_next_steps"):
        guidance["educational_recommendations"] = list(extracted["ai_tailored_next_steps"])

    limitations = CLINICAL_MODEL_LIMITATIONS if mode == "clinical" else DERM_LIMITATIONS
    conf_rounded = round(float(record.confidence_score), 6)
    diag_profile = (
        get_condition_diagnosis_profile(cat_code, cat_info)
        if prediction_status == "POSSIBLE LESION"
        else {
            "clinical_assessment_summary": cat_info.get("triage_note", ""),
            "possible_causes": [],
            "diagnostic_methods_used_by_doctors": [],
            "self_care_and_prevention": [],
            "when_to_seek_urgent_care": [],
        }
    )

    ai_summary = extracted.get("ai_personalized_summary")
    loc_payload = {
        "name": cat_info["name"],
        "clinical_group": cat_info["clinical_group"],
        "description": ai_summary or cat_info["description"],
        "triage_note": cat_info["triage_note"],
        "symptoms": [] if prediction_status != "POSSIBLE LESION" else list(cat_info.get("symptoms", [])),
        "possible_causes": diag_profile["possible_causes"],
        "diagnostic_methods_used_by_doctors": diag_profile["diagnostic_methods_used_by_doctors"],
        "recommended_next_steps": (
            list(extracted["ai_tailored_next_steps"])
            if extracted.get("ai_tailored_next_steps")
            else (
                [cat_info.get("triage_note", "Consult a qualified dermatologist for professional evaluation.")]
                if prediction_status != "POSSIBLE LESION"
                else list(cat_info.get("recommended_next_steps", [cat_info.get("triage_note", "")]))
            )
        ),
        "when_to_seek_urgent_care": diag_profile["when_to_seek_urgent_care"],
    }
    if prediction_status == "POSSIBLE LESION":
        loc_payload = apply_condition_localization(cat_code, loc_payload, lang_code)
        if ai_summary:
            loc_payload["description"] = ai_summary
        if extracted.get("ai_tailored_next_steps"):
            loc_payload["recommended_next_steps"] = list(extracted["ai_tailored_next_steps"])

    return {
        "id": record.id,
        "user_id": record.user_id,
        "analysis_mode": mode,
        "original_filename": record.original_filename,
        "image_url": _to_upload_url(record.image_path) or "",
        "gradcam_url": _to_upload_url(record.gradcam_path),
        "prediction_status": prediction_status,
        "predicted_class": cat_code,
        "confidence": conf_rounded,
        "warning_message": warning_message,
        "predicted_category": cat_code,
        "predicted_category_name": loc_payload["name"],
        "predicted_short_name": loc_payload.get("simple_name") or cat_info["short_name"],
        "simple_name": loc_payload.get("simple_name") or cat_info["name"],
        "clinical_group": loc_payload["clinical_group"],
        "urgency": cat_info.get("urgency", "routine"),
        "triage_note": loc_payload["triage_note"],
        "description": loc_payload["description"],
        "clinical_assessment_summary": ai_summary or diag_profile["clinical_assessment_summary"],
        "symptoms": loc_payload["symptoms"],
        "possible_causes": loc_payload["possible_causes"],
        "diagnostic_methods_used_by_doctors": loc_payload["diagnostic_methods_used_by_doctors"],
        "self_care_and_prevention": diag_profile["self_care_and_prevention"],
        "when_to_seek_urgent_care": loc_payload["when_to_seek_urgent_care"],
        "recommended_next_steps": loc_payload["recommended_next_steps"],
        "ui_labels": get_localized_ui(lang_code),
        "confidence_score": conf_rounded,
        "confidence_percentage": round(float(record.confidence_score) * 100.0, 2),
        "uncertainty": uncertainty,
        "screening_assessment": extracted["screening_assessment"],
        "ood_assessment": extracted["ood_assessment"],
        "top_predictions": all_preds[:3],
        "all_predictions": all_preds,
        "analysis_date": record.analysis_date,
        "model_version": record.model_version,
        "image_quality_status": record.image_quality_status,
        "quality_assessment": quality_data,
        "unsuitable_flag": bool(record.unsuitable_flag),
        "general_observations": guidance["general_observations"],
        "educational_recommendations": guidance["educational_recommendations"],
        "precautions": guidance["precautions"],
        "model_limitations": limitations,
        "medical_disclaimer": settings.MEDICAL_DISCLAIMER,
        "report_url": f"/api/history/{record.id}/report",
    }


def serialize_history_summary(record: AnalysisRecord, lang: str = "en") -> Dict[str, Any]:
    lang_code = normalize_lang(lang)
    mode = _infer_mode_from_version(record.model_version)
    cat_code = record.predicted_category
    cat_info = lookup_category_info(cat_code, mode=mode)
    loc = get_localized_condition(cat_code, lang_code) if lang_code != "en" else None
    extracted = _extract_stored_outcome_meta(record)
    conf_rounded = round(float(record.confidence_score), 6)
    localized_name = (loc.get("simple_name") if loc else None) or cat_info["name"]
    localized_short = (loc.get("simple_name") if loc else None) or cat_info["short_name"]
    return {
        "id": record.id,
        "original_filename": record.original_filename,
        "image_url": _to_upload_url(record.image_path) or "",
        "gradcam_url": _to_upload_url(record.gradcam_path),
        "prediction_status": extracted["prediction_status"],
        "predicted_class": cat_code,
        "confidence": conf_rounded,
        "warning_message": extracted["warning_message"],
        "predicted_category": cat_code,
        "predicted_category_name": localized_name,
        "predicted_short_name": localized_short,
        "confidence_score": conf_rounded,
        "confidence_percentage": round(float(record.confidence_score) * 100.0, 2),
        "analysis_date": record.analysis_date,
        "model_version": record.model_version,
        "image_quality_status": record.image_quality_status,
        "unsuitable_flag": bool(record.unsuitable_flag),
        "report_url": f"/api/history/{record.id}/report?lang={lang_code}",
    }


async def process_image_analysis(
    file: UploadFile,
    db: Session,
    predictor: DermaScanPredictor,
    user_id: Optional[int] = None,
    authorization: Optional[str] = None,
    mode: str = "dermoscopic",
    research_consent: bool = False,
    lang: str = "en",
) -> Dict[str, Any]:
    filename = file.filename or "upload.jpg"
    ext = Path(filename).suffix.lower()

    if ext not in settings.ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file extension '{ext or 'none'}'. Only JPG, JPEG, PNG, and WEBP images are allowed.",
        )

    if file.content_type and file.content_type.lower() not in settings.ALLOWED_MIME_TYPES and file.content_type != "application/octet-stream":
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported MIME type '{file.content_type}'. Please upload a JPG, PNG, or WEBP image.",
        )

    # Read up to MAX_UPLOAD_BYTES + 1 to enforce size limit safely without OOM
    raw_bytes = await file.read(settings.MAX_UPLOAD_BYTES + 1)
    if len(raw_bytes) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(raw_bytes) > settings.MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_MB} MB.",
        )

    # Validate actual image bytes via PIL (lazily imported only during image analysis)
    from ml.preprocess import InvalidImageError, load_and_validate_image

    try:
        pil_image = await run_in_threadpool(load_and_validate_image, raw_bytes)
    except InvalidImageError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # Save cleaned RGB image & Grad-CAM as compact optimized JPEG (~85% smaller than lossless PNG)
    unique_id = uuid.uuid4().hex
    settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    image_path = settings.UPLOAD_DIR / f"scan_{unique_id}.jpg"
    gradcam_path = settings.UPLOAD_DIR / f"gradcam_{unique_id}.jpg"
    await run_in_threadpool(pil_image.save, image_path, format="JPEG", quality=85, optimize=True)

    try:
        result = await run_in_threadpool(
            predictor.predict,
            pil_image,
            gradcam_output_path=gradcam_path,
            mode=mode,
        )
    except ValueError as exc:
        image_path.unlink(missing_ok=True)
        gradcam_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ModelNotReadyError as exc:
        image_path.unlink(missing_ok=True)
        gradcam_path.unlink(missing_ok=True)
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        image_path.unlink(missing_ok=True)
        gradcam_path.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"Inference failed: {exc}") from exc

    # Optional Hybrid Multimodal Cloud Vision Refinement (0 MB extra storage, runs only if LLM_API_KEY is set)
    ai_visual_obs: Optional[List[str]] = None
    ai_personal_summary: Optional[str] = None
    ai_tailored_steps: Optional[List[str]] = None
    try:
        from ml.vision_hybrid import analyze_skin_image_with_gemini

        v_res = await run_in_threadpool(
            analyze_skin_image_with_gemini,
            pil_image,
            mode,
            result,
            lang,
        )
        if isinstance(v_res, dict):
            v_obs = [str(x).strip() for x in (v_res.get("visual_observations") or []) if str(x).strip()]
            v_steps = [str(x).strip() for x in (v_res.get("tailored_next_steps") or []) if str(x).strip()]
            v_summary = str(v_res.get("personalized_summary") or "").strip()
            if v_obs:
                ai_visual_obs = v_obs[:4]
            if v_steps:
                ai_tailored_steps = v_steps[:4]
            if v_summary:
                ai_personal_summary = v_summary

            outcome = str(v_res.get("outcome") or "").strip().lower()
            v_code = str(v_res.get("condition_code") or "").strip().lower()
            v_conf = max(0.35, min(0.97, float(v_res.get("confidence_pct", 78)) / 100.0))
            local_is_non_skin = bool((result.get("ood_assessment") or {}).get("is_unrelated_non_skin"))

            if not local_is_non_skin and result.get("image_quality_status") != "unsuitable":
                if outcome == "normal_skin":
                    if result.get("prediction_status") != "NORMAL" or float(result.get("confidence_score", 0)) < 0.90:
                        result["prediction_status"] = "NORMAL"
                        result["predicted_class"] = "normal_skin"
                        result["predicted_category"] = "normal_skin"
                        result["confidence"] = round(v_conf, 6)
                        result["confidence_score"] = round(v_conf, 6)
                        result["warning_message"] = (
                            v_summary
                            or "Normal skin — no visible skin infection or disease detected in this photograph. "
                               "Educational AI screening only; consult a dermatologist for any symptom concerns."
                        )
                        result["all_predictions"] = [
                            {"category": "normal_skin", "probability": round(v_conf, 6)},
                            {"category": "supported_lesion", "probability": round(1.0 - v_conf, 6)},
                        ]
                elif outcome == "non_skin":
                    ood_now = dict(result.get("ood_assessment") or {})
                    ood_now["is_ood"] = True
                    ood_now["is_unrelated_non_skin"] = True
                    ood_now["non_skin_detected"] = True
                    result["ood_assessment"] = ood_now
                    result["prediction_status"] = "INCONCLUSIVE"
                    result["predicted_class"] = "inconclusive"
                    result["predicted_category"] = "inconclusive"
                    result["confidence"] = round(v_conf, 6)
                    result["confidence_score"] = round(v_conf, 6)
                    result["warning_message"] = (
                        v_summary
                        or "Not a skin image: this photo does not clearly show human skin. Please upload or capture a close-up of the skin area."
                    )
                elif outcome == "inconclusive":
                    result["prediction_status"] = "INCONCLUSIVE"
                    result["predicted_class"] = "inconclusive"
                    result["predicted_category"] = "inconclusive"
                    result["confidence"] = round(min(v_conf, 0.45), 6)
                    result["confidence_score"] = round(min(v_conf, 0.45), 6)
                    if v_summary:
                        result["warning_message"] = v_summary
                elif outcome == "possible_lesion" and v_code:
                    from ml.categories import HAM10000_CLASSES
                    from ml.clinical_categories import CLINICAL_CLASSES

                    valid_set = set(HAM10000_CLASSES if mode == "dermoscopic" else CLINICAL_CLASSES)
                    if v_code in valid_set:
                        result["prediction_status"] = "POSSIBLE LESION"
                        result["predicted_class"] = v_code
                        result["predicted_category"] = v_code
                        result["confidence"] = round(v_conf, 6)
                        result["confidence_score"] = round(v_conf, 6)
                        if v_summary:
                            result["warning_message"] = v_summary
                        existing = [p for p in result["all_predictions"] if p.get("category") != v_code]
                        rem_budget = max(0.01, 1.0 - v_conf)
                        rem_sum = sum(max(1e-6, float(p.get("probability", 0))) for p in existing) or 1.0
                        rebuilt = [{"category": v_code, "probability": round(v_conf, 6)}]
                        for p in existing:
                            scaled = (max(1e-6, float(p.get("probability", 0))) / rem_sum) * rem_budget
                            rebuilt.append({"category": p["category"], "probability": round(scaled, 6)})
                        result["all_predictions"] = rebuilt
    except Exception:
        pass

    user = resolve_user(db, user_id=user_id, authorization=authorization)
    quality = dict(result["quality_assessment"])
    quality_with_meta = dict(quality)
    quality_with_meta["_outcome_meta"] = {
        "prediction_status": result.get("prediction_status", "POSSIBLE LESION"),
        "warning_message": result.get("warning_message", ""),
        "screening_assessment": result.get("screening_assessment"),
        "ood_assessment": result.get("ood_assessment"),
        "ai_visual_observations": ai_visual_obs,
        "ai_personalized_summary": ai_personal_summary,
        "ai_tailored_next_steps": ai_tailored_steps,
        "gradcam_focus_summary": result.get("gradcam_focus_summary"),
    }

    record = AnalysisRecord(
        user_id=user.id,
        image_path=str(image_path),
        gradcam_path=str(gradcam_path),
        original_filename=filename[:255],
        predicted_category=result["predicted_category"],
        confidence_score=float(result["confidence_score"]),
        analysis_date=datetime.now(timezone.utc),
        model_version=result["model_version"],
        image_quality_status=quality["status"],
        quality_details_json=json.dumps(quality_with_meta),
        unsuitable_flag=1 if not quality["is_suitable"] else 0,
    )
    db.add(record)
    db.flush()

    for pred in result["all_predictions"]:
        db.add(
            PredictionDetail(
                analysis_id=record.id,
                category=pred["category"],
                probability=float(pred["probability"]),
            )
        )

    db.commit()
    db.refresh(record)

    contrib_id = None
    if research_consent:
        from app.services.mlops_service import create_research_contribution

        contrib = create_research_contribution(
            db=db,
            pil_image=pil_image,
            analysis_mode=mode,
            ai_suggested_category=result["predicted_category"],
            analysis_id=record.id,
        )
        contrib_id = contrib.id

    record_full = (
        db.query(AnalysisRecord)
        .options(joinedload(AnalysisRecord.prediction_details))
        .filter(AnalysisRecord.id == record.id)
        .first()
    )
    payload = serialize_analysis_record(record_full, lang=lang)
    payload["research_contribution_id"] = contrib_id
    return payload


def cleanup_record_files(record: AnalysisRecord) -> None:
    """Remove local uploaded image, Grad-CAM image, and all multilingual PDF reports from disk."""
    if record.image_path:
        Path(record.image_path).unlink(missing_ok=True)
    if record.gradcam_path:
        Path(record.gradcam_path).unlink(missing_ok=True)
    for pdf_candidate in settings.REPORTS_DIR.glob(f"DermaScan_Report_{record.id}*.pdf"):
        pdf_candidate.unlink(missing_ok=True)
