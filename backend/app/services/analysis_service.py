"""
Core analysis orchestration service connecting image validation, local ML
inference, Grad-CAM generation, SQLite persistence, and local file management.
"""

from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.models.tables import AnalysisRecord, LesionSpot, PredictionDetail
from app.services.auth_service import resolve_user
from ml.categories import MODEL_LIMITATIONS as DERM_LIMITATIONS
from ml.clinical_categories import CLINICAL_MODEL_LIMITATIONS
from ml.condition_diagnosis_profiles import get_condition_diagnosis_profile
from ml.condition_translations import (
    apply_condition_localization,
    get_analysis_templates,
    get_localized_condition,
    get_localized_group_profile,
    get_localized_ui,
    normalize_group_key,
    normalize_lang,
    safe_format_template,
)
from ml.predict import (
    INSUFFICIENT_QUALITY_MESSAGE,
    DermaScanPredictor,
    ModelNotReadyError,
    compute_uncertainty,
    lookup_category_info,
)


def _to_upload_url(file_path: Optional[str]) -> Optional[str]:
    # Strict Zero-Retention Photo Privacy: uploaded user photos are never persisted or exposed via URL.
    return None


def _infer_mode_from_version(model_version: Optional[str]) -> str:
    if model_version and "clinical" in model_version.lower():
        return "clinical"
    return "dermoscopic"


def _localize_pseudo_code(
    code: str,
    tpl: Dict[str, Any],
    cat_info: Dict[str, Any],
) -> Optional[Dict[str, str]]:
    """Return localized (name, short_name, clinical_group) for screening pseudo-codes."""
    c = (code or "").strip().lower()
    if c == "normal_skin":
        status_lbl = str(tpl.get("status_normal") or cat_info.get("short_name") or "NORMAL")
        title_lbl = str(tpl.get("title_normal_skin") or status_lbl)
        return {"name": title_lbl, "short_name": status_lbl, "clinical_group": status_lbl}
    if c == "inconclusive":
        status_lbl = str(tpl.get("status_inconclusive") or cat_info.get("short_name") or "INCONCLUSIVE")
        title_lbl = str(tpl.get("title_inconclusive") or status_lbl)
        return {"name": title_lbl, "short_name": status_lbl, "clinical_group": status_lbl}
    if c == "supported_lesion":
        status_lbl = str(tpl.get("status_possible_lesion") or cat_info.get("short_name") or "POSSIBLE LESION")
        return {"name": status_lbl, "short_name": status_lbl, "clinical_group": status_lbl}
    return None


def build_clinical_report_guidance(
    cat_code: str,
    confidence: float,
    all_preds: List[Dict[str, Any]],
    quality_data: Dict[str, Any],
    unsuitable_flag: bool,
    mode: str = "dermoscopic",
    lang: str = "en",
) -> Dict[str, List[str]]:
    """Generate non-diagnostic, localized educational observations, recommendations, and precautions."""
    lang_code = normalize_lang(lang)
    tpl = get_analysis_templates(lang_code)
    cat_info = lookup_category_info(cat_code, mode=mode)
    pseudo_loc = _localize_pseudo_code(cat_code, tpl, cat_info) if lang_code != "en" else None
    loc_cond = get_localized_condition(cat_code, lang_code) if (lang_code != "en" and not pseudo_loc) else None
    display_name = (
        (pseudo_loc["name"] if pseudo_loc else None)
        or (loc_cond.get("simple_name") if loc_cond else None)
        or cat_info.get("name", cat_code)
    )
    mode_label = tpl.get("mode_clinical" if mode == "clinical" else "mode_dermoscopic") or mode
    conf_pct = confidence * 100.0
    runner_up = all_preds[1] if len(all_preds) > 1 else None

    observations = [
        safe_format_template(
            str(tpl["obs_top_category"]),
            mode=mode_label,
            name=display_name,
            code=cat_code.upper(),
            pct=f"{conf_pct:.2f}",
        ),
    ]
    if runner_up:
        margin = conf_pct - float(runner_up.get("percentage", 0.0))
        observations.append(
            safe_format_template(
                str(tpl["obs_runner_up"]),
                name=runner_up.get("category_name", runner_up.get("category", "")),
                code=str(runner_up.get("category", "")).upper(),
                pct=f"{float(runner_up.get('percentage', 0.0)):.2f}",
                margin=f"{margin:.1f}",
            )
        )
    if unsuitable_flag or quality_data.get("status") != "good":
        observations.append(
            safe_format_template(
                str(tpl["obs_quality_warning"]),
                status=str(quality_data.get("status", "warning")).upper(),
            )
        )
    else:
        metrics = quality_data.get("metrics") or {}
        observations.append(
            safe_format_template(
                str(tpl["obs_quality_good"]),
                w=metrics.get("width", "?"),
                h=metrics.get("height", "?"),
                sharp=metrics.get("sharpness_laplacian_var", "?"),
                bright=metrics.get("brightness_mean", "?"),
            )
        )

    recommendations = list(tpl.get("educational_recommendations") or [])

    high_risk = cat_code in {"mel", "bcc", "scc", "akiec", "ack"}
    precautions = [
        str(tpl["precaution_high_risk"] if high_risk else tpl["precaution_standard"]),
        str(tpl["precaution_abcde"]),
        str(tpl["precaution_no_self_diagnose"]),
    ]

    return {
        "general_observations": observations,
        "educational_recommendations": recommendations,
        "precautions": precautions,
    }


