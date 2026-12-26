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
import threading
import time
from typing import Any, Dict, List, Optional

from PIL import Image

from app.config import ENV_PATH, settings
from ml.categories import CATEGORY_INFO, HAM10000_CLASSES
from ml.clinical_categories import CLINICAL_CATEGORY_INFO, CLINICAL_CLASSES
from ml.condition_diagnosis_profiles import EXTENDED_REFERENCE_CONDITIONS
from ml.condition_translations import SUPPORTED_LANGUAGE_META, normalize_lang

logger = logging.getLogger(__name__)

_VISION_LOCK = threading.Lock()
_VISION_COOLDOWN_UNTIL: Dict[str, float] = {}
_VISION_NO_THINKING_MODELS: set[str] = set()
_VISION_LAST_WORKING_MODEL: Optional[str] = None
_VISION_HTTP_CLIENT: Optional[Any] = None


def _get_vision_http_client():
    """Return a shared keep-alive httpx.Client to avoid TLS handshake overhead on every scan."""
    global _VISION_HTTP_CLIENT
    import httpx

    with _VISION_LOCK:
        if _VISION_HTTP_CLIENT is None or _VISION_HTTP_CLIENT.is_closed:
            _VISION_HTTP_CLIENT = httpx.Client(
                limits=httpx.Limits(max_connections=8, max_keepalive_connections=4)
            )
        return _VISION_HTTP_CLIENT


def _mark_vision_cooldown(model: str, seconds: float = 45.0) -> None:
    if not model:
        return
    with _VISION_LOCK:
        _VISION_COOLDOWN_UNTIL[model] = time.monotonic() + seconds


def _record_vision_success(model: str) -> None:
    global _VISION_LAST_WORKING_MODEL
    if not model:
        return
    with _VISION_LOCK:
        _VISION_COOLDOWN_UNTIL.pop(model, None)
        _VISION_LAST_WORKING_MODEL = model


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


