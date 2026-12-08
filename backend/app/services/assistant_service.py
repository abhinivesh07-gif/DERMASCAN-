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

import json
import os
import re
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.models.tables import AnalysisRecord, BotKnowledgeItem
from ml.categories import CATEGORY_INFO as DERM_CATEGORY_INFO
from ml.clinical_categories import CLINICAL_CATEGORY_INFO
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
    return (
        f"Analysis #{record.id} (Mode: {mode}, Date: {record.analysis_date.strftime('%Y-%m-%d %H:%M UTC')}): "
        f"Top Predicted Category = {info.get('name', record.predicted_category)} ({record.predicted_category.upper()}), "
        f"Clinical Group = {info.get('clinical_group', 'N/A')}, "
        f"Calibrated Confidence = {record.confidence_score * 100:.2f}%, "
        f"Top-3 = [{top3_str}], "
        f"Image Quality = {record.image_quality_status}"
        + (" (Flagged Unsuitable)" if record.unsuitable_flag else "")
        + (f", Common Symptoms = {syms}" if syms else "")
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

    matched_codes: List[str] = []
    for code, info in CLINICAL_CATEGORY_INFO.items():
        short_l = info["short_name"].lower()
        code_spaced = code.replace("_", " ")
        if (len(short_l) >= 4 and short_l in q) or (len(code_spaced) >= 4 and code_spaced in q):
            matched_codes.append(code)
            if len(matched_codes) >= 2:
                break

    if not matched_codes and raw_message:
        matched_codes = find_condition_codes_by_localized_text(raw_message, lang=lang_code)[:2]
    if not matched_codes:
        matched_codes = find_condition_codes_by_localized_text(message_en, lang="en")[:2]

    for code in matched_codes:
        info = CLINICAL_CATEGORY_INFO.get(code) or DERM_CATEGORY_INFO.get(code)
        if not info:
            continue
        loc_en = get_localized_condition(code, "en")
        simple_name = (loc_en or {}).get("simple_name") or info["name"]
        desc = (loc_en or {}).get("description") or info["description"]
        syms = "; ".join(((loc_en or {}).get("symptoms") or info.get("symptoms") or [])[:3])
        steps = "; ".join(((loc_en or {}).get("recommended_next_steps") or info.get("recommended_next_steps") or [])[:2])
        snippets.append(
            f"Verified Plain-Language Condition — {simple_name} ({info.get('clinical_group', 'Skin Condition')}): "
            f"{desc} Common Symptoms: {syms}. Recommended Next Steps: {steps}"
        )

    return "\n".join(snippets)


def _get_custom_memories(db: Session) -> List[str]:
    try:
        items = (
            db.query(BotKnowledgeItem)
            .order_by(BotKnowledgeItem.created_at.desc(), BotKnowledgeItem.id.desc())
            .limit(15)
            .all()
        )
        return [f"{it.topic}: {it.instruction}" for it in items]
    except Exception:
        return []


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
        "cloud_llm_configured": bool(settings.LLM_API_KEY or os.getenv("GEMINI_API_KEY")),
        "bot_version": metrics.get("bot_version", "dermascan_personal_bot_offline_v2.0"),
        "base_model": metrics.get("base_model", "Qwen/Qwen2.5-1.5B-Instruct"),
        "trained_at": metrics.get("trained_at"),
        "num_training_examples": metrics.get("num_training_examples", 0),
        "custom_memories_count": memory_count,
    }


def _call_optional_cloud_llm(
    message: str,
    context_str: str,
    custom_memories: List[str],
    history: List[Dict[str, str]],
    language: str = "en",
) -> Optional[str]:
    """Call optional online Gemini / OpenAI-compatible API if explicitly configured in .env."""
    api_key = settings.LLM_API_KEY or os.getenv("GEMINI_API_KEY", "")
    if not api_key:
        return None

    lang_code = normalize_lang(language)
    lang_meta = SUPPORTED_LANGUAGE_META[lang_code]
    sys_parts = [
        SYSTEM_PROMPT,
        f"Respond naturally like ChatGPT/Claude in {lang_meta['name']} ({lang_meta['native']}, {lang_meta['script']} script), "
        f"explaining any skin disease names and symptoms in simple everyday {lang_meta['name']} words.",
    ]
    if custom_memories:
        sys_parts.append("Personal user-taught memories:\n" + "\n".join(f"- {m}" for m in custom_memories))
    if context_str:
        sys_parts.append("Referenced DermaScan AI scan:\n" + context_str)
    full_system = "\n\n".join(sys_parts)

    try:
        if settings.LLM_API_BASE_URL:
            url = settings.LLM_API_BASE_URL.rstrip("/") + "/chat/completions"
            msgs = [{"role": "system", "content": full_system}]
            for h in history[-8:]:
                if h.get("role") in {"user", "assistant"} and h.get("content"):
                    msgs.append({"role": h["role"], "content": h["content"][:1200]})
            msgs.append({"role": "user", "content": message})
            payload = json.dumps({
                "model": settings.LLM_MODEL_NAME or "gpt-4o-mini",
                "messages": msgs,
                "temperature": 0.5,
                "max_tokens": 600,
            }).encode("utf-8")
            req = urllib.request.Request(
                url,
                data=payload,
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
            )
            with urllib.request.urlopen(req, timeout=18) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return data["choices"][0]["message"]["content"].strip()

        model = settings.LLM_MODEL_NAME or "gemini-2.5-flash"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        contents = []
        for h in history[-8:]:
            role = "model" if h.get("role") == "assistant" else "user"
            txt = (h.get("content") or "").strip()
            if txt:
                contents.append({"role": role, "parts": [{"text": txt[:1200]}]})
        if not contents or contents[-1]["parts"][0]["text"] != message.strip():
            contents.append({"role": "user", "parts": [{"text": message}]})

        payload = json.dumps({
            "system_instruction": {"parts": [{"text": full_system}]},
            "contents": contents,
            "generationConfig": {"temperature": 0.5, "maxOutputTokens": 650},
        }).encode("utf-8")
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=18) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception:
        return None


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


