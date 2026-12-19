"""
Zero-Storage Hybrid Multimodal Vision Verifier & Personalized Observation Engine.

When `LLM_API_KEY` / `GEMINI_API_KEY` is configured (and we are not inside an
offline socket-blocked test), this lightweight helper uses `httpx` over HTTPS
Port 443 to ask Gemini Multimodal Vision to inspect the actual uploaded skin
image alongside DermaScan AI's EfficientNet-B0 probabilities and OpenCV surface
metrics.

Benefits (0 MB extra container storage, ~0 MB extra RAM):
  1. Prevents normal indoor skin photos (pores, natural shadows, facial hair)
     from being misclassified as low-confidence clinical diseases (~30%).
  2. Verifies skin vs non-skin and aligns condition predictions across all
     Fitzpatrick I-VI skin tones on both mobile and desktop cameras.
  3. Generates genuinely photo-specific visual observations, explanation, and
     tailored next steps describing THIS exact image rather than generic text.
"""

from __future__ import annotations

import base64
from io import BytesIO
import json
import logging
import os
import re
import time
from typing import Any, Dict, List, Optional

from PIL import Image

from app.config import ENV_PATH, settings
from ml.categories import CATEGORY_INFO, HAM10000_CLASSES
from ml.clinical_categories import CLINICAL_CATEGORY_INFO, CLINICAL_CLASSES
from ml.condition_translations import SUPPORTED_LANGUAGE_META, normalize_lang

logger = logging.getLogger(__name__)


def _get_gemini_api_key() -> str:
    if os.getenv("PYTEST_CURRENT_TEST"):
        return ""
    try:
        from dotenv import dotenv_values

        if ENV_PATH.exists():
            vals = dotenv_values(ENV_PATH)
            k = (vals.get("LLM_API_KEY") or vals.get("GEMINI_API_KEY") or "").strip()
            if k:
                return k
    except Exception:
        pass
    return (
        os.getenv("LLM_API_KEY")
        or os.getenv("GEMINI_API_KEY")
        or settings.LLM_API_KEY
        or ""
    ).strip()