def _sanitize_clinical_intake(raw: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    out: Dict[str, Any] = {}
    body_region = str(raw.get("body_region") or "").strip().lower()[:64]
    if body_region:
        out["body_region"] = body_region
    duration = str(raw.get("duration") or "").strip()[:48]
    if duration:
        out["duration"] = duration
    syms_raw = raw.get("symptoms")
    if isinstance(syms_raw, list):
        syms = [str(s).strip()[:48] for s in syms_raw if str(s).strip()][:8]
        if syms:
            out["symptoms"] = syms
    recent_change = str(raw.get("recent_change") or "").strip().lower()[:32]
    if recent_change:
        out["recent_change"] = recent_change
    fitz = str(raw.get("fitzpatrick_type") or "").strip()[:16]
    if fitz:
        out["fitzpatrick_type"] = fitz
    if raw.get("diameter_mm") not in (None, ""):
        try:
            d = float(raw["diameter_mm"])
            if 0.5 <= d <= 200.0:
                out["diameter_mm"] = round(d, 1)
        except (TypeError, ValueError):
            pass
    if raw.get("lesion_spot_id") not in (None, ""):
        try:
            sid = int(raw["lesion_spot_id"])
            if sid > 0:
                out["lesion_spot_id"] = sid
        except (TypeError, ValueError):
            pass
    return out or None


def build_sbar_and_doctor_questions(
    cat_code: str,
    cat_name: str,
    pred_status: str,
    conf_pct: float,
    clinical_intake: Optional[Dict[str, Any]],
    quality_status: str,
    urgency: str,
    mode: str = "dermoscopic",
    lang: str = "en",
) -> tuple[Dict[str, str], List[str]]:
    lang_code = normalize_lang(lang)
    tpl = get_analysis_templates(lang_code)
    intake = clinical_intake or {}
    region = str(intake.get("body_region") or "").replace("_", " ")
    duration = str(intake.get("duration") or "")
    symptoms = [str(s) for s in (intake.get("symptoms") or [])]
    sym_lower = " ".join(symptoms).lower()
    recent_change = str(intake.get("recent_change") or "")
    fitz = str(intake.get("fitzpatrick_type") or "")
    diameter = intake.get("diameter_mm")

    high_risk = cat_code in {"mel", "bcc", "scc", "akiec", "ack"} or urgency in {"emergency", "high"}
    has_bleeding = "bleed" in sym_lower or "ooz" in sym_lower
    has_fever = "fever" in sym_lower or "warm" in sym_lower
    is_changing = "chang" in recent_change or "grow" in recent_change or "spread" in sym_lower
    large_size = isinstance(diameter, (int, float)) and diameter >= 6.0

    red_flags = []
    if high_risk:
        red_flags.append("high-risk or malignant/pre-malignant screening category")
    if has_bleeding:
        red_flags.append("reported bleeding or oozing")
    if has_fever:
        red_flags.append("reported fever or spreading warmth")
    if is_changing and (has_bleeding or large_size):
        red_flags.append("rapidly changing appearance combined with size or bleeding")
    elif large_size:
        red_flags.append(f"estimated diameter >= 6 mm ({diameter} mm)")

    if red_flags:
        rf_text = "; ".join(red_flags).capitalize()
        if lang_code != "en":
            try:
                from ml.vision_hybrid import translate_dynamic_texts_with_gemini

                tr_rf = translate_dynamic_texts_with_gemini([rf_text], lang_code)
                if tr_rf and tr_rf[0]:
                    rf_text = tr_rf[0]
            except Exception:
                pass
        red_flag_alert = f"{tpl['sbar_red_flag_prefix']}{rf_text}{tpl['sbar_red_flag_suffix']}"
    else:
        red_flag_alert = ""

    status_label = (
        str(tpl.get("status_normal") or "NORMAL")
        if pred_status == "NORMAL"
        else str(tpl.get("status_inconclusive") or "INCONCLUSIVE")
        if pred_status == "INCONCLUSIVE"
        else str(tpl.get("status_possible_lesion") or "POSSIBLE LESION")
    )
    mode_label = str(tpl.get("mode_clinical" if mode == "clinical" else "mode_dermoscopic") or mode)
    loc_phrase = f" ({region})" if (region and lang_code != "en") else (f" on the {region}" if region else "")
    dur_phrase = f" ({duration})" if (duration and lang_code != "en") else (f" present for {duration}" if duration else "")
    situation = safe_format_template(
        str(tpl["sbar_situation"]),
        status=status_label,
        name=cat_name,
        pct=f"{conf_pct:.1f}",
        mode=mode_label,
        region_part=loc_phrase,
        dur_part=dur_phrase,
    )

    bg_parts = []
    if symptoms:
        bg_parts.append(safe_format_template(str(tpl["sbar_bg_symptoms"]), symptoms=", ".join(symptoms)))
    if recent_change:
        bg_parts.append(safe_format_template(str(tpl["sbar_bg_trend"]), trend=recent_change))
    if diameter is not None:
        bg_parts.append(safe_format_template(str(tpl["sbar_bg_size"]), size=diameter))
    if fitz:
        bg_parts.append(safe_format_template(str(tpl["sbar_bg_fitz"]), fitz=fitz))
    background = ". ".join(bg_parts) + "." if bg_parts else str(tpl["sbar_bg_none"])

    if pred_status == "NORMAL":
        assessment = safe_format_template(str(tpl["sbar_assess_normal"]), quality=quality_status.upper())
    elif pred_status == "INCONCLUSIVE":
        assessment = safe_format_template(str(tpl["sbar_assess_inconclusive"]), quality=quality_status.upper())
    else:
        assessment = safe_format_template(
            str(tpl["sbar_assess_lesion"]),
            name=cat_name,
            code=cat_code.upper(),
            quality=quality_status.upper(),
        )

    if red_flag_alert:
        recommendation = str(tpl["sbar_rec_red_flag"])
    elif pred_status == "NORMAL":
        recommendation = str(tpl["sbar_rec_normal"])
    else:
        recommendation = str(tpl["sbar_rec_routine"])

    sbar = {
        "situation": situation,
        "background": background,
        "assessment": assessment,
        "recommendation": recommendation,
        "red_flag_alert": red_flag_alert,
    }

    q_name = cat_name if pred_status == "POSSIBLE LESION" else status_label
    raw_questions = list(tpl.get("doctor_questions") or [])
    questions = [
        safe_format_template(str(q), name=q_name, loc_phrase=loc_phrase)
        for q in raw_questions
    ]
    return sbar, questions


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
    ood_meta = meta.get("ood_assessment") or {}
    is_non_skin_record = bool(
        ood_meta.get("is_unrelated_non_skin") or ood_meta.get("non_skin_detected")
    )
    non_skin_fallback_msg = (
        "No human skin detected in this photo. It appears to show a non-skin surface, "
        "wall, object, or background rather than a close-up of human skin. Please upload "
        "or capture a clear, well-lit close-up of the skin area you would like to check."
    )

    prediction_status = str(meta.get("prediction_status") or default_status)
    if is_non_skin_record or bool(record.unsuitable_flag) or record.image_quality_status == "unsuitable":
        prediction_status = "INCONCLUSIVE"

    default_warning = (
        non_skin_fallback_msg
        if is_non_skin_record
        else (
            INSUFFICIENT_QUALITY_MESSAGE
            if (bool(record.unsuitable_flag) or record.image_quality_status == "unsuitable")
            else (
                "No supported visible skin lesion detected. Automated screening cannot guarantee the absence of skin disease."
                if prediction_status == "NORMAL"
                else "Educational AI screening result only — not a medical diagnosis. Consult a qualified dermatologist."
            )
        )
    )
    warning_message = str(meta.get("warning_message") or default_warning)
    if is_non_skin_record:
        if not warning_message or warning_message.strip() == INSUFFICIENT_QUALITY_MESSAGE:
            warning_message = non_skin_fallback_msg
    elif bool(record.unsuitable_flag) or record.image_quality_status == "unsuitable":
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
        "ai_summary_lang": normalize_lang(meta.get("ai_summary_lang") or "en"),
        "gradcam_focus_summary": meta.get("gradcam_focus_summary"),
        "clinical_intake": meta.get("clinical_intake"),
        "lesion_spot_id": meta.get("lesion_spot_id"),
        "catalog_matched_code": meta.get("catalog_matched_code"),
        "icd10_codes": meta.get("icd10_codes"),
        "catalog_tier": meta.get("catalog_tier"),
        "is_non_skin_record": is_non_skin_record,
    }