def _offline_fallback_reply(
    message: str,
    record: Optional[AnalysisRecord],
    custom_memories: List[str],
) -> str:
    """Comprehensive deterministic fallback covering all 65+7 conditions, scans, math, and custom memories."""
    q = message.lower().strip()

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
        sym_block = ("\n\n**Common Symptoms:**\n" + "\n".join(f"• {s}" for s in syms[:3])) if syms else ""
        step_block = ("\n\n**Recommended Next Steps:**\n" + "\n".join(f"• {s}" for s in steps[:3])) if steps else ""
        return (
            f"### Plain-Language Explanation of Analysis #{record.id}\n\n"
            f"• **Top AI Category:** **{info.get('name', record.predicted_category)} (`{record.predicted_category.upper()}`)** "
            f"(*{info.get('clinical_group', 'Category')}*)\n"
            f"• **Calibrated Confidence:** **{record.confidence_score * 100:.2f}%** — relative model probability, **not** a confirmed medical diagnosis.\n\n"
            f"**Overview:** {info.get('description', '')}\n\n"
            f"**Top-3 Model Probabilities:**\n{top3_lines}"
            f"{sym_block}{step_block}\n\n"
            f"**Clinical Guidance:** {info.get('triage_note', 'Please consult a qualified dermatologist.')}"
        )

    # 2. Grad-CAM explanation
    if any(w in q for w in ["grad-cam", "gradcam", "heatmap", "red area", "warm color"]):
        return (
            "### Understanding Your Grad-CAM Heatmap\n\n"
            "**Grad-CAM** highlights the image pixels that most strongly influenced the AI model's prediction.\n"
            "• **Warm colors (red / orange / yellow):** High-attention skin features.\n"
            "• **Cool colors (blue):** Lower-influence background regions.\n"
            "• Grad-CAM is an interpretability aid — not confirmed clinical pathology."
        )

    # 3. ABCDE / Dermatologist
    if any(w in q for w in ["abcde", "when should i see", "dermatologist", "warning sign"]):
        return (
            "### When to Consult a Dermatologist (ABCDE Guide)\n\n"
            "• **A — Asymmetry:** One half does not match the other.\n"
            "• **B — Border:** Irregular, ragged, notched, or blurred edges.\n"
            "• **C — Color:** Multiple shades (brown, black, tan, pink, red, white, or blue).\n"
            "• **D — Diameter:** Larger than 6 mm, though early melanomas can be smaller.\n"
            "• **E — Evolving:** Any change in size, shape, color, elevation, itching, crusting, or bleeding.\n\n"
            "Consult a qualified dermatologist promptly for any new, changing, or concerning spot."
        )

    # 4. Match ANY of the 65 clinical + 7 dermoscopic conditions dynamically
    matched = []
    for code, info in CLINICAL_CATEGORY_INFO.items():
        name_l = info["name"].lower()
        short_l = info["short_name"].lower()
        if code.replace("_", " ") in q or short_l in q or any(tok in q for tok in re.split(r"[\s/()]+", name_l) if len(tok) >= 5):
            matched.append(info)
    if matched:
        blocks = []
        for info in matched[:2]:
            syms = "; ".join(info.get("symptoms", [])[:3])
            steps = "; ".join(info.get("recommended_next_steps", [])[:2])
            blocks.append(
                f"### {info['name']}\n"
                f"*{info['clinical_group']}* — {info['description']}\n"
                f"• **Common Symptoms:** {syms}\n"
                f"• **Recommended Next Steps:** {steps}"
            )
        return "\n\n".join(blocks) + "\n\n*Educational information only — consult a qualified dermatologist for diagnosis.*"

    # 5. Match user-taught custom memories
    for mem in custom_memories:
        topic = mem.split(":", 1)[0].strip().lower()
        if topic and topic in q:
            return f"Based on what you taught me — **{mem}**"

    # 6. Safe arithmetic evaluation if user asks a quick math expression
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
            return f"The result of `{math_match.group(1)} {op} {math_match.group(3)}` is **{fmt}**."

    # 7. Friendly conversational reply
    if any(w in q.split() for w in ["hi", "hello", "hey", "namaste", "vanakkam", "salam"]):
        return (
            "Hello! I'm your personal AI assistant in DermaScan AI. Ask me anything — from your skin scan results "
            "and our 65 supported dermatology conditions to general questions, coding, math, or study help!"
        )

    return (
        "I'm your DermaScan AI Personal Assistant! I can help explain your skin analysis results, symptoms and next steps "
        "for all **65 supported skin conditions**, or answer general questions once the local personal LLM is enabled.\n\n"
        "*Tip: You can also teach me custom facts or preferences using the **Teach My Personal Bot** panel.*"
    )


