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
from typing import Any, Dict, List, Optional

from PIL import Image

from app.config import ENV_PATH, settings
from ml.categories import HAM10000_CLASSES
from ml.clinical_categories import CLINICAL_CLASSES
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
) -> Optional[Dict[str, Any]]:
    """
    Ask Gemini Vision (2.5-flash -> 2.5-flash-lite -> 2.0-flash) for an image-grounded
    clinical second-opinion and specific visual description of the uploaded skin photo.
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
        "1. Do NOT blindly trust the local EfficientNet top-1 prediction if your visual inspection clearly shows healthy skin or a different condition.\n"
        "2. For `condition_code`, if outcome is `possible_lesion`, choose the SINGLE closest matching code from this exact list:\n"
        f"   {', '.join(allowed_codes)}\n"
        "   Otherwise use `normal_skin`, `inconclusive`, or `non_skin`.\n"
        f"3. Write ALL descriptive text (`visual_observations`, `personalized_summary`, `tailored_next_steps`) in natural, simple {lang_meta['name']} ({lang_meta['native']}), describing concrete visual details you actually observe in THIS photo (color, texture, borders, location, lighting/focus).\n"
        "4. Never prescribe medications or give confirmed medical diagnoses. Return ONLY valid JSON matching the schema."
    )

    user_text = (
        f"Mode: {mode}\n"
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
        '"visual_observations": ["string", "string", "string"], '
        '"personalized_summary": "string", '
        '"tailored_next_steps": ["string", "string", "string"]}'
    )

    b64_img = _encode_compact_jpeg_b64(pil_image, max_side=512)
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
        "generationConfig": {
            "temperature": 0.25,
            "maxOutputTokens": 650,
            "responseMimeType": "application/json",
        },
    }

    models_to_try = []
    for candidate in (
        settings.LLM_MODEL_NAME or "gemini-2.5-flash",
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
        "gemini-2.0-flash",
    ):
        if candidate and candidate not in models_to_try:
            models_to_try.append(candidate)

    for model in models_to_try:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            resp = httpx.post(url, json=payload, timeout=16.0)
            if resp.status_code >= 400:
                logger.warning("Gemini vision %s returned HTTP %s", model, resp.status_code)
                continue
            body = resp.json()
            text = body["candidates"][0]["content"]["parts"][0]["text"].strip()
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