def serialize_analysis_record(record: AnalysisRecord, lang: str = "en") -> Dict[str, Any]:
    lang_code = normalize_lang(lang)
    tpl = get_analysis_templates(lang_code)
    mode = _infer_mode_from_version(record.model_version)
    cat_code = record.predicted_category
    cat_info = lookup_category_info(cat_code, mode=mode)

    sorted_details = sorted(record.prediction_details, key=lambda d: d.probability, reverse=True)
    all_preds = []
    probs_list = []
    for d in sorted_details:
        d_info = lookup_category_info(d.category, mode=mode)
        d_pseudo = _localize_pseudo_code(d.category, tpl, d_info) if lang_code != "en" else None
        d_loc = get_localized_condition(d.category, lang_code) if (lang_code != "en" and not d_pseudo) else None
        d_group = (d_pseudo["clinical_group"] if d_pseudo else None) or (d_loc.get("clinical_group") if d_loc else None)
        if not d_group and lang_code != "en":
            d_gkey = (d_loc.get("clinical_group_key") if d_loc else None) or normalize_group_key(d_info["clinical_group"])
            d_group = get_localized_group_profile(d_gkey, lang_code).get("clinical_group_label")
        prob_val = float(d.probability)
        probs_list.append(prob_val)
        all_preds.append({
            "category": d.category,
            "category_name": (
                (d_pseudo["name"] if d_pseudo else None)
                or (d_loc.get("simple_name") if d_loc else None)
                or d_info["name"]
            ),
            "short_name": (
                (d_pseudo["short_name"] if d_pseudo else None)
                or (d_loc.get("simple_name") if d_loc else None)
                or d_info["short_name"]
            ),
            "clinical_group": d_group or d_info["clinical_group"],
            "probability": round(prob_val, 6),
            "percentage": round(prob_val * 100.0, 2),
        })

    uncertainty = compute_uncertainty(probs_list, mode=mode) if probs_list else None
    extracted = _extract_stored_outcome_meta(record)
    quality_data = extracted["quality_data"]
    prediction_status = extracted["prediction_status"]
    warning_message = extracted["warning_message"]
    ai_summary_lang = normalize_lang(extracted.get("ai_summary_lang") or "en")
    is_non_skin_record = bool(extracted.get("is_non_skin_record"))

    # Batch-translate dynamic Gemini/live text cleanly if switching into another non-English language
    ai_summary = extracted.get("ai_personalized_summary")
    ai_obs = list(extracted["ai_visual_observations"]) if extracted.get("ai_visual_observations") else None
    ai_steps = list(extracted["ai_tailored_next_steps"]) if extracted.get("ai_tailored_next_steps") else None
    gradcam_focus = extracted.get("gradcam_focus_summary")
    lang_mismatch = ai_summary_lang != lang_code

    diag_profile = (
        get_condition_diagnosis_profile(cat_code, cat_info)
        if prediction_status == "POSSIBLE LESION"
        else {
            "clinical_assessment_summary": cat_info.get("triage_note", ""),
            "possible_causes": [],
            "diagnostic_methods_used_by_doctors": [],
            "differential_diagnoses": [],
            "common_body_sites": "",
            "contagious_status": "",
            "self_care_and_prevention": [],
            "when_to_seek_urgent_care": [],
        }
    )
    meta_icd10 = extracted.get("icd10_codes") if isinstance(extracted.get("icd10_codes"), list) else []
    meta_tier = extracted.get("catalog_tier")
    diag_profile.setdefault("icd10_codes", list(meta_icd10 or cat_info.get("icd10_codes") or []))
    if not diag_profile.get("icd10_codes") and meta_icd10:
        diag_profile["icd10_codes"] = list(meta_icd10)
    diag_profile.setdefault("source_urls", list(cat_info.get("source_urls") or []))
    diag_profile.setdefault("live_update_summary", None)
    diag_profile.setdefault("live_sources", [])
    diag_profile.setdefault("last_live_refresh_at", None)
    if not diag_profile.get("tier") and (meta_tier or cat_info.get("tier")):
        diag_profile["tier"] = str(meta_tier or cat_info.get("tier"))
    else:
        diag_profile.setdefault("tier", "")

    live_summary = diag_profile.get("live_update_summary")

    if lang_code != "en" and (lang_mismatch or live_summary):
        tr_slots: List[tuple[str, int]] = []
        tr_batch: List[str] = []
        if lang_mismatch and ai_summary:
            tr_slots.append(("summary", len(tr_batch)))
            tr_batch.append(str(ai_summary))
        if lang_mismatch and ai_obs:
            for i, item in enumerate(ai_obs):
                tr_slots.append((f"obs:{i}", len(tr_batch)))
                tr_batch.append(str(item))
        if lang_mismatch and ai_steps:
            for i, item in enumerate(ai_steps):
                tr_slots.append((f"step:{i}", len(tr_batch)))
                tr_batch.append(str(item))
        if lang_mismatch and gradcam_focus:
            tr_slots.append(("gradcam", len(tr_batch)))
            tr_batch.append(str(gradcam_focus))
        if live_summary:
            tr_slots.append(("live", len(tr_batch)))
            tr_batch.append(str(live_summary))

        translated_batch = None
        if tr_batch:
            try:
                from ml.vision_hybrid import translate_dynamic_texts_with_gemini

                translated_batch = translate_dynamic_texts_with_gemini(tr_batch, lang_code)
            except Exception:
                translated_batch = None

        if translated_batch and len(translated_batch) == len(tr_batch):
            for tag, idx in tr_slots:
                val = translated_batch[idx]
                if tag == "summary":
                    ai_summary = val
                elif tag.startswith("obs:") and ai_obs is not None:
                    ai_obs[int(tag.split(":")[1])] = val
                elif tag.startswith("step:") and ai_steps is not None:
                    ai_steps[int(tag.split(":")[1])] = val
                elif tag == "gradcam":
                    gradcam_focus = val
                elif tag == "live":
                    live_summary = val
                    diag_profile["live_update_summary"] = val
        elif lang_mismatch:
            # Offline/unavailable fallback: never leak untranslated English AI prose!
            ai_summary = None
            ai_obs = None
            ai_steps = None
            if live_summary:
                diag_profile["live_update_summary"] = None
                live_summary = None
    elif lang_code == "en" and lang_mismatch:
        ai_summary = None
        ai_obs = None
        ai_steps = None

    guidance = build_clinical_report_guidance(
        cat_code=cat_code,
        confidence=float(record.confidence_score),
        all_preds=all_preds,
        quality_data=quality_data,
        unsuitable_flag=bool(record.unsuitable_flag),
        mode=mode,
        lang=lang_code,
    )
    if gradcam_focus:
        guidance["general_observations"].append(
            safe_format_template(str(tpl["obs_gradcam_focus"]), focus=gradcam_focus)
        )
    if ai_obs:
        guidance["general_observations"] = list(ai_obs) + guidance["general_observations"][:2]
    if ai_steps:
        guidance["educational_recommendations"] = list(ai_steps)

    limitations = CLINICAL_MODEL_LIMITATIONS if mode == "clinical" else DERM_LIMITATIONS
    conf_rounded = round(float(record.confidence_score), 6)

    loc_payload = {
        "name": cat_info["name"],
        "clinical_group": cat_info["clinical_group"],
        "description": ai_summary or cat_info["description"],
        "triage_note": cat_info["triage_note"],
        "symptoms": [] if prediction_status != "POSSIBLE LESION" else list(cat_info.get("symptoms", [])),
        "possible_causes": list(diag_profile.get("possible_causes") or []),
        "diagnostic_methods_used_by_doctors": list(diag_profile.get("diagnostic_methods_used_by_doctors") or []),
        "differential_diagnoses": list(diag_profile.get("differential_diagnoses") or []),
        "common_body_sites": str(diag_profile.get("common_body_sites") or ""),
        "contagious_status": str(diag_profile.get("contagious_status") or ""),
        "self_care_and_prevention": list(diag_profile.get("self_care_and_prevention") or []),
        "recommended_next_steps": (
            list(ai_steps)
            if ai_steps
            else (
                [cat_info.get("triage_note", "Consult a qualified dermatologist for professional evaluation.")]
                if prediction_status != "POSSIBLE LESION"
                else list(cat_info.get("recommended_next_steps", [cat_info.get("triage_note", "")]))
            )
        ),
        "when_to_seek_urgent_care": list(diag_profile.get("when_to_seek_urgent_care") or []),
    }
    if prediction_status == "POSSIBLE LESION":
        loc_payload = apply_condition_localization(cat_code, loc_payload, lang_code)
        if ai_summary:
            loc_payload["description"] = ai_summary
        if ai_steps:
            loc_payload["recommended_next_steps"] = list(ai_steps)
        # Keep nested diagnosis_profile 100% synchronized with localized fields
        diag_profile["possible_causes"] = list(loc_payload.get("possible_causes") or [])
        diag_profile["diagnostic_methods_used_by_doctors"] = list(loc_payload.get("diagnostic_methods_used_by_doctors") or [])
        diag_profile["differential_diagnoses"] = list(loc_payload.get("differential_diagnoses") or [])
        diag_profile["common_body_sites"] = str(loc_payload.get("common_body_sites") or "")
        diag_profile["contagious_status"] = str(loc_payload.get("contagious_status") or "")
        diag_profile["self_care_and_prevention"] = list(loc_payload.get("self_care_and_prevention") or [])
        diag_profile["when_to_seek_urgent_care"] = list(loc_payload.get("when_to_seek_urgent_care") or [])
        diag_profile["clinical_assessment_summary"] = ai_summary or loc_payload.get("description") or diag_profile.get("clinical_assessment_summary", "")
    elif lang_code != "en":
        is_normal_outcome = prediction_status == "NORMAL" or cat_code == "normal_skin"
        title_key = "title_normal_skin" if is_normal_outcome else "title_inconclusive"
        status_key = "status_normal" if is_normal_outcome else "status_inconclusive"
        warn_key = (
            "warning_normal_skin"
            if is_normal_outcome
            else ("warning_non_skin" if is_non_skin_record else "warning_inconclusive")
        )
        assess_key = "sbar_assess_normal" if is_normal_outcome else "sbar_assess_inconclusive"
        localized_title = str(tpl.get(title_key) or loc_payload["name"])
        localized_status = str(tpl.get(status_key) or loc_payload["name"])
        localized_msg = str(tpl.get(warn_key) or loc_payload["description"])
        localized_triage = str(
            tpl.get("sbar_rec_normal") if is_normal_outcome else tpl.get(warn_key) or loc_payload["triage_note"]
        )
        loc_payload["name"] = localized_title
        loc_payload["simple_name"] = localized_title
        loc_payload["short_name"] = localized_status
        loc_payload["clinical_group"] = localized_status
        loc_payload["description"] = ai_summary or localized_msg
        loc_payload["triage_note"] = localized_triage
        loc_payload["recommended_next_steps"] = list(ai_steps) if ai_steps else [localized_triage]
        diag_profile["clinical_assessment_summary"] = ai_summary or safe_format_template(
            str(tpl.get(assess_key) or localized_msg),
            quality=str(record.image_quality_status or ("good" if is_normal_outcome else "unsuitable")).upper(),
        )

    # Localize warning_message cleanly across NORMAL, INCONCLUSIVE, non_skin, and mismatched POSSIBLE LESION
    if lang_mismatch or (lang_code != "en" and not ai_summary):
        if prediction_status == "NORMAL":
            warning_message = ai_summary or str(tpl.get("warning_normal_skin") or warning_message)
        elif prediction_status == "INCONCLUSIVE":
            if is_non_skin_record:
                warning_message = ai_summary or str(tpl.get("warning_non_skin") or warning_message)
            else:
                warning_message = ai_summary or str(tpl.get("warning_inconclusive") or warning_message)
        elif lang_mismatch:
            warning_message = ai_summary or loc_payload.get("description") or loc_payload.get("triage_note") or warning_message

    if uncertainty is not None and prediction_status == "INCONCLUSIVE":
        uncertainty["level"] = "high"
        uncertainty["is_uncertain"] = True
        uncertainty["message"] = warning_message

    sbar_summary, doctor_questions = build_sbar_and_doctor_questions(
        cat_code=cat_code,
        cat_name=loc_payload["name"],
        pred_status=prediction_status,
        conf_pct=float(record.confidence_score) * 100.0,
        clinical_intake=extracted.get("clinical_intake"),
        quality_status=str(record.image_quality_status or "good"),
        urgency=str(cat_info.get("urgency", "routine")),
        mode=mode,
        lang=lang_code,
    )
    if sbar_summary.get("red_flag_alert"):
        guidance["precautions"].insert(0, sbar_summary["red_flag_alert"])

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
        "predicted_short_name": (
            loc_payload.get("short_name")
            if (lang_code != "en" and prediction_status != "POSSIBLE LESION")
            else (loc_payload.get("simple_name") or cat_info["short_name"])
        ),
        "simple_name": loc_payload.get("simple_name") or loc_payload["name"],
        "clinical_group": loc_payload["clinical_group"],
        "urgency": cat_info.get("urgency", "routine"),
        "triage_note": loc_payload["triage_note"],
        "description": loc_payload["description"],
        "clinical_assessment_summary": ai_summary or diag_profile["clinical_assessment_summary"],
        "symptoms": loc_payload["symptoms"],
        "possible_causes": loc_payload["possible_causes"],
        "diagnostic_methods_used_by_doctors": loc_payload["diagnostic_methods_used_by_doctors"],
        "differential_diagnoses": loc_payload.get("differential_diagnoses", []),
        "common_body_sites": loc_payload.get("common_body_sites", ""),
        "contagious_status": loc_payload.get("contagious_status", ""),
        "self_care_and_prevention": loc_payload["self_care_and_prevention"],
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
        "clinical_intake": extracted.get("clinical_intake"),
        "lesion_spot_id": extracted.get("lesion_spot_id"),
        "sbar_summary": sbar_summary,
        "doctor_questions": doctor_questions,
        "diagnosis_profile": diag_profile,
        "icd10_codes": list(diag_profile.get("icd10_codes") or []),
        "source_urls": list(diag_profile.get("source_urls") or []),
        "live_update_summary": diag_profile.get("live_update_summary"),
        "live_sources": list(diag_profile.get("live_sources") or []),
        "last_live_refresh_at": diag_profile.get("last_live_refresh_at"),
        "tier": diag_profile.get("tier") or "",
    }