def _encode_compact_jpeg_b64(pil_image: Image.Image, max_side: int = 512) -> str:
    img = pil_image.convert("RGB")
    img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=86, optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def analyze_skin_image_with_gemini(
    pil_image: Image.Image,
    mode: str,
    local_result: Dict[str, Any],
    language: str = "en",
    clinical_intake: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Ask Gemini Vision (3.5-flash-lite -> 3.8-flash -> 3.6-flash -> 3.1-flash-lite)
    for an image-grounded clinical second-opinion and specific visual description of
    the uploaded skin photo.
    Returns None gracefully if unconfigured, offline, or any transient error occurs.
    """
    api_key = _get_gemini_api_key()
    if not api_key or settings.LLM_API_BASE_URL:
        return None

    try:
        import httpx
    except ImportError:
        return None

    lang_code = normalize_lang(language)
    lang_meta = SUPPORTED_LANGUAGE_META.get(lang_code, SUPPORTED_LANGUAGE_META["en"])

    allowed_codes = list(HAM10000_CLASSES if mode == "dermoscopic" else CLINICAL_CLASSES)
    info_map = CATEGORY_INFO if mode == "dermoscopic" else CLINICAL_CATEGORY_INFO
    allowed_catalog = ", ".join(
        f"{c}: {info_map[c].get('short_name', c)}" if c in info_map else c
        for c in allowed_codes
    )
    top5 = [
        f"{p.get('category')} ({p.get('category_name')}): {p.get('percentage')}%"
        for p in (local_result.get("top_predictions") or [])[:5]
    ]
    qm = (local_result.get("quality_assessment") or {}).get("metrics") or {}
    scr = local_result.get("screening_assessment") or {}

    system_prompt = (
        "You are an expert dermatology screening AI assistant helping analyze a user's skin photo "
        "on DermaScan AI (educational non-diagnostic screening only). Inspect the ACTUAL uploaded image carefully.\n"
        "Classify into ONE outcome:\n"
        '  - "non_skin": if the photo shows NO visible human skin or is mainly a screenshot, poster, wall, text, food, or object.\n'
        '  - "inconclusive": if the photo is far too blurry, pitch dark, severely washed out by flash glare, or too far/tiny to see skin clearly.\n'
        '  - "normal_skin": if the visible skin looks like healthy/unremarkable bare skin (face, arm, hand, neck, cheek) with normal pores/hair/shadows and NO notable disease lesion, rash, acne cluster, infection, or suspicious mole.\n'
        '  - "possible_lesion": if you visibly see a skin condition, rash, acne/pimples, eczema/dermatitis, psoriasis plaque, ringworm, vitiligo patch, warts, cyst, pigmented mole/nevus, or suspicious lesion.\n\n'
        "CRITICAL RULES:\n"
        "1. CULTURAL, COSMETIC & NON-MEDICAL SURFACE MARKINGS: Carefully distinguish genuine biological skin disease from non-medical substances or markings sitting on top of healthy skin — including dried sandalwood paste (chandanam/chandan), tilak, vibhuti (sacred ash), kumkum/sindoor, turmeric (haldi) paste, bindi/pottu, mehndi/henna, face cream/sunscreen residue, makeup, ink, paint, adhesive, eyebrows/facial hair, normal pores, natural skin shine, and camera date/brand watermarks. Dried sandalwood paste (chandanam) or tilak on the forehead naturally cracks into pale-tan/yellowish flakes — NEVER misclassify this as seborrheic dermatitis, psoriasis, eczema, or a scaly plaque! If the visible spot is a cultural/cosmetic/topical marking on healthy skin, set `outcome` to `\"normal_skin\"`, `condition_code` to `\"normal_skin\"`, `surface_marking_detected` to `true`, and calmly note in `personalized_summary` and `visual_observations` that the visible skin appears healthy and a non-medical surface/cultural marking was recognized and excluded from disease detection.\n"
        "2. HIGH BAR BEFORE OVERRIDING NORMAL SKIN: Normal pores, subtle indoor shadows, eyebrows, minor isolated blemishes, or natural oil shine are healthy `normal_skin`. When `Local Stage-1 screen` already reports `status=NORMAL` (`normal_prob >= 0.65`), default to `\"normal_skin\"` unless you visually observe an unmistakable, active biological skin condition with high certainty (`confidence_pct >= 88`).\n"
        "3. Do NOT blindly trust the local EfficientNet top-1 prediction if your visual inspection clearly shows healthy skin or a different condition.\n"
        "4. ANTI-HALLUCINATION & USER TRUST: NEVER invent visible clinical signs (such as bleeding, crusting, pus, oozing, blistering, or silvery scaling) unless they are genuinely and clearly visible in THIS photograph. If you are uncertain between healthy skin and a faint artifact, shadow, cosmetic/cultural marking, or harmless lighting variation, choose `normal_skin` (or `inconclusive` if photo quality is poor) rather than frightening the user with an unverified disease label.\n"
        "5. For `condition_code`, if outcome is `possible_lesion`, choose the SINGLE closest matching code from this exact catalog:\n"
        f"   {allowed_catalog}\n"
        "   Otherwise use `normal_skin`, `inconclusive`, or `non_skin`.\n"
        f"6. Write ALL descriptive text (`visual_observations`, `personalized_summary`, `tailored_next_steps`, `confidence_rationale`) in natural, simple {lang_meta['name']} ({lang_meta['native']}), describing concrete visual details you actually observe in THIS photo (color, texture, borders, location, lighting/focus).\n"
        "7. Never prescribe medications or give confirmed medical diagnoses. Return ONLY valid JSON matching the schema."
    )

    intake_block = ""
    if isinstance(clinical_intake, dict) and clinical_intake:
        bits = []
        if clinical_intake.get("body_region"):
            bits.append(f"body_region={clinical_intake['body_region']}")
        if clinical_intake.get("duration"):
            bits.append(f"duration={clinical_intake['duration']}")
        if clinical_intake.get("symptoms"):
            bits.append(f"symptoms={', '.join(str(s) for s in clinical_intake['symptoms'])}")
        if clinical_intake.get("recent_change"):
            bits.append(f"recent_change={clinical_intake['recent_change']}")
        if clinical_intake.get("fitzpatrick_type"):
            bits.append(f"fitzpatrick={clinical_intake['fitzpatrick_type']}")
        if clinical_intake.get("diameter_mm") is not None:
            bits.append(f"estimated_diameter_mm={clinical_intake['diameter_mm']}")
        if bits:
            intake_block = f"Patient-Reported Clinical Intake: {'; '.join(bits)}\n"

    user_text = (
        f"Mode: {mode}\n"
        f"{intake_block}"
        f"Local Stage-1 screen: status={local_result.get('prediction_status')}, "
        f"normal_prob={scr.get('normal_probability')}, lesion_prob={scr.get('lesion_probability')}, "
        f"unrelated_prob={scr.get('unrelated_probability')}\n"
        f"Local EfficientNet Top-5: {', '.join(top5) if top5 else 'N/A'}\n"
        f"Image Quality Metrics: {qm.get('width')}x{qm.get('height')}px, "
        f"brightness={qm.get('brightness_mean')}/255, sharpness={qm.get('sharpness_laplacian_var')}\n"
        "Return strict JSON with keys:\n"
        '{"outcome": "normal_skin|possible_lesion|inconclusive|non_skin", '
        '"condition_code": "string", '
        '"confidence_pct": number (1-99), '
        '"surface_marking_detected": boolean, '
        '"differential_possibilities": ["code1", "code2"], '
        '"confidence_rationale": "string", '
        '"visual_observations": ["string", "string", "string"], '
        '"personalized_summary": "string", '
        '"tailored_next_steps": ["string", "string", "string"]}'
    )

    b64_img = _encode_compact_jpeg_b64(pil_image, max_side=768)
    base_gen_cfg: Dict[str, Any] = {
        "temperature": 0.25,
        "maxOutputTokens": 2048,
        "responseMimeType": "application/json",
        "thinkingConfig": {"thinkingLevel": "low"},
    }
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"inline_data": {"mime_type": "image/jpeg", "data": b64_img}},
                    {"text": user_text},
                ],
            }
        ],
        "generationConfig": base_gen_cfg,
    }

    deprecated_models = {
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
        "gemini-2.0-flash",
        "gemini-2.0-flash-lite",
    }
    models_to_try = []
    for candidate in (
        settings.LLM_MODEL_NAME or "gemini-3.5-flash-lite",
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-3.8-flash",
        "gemini-3.6-flash",
    ):
        if candidate and candidate not in deprecated_models and candidate not in models_to_try:
            models_to_try.append(candidate)
    if not models_to_try:
        models_to_try = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.8-flash"]

    deadline = time.monotonic() + 24.0
    with httpx.Client(
        limits=httpx.Limits(max_connections=4, max_keepalive_connections=2)
    ) as client:
        for model in models_to_try:
            remaining = deadline - time.monotonic()
            if remaining <= 2.0:
                break
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            req_timeout = httpx.Timeout(min(12.0, remaining), connect=min(4.0, remaining))
            active_payload = payload
            try:
                resp = client.post(url, json=active_payload, timeout=req_timeout)
                if (
                    resp.status_code == 400
                    and "thinking" in resp.text.lower()
                    and "thinkingConfig" in active_payload["generationConfig"]
                ):
                    remaining = deadline - time.monotonic()
                    if remaining <= 2.0:
                        break
                    fallback_cfg = dict(base_gen_cfg)
                    fallback_cfg.pop("thinkingConfig", None)
                    active_payload = {
                        "system_instruction": {"parts": [{"text": system_prompt}]},
                        "contents": payload["contents"],
                        "generationConfig": fallback_cfg,
                    }
                    resp = client.post(
                        url,
                        json=active_payload,
                        timeout=httpx.Timeout(min(12.0, remaining), connect=min(4.0, remaining)),
                    )
                if resp.status_code in {429, 503}:
                    logger.warning("Gemini vision %s returned HTTP %s", model, resp.status_code)
                    continue
                if resp.status_code >= 400:
                    logger.warning("Gemini vision %s returned HTTP %s", model, resp.status_code)
                    continue
                body = resp.json()
                candidates = body.get("candidates") or []
                parts = (candidates[0].get("content") or {}).get("parts") or [] if candidates else []
                text = "".join(
                    str(p.get("text") or "")
                    for p in parts
                    if isinstance(p, dict) and not p.get("thought") and p.get("text")
                ).strip()
                if not text:
                    continue
                # Strip optional markdown code fences if present
                text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE | re.DOTALL).strip()
                parsed = json.loads(text)
                if not isinstance(parsed, dict) or "outcome" not in parsed:
                    continue
                parsed["_vision_model"] = model
                return parsed
            except Exception as exc:
                logger.warning("Gemini vision check (%s) failed: %s", model, exc)
                continue

    return None