def _encode_compact_jpeg_b64(pil_image: Image.Image, max_side: int = 768, quality: int = 90) -> str:
    img = pil_image.convert("RGB")
    img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=True)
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

    if mode == "dermoscopic":
        allowed_codes = list(HAM10000_CLASSES)
        info_map = CATEGORY_INFO
    else:
        allowed_codes = list(CLINICAL_CLASSES) + [
            c for c in EXTENDED_REFERENCE_CONDITIONS if c not in CLINICAL_CATEGORY_INFO
        ]
        info_map = {**CLINICAL_CATEGORY_INFO, **EXTENDED_REFERENCE_CONDITIONS}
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

    if mode == "clinical":
        rule_7_text = (
            "7. For `condition_code`, if outcome is `possible_lesion`, PREFER the SINGLE closest matching code from the 100 core codes below when they accurately match:\n"
            f"   {allowed_catalog}\n"
            "   OR, if the photo clearly depicts another recognized dermatology disease OUTSIDE those 100 codes "
            "(for example: erythema nodosum, pemphigus vulgaris, lichen sclerosus, perioral dermatitis, "
            "pyoderma gangrenosum, stasis ulcer, cutaneous lupus, etc.), return a clean lowercase snake_case "
            "`condition_code`, exact medical `condition_name`, and `icd10_hint` (e.g., \"L52\"). "
            "Otherwise use `normal_skin`, `inconclusive`, or `non_skin`.\n"
        )
        schema_extra = (
            '"condition_name": "exact medical name of the condition (empty if normal_skin/inconclusive/non_skin)", '
            '"icd10_hint": "optional ICD-10-CM code like L52 or empty string", '
        )
    else:
        rule_7_text = (
            "7. For `condition_code`, if outcome is `possible_lesion`, choose the SINGLE closest matching code from this exact catalog:\n"
            f"   {allowed_catalog}\n"
            "   Otherwise use `normal_skin`, `inconclusive`, or `non_skin`.\n"
        )
        schema_extra = ""

    system_prompt = (
        "You are an expert dermatology screening AI assistant helping analyze a user's photo closely "
        "on DermaScan AI (educational non-diagnostic screening only). Inspect the ACTUAL uploaded image carefully.\n"
        "STEP 1 — VERIFY HUMAN SKIN FIRST:\n"
        "Look closely at what the photo literally shows (set `skin_visible` and a short factual `image_subject`). "
        "Be especially vigilant against beige/tan/brown/pink NON-SKIN surfaces (painted walls, doors, metal window grills, "
        "wood, cardboard, cloth, floors, ceilings, tiles, furniture, wallpapers, screens, text, food, pets) — even if their color resembles skin.\n"
        "Classify into ONE outcome:\n"
        '  - "non_skin": set `skin_visible: false` if the photo shows NO real human skin (e.g., wall, window grill, door, furniture, wallpaper, screenshot, poster, object, animal, food). In `personalized_summary` and `visual_observations`, state clearly and calmly what the photo actually shows (e.g., "No human skin detected — this photo shows a painted wall and green metal window frame rather than human skin.") and politely ask for a close-up photo of the skin area.\n'
        '  - "inconclusive": ONLY when real human skin IS visible (`skin_visible: true`) OR too obscured to tell, AND there is a genuine optical defect (severe blur, pitch dark, harsh flash glare, or subject far away). State the exact visible optical issue (never generic boilerplate).\n'
        '  - "normal_skin": when real human skin IS visible (`skin_visible: true`) and looks like healthy/unremarkable bare skin with normal pores/hair/shadows and NO notable disease lesion, rash, acne cluster, infection, or suspicious mole.\n'
        '  - "possible_lesion": when real human skin IS visible (`skin_visible: true`) and you clearly observe a biological skin condition, rash, acne/pimples, eczema/dermatitis, psoriasis plaque, ringworm, vitiligo patch, warts, cyst, pigmented mole/nevus, or suspicious lesion.\n\n'
        "CRITICAL CLINICAL MORPHOLOGY RULES:\n"
        "1. CULTURAL, COSMETIC & NON-MEDICAL SURFACE MARKINGS: Carefully distinguish genuine biological skin disease from non-medical substances or markings sitting on top of healthy skin — including dried sandalwood paste (chandanam/chandan), tilak, vibhuti (sacred ash), kumkum/sindoor, turmeric (haldi) paste, bindi/pottu, mehndi/henna, face cream/sunscreen residue, makeup, ink, paint, adhesive, eyebrows/facial hair, normal pores, natural skin shine, and camera date/brand watermarks. Dried sandalwood paste (chandanam) or tilak on the forehead naturally cracks into pale-tan/yellowish flakes — NEVER misclassify this as seborrheic dermatitis, psoriasis, eczema, or a scaly plaque! If the visible spot is a cultural/cosmetic/topical marking on healthy skin, set `outcome` to `\"normal_skin\"`, `condition_code` to `\"normal_skin\"`, `surface_marking_detected` to `true`, and calmly note that the visible skin appears healthy and a non-medical surface/cultural marking was recognized and excluded from disease detection.\n"
        "2. CLOSE INSPECTION OF VISIBLE MORPHOLOGY (when `skin_visible` is true): Examine color/erythema, surface texture (smooth vs. dry flaky vs. rough hyperkeratotic vs. crusted/oozing), border clarity (sharp annular ring with central clearing for `tinea_ringworm` vs. ill-defined itchy patches for `eczema` vs. greasy yellow scaling in brows/nasolabial/scalp for `seborrheic_dermatitis` vs. thick well-demarcated silvery plaques for `psoriasis`), pigment pattern (uniform flat brown post-blemish marks -> `pih_dark_spots`, symmetric facial patches -> `melasma`), and discrete bumps (hair-centered -> `folliculitis`, tiny sweat bumps -> `miliaria_prickly_heat`, pruritic welts/puncta -> `insect_bite` / `urticaria`), accounting fairly for Fitzpatrick I–VI skin tones (redness often looks violaceous/brown/hyperpigmented on deeper tones).\n"
        "3. HIGH BAR BEFORE OVERRIDING NORMAL SKIN: Normal pores, subtle indoor shadows, eyebrows, minor isolated blemishes, or natural oil shine are healthy `normal_skin`. When `Local Stage-1 screen` already reports `status=NORMAL` (`normal_prob >= 0.65`), default to `\"normal_skin\"` unless you visually observe an unmistakable, active biological skin condition with high certainty (`confidence_pct >= 88`).\n"
        "4. Do NOT blindly trust the local EfficientNet top-1 prediction if your visual inspection clearly shows non-skin, healthy skin, or a different condition.\n"
        "5. ANTI-HALLUCINATION & USER TRUST: NEVER invent visible clinical signs (bleeding, crusting, pus, oozing, blistering, or silvery scaling) unless genuinely and clearly visible in THIS photograph. If uncertain between healthy skin and a faint artifact, shadow, or lighting variation, choose `normal_skin` (or `inconclusive` if optically unclear) rather than frightening the user with an unverified disease label.\n"
        "6. DRY SKIN vs. ACNE & EXACT LABEL MATCHING: Distinguish **Dry Skin (`xerosis_dry_skin`)** (rough, tight, flaky, scaly, ashy, or dehydrated skin texture WITHOUT distinct active pimples) from **Acne (`acne`)** (clearly visible comedones/blackheads/whiteheads, inflamed red papules, or pus-filled pustules). NEVER classify dry, flaky, or mildly dehydrated skin as `acne`! Flat dark post-blemish marks with no active raised bumps are `pih_dark_spots`. Your `condition_code` MUST strictly match what your `personalized_summary` describes.\n"
        + rule_7_text
        + f"8. Write ALL descriptive text (`image_subject`, `visual_observations`, `personalized_summary`, `tailored_next_steps`, `confidence_rationale`) in natural, simple {lang_meta['name']} ({lang_meta['native']}), describing concrete details actually visible in THIS exact photo.\n"
        "9. Never prescribe medications or give confirmed medical diagnoses. Return ONLY valid JSON matching the schema."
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
        '{"skin_visible": boolean, '
        '"image_subject": "short factual description of what is literally visible in the photo", '
        '"outcome": "normal_skin|possible_lesion|inconclusive|non_skin", '
        '"condition_code": "string", '
        + schema_extra
        + '"confidence_pct": number (1-99), '
        '"surface_marking_detected": boolean, '
        '"differential_possibilities": ["code1", "code2"], '
        '"confidence_rationale": "string", '
        '"visual_observations": ["string", "string", "string"], '
        '"personalized_summary": "string", '
        '"tailored_next_steps": ["string", "string", "string"]}'
    )

    b64_img = _encode_compact_jpeg_b64(pil_image, max_side=768, quality=90)
    base_gen_cfg: Dict[str, Any] = {
        "temperature": 0.1,
        "maxOutputTokens": 1400,
        "responseMimeType": "application/json",
    }

    deprecated_models = {
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
        "gemini-2.0-flash",
        "gemini-2.0-flash-lite",
    }
    raw_candidates = (
        _VISION_LAST_WORKING_MODEL,
        settings.LLM_MODEL_NAME or "gemini-3.5-flash-lite",
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-3.8-flash",
        "gemini-3.6-flash",
    )
    ordered_candidates: List[str] = []
    for candidate in raw_candidates:
        if candidate and candidate not in deprecated_models and candidate not in ordered_candidates:
            ordered_candidates.append(candidate)
    if not ordered_candidates:
        ordered_candidates = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.8-flash"]

    now = time.monotonic()
    with _VISION_LOCK:
        healthy = [m for m in ordered_candidates if _VISION_COOLDOWN_UNTIL.get(m, 0.0) <= now]
        cooled = sorted(
            [m for m in ordered_candidates if _VISION_COOLDOWN_UNTIL.get(m, 0.0) > now],
            key=lambda m: _VISION_COOLDOWN_UNTIL.get(m, 0.0),
        )
    models_to_try = healthy + cooled

    contents_block = [
        {
            "role": "user",
            "parts": [
                {"inline_data": {"mime_type": "image/jpeg", "data": b64_img}},
                {"text": user_text},
            ],
        }
    ]

    deadline = time.monotonic() + 20.0
    client = _get_vision_http_client()
    for model in models_to_try:
        remaining = deadline - time.monotonic()
        if remaining <= 2.0:
            break
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        req_timeout = httpx.Timeout(min(10.0, remaining), connect=min(4.0, remaining))
        with _VISION_LOCK:
            skip_thinking = model in _VISION_NO_THINKING_MODELS
        gen_cfg = dict(base_gen_cfg)
        if not skip_thinking:
            gen_cfg["thinkingConfig"] = {"thinkingLevel": "low"}
        active_payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": contents_block,
            "generationConfig": gen_cfg,
        }
        try:
            resp = client.post(url, json=active_payload, timeout=req_timeout)
            if (
                resp.status_code == 400
                and "thinking" in resp.text.lower()
                and "thinkingConfig" in active_payload["generationConfig"]
            ):
                with _VISION_LOCK:
                    _VISION_NO_THINKING_MODELS.add(model)
                remaining = deadline - time.monotonic()
                if remaining <= 2.0:
                    break
                active_payload = {
                    "system_instruction": {"parts": [{"text": system_prompt}]},
                    "contents": contents_block,
                    "generationConfig": dict(base_gen_cfg),
                }
                resp = client.post(
                    url,
                    json=active_payload,
                    timeout=httpx.Timeout(min(10.0, remaining), connect=min(4.0, remaining)),
                )
            if resp.status_code == 404:
                _mark_vision_cooldown(model, 600.0)
                logger.warning("Gemini vision %s returned HTTP 404 (cooled 600s)", model)
                continue
            if resp.status_code in {429, 503}:
                _mark_vision_cooldown(model, 45.0)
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
            _record_vision_success(model)
            parsed["_vision_model"] = model
            return parsed
        except Exception as exc:
            _mark_vision_cooldown(model, 45.0)
            logger.warning("Gemini vision check (%s) failed: %s", model, exc)
            continue

    return None