def serialize_history_summary(record: AnalysisRecord, lang: str = "en") -> Dict[str, Any]:
    lang_code = normalize_lang(lang)
    tpl = get_analysis_templates(lang_code)
    mode = _infer_mode_from_version(record.model_version)
    cat_code = record.predicted_category
    cat_info = lookup_category_info(cat_code, mode=mode)
    pseudo_loc = _localize_pseudo_code(cat_code, tpl, cat_info) if lang_code != "en" else None
    loc = get_localized_condition(cat_code, lang_code) if (lang_code != "en" and not pseudo_loc) else None
    extracted = _extract_stored_outcome_meta(record)
    prediction_status = extracted["prediction_status"]
    warning_message = extracted["warning_message"]
    ai_summary_lang = normalize_lang(extracted.get("ai_summary_lang") or "en")
    if lang_code != "en" and ai_summary_lang != lang_code:
        if prediction_status == "NORMAL":
            warning_message = str(tpl.get("warning_normal_skin") or warning_message)
        elif prediction_status == "INCONCLUSIVE":
            warn_key = "warning_non_skin" if extracted.get("is_non_skin_record") else "warning_inconclusive"
            warning_message = str(tpl.get(warn_key) or warning_message)
    conf_rounded = round(float(record.confidence_score), 6)
    localized_name = (
        (pseudo_loc["name"] if pseudo_loc else None)
        or (loc.get("simple_name") if loc else None)
        or cat_info["name"]
    )
    localized_short = (
        (pseudo_loc["short_name"] if pseudo_loc else None)
        or (loc.get("simple_name") if loc else None)
        or cat_info["short_name"]
    )
    return {
        "id": record.id,
        "original_filename": record.original_filename,
        "image_url": _to_upload_url(record.image_path) or "",
        "gradcam_url": _to_upload_url(record.gradcam_path),
        "prediction_status": prediction_status,
        "predicted_class": cat_code,
        "confidence": conf_rounded,
        "warning_message": warning_message,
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
        "lesion_spot_id": extracted.get("lesion_spot_id"),
        "body_region": (extracted.get("clinical_intake") or {}).get("body_region")
        if isinstance(extracted.get("clinical_intake"), dict)
        else None,
    }