def generate_assistant_response(
    message: str,
    db: Session,
    analysis_id: Optional[int] = None,
    history: Optional[List[Dict[str, str]]] = None,
    language: str = "en",
) -> Dict[str, Any]:
    lang_code = normalize_lang(language)
    # Translate incoming Indian-language messages to English once (zero-cost if already English/ASCII)
    message_en, effective_lang = offline_translator.translate_to_english(message, ui_lang=lang_code)
    localized_prompts = get_localized_suggested_prompts(effective_lang)
    combined_lower = f"{message} {message_en}".lower()

    record: Optional[AnalysisRecord] = None
    if analysis_id is not None:
        record = (
            db.query(AnalysisRecord)
            .options(joinedload(AnalysisRecord.prediction_details))
            .filter(AnalysisRecord.id == analysis_id)
            .first()
        )
    elif any(k in combined_lower for k in ["latest", "my result", "my scan", "my analysis"]):
        record = (
            db.query(AnalysisRecord)
            .options(joinedload(AnalysisRecord.prediction_details))
            .order_by(AnalysisRecord.analysis_date.desc(), AnalysisRecord.id.desc())
            .first()
        )

    # 1. Hard medical safety guardrail for prescriptions/dosages (catches ALL 14 languages)
    refusal = _safety_prescription_refusal(combined_lower, language=effective_lang)
    if refusal:
        return {
            "reply": refusal,
            "mode": "safety_guardrail",
            "language": effective_lang,
            "referenced_analysis_id": record.id if record else None,
            "suggested_prompts": localized_prompts,
            "medical_disclaimer": settings.MEDICAL_DISCLAIMER,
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
    custom_memories = _get_custom_memories(db)

    # 2. Optional online Cloud LLM (Gemini / OpenAI-compatible) if configured
    cloud_reply = _call_optional_cloud_llm(
        message, context_str, custom_memories, history or [], language=effective_lang
    )
    if cloud_reply:
        if record is not None and f"#{record.id}" not in cloud_reply and any(
            k in combined_lower for k in ["result", "my scan", "analysis", "explain", "latest"]
        ):
            cloud_reply = f"**Analysis #{record.id}:**\n\n{cloud_reply}"
        return {
            "reply": cloud_reply,
            "mode": "llm_api",
            "language": effective_lang,
            "referenced_analysis_id": record.id if record else None,
            "suggested_prompts": localized_prompts,
            "medical_disclaimer": settings.MEDICAL_DISCLAIMER,
        }

    # 3. Locally trained Personal Bot LLM (disabled by default in 512 MB production; enabled locally)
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
            k in combined_lower for k in ["result", "my scan", "analysis", "explain", "latest"]
        ):
            local_llm_reply = f"**Analysis #{record.id}:**\n\n{local_llm_reply}"
        return {
            "reply": local_llm_reply,
            "mode": "local_personal_llm",
            "language": effective_lang,
            "referenced_analysis_id": record.id if record else None,
            "suggested_prompts": localized_prompts,
            "medical_disclaimer": settings.MEDICAL_DISCLAIMER,
        }

    # 4. Deterministic 65-condition + general fallback (also localized in all 14 languages)
    fallback_en = _offline_fallback_reply(message_en, record, custom_memories)
    fallback_reply = (
        offline_translator.translate_markdown(fallback_en, src_lang="en", tgt_lang=effective_lang)
        if effective_lang != "en"
        else fallback_en
    )
    return {
        "reply": fallback_reply,
        "mode": "offline_clinical_engine",
        "language": effective_lang,
        "referenced_analysis_id": record.id if record else None,
        "suggested_prompts": localized_prompts,
        "medical_disclaimer": settings.MEDICAL_DISCLAIMER,
    }
