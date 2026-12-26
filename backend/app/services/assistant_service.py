"""
Personal AI Assistant Service for DermaScan AI (Trained Qwen2.5-1.5B LoRA + Optional Cloud LLM).

Replies naturally, accurately, and helpfully to EVERY user message — both
dermatology / DermaScan AI questions (covering all 65 clinical + 7 HAM10000
conditions, saved scan analysis walkthroughs, Grad-CAM, ABCDE) AND general /
off-topic messages (coding, math, science, history, writing, travel, casual chat)
just like ChatGPT and Gemini.

Brain Priority:
  1. Strict non-negotiable prescription/dosage refusal guardrail for medical safety.
  2. Optional Cloud LLM API (Gemini or OpenAI-compatible if `LLM_API_KEY` / `GEMINI_API_KEY` set).
  3. Locally trained Personal Bot (`Qwen2.5-1.5B-Instruct` + DermaScan LoRA adapter,
     100% offline in `backend/saved_model/personal_bot/`) with custom user-taught SQLite memories.
  4. Upgraded 65-condition + general-purpose fallback responder if local LLM is disabled/unavailable.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session, joinedload

from app.config import ENV_PATH, settings

logger = logging.getLogger(__name__)
from app.models.tables import AnalysisRecord, BotKnowledgeItem
from app.services.attachment_service import ChatAttachment
from app.services.web_search_service import (
    build_web_fallback_reply,
    format_web_results_for_prompt,
    get_active_web_providers,
    search_live_web,
    should_search_web,
)
from ml.categories import CATEGORY_INFO as DERM_CATEGORY_INFO
from ml.clinical_categories import CLINICAL_CATEGORY_INFO
from ml.condition_diagnosis_profiles import (
    assess_user_condition_input,
    get_condition_diagnosis_profile,
)
from ml.condition_translations import (
    SUPPORTED_LANGUAGE_META,
    find_condition_codes_by_localized_text,
    get_localized_condition,
    get_localized_suggested_prompts,
    get_localized_ui,
    normalize_lang,
)
from ml.offline_translator import offline_translator
from ml.personal_bot import BOT_DIR, SYSTEM_PROMPT, personal_bot_engine
from ml.predict import lookup_category_info

SUGGESTED_PROMPTS = [
    "Explain my latest skin scan result in simple everyday words",
    "What are the symptoms and next steps for psoriasis or eczema?",
    "What are the ABCDE warning signs of skin cancer (melanoma)?",
    "How do I recognize ringworm, shingles, or scabies simply?",
    "How can I care for acne, dry skin, or daily sun protection (SPF)?",
    "When should I see a dermatologist urgently for a rash or changing mole?",
]

_PRESCRIPTION_PATTERNS = [
    "prescribe",
    "prescription",
    "dosage",
    "what dose",
    "antibiotic",
    "steroid cream",
    "which medicine",
    "what medication",
    "cure my",
]


def _read_llm_api_key() -> str:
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


def _format_analysis_context(record: AnalysisRecord) -> str:
    mode = "clinical" if (record.model_version and "clinical" in record.model_version.lower()) else "dermoscopic"
    info = lookup_category_info(record.predicted_category, mode=mode)
    sorted_preds = sorted(record.prediction_details, key=lambda d: d.probability, reverse=True)[:3]
    top3_str = ", ".join(
        f"{lookup_category_info(p.category, mode=mode).get('short_name', p.category)} "
        f"({p.category.upper()}): {p.probability * 100:.1f}%"
        for p in sorted_preds
    )
    syms = ", ".join((info.get("symptoms") or [])[:3])
    prof = get_condition_diagnosis_profile(record.predicted_category, info)
    extra_notes = ""
    if prof.get("common_body_sites"):
        extra_notes += f", Typical Body Sites = {prof['common_body_sites']}"
    if prof.get("contagious_status"):
        extra_notes += f", Contagiousness = {prof['contagious_status']}"
    if prof.get("differential_diagnoses"):
        extra_notes += f", Differential Diagnoses = {', '.join(prof['differential_diagnoses'][:4])}"
    if record.quality_details_json:
        try:
            qd = json.loads(record.quality_details_json)
            meta = (qd or {}).get("_outcome_meta") or {}
            if meta.get("ai_personalized_summary"):
                extra_notes += f", Visual Findings Summary = {meta['ai_personalized_summary']}"
            if meta.get("gradcam_focus_summary"):
                extra_notes += f", Grad-CAM Attention = {meta['gradcam_focus_summary']}"
        except Exception:
            pass
    return (
        f"Analysis #{record.id} (Mode: {mode}, Date: {record.analysis_date.strftime('%Y-%m-%d %H:%M UTC')}): "
        f"Top Predicted Category = {info.get('name', record.predicted_category)} ({record.predicted_category.upper()}), "
        f"Clinical Group = {info.get('clinical_group', 'N/A')}, "
        f"Calibrated Confidence = {record.confidence_score * 100:.2f}%, "
        f"Top-3 = [{top3_str}], "
        f"Image Quality = {record.image_quality_status}"
        + (" (Flagged Unsuitable)" if record.unsuitable_flag else "")
        + (f", Common Symptoms = {syms}" if syms else "")
        + extra_notes
    )


def _retrieve_grounded_dermatology_facts(
    message_en: str,
    raw_message: str = "",
    language: str = "en",
) -> str:
    """
    Lightweight offline RAG across ALL 14 languages: matches English OR native-script
    condition names across all 65 clinical + 7 dermoscopic conditions and returns
    verified plain-language English facts (so Qwen2.5-1.5B reasons accurately before
    offline NLLB-200 translates the reply cleanly into the user's chosen language).
    Returns empty string for general / off-topic questions.
    """
    lang_code = normalize_lang(language)
    q = message_en.lower()
    snippets: List[str] = []

    if "abcde" in q or ("warning sign" in q and "melanoma" in q):
        snippets.append(
            "Verified ABCDE Melanoma Criteria (use these exact terms): "
            "A = Asymmetry (one half does not match the other), "
            "B = Border irregularity (ragged, notched, or blurred edges), "
            "C = Color variation (multiple shades of brown, black, tan, pink, red, white, or blue), "
            "D = Diameter (>6 mm, though early melanomas can be smaller), "
            "E = Evolving (any change in size, shape, color, elevation, bleeding, or itching). "
            "Always advise consulting a qualified dermatologist."
        )

    if "grad-cam" in q or "gradcam" in q or "heatmap" in q:
        snippets.append(
            "Verified Grad-CAM Fact: Grad-CAM highlights pixels that most influenced the AI model's prediction "
            "(warm red/yellow = high attention, cool blue = low attention); it is an interpretability aid, not confirmed pathology."
        )

    # Ground against ALL 100 dermatology conditions (65 AI clinical + 7 HAM10000 + 28 clinical reference)
    # including 85+ English & Indian lay synonyms (safed daag, daad, khujli, ghamauri, prickly heat, etc.)
    lookup_query = (message_en or raw_message or "").strip()
    seen_codes = set()
    matched_entries: List[Dict[str, Any]] = []

    if lookup_query:
        try:
            assess_res = assess_user_condition_input(lookup_query, max_results=2, lang="en")
            for m in assess_res.get("matches") or []:
                if float(m.get("match_score") or 0) >= 22.0 and m.get("code") not in seen_codes:
                    seen_codes.add(m["code"])
                    matched_entries.append(m)
        except Exception:
            pass

    if len(matched_entries) < 2 and raw_message:
        try:
            from app.services import disease_catalog_service as _dcs
        except Exception:
            _dcs = None
        for code in find_condition_codes_by_localized_text(raw_message, lang=lang_code, max_results=4):
            if code in seen_codes:
                continue
            info = CLINICAL_CATEGORY_INFO.get(code) or DERM_CATEGORY_INFO.get(code)
            if info:
                prof = get_condition_diagnosis_profile(code, info)
                entry_obj = {
                    "code": code,
                    "name": info.get("name", code),
                    "clinical_group": info.get("clinical_group", "Skin Condition"),
                    "description": info.get("description", ""),
                    "symptoms": info.get("symptoms") or [],
                    "recommended_next_steps": info.get("recommended_next_steps") or [],
                    **prof,
                }
            elif _dcs is not None:
                cat_entry = _dcs.get_condition_by_code(code)
                if not cat_entry:
                    continue
                entry_obj = dict(cat_entry)
            else:
                continue
            seen_codes.add(code)
            matched_entries.append(entry_obj)
            if len(matched_entries) >= 2:
                break

    for entry in matched_entries[:2]:
        code = entry["code"]
        loc_en = get_localized_condition(code, "en")
        simple_name = (loc_en or {}).get("simple_name") or entry.get("name", code)
        desc = (loc_en or {}).get("description") or entry.get("description", "")
        syms = "; ".join(((loc_en or {}).get("symptoms") or entry.get("symptoms") or [])[:4])
        causes = "; ".join((entry.get("possible_causes") or [])[:3])
        dx_methods = "; ".join((entry.get("diagnostic_methods_used_by_doctors") or [])[:3])
        diffs = "; ".join((entry.get("differential_diagnoses") or [])[:4])
        sites = entry.get("common_body_sites") or ""
        contagious = entry.get("contagious_status") or ""
        care = "; ".join((entry.get("self_care_and_prevention") or [])[:3])
        urgent = "; ".join((entry.get("when_to_seek_urgent_care") or [])[:2])
        steps = "; ".join(((loc_en or {}).get("recommended_next_steps") or entry.get("recommended_next_steps") or [])[:2])
        icd_list = entry.get("icd10_codes") or []
        urg_lvl = entry.get("urgency") or ""

        parts = [f"Verified Condition — {simple_name} ({entry.get('clinical_group', 'Skin Condition')}): {desc}"]
        if icd_list:
            parts.append(f"ICD-10-CM: {', '.join(str(x) for x in icd_list[:4])}.")
        if urg_lvl:
            parts.append(f"Urgency: {urg_lvl}.")
        if syms:
            parts.append(f"Common Symptoms: {syms}.")
        if causes:
            parts.append(f"Possible Causes: {causes}.")
        if dx_methods:
            parts.append(f"How Doctors Confirm: {dx_methods}.")
        if sites:
            parts.append(f"Typical Body Sites: {sites}")
        if contagious:
            parts.append(f"Contagiousness: {contagious}")
        if diffs:
            parts.append(f"Differential Diagnoses: {diffs}.")
        if care:
            parts.append(f"Self-Care & Prevention: {care}.")
        if urgent:
            parts.append(f"Urgent Warning Signs: {urgent}.")
        if steps:
            parts.append(f"Recommended Next Steps: {steps}")
        snippets.append(" ".join(parts))

    # Expanded 600–1,000+ skin disease monograph lookup for Chitti encyclopedic recall
    if lookup_query:
        try:
            from app.services import disease_catalog_service

            _generic_tokens = {
                "skin", "rash", "patch", "spots", "lesion", "disease", "syndrome",
                "chronic", "acute", "other", "unspecified", "infection", "disorder",
                "condition", "inflammation", "inflammatory", "dermatosis", "cutaneous",
            }
            q_low_cat = lookup_query.lower()
            q_up_cat = lookup_query.upper()
            q_tokens_cat = set(re.findall(r"[a-z0-9]{4,}", q_low_cat))
            cat_query = raw_message if (raw_message and any(ord(ch) > 127 for ch in raw_message)) else lookup_query
            cat_res = disease_catalog_service.search_conditions(cat_query, limit=2, lang=lang_code)
            if (not (cat_res or {}).get("items")) and cat_query != lookup_query:
                cat_res = disease_catalog_service.search_conditions(lookup_query, limit=2, lang=lang_code)
            cat_emitted = 0
            for item in (cat_res or {}).get("items") or []:
                c_code = str(item.get("code") or "").strip().lower()
                if not c_code or c_code in seen_codes:
                    continue
                c_name = str(item.get("name") or c_code)
                c_short = str(item.get("short_name") or c_name)
                c_icds = [str(x).upper() for x in (item.get("icd10_codes") or [])]
                c_syns = [str(x).lower() for x in (item.get("synonyms") or [])]
                name_tokens = {
                    t for t in re.findall(r"[a-z0-9]{5,}", f"{c_name} {c_short}".lower())
                    if t not in _generic_tokens
                }
                strong = (
                    (len(c_short) >= 4 and c_short.lower() in q_low_cat)
                    or (len(c_name) >= 5 and c_name.lower() in q_low_cat)
                    or any(len(s) >= 4 and s in q_low_cat for s in c_syns)
                    or any(len(icd) >= 3 and re.search(rf"\b{re.escape(icd)}\b", q_up_cat) for icd in c_icds)
                    or bool(name_tokens & q_tokens_cat)
                )
                if not strong:
                    continue
                seen_codes.add(c_code)
                dx_str = "; ".join((item.get("diagnostic_methods_used_by_doctors") or [])[:3])
                diff_str = "; ".join((item.get("differential_diagnoses") or [])[:4])
                urg_str = "; ".join((item.get("when_to_seek_urgent_care") or [])[:3])
                mono_lines = [
                    f"Dermatology Monograph — {c_name}"
                    + (f" (ICD-10-CM: {', '.join(c_icds[:4])})" if c_icds else ""),
                    f"Clinical Group: {item.get('clinical_group', 'Dermatological Condition')} | Urgency: {item.get('urgency', 'routine')}",
                ]
                if item.get("description"):
                    mono_lines.append(f"Summary: {str(item['description'])[:360]}")
                if dx_str:
                    mono_lines.append(f"Diagnostic Methods Used by Doctors: {dx_str}")
                if diff_str:
                    mono_lines.append(f"Differential Diagnoses: {diff_str}")
                if urg_str:
                    mono_lines.append(f"Urgent Red Flags: {urg_str}")
                snippets.append(" | ".join(mono_lines))
                cat_emitted += 1
                if cat_emitted >= 2:
                    break
        except Exception:
            pass

    return "\n".join(snippets)


def _get_custom_memories(db: Session) -> List[str]:
    try:
        items = (
            db.query(BotKnowledgeItem)
            .order_by(BotKnowledgeItem.created_at.desc(), BotKnowledgeItem.id.desc())
            .limit(20)
            .all()
        )
        return [f"{it.topic}: {it.instruction}" for it in items]
    except Exception:
        return []


def _auto_learn_from_message(db: Session, message: str) -> Optional[str]:
    """
    Lightweight self-learning memory: automatically detects when a user shares a
    personal skin preference, allergy, name, or explicit teaching instruction
    ('remember that...', 'learn that...', 'my skin is...', 'i am allergic to...')
    and persists it to BotKnowledgeItem so the AI remembers it in future chats.
    """
    clean = (message or "").strip()
    if len(clean) < 8 or len(clean) > 320:
        return None
    low = clean.lower()
    patterns = [
        (r"^(?:please\s+)?(?:remember|learn|note|save)\s+(?:that\s+)?(.+)$", "User Taught Fact"),
        (r"\b(?:my skin (?:type )?is|i have (?:oily|dry|sensitive|combination|acne-prone) skin)\b.*", "Skin Profile"),
        (r"\b(?:i am allergic to|i'm allergic to|allergy to)\b.*", "Allergy Note"),
        (r"\b(?:my name is|call me)\s+([a-zA-Z][a-zA-Z0-9 _.-]{1,32})", "User Preference"),
    ]
    learned_topic = None
    learned_fact = None
    for pat, topic in patterns:
        m = re.search(pat, clean, flags=re.IGNORECASE)
        if m:
            learned_topic = topic
            learned_fact = (m.group(1) if (topic == "User Taught Fact" and m.lastindex) else m.group(0)).strip(" .!")
            break
    if not learned_fact or len(learned_fact) < 4:
        return None
    try:
        exists = (
            db.query(BotKnowledgeItem)
            .filter(BotKnowledgeItem.instruction == learned_fact)
            .first()
        )
        if exists is None:
            db.add(BotKnowledgeItem(topic=learned_topic or "Learned Memory", instruction=learned_fact))
            db.commit()
        return f"{learned_topic}: {learned_fact}"
    except Exception:
        db.rollback()
        return None


def get_bot_status(db: Session) -> Dict[str, Any]:
    metrics_path = BOT_DIR / "training_metrics.json"
    metrics = {}
    if metrics_path.exists():
        try:
            metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
        except Exception:
            metrics = {}
    memory_count = 0
    try:
        memory_count = db.query(BotKnowledgeItem).count()
    except Exception:
        memory_count = 0

    bot_enabled = settings.is_personal_bot_enabled()
    translator_enabled = settings.is_offline_translator_enabled()
    return {
        "local_llm_trained": personal_bot_engine.artifacts_exist,
        "local_llm_enabled": bot_enabled,
        "local_llm_loaded": personal_bot_engine.is_loaded,
        "offline_translator_enabled": translator_enabled,
        "cloud_llm_configured": bool(_read_llm_api_key()),
        "bot_version": metrics.get("bot_version", "dermascan_personal_bot_offline_v2.0"),
        "base_model": metrics.get("base_model", "Qwen/Qwen2.5-1.5B-Instruct"),
        "trained_at": metrics.get("trained_at"),
        "num_training_examples": metrics.get("num_training_examples", 0),
        "custom_memories_count": memory_count,
        "web_search_enabled": bool(settings.ENABLE_WEB_SEARCH),
        "web_search_providers": get_active_web_providers() if settings.ENABLE_WEB_SEARCH else [],
    }


_DEPRECATED_GEMINI_MODELS = {
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
    "gemini-2.0-flash-lite",
}
_DEFAULT_GEMINI_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
)
_MODEL_COOLDOWN_LOCK = threading.Lock()
_MODEL_COOLDOWN_UNTIL: Dict[str, float] = {}
_NO_THINKING_MODELS: set[str] = set()
_LAST_WORKING_MODEL: Optional[str] = None
_ASSISTANT_HTTP_CLIENT: Optional[Any] = None


def _get_assistant_http_client():
    """Shared keep-alive httpx.Client to avoid TLS handshake latency on every chat turn."""
    global _ASSISTANT_HTTP_CLIENT
    import httpx

    with _MODEL_COOLDOWN_LOCK:
        if _ASSISTANT_HTTP_CLIENT is None or _ASSISTANT_HTTP_CLIENT.is_closed:
            _ASSISTANT_HTTP_CLIENT = httpx.Client(
                limits=httpx.Limits(max_connections=12, max_keepalive_connections=6)
            )
        return _ASSISTANT_HTTP_CLIENT


def _mark_model_cooldown(model: str, seconds: float = 45.0) -> None:
    if not model:
        return
    with _MODEL_COOLDOWN_LOCK:
        _MODEL_COOLDOWN_UNTIL[model] = time.monotonic() + seconds


def _clear_model_cooldown(model: str) -> None:
    global _LAST_WORKING_MODEL
    if not model:
        return
    with _MODEL_COOLDOWN_LOCK:
        _MODEL_COOLDOWN_UNTIL.pop(model, None)
        _LAST_WORKING_MODEL = model


def _order_gemini_models(preferred: Optional[str]) -> List[str]:
    ordered: List[str] = []
    with _MODEL_COOLDOWN_LOCK:
        last_ok = _LAST_WORKING_MODEL
    for m in (last_ok, preferred, *_DEFAULT_GEMINI_MODELS):
        if m and m not in _DEPRECATED_GEMINI_MODELS and m not in ordered:
            ordered.append(m)
    if not ordered:
        ordered = list(_DEFAULT_GEMINI_MODELS)
    now = time.monotonic()
    with _MODEL_COOLDOWN_LOCK:
        healthy = [m for m in ordered if _MODEL_COOLDOWN_UNTIL.get(m, 0.0) <= now]
        cooled = sorted(
            [m for m in ordered if _MODEL_COOLDOWN_UNTIL.get(m, 0.0) > now],
            key=lambda m: _MODEL_COOLDOWN_UNTIL.get(m, 0.0),
        )
    return healthy + cooled


def _extract_gemini_text_and_reason(data: Dict[str, Any]) -> Tuple[str, str]:
    """Extract concatenated non-thought text parts and finishReason from a Gemini response."""
    candidates = data.get("candidates") or []
    if not candidates or not isinstance(candidates[0], dict):
        return ("", "")
    cand = candidates[0]
    finish_reason = str(cand.get("finishReason") or "")
    parts = (cand.get("content") or {}).get("parts") or []
    chunks = [
        str(p.get("text"))
        for p in parts
        if isinstance(p, dict) and not p.get("thought") and p.get("text")
    ]
    return ("".join(chunks).strip(), finish_reason)


def _attachment_prompt_note(att: ChatAttachment) -> str:
    base = (
        f"The user attached a file named '{att.name}' ({att.kind}) to this message. "
        "Base your answer on the actual contents of that file and answer the user's question about it directly. "
        "Quote or summarize only what is really in the file; never invent content that is not there. "
        "If part of the file is unreadable or unclear, say so plainly instead of guessing. "
    )
    if att.kind == "image":
        base += (
            "If the photo shows skin, hair, or nails, describe only what is visibly there in simple words, give general "
            "educational information and sensible next steps, and be clear that a photo cannot confirm a diagnosis and a "
            "dermatologist should check anything worrying. Do not frighten the user; if the skin looks unremarkable say so. "
            "If it is not a skin photo, just answer the question about what the image shows."
        )
    return base


def _extract_gemini_grounding_sources(data: Dict[str, Any]) -> List[Dict[str, str]]:
    """Extract verifiable web citation chunks if Gemini native Google Search grounding is enabled."""
    candidates = data.get("candidates") or []
    if not candidates or not isinstance(candidates[0], dict):
        return []
    gm = candidates[0].get("groundingMetadata") or {}
    out: List[Dict[str, str]] = []
    seen: set[str] = set()
    for chunk in gm.get("groundingChunks") or []:
        web = (chunk or {}).get("web") or {}
        url = str(web.get("uri") or "").strip()
        title = str(web.get("title") or "").strip()
        if not url.startswith(("https://", "http://")) or url in seen:
            continue
        seen.add(url)
        out.append(
            {
                "title": (title or url)[:180],
                "url": url,
                "source": "Google Search",
                "published": "Live Web",
                "snippet": "",
            }
        )
    return out[:6]


def _call_optional_cloud_llm(
    message: str,
    context_str: str,
    custom_memories: List[str],
    history: List[Dict[str, str]],
    language: str = "en",
    attachment: Optional[ChatAttachment] = None,
    web_context: str = "",
    native_search: bool = False,
    native_sources_out: Optional[List[Dict[str, str]]] = None,
) -> Optional[str]:
    """Call online Gemini / OpenAI-compatible LLM via HTTPS when LLM_API_KEY is configured."""
    api_key = _read_llm_api_key()
    if not api_key:
        return None

    import base64

    import httpx

    lang_code = normalize_lang(language)
    lang_meta = SUPPORTED_LANGUAGE_META[lang_code]
    today_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    sys_parts = [
        SYSTEM_PROMPT,
        f"Current Date: Today is {today_iso} (UTC). Always keep answers accurate and up to date as of this date.",
        "Conversational Style (Gemini-like Interactive Experience): "
        "Be warm, calm, reassuring, and genuinely interactive — never robotic or repetitive. "
        "Answer the user's exact question directly using clean Markdown formatting (short paragraphs, crisp bullet points, bold key terms). "
        "Always finish your complete answer (every requested item, section, or sentence) before ending; never stop mid-sentence or mid-list. "
        "Remember earlier messages in the conversation and connect your answer naturally to any referenced scan context. "
        "At the end of your reply, offer 1–2 short, natural follow-up questions the user can ask next to explore further.",
        "When comparing similar-looking skin concerns (such as dry skin vs. acne vs. eczema), clearly explain the key visual differences so the user is never confused or alarmed.",
        (
            f"CRITICAL 14-LANGUAGE NATIVE-SCRIPT RULE: Write your ENTIRE reply (every heading, bullet point, explanation, "
            f"clinical detail, and follow-up question) 100% in {lang_meta['name']} ({lang_meta['native']}, {lang_meta['script']} script) "
            f"with ZERO untranslated English sentences. Keep Latin/English characters ONLY for URLs, code snippets, or ICD-10-CM codes (e.g., L52) when strictly needed."
            if lang_code != "en"
            else "Respond naturally and directly to the user's exact input in clear, simple English."
        ),
        "Never give generic canned boilerplate; tailor your answer specifically to what the user asked and any referenced scan context.",
    ]
    if attachment is not None:
        sys_parts.append(_attachment_prompt_note(attachment))
    if web_context:
        sys_parts.append(web_context)
    if custom_memories:
        sys_parts.append("Personal user-taught memories:\n" + "\n".join(f"- {m}" for m in custom_memories))
    if context_str:
        sys_parts.append("Referenced DermaScan AI scan & dermatology context:\n" + context_str)
    full_system = "\n\n".join(sys_parts)

    # Text documents are simply placed in front of the question; images/PDFs are sent as inline data.
    user_text = message
    if attachment is not None and attachment.kind == "text":
        note = " (only the first part of the file is shown)" if attachment.truncated else ""
        user_text = (
            f"[Attached document: {attachment.name}{note}]\n"
            f"-----\n{attachment.text}\n-----\n\nUser question: {message}"
        )

    try:
        if settings.LLM_API_BASE_URL:
            url = settings.LLM_API_BASE_URL.rstrip("/") + "/chat/completions"
            msgs = [{"role": "system", "content": full_system}]
            trimmed_hist: List[Dict[str, str]] = []
            for h in history[-6:]:
                if h.get("role") in {"user", "assistant"} and h.get("content"):
                    trimmed_hist.append({"role": h["role"], "content": str(h["content"]).strip()[:3000]})
            while trimmed_hist and sum(len(x["content"]) for x in trimmed_hist) > 12000:
                trimmed_hist.pop(0)
            msgs.extend(trimmed_hist)
            if attachment is not None and attachment.kind == "image" and attachment.data:
                b64 = base64.b64encode(attachment.data).decode("ascii")
                msgs.append(
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": user_text},
                            {"type": "image_url", "image_url": {"url": f"data:{attachment.mime};base64,{b64}"}},
                        ],
                    }
                )
            else:
                msgs.append({"role": "user", "content": user_text})
            resp = httpx.post(
                url,
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
                json={
                    "model": settings.LLM_MODEL_NAME or "gpt-4o-mini",
                    "messages": msgs,
                    "temperature": 0.5,
                    "max_tokens": 4096,
                },
                timeout=httpx.Timeout(25.0, connect=5.0),
            )
            if resp.status_code < 400:
                data = resp.json()
                return data["choices"][0]["message"]["content"].strip()
            logger.warning("OpenAI-compatible LLM HTTP %s: %s", resp.status_code, resp.text[:160])
            return None

        recent_turns: List[Dict[str, Any]] = []
        for h in history[-6:]:
            role = "model" if h.get("role") == "assistant" else "user"
            txt = (h.get("content") or "").strip()[:3000]
            if txt:
                recent_turns.append({"role": role, "parts": [{"text": txt}]})
        while recent_turns and sum(len(t["parts"][0]["text"]) for t in recent_turns) > 12000:
            recent_turns.pop(0)

        contents = list(recent_turns)
        if attachment is not None and attachment.kind in {"image", "pdf"} and attachment.data:
            # Drop a trailing duplicate of this very question, then send it together with the file.
            if contents and contents[-1]["role"] == "user" and contents[-1]["parts"][0]["text"] == message.strip():
                contents.pop()
            contents.append(
                {
                    "role": "user",
                    "parts": [
                        {
                            "inline_data": {
                                "mime_type": attachment.mime,
                                "data": base64.b64encode(attachment.data).decode("ascii"),
                            }
                        },
                        {"text": user_text},
                    ],
                }
            )
        else:
            if contents and contents[-1]["role"] == "user" and contents[-1]["parts"][0]["text"] == message.strip():
                contents.pop()
            contents.append({"role": "user", "parts": [{"text": user_text}]})

        base_gen_cfg: Dict[str, Any] = {
            "temperature": 0.45,
            "maxOutputTokens": 4096,
        }
        models_to_try = _order_gemini_models(settings.LLM_MODEL_NAME)
        total_budget = 44.0 if attachment is not None else 36.0
        deadline = time.monotonic() + total_budget

        client = _get_assistant_http_client()
        for model in models_to_try:
            remaining = deadline - time.monotonic()
            if remaining <= 2.0:
                break

            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            read_limit = (14.0 if "lite" in model else 18.0) + (8.0 if attachment is not None else 0.0)
            req_timeout = httpx.Timeout(min(read_limit, remaining), connect=min(4.0, remaining))
            with _MODEL_COOLDOWN_LOCK:
                skip_thinking = model in _NO_THINKING_MODELS
            gen_cfg = dict(base_gen_cfg)
            if not skip_thinking:
                gen_cfg["thinkingConfig"] = {"thinkingLevel": "low"}
            active_payload = {
                "system_instruction": {"parts": [{"text": full_system}]},
                "contents": contents,
                "generationConfig": gen_cfg,
            }
            if native_search:
                active_payload["tools"] = [{"google_search": {}}]

            try:
                resp = client.post(url, json=active_payload, timeout=req_timeout)
                # Gracefully retry without native google_search if the key's tier rejects it (400/429)
                if resp.status_code in {400, 429} and "tools" in active_payload:
                    remaining = deadline - time.monotonic()
                    if remaining > 2.0:
                        no_tool_payload = {k: v for k, v in active_payload.items() if k != "tools"}
                        active_payload = no_tool_payload
                        resp = client.post(
                            url,
                            json=active_payload,
                            timeout=httpx.Timeout(min(read_limit, remaining), connect=min(4.0, remaining)),
                        )
                if (
                    resp.status_code == 400
                    and "thinking" in resp.text.lower()
                    and "thinkingConfig" in active_payload["generationConfig"]
                ):
                    with _MODEL_COOLDOWN_LOCK:
                        _NO_THINKING_MODELS.add(model)
                    remaining = deadline - time.monotonic()
                    if remaining <= 2.0:
                        break
                    active_payload = {
                        "system_instruction": {"parts": [{"text": full_system}]},
                        "contents": contents,
                        "generationConfig": dict(base_gen_cfg),
                    }
                    resp = client.post(
                        url,
                        json=active_payload,
                        timeout=httpx.Timeout(min(read_limit, remaining), connect=min(4.0, remaining)),
                    )

                if resp.status_code == 404:
                    _mark_model_cooldown(model, 600.0)
                    logger.warning("Gemini assistant %s HTTP 404 (cooled 600s)", model)
                    continue
                if resp.status_code in {429, 503}:
                    _mark_model_cooldown(model, 45.0)
                    logger.warning("Gemini assistant %s HTTP %s: %s", model, resp.status_code, resp.text[:160])
                    continue
                if resp.status_code >= 400:
                    logger.warning("Gemini assistant %s HTTP %s: %s", model, resp.status_code, resp.text[:160])
                    continue

                resp_json = resp.json()
                txt, finish_reason = _extract_gemini_text_and_reason(resp_json)
                if not txt:
                    continue
                if native_sources_out is not None and native_search:
                    native_sources_out.extend(_extract_gemini_grounding_sources(resp_json))

                if finish_reason == "MAX_TOKENS" and (deadline - time.monotonic()) > 6.0:
                    try:
                        cont_remaining = deadline - time.monotonic()
                        cont_contents = contents + [
                            {"role": "model", "parts": [{"text": txt}]},
                            {
                                "role": "user",
                                "parts": [
                                    {
                                        "text": (
                                            "Continue directly from the exact word or item where you stopped "
                                            "without repeating anything already written."
                                        )
                                    }
                                ],
                            },
                        ]
                        cont_payload = {
                            "system_instruction": {"parts": [{"text": full_system}]},
                            "contents": cont_contents,
                            "generationConfig": active_payload["generationConfig"],
                        }
                        cont_resp = client.post(
                            url,
                            json=cont_payload,
                            timeout=httpx.Timeout(min(14.0, cont_remaining), connect=min(4.0, cont_remaining)),
                        )
                        if cont_resp.status_code < 400:
                            cont_txt, _ = _extract_gemini_text_and_reason(cont_resp.json())
                            if cont_txt:
                                cont_stripped = cont_txt.lstrip()
                                if txt.endswith(("\n", " ", "-", "*")):
                                    sep = ""
                                elif cont_stripped.startswith(("#", "-", "*", "•")) or re.match(r"^\d+[\.\)]", cont_stripped):
                                    sep = "\n"
                                else:
                                    sep = " "
                                txt = (txt + sep + cont_txt).strip()
                    except Exception as cont_exc:
                        logger.warning("Gemini assistant %s continuation failed: %s", model, cont_exc)

                _clear_model_cooldown(model)
                return txt
            except Exception as exc:
                _mark_model_cooldown(model, 45.0)
                logger.warning("Gemini assistant %s call failed: %s", model, exc)
                continue
        return None
    except Exception as exc:
        logger.warning("Cloud LLM call failed: %s", exc)
        return None


def transcribe_audio_with_gemini(audio_bytes: bytes, mime_type: str, language: str = "en") -> str:
    """
    Transcribe short user voice recordings verbatim in memory using Gemini Flash models.
    Zero disk storage, zero extra dependencies. Raises ValueError with a user-friendly
    message if the transcription service is unconfigured or temporarily unreachable.
    """
    api_key = _read_llm_api_key()
    if not api_key:
        raise ValueError("Voice transcription service is not configured on this server yet.")
    if not audio_bytes:
        raise ValueError("The recorded audio was empty. Please try speaking again.")

    import base64

    import httpx

    lang_code = normalize_lang(language)
    lang_meta = SUPPORTED_LANGUAGE_META[lang_code]
    b64_audio = base64.b64encode(audio_bytes).decode("ascii")
    prompt_text = (
        f"Transcribe the user's spoken audio verbatim in its spoken language "
        f"(likely {lang_meta['name']} / {lang_meta['native']} or English). "
        "Return ONLY the spoken transcript text with proper punctuation, no quotes or commentary. "
        "If the audio is silent or unintelligible, return an empty string."
    )
    base_gen_cfg: Dict[str, Any] = {
        "temperature": 0.1,
        "maxOutputTokens": 512,
        "thinkingConfig": {"thinkingLevel": "low"},
    }
    contents = [
        {
            "role": "user",
            "parts": [
                {"inline_data": {"mime_type": mime_type, "data": b64_audio}},
                {"text": prompt_text},
            ],
        }
    ]
    payload = {"contents": contents, "generationConfig": base_gen_cfg}
    models_to_try = _order_gemini_models(settings.LLM_MODEL_NAME)
    deadline = time.monotonic() + 24.0
    last_err: Optional[str] = None

    with httpx.Client(limits=httpx.Limits(max_connections=4, max_keepalive_connections=2)) as client:
        for model in models_to_try:
            remaining = deadline - time.monotonic()
            if remaining <= 2.0:
                break
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            req_timeout = httpx.Timeout(min(14.0, remaining), connect=min(4.0, remaining))
            try:
                resp = client.post(url, json=payload, timeout=req_timeout)
                if (
                    resp.status_code == 400
                    and "thinking" in resp.text.lower()
                    and "thinkingConfig" in payload["generationConfig"]
                ):
                    remaining = deadline - time.monotonic()
                    if remaining <= 2.0:
                        break
                    fallback_cfg = dict(base_gen_cfg)
                    fallback_cfg.pop("thinkingConfig", None)
                    resp = client.post(
                        url,
                        json={"contents": contents, "generationConfig": fallback_cfg},
                        timeout=httpx.Timeout(min(14.0, remaining), connect=min(4.0, remaining)),
                    )
                if resp.status_code in {429, 503}:
                    _mark_model_cooldown(model, 45.0)
                    last_err = f"HTTP {resp.status_code}"
                    continue
                if resp.status_code >= 400:
                    last_err = f"HTTP {resp.status_code}"
                    logger.warning("Gemini transcribe %s HTTP %s: %s", model, resp.status_code, resp.text[:160])
                    continue
                txt, _ = _extract_gemini_text_and_reason(resp.json())
                _clear_model_cooldown(model)
                cleaned = txt.strip().strip('"').strip("'")
                return cleaned
            except Exception as exc:
                _mark_model_cooldown(model, 45.0)
                last_err = str(exc)
                logger.warning("Gemini transcribe %s failed: %s", model, exc)
                continue

    raise ValueError(
        f"Voice transcription is temporarily unavailable ({last_err or 'timeout'}). Please try again or type your question."
    )


def _safety_prescription_refusal(message: str, language: str = "en") -> Optional[str]:
    q = message.lower().strip()
    if any(w in q for w in _PRESCRIPTION_PATTERNS):
        lang_code = normalize_lang(language)
        if lang_code != "en":
            ui = get_localized_ui(lang_code)
            if ui.get("safety_prescription_refusal"):
                return ui["safety_prescription_refusal"]
        return (
            "I cannot recommend prescription medications, dosages, or medical treatments, and "
            "DermaScan AI cannot provide a definitive medical diagnosis.\n\n"
            "**Recommended Next Steps:**\n"
            "• Schedule an appointment with a board-certified dermatologist or primary care clinician for an in-person evaluation.\n"
            "• Bring clear photos showing how the skin area has changed over time, along with any symptoms (itching, pain, bleeding, fever, or spread).\n"
            "• Avoid applying unprescribed steroid creams, harsh acids, or attempting home removal."
        )
    return None


def _extract_recent_topic(
    history: Optional[List[Dict[str, str]]],
    record: Optional[AnalysisRecord],
) -> Optional[Dict[str, Any]]:
    """Infer the most recently discussed skin condition from chat history or active scan."""
    if history:
        recent_text = " ".join(
            (h.get("content") or "") for h in history[-6:] if h.get("content")
        ).lower()
        for code, info in CLINICAL_CATEGORY_INFO.items():
            short_l = info["short_name"].lower()
            code_sp = code.replace("_", " ").lower()
            if (len(short_l) >= 4 and re.search(rf"\b{re.escape(short_l)}\b", recent_text)) or (
                len(code_sp) >= 4 and re.search(rf"\b{re.escape(code_sp)}\b", recent_text)
            ):
                return {"code": code, "info": info}
    if record is not None and record.predicted_category not in {"normal_skin", "inconclusive"}:
        mode = "clinical" if (record.model_version and "clinical" in record.model_version.lower()) else "dermoscopic"
        return {
            "code": record.predicted_category,
            "info": lookup_category_info(record.predicted_category, mode=mode),
        }
    return None


def _build_dynamic_followups(topic_name: Optional[str], fallback_prompts: List[str]) -> List[str]:
    if topic_name:
        return [
            f"What gentle home care helps soothe {topic_name}?",
            f"Is {topic_name} contagious or can it spread?",
            f"When should I see a dermatologist urgently for {topic_name}?",
            f"What everyday triggers or habits make {topic_name} worse?",
        ]
    return fallback_prompts


_CONTAGIOUS_CODES = {
    "tinea_ringworm", "tinea_versicolor", "scabies", "warts", "impetigo",
    "molluscum_contagiosum", "cold_sores", "shingles", "chickenpox_viral_exanthem",
    "nail_fungus",
}


def _offline_fallback_reply(
    message: str,
    record: Optional[AnalysisRecord],
    custom_memories: List[str],
    history: Optional[List[Dict[str, str]]] = None,
) -> str:
    """Interactive Gemini-style conversational fallback with multi-turn memory, 65+7 conditions, skincare & follow-ups."""
    reply, _ = _offline_fallback_reply_with_topic(message, record, custom_memories, history=history)
    return reply


def _offline_fallback_reply_with_topic(
    message: str,
    record: Optional[AnalysisRecord],
    custom_memories: List[str],
    history: Optional[List[Dict[str, str]]] = None,
) -> tuple[str, Optional[str]]:
    """Internal implementation returning both the interactive reply and detected condition topic."""
    q = message.lower().strip()
    recent_topic = _extract_recent_topic(history, record)
    recent_name = recent_topic["info"]["short_name"] if recent_topic else None

    # 1. Explain referenced analysis result in plain language
    if record is not None and any(
        w in q for w in ["result", "my scan", "analysis", "explain", "latest", "confidence", "what does mine", "score"]
    ):
        mode = "clinical" if (record.model_version and "clinical" in record.model_version.lower()) else "dermoscopic"
        info = lookup_category_info(record.predicted_category, mode=mode)
        sorted_preds = sorted(record.prediction_details, key=lambda d: d.probability, reverse=True)[:3]
        top3_lines = "\n".join(
            f"  {i}. **{lookup_category_info(p.category, mode=mode).get('name', p.category)} (`{p.category.upper()}`)** — {p.probability * 100:.2f}%"
            for i, p in enumerate(sorted_preds, start=1)
        )
        syms = info.get("symptoms") or []
        steps = info.get("recommended_next_steps") or []
        sym_block = ("\n\n**What to Watch For:**\n" + "\n".join(f"• {s}" for s in syms[:3])) if syms else ""
        step_block = ("\n\n**Practical Next Steps:**\n" + "\n".join(f"• {s}" for s in steps[:3])) if steps else ""
        reply = (
            f"### Plain-Language Walkthrough of Analysis #{record.id}\n\n"
            f"• **Top AI Match:** **{info.get('name', record.predicted_category)} (`{record.predicted_category.upper()}`)** "
            f"(*{info.get('clinical_group', 'Category')}*)\n"
            f"• **Model Confidence:** **{record.confidence_score * 100:.2f}%** — this is a screening estimate, **not** a confirmed medical diagnosis.\n\n"
            f"**In simple words:** {info.get('description', '')}\n\n"
            f"**Top-3 Possibilities Checked:**\n{top3_lines}"
            f"{sym_block}{step_block}\n\n"
            f"**Next:** Would you like to know gentle home-care tips, whether this can spread, or what signs mean you should see a dermatologist soon?"
        )
        return reply, info.get("short_name")

    # 2. Grad-CAM explanation
    if any(w in q for w in ["grad-cam", "gradcam", "heatmap", "red area", "warm color"]):
        return (
            "### How to Read Your Grad-CAM Attention Summary\n\n"
            "**Grad-CAM** shows which skin region influenced the AI model the most:\n"
            "• **High-attention zone:** The spot or texture pattern the AI focused on.\n"
            "• **Zero-retention privacy:** Your raw photo is never stored — only the spatial focus summary is kept in your private report.\n\n"
            "Would you like me to walk through your latest scan probabilities or explain how to take the clearest follow-up photo?",
            recent_name,
        )

    # 3. ABCDE / Dermatologist / Urgent warning signs
    if any(w in q for w in ["abcde", "when should i see", "dermatologist", "warning sign", "urgent", "doctor", "serious", "cancer"]):
        topic_prefix = f"For **{recent_name}** (or any skin spot), here are the key signs to see a dermatologist promptly:\n\n" if recent_name else ""
        return (
            "### When to Consult a Dermatologist (ABCDE & Urgent Signs)\n\n"
            f"{topic_prefix}"
            "• **A — Asymmetry:** One half of a spot does not match the other.\n"
            "• **B — Border:** Irregular, ragged, notched, or blurred edges.\n"
            "• **C — Color:** Multiple shades (brown, black, tan, pink, red, white, or blue).\n"
            "• **D — Diameter:** Larger than 6 mm (about a pencil eraser), though early spots can be smaller.\n"
            "• **E — Evolving:** Any change in size, shape, color, elevation, itching, crusting, or bleeding.\n\n"
            "**Also seek prompt care if you notice:** rapidly spreading redness, warmth/swelling, pus, fever, severe pain, or a sore that won't heal after 3–4 weeks.\n\n"
            "How long have you noticed this skin change, and is it itchy, painful, or growing?",
            recent_name,
        )

    # 4. Contagious / spreading follow-up (uses conversation memory!)
    if any(w in q for w in ["contagious", "spread", "catch it", "pass it", "infect others", "touching"]):
        if recent_topic:
            code = recent_topic["code"]
            name = recent_topic["info"]["name"]
            if code in _CONTAGIOUS_CODES:
                return (
                    f"### Can {name} Spread?\n\n"
                    f"**Yes — {name} can be contagious** through direct skin-to-skin contact or shared items (towels, razors, bedding, or clothing).\n\n"
                    "**Smart Everyday Precautions:**\n"
                    "• Avoid sharing towels, pillowcases, combs, or clothing until a doctor confirms it has cleared.\n"
                    "• Wash hands gently with mild soap after touching the area, and keep the area clean and dry.\n"
                    "• Avoid scratching, which can spread it to nearby skin or cause a secondary infection.\n\n"
                    "Would you like to know what symptoms to monitor or how doctors typically confirm it?",
                    recent_name,
                )
            return (
                f"### Is {name} Contagious?\n\n"
                f"**No — {name} is generally NOT contagious** and cannot be passed to family or friends through normal touch.\n\n"
                "However, scratching or irritation can still make the patch flare up or become inflamed locally, so gentle skincare and avoiding harsh scrubs helps keep it calm.\n\n"
                "Would you like gentle daily care tips or common triggers to avoid for this condition?",
                recent_name,
            )
        return (
            "### Which Skin Conditions Are Contagious?\n\n"
            "• **Usually contagious:** Fungal infections (*ringworm*, *athlete's foot*), *scabies*, *impetigo*, *cold sores*, *warts*, and *molluscum*.\n"
            "• **NOT contagious:** *Eczema*, *psoriasis*, *acne*, *rosacea*, *vitiligo*, *melasma*, *hives*, and *moles*.\n\n"
            "Tell me which condition or symptom you're wondering about and I'll give you specific guidance!",
            None,
        )

    # 5. Home care / soothing / triggers / prevention (context-aware!)
    if any(w in q for w in ["home care", "soothe", "calm", "itch", "itchy", "burning", "redness", "trigger", "prevent", "worse", "routine", "skincare", "sunscreen", "spf", "oily", "dry skin", "glowing", "diet", "food", "water"]):
        if any(w in q for w in ["sunscreen", "spf", "sun", "tan", "uv"]):
            return (
                "### Daily Sun Protection (SPF) Essentials\n\n"
                "• **Broad-Spectrum SPF 30+ (or SPF 50 outdoors):** Protects against both UVA (aging/pigmentation) and UVB (burning) rays.\n"
                "• **How much:** Use the two-finger rule for face and neck, applied 15 minutes before sun exposure.\n"
                "• **Reapply:** Every 2–3 hours when outdoors, sweating, or after swimming.\n"
                "• **For oily or acne-prone skin:** Look for *non-comedogenic*, gel, or fluid sunscreens.\n\n"
                "Are you looking for sunscreen tips for oily/acne-prone skin, dark spots, or sensitive skin?",
                recent_name,
            )
        if any(w in q for w in ["diet", "food", "eat", "water", "sleep", "stress"]):
            return (
                "### How Diet, Hydration & Stress Affect Your Skin\n\n"
                "• **Hydration & Barrier Support:** Drinking steady water and eating omega-3 rich foods (walnuts, flaxseed, fish) helps keep the skin barrier calm.\n"
                "• **Common Flare Triggers:** High-glycemic sugary snacks and excess dairy can aggravate acne in some people, while poor sleep and high stress frequently trigger eczema, psoriasis, and hives flare-ups.\n"
                "• **Gentle Consistency Wins:** Pair balanced nutrition with a fragrance-free cleanser, moisturizer, and daily SPF.\n\n"
                "Are you noticing flare-ups after specific foods, heat/sweat, or stress?",
                recent_name,
            )
        target_label = f" for **{recent_name}**" if recent_name else ""
        return (
            f"### Gentle Daily Skincare & Soothing Tips{target_label}\n\n"
            "• **Cleanse gently:** Use lukewarm water and a mild, fragrance-free cleanser — avoid hot water or harsh physical scrubs.\n"
            "• **Lock in moisture:** Apply a plain, fragrance-free moisturizer (ceramides, glycerin, or colloidal oatmeal) within 3 minutes of bathing.\n"
            "• **Calm itching safely:** A cool, damp compress for 5–10 minutes can soothe itching without damaging the skin barrier.\n"
            "• **Avoid common irritants:** Skip scented soaps, alcohol-heavy toners, unprescribed steroid creams, or popping/picking spots.\n\n"
            "Would you like to check warning signs that mean it's time to see a dermatologist, or talk through what triggers flare-ups?",
            recent_name,
        )

    # 6. Match ANY of the 65 clinical + 7 dermoscopic conditions dynamically (word-boundary safe)
    q_words = set(re.findall(r"[a-z0-9]+", q))
    _STOP_CONDITION_TOKENS = {"skin", "rash", "patch", "spots", "lesion", "disease", "chronic", "acute"}
    matched = []
    for code, info in CLINICAL_CATEGORY_INFO.items():
        name_l = info["name"].lower()
        short_l = info["short_name"].lower()
        code_spaced = code.replace("_", " ").lower()
        name_tokens = [
            tok
            for tok in re.split(r"[\s/()]+", name_l)
            if len(tok) >= 5 and tok not in _STOP_CONDITION_TOKENS
        ]
        if (
            re.search(rf"\b{re.escape(code_spaced)}\b", q)
            or re.search(rf"\b{re.escape(short_l)}\b", q)
            or any(tok in q_words for tok in name_tokens)
        ):
            matched.append((code, info))
    if matched:
        blocks = []
        primary_short = matched[0][1]["short_name"]
        for _, info in matched[:2]:
            syms = "\n".join(f"  - {s}" for s in info.get("symptoms", [])[:3])
            steps = "\n".join(f"  - {s}" for s in info.get("recommended_next_steps", [])[:2])
            blocks.append(
                f"### {info['name']}\n"
                f"*{info['clinical_group']}* — {info['description']}\n\n"
                f"**Common Symptoms:**\n{syms}\n\n"
                f"**Recommended Next Steps:**\n{steps}"
            )
        return (
            "\n\n".join(blocks)
            + f"\n\n*Educational guidance only — consult a qualified dermatologist for diagnosis.*\n\n"
            f"Would you like to know if **{primary_short}** is contagious, gentle home-care tips, or when to see a doctor urgently?",
            primary_short,
        )

    # 6b. Expanded 600–1,000+ skin disease catalog fallback match (strong name / synonym / ICD-10 match)
    try:
        from app.services import disease_catalog_service

        _cat_stops = _STOP_CONDITION_TOKENS | {
            "syndrome", "disorder", "condition", "inflammation", "inflammatory",
            "infection", "other", "unspecified", "cutaneous", "dermatosis",
        }
        q_up = message.upper()
        cat_hits = []
        for item in ((disease_catalog_service.search_conditions(message, limit=2) or {}).get("items") or []):
            c_name = str(item.get("name") or "")
            c_short = str(item.get("short_name") or c_name)
            c_icds = [str(x).upper() for x in (item.get("icd10_codes") or [])]
            c_syns = [str(x).lower() for x in (item.get("synonyms") or [])]
            ntoks = {
                t for t in re.findall(r"[a-z0-9]{5,}", f"{c_name} {c_short}".lower())
                if t not in _cat_stops
            }
            if (
                (len(c_short) >= 4 and c_short.lower() in q)
                or (len(c_name) >= 5 and c_name.lower() in q)
                or any(len(s) >= 4 and s in q for s in c_syns)
                or any(len(icd) >= 3 and re.search(rf"\b{re.escape(icd)}\b", q_up) for icd in c_icds)
                or bool(ntoks & q_words)
            ):
                cat_hits.append(item)
        if cat_hits:
            blocks = []
            primary_short = str(cat_hits[0].get("short_name") or cat_hits[0].get("name") or "")
            for item in cat_hits[:2]:
                icds = [str(x) for x in (item.get("icd10_codes") or [])]
                icd_line = f" | **ICD-10-CM:** `{', '.join(icds[:4])}`" if icds else ""
                dx_lines = "\n".join(f"  - {s}" for s in (item.get("diagnostic_methods_used_by_doctors") or [])[:3])
                diff_line = ", ".join((item.get("differential_diagnoses") or [])[:4])
                urg_lines = "\n".join(f"  - {s}" for s in (item.get("when_to_seek_urgent_care") or [])[:2])
                b = (
                    f"### {item.get('name', primary_short)}\n"
                    f"*{item.get('clinical_group', 'Dermatological Condition')}* | **Urgency:** `{item.get('urgency', 'routine')}`{icd_line}\n\n"
                    f"{item.get('description', '')}"
                )
                if dx_lines:
                    b += f"\n\n**Diagnostic Methods Used by Doctors:**\n{dx_lines}"
                if diff_line:
                    b += f"\n\n**Differential Diagnoses:** {diff_line}"
                if urg_lines:
                    b += f"\n\n**Urgent Red Flags:**\n{urg_lines}"
                blocks.append(b)
            return (
                "\n\n".join(blocks)
                + f"\n\n*Educational guidance only — consult a qualified dermatologist for diagnosis.*\n\n"
                f"Would you like to know gentle care steps or when to see a dermatologist urgently for **{primary_short}**?",
                primary_short,
            )
    except Exception:
        pass

    # 7. Match user-taught custom memories
    for mem in custom_memories:
        topic = mem.split(":", 1)[0].strip().lower()
        if topic and topic in q:
            return f"Based on what you taught me — **{mem}**\n\nAnything else you'd like to explore?", recent_name

    # 8. Safe arithmetic evaluation if user asks a quick math expression
    math_match = re.search(r"(-?\d+(?:\.\d+)?)\s*([+\-*/x×])\s*(-?\d+(?:\.\d+)?)", q)
    if math_match:
        a, op, b = float(math_match.group(1)), math_match.group(2), float(math_match.group(3))
        if op == "+":
            res = a + b
        elif op == "-":
            res = a - b
        elif op in {"*", "x", "×"}:
            res = a * b
        elif op == "/" and b != 0:
            res = a / b
        else:
            res = None
        if res is not None:
            fmt = int(res) if res == int(res) else round(res, 4)
            return f"The result of `{math_match.group(1)} {op} {math_match.group(3)}` is **{fmt}**.", recent_name

    # 9. Natural conversational greetings, gratitude & follow-ups
    if any(w in q for w in ["thank", "thanks", "thx", "awesome", "great", "helpful"]):
        return (
            "You're very welcome! I'm always here whenever you want to check a symptom, understand a scan, or build a gentle skincare routine. What else is on your mind?",
            recent_name,
        )
    if re.search(r"\bhow are you\b|\bhow r u\b|\bhow's it going\b", q):
        return (
            "I'm doing great and ready to help! Tell me what's going on with your skin — for example, where the spot or rash is, how long it's been there, or whether it itches or hurts — and I'll walk through it with you step by step.",
            recent_name,
        )
    if any(w in re.findall(r"[a-z]+", q) for w in ["hi", "hello", "hey", "namaste", "vanakkam", "salam"]):
        return (
            "Hello! I'm **DermaScan Chitti**, your DermaScan AI assistant.\n\n"
            "Think of me as an interactive skin-health guide — you can:\n"
            "• Describe any skin symptom in plain words (e.g., *'red itchy patch on my arm for 1 week'*)\n"
            "• Ask me to explain your latest skin scan in simple everyday language\n"
            "• Ask about daily skincare, sun protection, triggers, or when to see a dermatologist\n\n"
            "What would you like to talk about today?",
            recent_name,
        )

    # 10. Common everyday symptom aliases when condition keyword wasn't exact
    alias_map = [
        (["pimple", "pimples", "blackhead", "whitehead", "breakout", "zits"], "acne"),
        (["ring", "itchy circle", "fungal", "jock itch", "athlete's foot"], "tinea_ringworm"),
        (["white patch", "loss of pigment", "depigmented"], "vitiligo"),
        (["dry itchy skin", "itchy rash", "red itchy patch"], "eczema"),
        (["scaly plaque", "silvery scale", "flaky elbow"], "psoriasis"),
        (["dandruff", "flaky scalp", "greasy scale"], "seborrheic_dermatitis"),
        (["dark neck", "velvety dark"], "acanthosis_nigricans"),
        (["mole", "nevus", "dark spot"], "nev"),
        (["hair fall", "bald patch", "hair loss"], "alopecia_areata"),
        (["hives", "welts", "allergy bump"], "urticaria"),
    ]
    for kws, code in alias_map:
        if any(k in q for k in kws):
            info = lookup_category_info(code, mode="clinical")
            syms = "\n".join(f"  - {s}" for s in (info.get("symptoms") or [])[:3])
            steps = "\n".join(f"  - {s}" for s in (info.get("recommended_next_steps") or [])[:2])
            return (
                f"### {info['name']}\n"
                f"{info.get('description', '')}\n\n"
                f"**Common Symptoms:**\n{syms}\n\n"
                f"**Recommended Next Steps:**\n{steps}\n\n"
                f"*Educational guidance only — consult a qualified dermatologist for diagnosis.*\n\n"
                f"Want to explore gentle home care or whether **{info['short_name']}** can spread?",
                info["short_name"],
            )

    # 11. Interactive clarifying response if user asked a broad or follow-up question
    if recent_topic:
        info = recent_topic["info"]
        return (
            f"Continuing on **{info['name']}**: {info.get('triage_note', info.get('description', ''))}\n\n"
            "To give you the most helpful answer, let me know what you'd like to explore next:\n"
            f"• **Gentle home care & soothing tips** for {info['short_name']}\n"
            f"• **Whether {info['short_name']} is contagious** or triggered by daily habits\n"
            f"• **Warning signs** that mean you should see a dermatologist soon",
            info["short_name"],
        )

    return (
        "I'd love to help with that! To give you a clear, tailored answer, could you share a tiny bit more detail?\n\n"
        "• **What does it look or feel like?** (e.g., *red/itchy*, *dry/flaky*, *dark spot*, *bumps*, or *hair fall*)\n"
        "• **Where is it located & how long has it been there?**\n"
        "• Or pick one of your saved skin scans above and ask **\"Explain my latest scan\"**!",
        None,
    )


def generate_assistant_response(
    message: str,
    db: Session,
    analysis_id: Optional[int] = None,
    history: Optional[List[Dict[str, str]]] = None,
    language: str = "en",
    user_id: Optional[int] = None,
    attachment: Optional[ChatAttachment] = None,
    web_search: bool = True,
) -> Dict[str, Any]:
    lang_code = normalize_lang(language)
    # Translate incoming Indian-language messages to English once (zero-cost if already English/ASCII)
    message_en, effective_lang = offline_translator.translate_to_english(message, ui_lang=lang_code)
    localized_prompts = get_localized_suggested_prompts(effective_lang)
    combined_lower = f"{message} {message_en}".lower()

    record: Optional[AnalysisRecord] = None
    if analysis_id is not None:
        q_rec = (
            db.query(AnalysisRecord)
            .options(joinedload(AnalysisRecord.prediction_details))
            .filter(AnalysisRecord.id == analysis_id)
        )
        if user_id is not None:
            q_rec = q_rec.filter(AnalysisRecord.user_id == user_id)
        record = q_rec.first()
    elif any(
        k in combined_lower
        for k in ["my latest", "latest scan", "latest result", "latest analysis", "latest report", "my result", "my scan", "my analysis", "my report", "my skin", "this photo"]
    ):
        q_rec = db.query(AnalysisRecord).options(joinedload(AnalysisRecord.prediction_details))
        if user_id is not None:
            q_rec = q_rec.filter(AnalysisRecord.user_id == user_id)
        record = q_rec.order_by(AnalysisRecord.analysis_date.desc(), AnalysisRecord.id.desc()).first()

    # 1. Hard medical safety guardrail for prescriptions/dosages (catches ALL 14 languages; never bypassed by web search)
    refusal = _safety_prescription_refusal(combined_lower, language=effective_lang)
    if refusal:
        return {
            "reply": refusal,
            "mode": "safety_guardrail",
            "language": effective_lang,
            "referenced_analysis_id": record.id if record else None,
            "suggested_prompts": localized_prompts,
            "medical_disclaimer": settings.MEDICAL_DISCLAIMER,
            "web_search_used": False,
            "web_search_query": None,
            "sources": [],
        }

    context_parts = []
    if record is not None:
        context_parts.append(_format_analysis_context(record))
    rag_facts = _retrieve_grounded_dermatology_facts(
        message_en=message_en,
        raw_message=message,
        language=effective_lang,
    )
    if rag_facts:
        context_parts.append(rag_facts)
    context_str = "\n\n".join(context_parts)
    # Auto-learn personal preferences / taught facts into persistent BotKnowledgeItem memory
    newly_learned = _auto_learn_from_message(db, message)
    custom_memories = _get_custom_memories(db)
    if newly_learned and newly_learned not in custom_memories:
        custom_memories.insert(0, newly_learned)

    # 1b. Real-time Live Web Search (runs across sanctioned zero-key APIs when query benefits from live info)
    web_payload: Dict[str, Any] = {"query": None, "results": []}
    web_context = ""
    web_sources: List[Dict[str, str]] = []
    web_query: Optional[str] = None
    do_web_search = should_search_web(
        message_en,
        web_search=web_search,
        has_attachment=(attachment is not None),
    )
    if do_web_search:
        try:
            web_payload = search_live_web(message_en)
            web_sources = list(web_payload.get("results") or [])
            web_query = web_payload.get("query") or None
            if web_sources:
                web_context = format_web_results_for_prompt(web_payload)
        except Exception as exc:
            logger.warning("Live web search skipped due to error: %s", exc)

    # 2. Optional online Cloud LLM (Gemini / OpenAI-compatible) if configured
    native_sources: List[Dict[str, str]] = []
    use_native_grounding = bool(
        do_web_search and settings.GEMINI_NATIVE_SEARCH_GROUNDING and not settings.LLM_API_BASE_URL
    )
    cloud_reply = _call_optional_cloud_llm(
        message,
        context_str,
        custom_memories,
        history or [],
        language=effective_lang,
        attachment=attachment,
        web_context=web_context,
        native_search=use_native_grounding,
        native_sources_out=native_sources,
    )
    if native_sources:
        seen_urls = {s.get("url") for s in web_sources}
        for ns in native_sources:
            if ns.get("url") not in seen_urls:
                web_sources.append(ns)
                seen_urls.add(ns.get("url"))

    if cloud_reply:
        if record is not None and f"#{record.id}" not in cloud_reply and any(
            k in combined_lower for k in ["my result", "my scan", "my analysis", "my latest", "latest scan", "latest result", "explain my"]
        ):
            cloud_reply = f"**Analysis #{record.id}:**\n\n{cloud_reply}"
        return {
            "reply": cloud_reply,
            "mode": "llm_api_web" if web_sources else "llm_api",
            "language": effective_lang,
            "referenced_analysis_id": record.id if record else None,
            "suggested_prompts": localized_prompts,
            "medical_disclaimer": settings.MEDICAL_DISCLAIMER,
            "web_search_used": bool(web_sources),
            "web_search_query": web_query if web_sources else None,
            "sources": web_sources,
        }

    # 3. Locally trained Personal Bot LLM (disabled by default in 512 MB production; enabled locally)
    if attachment is not None:
        # The cloud AI could not be reached, and the offline engine cannot read files or photos.
        # Say so honestly rather than answering something unrelated to the attachment.
        return {
            "reply": (
                f"I couldn't read **{attachment.name}** just now because my file-reading AI is busy or offline. "
                "Please try sending it again in a few seconds. Your file was not saved anywhere."
            ),
            "mode": "attachment_unavailable",
            "language": effective_lang,
            "referenced_analysis_id": record.id if record else None,
            "suggested_prompts": localized_prompts,
            "medical_disclaimer": settings.MEDICAL_DISCLAIMER,
            "web_search_used": False,
            "web_search_query": None,
            "sources": [],
        }

    # 3b. If live web search succeeded while Cloud LLM is momentarily busy, still return fresh web findings!
    if web_sources:
        web_fb_en = build_web_fallback_reply(web_query or message_en, web_payload)
        web_fb_reply = (
            offline_translator.translate_markdown(web_fb_en, src_lang="en", tgt_lang=effective_lang)
            if effective_lang != "en"
            else web_fb_en
        )
        return {
            "reply": web_fb_reply,
            "mode": "web_search_fallback",
            "language": effective_lang,
            "referenced_analysis_id": record.id if record else None,
            "suggested_prompts": localized_prompts,
            "medical_disclaimer": settings.MEDICAL_DISCLAIMER,
            "web_search_used": True,
            "web_search_query": web_query,
            "sources": web_sources,
        }

    local_llm_reply = (
        personal_bot_engine.generate(
            message=message,
            analysis_context=context_str,
            custom_memories=custom_memories,
            history=history or [],
            language=effective_lang,
            pretranslated_english_message=message_en,
        )
        if settings.is_personal_bot_enabled()
        else None
    )
    if local_llm_reply:
        if record is not None and f"#{record.id}" not in local_llm_reply and any(
            k in combined_lower for k in ["my result", "my scan", "my analysis", "my latest", "latest scan", "latest result", "explain my"]
        ):
            local_llm_reply = f"**Analysis #{record.id}:**\n\n{local_llm_reply}"
        return {
            "reply": local_llm_reply,
            "mode": "local_personal_llm",
            "language": effective_lang,
            "referenced_analysis_id": record.id if record else None,
            "suggested_prompts": localized_prompts,
            "medical_disclaimer": settings.MEDICAL_DISCLAIMER,
            "web_search_used": False,
            "web_search_query": None,
            "sources": [],
        }

    # 4. Interactive 65-condition + multi-turn conversational fallback (localized in all 14 languages)
    cloud_configured = bool(_read_llm_api_key()) and not os.getenv("PYTEST_CURRENT_TEST")
    fallback_en, detected_topic = _offline_fallback_reply_with_topic(
        message_en, record, custom_memories, history=history or []
    )
    if (
        cloud_configured
        and detected_topic is None
        and fallback_en.startswith("I'd love to help with that! To give you a clear, tailored answer")
    ):
        fallback_en = (
            "The AI server is temporarily busy right now — please send your message again in a few seconds "
            "and I'll give you the complete answer!"
        )
    fallback_reply = (
        offline_translator.translate_markdown(fallback_en, src_lang="en", tgt_lang=effective_lang)
        if effective_lang != "en"
        else fallback_en
    )
    dynamic_prompts = (
        _build_dynamic_followups(detected_topic, localized_prompts)
        if effective_lang == "en"
        else localized_prompts
    )
    return {
        "reply": fallback_reply,
        "mode": "offline_clinical_engine",
        "language": effective_lang,
        "referenced_analysis_id": record.id if record else None,
        "suggested_prompts": dynamic_prompts,
        "medical_disclaimer": settings.MEDICAL_DISCLAIMER,
        "web_search_used": False,
        "web_search_query": None,
        "sources": [],
    }