_VISION_CLINICAL_ALIASES: Dict[str, str] = {
    "dry_skin": "xerosis_dry_skin",
    "dry skin": "xerosis_dry_skin",
    "xerosis": "xerosis_dry_skin",
    "xerosis_cutis": "xerosis_dry_skin",
    "dryness": "xerosis_dry_skin",
    "flaky_skin": "xerosis_dry_skin",
    "dehydrated_skin": "xerosis_dry_skin",
    "prickly_heat": "miliaria_prickly_heat",
    "heat_rash": "miliaria_prickly_heat",
    "miliaria": "miliaria_prickly_heat",
    "dark_spots": "pih_dark_spots",
    "pih": "pih_dark_spots",
    "hyperpigmentation": "pih_dark_spots",
    "acne_marks": "pih_dark_spots",
    "dandruff": "dandruff_pityriasis",
    "chapped_lips": "chapped_lips_cheilitis",
    "cheilitis": "chapped_lips_cheilitis",
    "skin_tags": "acrochordons_skin_tags",
    "dark_circles": "dark_circles_periorbital",
    "ingrown_hair": "ingrown_hair_pfb",
    "razor_bumps": "ingrown_hair_pfb",
}


def _normalize_vision_condition_code(raw_code: str, mode: str) -> str:
    code = str(raw_code or "").strip().lower()
    if mode == "clinical":
        return _VISION_CLINICAL_ALIASES.get(code, code)
    return code


def _has_unnegated_term(text: str, terms: tuple[str, ...]) -> bool:
    for term in terms:
        start = 0
        while True:
            idx = text.find(term, start)
            if idx == -1:
                break
            prefix = text[max(0, idx - 22) : idx]
            if not any(neg in prefix for neg in ("no ", "not ", "without ", "no active ", "no visible ", "lacks ")):
                return True
            start = idx + len(term)
    return False


def _reconcile_vision_code_with_summary(
    v_code: str,
    summary: str,
    observations: List[str],
    mode: str,
) -> str:
    """Prevent Dry Skin vs. Acne label contradictions (e.g., summary says dry skin with no pimples)."""
    if mode != "clinical":
        return v_code
    text = " ".join([summary or ""] + list(observations or [])).lower()
    if not text:
        return v_code
    mentions_dry = any(
        k in text
        for k in (
            "dry skin",
            "xerosis",
            "dryness",
            "dry patch",
            "dry patches",
            "flaky skin",
            "flaking",
            "dehydrated skin",
            "parched skin",
        )
    )
    negates_acne = any(
        k in text
        for k in (
            "no acne",
            "not acne",
            "without acne",
            "no visible acne",
            "no active acne",
            "no pimples",
            "without pimples",
            "rather than acne",
            "instead of acne",
        )
    )
    has_active_acne_signs = _has_unnegated_term(
        text,
        (
            "pimple",
            "pustule",
            "comedone",
            "blackhead",
            "whitehead",
            "acne lesion",
            "acne breakout",
            "cystic acne",
            "inflamed papule",
        ),
    )
    if v_code in {"acne", "seborrheic_dermatitis", ""} and mentions_dry and (negates_acne or not has_active_acne_signs):
        return "xerosis_dry_skin"

    # Reconcile unmistakable fungal ringworm (tinea_ringworm) vs. eczema contradictions
    mentions_ringworm = any(
        k in text
        for k in (
            "ringworm",
            "tinea",
            "annular ring",
            "central clearing",
            "ring-shaped",
            "fungal ring",
            "raised scaly border",
        )
    )
    negates_ringworm = any(
        k in text
        for k in (
            "not ringworm",
            "no ringworm",
            "not fungal",
            "no fungal",
            "rather than ringworm",
            "instead of ringworm",
        )
    )
    negates_eczema = any(
        k in text
        for k in (
            "not eczema",
            "no eczema",
            "rather than eczema",
            "instead of eczema",
        )
    )
    has_eczema_signs = _has_unnegated_term(text, ("eczema", "atopic dermatitis", "flexural", "weeping"))
    if v_code in {"eczema", "contact_dermatitis", "dermatitis", ""} and mentions_ringworm and not negates_ringworm and (negates_eczema or not has_eczema_signs):
        return "tinea_ringworm"
    if v_code in {"tinea_ringworm", "tinea"} and negates_ringworm and has_eczema_signs:
        return "eczema"

    return v_code


async def process_image_analysis(
    file: UploadFile,
    db: Session,
    predictor: DermaScanPredictor,
    user_id: Optional[int] = None,
    authorization: Optional[str] = None,
    mode: str = "dermoscopic",
    research_consent: bool = False,
    lang: str = "en",
    clinical_intake: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    sanitized_intake = _sanitize_clinical_intake(clinical_intake)
    linked_spot_id = sanitized_intake.get("lesion_spot_id") if sanitized_intake else None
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

    # Zero-Retention Photo Privacy: process strictly in memory; NEVER save uploaded user photos
    # or Grad-CAM image files to disk or persist image paths in the user's account.
    try:
        result = await run_in_threadpool(
            predictor.predict,
            pil_image,
            gradcam_output_path=None,
            mode=mode,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ModelNotReadyError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Inference failed: {exc}") from exc

    # Optional Hybrid Multimodal Cloud Vision Refinement (0 MB extra storage, runs only if LLM_API_KEY is set)
    ai_visual_obs: Optional[List[str]] = None
    ai_personal_summary: Optional[str] = None
    ai_tailored_steps: Optional[List[str]] = None
    catalog_matched_code: Optional[str] = None
    catalog_icd10_codes: Optional[List[str]] = None
    catalog_tier: Optional[str] = None
    try:
        from ml.vision_hybrid import analyze_skin_image_with_gemini

        v_res = await run_in_threadpool(
            analyze_skin_image_with_gemini,
            pil_image,
            mode,
            result,
            lang,
            sanitized_intake,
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
            v_skin_visible = v_res.get("skin_visible")
            v_subject = str(v_res.get("image_subject") or "").strip()
            gemini_says_non_skin = (outcome == "non_skin") or (v_skin_visible is False)
            v_code = _normalize_vision_condition_code(str(v_res.get("condition_code") or ""), mode)
            v_code = _reconcile_vision_code_with_summary(v_code, v_summary, v_obs, mode)
            v_name = str(v_res.get("condition_name") or "").strip()
            v_icd10 = str(v_res.get("icd10_hint") or "").strip()
            v_conf = max(0.35, min(0.97, float(v_res.get("confidence_pct", 78)) / 100.0))
            local_is_non_skin = bool(
                (result.get("ood_assessment") or {}).get("is_unrelated_non_skin")
                or (result.get("ood_assessment") or {}).get("non_skin_detected")
            )
            local_status = str(result.get("prediction_status") or "")
            local_normal_prob = float((result.get("screening_assessment") or {}).get("normal_probability") or 0.0)
            surface_marking = bool(v_res.get("surface_marking_detected"))
            has_active_symptoms = bool(
                sanitized_intake
                and (sanitized_intake.get("symptoms") or sanitized_intake.get("recent_change") == "changing")
            )

            # Non-skin guard runs FIRST so photo-specific non-skin descriptions (e.g., wall, grill,
            # object, wallpaper) are NEVER discarded or replaced by an image-quality error.
            if local_is_non_skin or gemini_says_non_skin:
                summary_lower = v_summary.lower()
                if v_summary and ("skin" in summary_lower or "no human" in summary_lower or "non-skin" in summary_lower):
                    non_skin_msg = v_summary
                elif v_subject:
                    non_skin_msg = (
                        f"No human skin detected — this photo appears to show {v_subject} rather than "
                        "a close-up of human skin. Please upload or capture a clear, well-lit close-up "
                        "of the actual skin area you would like to check."
                    )
                else:
                    non_skin_msg = str(result.get("warning_message") or "").strip() or (
                        "No human skin detected in this photo. Please upload or capture a clear, "
                        "well-lit close-up of the skin area you would like to check."
                    )
                ood_now = dict(result.get("ood_assessment") or {})
                ood_now["is_ood"] = True
                ood_now["is_unrelated_non_skin"] = True
                ood_now["non_skin_detected"] = True
                if v_subject:
                    ood_now["detected_subject"] = v_subject
                result["ood_assessment"] = ood_now
                q_now = dict(result.get("quality_assessment") or {})
                q_now["status"] = "unsuitable"
                q_now["is_suitable"] = False
                q_now["warnings"] = [non_skin_msg]
                result["quality_assessment"] = q_now
                result["image_quality_status"] = "unsuitable"
                result["prediction_status"] = "INCONCLUSIVE"
                result["predicted_class"] = "inconclusive"
                result["predicted_category"] = "inconclusive"
                result["confidence"] = round(max(v_conf, float(result.get("confidence_score") or 0.0)), 6)
                result["confidence_score"] = result["confidence"]
                result["warning_message"] = non_skin_msg
                ai_personal_summary = non_skin_msg
            else:
                # Surface-marking guard: cultural/cosmetic topical markings (e.g., sandalwood paste/tilak/bindi)
                # sitting on healthy skin must never trigger a false lesion alert.
                if surface_marking and (outcome != "possible_lesion" or v_conf < 0.90 or local_status == "NORMAL"):
                    outcome = "normal_skin"
                    v_conf = max(v_conf, local_normal_prob, 0.86)
                    if not v_summary or "dermatitis" in v_summary.lower() or "lesion" in v_summary.lower() or "plaque" in v_summary.lower():
                        v_summary = (
                            "Normal skin — the visible skin appears healthy. A non-medical surface or cultural marking "
                            "(such as sandalwood paste/tilak, bindi, powder, or cosmetic residue) was recognized and "
                            "excluded from disease screening. Educational screening only; consult a dermatologist for "
                            "any persistent skin concern."
                        )
                        ai_personal_summary = v_summary

                if result.get("image_quality_status") != "unsuitable":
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
                    elif outcome == "inconclusive":
                        result["prediction_status"] = "INCONCLUSIVE"
                        result["predicted_class"] = "inconclusive"
                        result["predicted_category"] = "inconclusive"
                        result["confidence"] = round(min(v_conf, 0.45), 6)
                        result["confidence_score"] = round(min(v_conf, 0.45), 6)
                        if v_summary:
                            result["warning_message"] = v_summary
                    elif outcome == "possible_lesion" and (v_code or (mode == "clinical" and (v_name or v_icd10))):
                        # Stage-1 Normal-Skin Consensus Guard: do not allow a borderline (<88%) cloud vision
                        # override to flip a healthy PyTorch Stage-1 NORMAL prediction into a false lesion
                        # when the user reported no active symptoms.
                        if local_status == "NORMAL" and local_normal_prob >= 0.65 and not has_active_symptoms and v_conf < 0.88:
                            ai_visual_obs = None
                            ai_tailored_steps = None
                            ai_personal_summary = None
                        else:
                            from ml.categories import HAM10000_CLASSES
                            from ml.clinical_categories import CLINICAL_CLASSES
                            from ml.condition_diagnosis_profiles import EXTENDED_REFERENCE_CONDITIONS

                            valid_set = (
                                set(HAM10000_CLASSES)
                                if mode == "dermoscopic"
                                else (set(CLINICAL_CLASSES) | set(EXTENDED_REFERENCE_CONDITIONS.keys()))
                            )
                            resolved_from_catalog = False
                            if mode == "clinical" and v_code not in valid_set:
                                try:
                                    from app.services import disease_catalog_service

                                    matched = disease_catalog_service.resolve_condition(
                                        v_code or v_name, icd10_hint=v_icd10
                                    )
                                    if not matched and v_name and v_code:
                                        matched = disease_catalog_service.resolve_condition(
                                            v_name, icd10_hint=v_icd10
                                        )
                                    if matched and matched.get("code"):
                                        m_code = str(matched["code"]).strip().lower()[:60]
                                        v_code = m_code
                                        valid_set.add(m_code)
                                        resolved_from_catalog = True
                                        catalog_matched_code = m_code
                                        catalog_icd10_codes = list(matched.get("icd10_codes") or [])
                                        catalog_tier = str(matched.get("tier") or "catalog")
                                except Exception:
                                    pass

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
                                if resolved_from_catalog and not os.getenv("PYTEST_CURRENT_TEST"):
                                    def _bg_catalog_refresh(code_to_refresh: str) -> None:
                                        try:
                                            from app.services import disease_catalog_service as _dcs

                                            _dcs.refresh_condition_live(code_to_refresh, db=None)
                                        except Exception:
                                            pass

                                    threading.Thread(
                                        target=_bg_catalog_refresh,
                                        args=(v_code,),
                                        daemon=True,
                                    ).start()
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
        "ai_summary_lang": normalize_lang(lang),
        "gradcam_focus_summary": result.get("gradcam_focus_summary"),
        "clinical_intake": sanitized_intake,
        "lesion_spot_id": linked_spot_id,
        "catalog_matched_code": catalog_matched_code,
        "icd10_codes": catalog_icd10_codes,
        "catalog_tier": catalog_tier,
    }

    record = AnalysisRecord(
        user_id=user.id,
        image_path="",
        gradcam_path="",
        original_filename="private_ephemeral_scan",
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

    if linked_spot_id is not None:
        spot = (
            db.query(LesionSpot)
            .filter(LesionSpot.id == linked_spot_id, LesionSpot.user_id == user.id)
            .first()
        )
        if spot is not None:
            if sanitized_intake and sanitized_intake.get("diameter_mm") is not None:
                spot.diameter_mm = float(sanitized_intake["diameter_mm"])
            spot.updated_at = datetime.now(timezone.utc)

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

    # Strict Zero-Retention Photo Privacy: never persist user photos even to research storage.
    contrib_id = None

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
