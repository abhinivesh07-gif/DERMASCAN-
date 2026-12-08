"""
100% Offline 14-Language Plain-Language Condition, Symptom & Bot Localization Loader.

Reads the static pre-built asset `backend/assets/condition_translations_14lang.json`
once into memory (ZERO external network calls at runtime) so every user sees
disease names, simple everyday explanations, symptoms, causes, doctor diagnostic
methods, recommended next steps, urgent warning signs, and AI Bot replies in
their own chosen language across all 14 supported languages.
"""

from __future__ import annotations

import gzip
import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

BACKEND_DIR = Path(__file__).resolve().parents[1]
TRANSLATIONS_GZ_PATH = BACKEND_DIR / "assets" / "condition_translations_14lang.json.gz"
TRANSLATIONS_PATH = TRANSLATIONS_GZ_PATH if TRANSLATIONS_GZ_PATH.exists() else (BACKEND_DIR / "assets" / "condition_translations_14lang.json")

SUPPORTED_LANGUAGE_META: Dict[str, Dict[str, str]] = {
    "en": {"name": "English", "native": "English", "script": "Latin"},
    "ta": {"name": "Tamil", "native": "தமிழ்", "script": "Tamil"},
    "hi": {"name": "Hindi", "native": "हिन्दी", "script": "Devanagari"},
    "te": {"name": "Telugu", "native": "తెలుగు", "script": "Telugu"},
    "ml": {"name": "Malayalam", "native": "മലയാളം", "script": "Malayalam"},
    "kn": {"name": "Kannada", "native": "ಕನ್ನಡ", "script": "Kannada"},
    "bn": {"name": "Bengali", "native": "বাংলা", "script": "Bengali"},
    "mr": {"name": "Marathi", "native": "मराठी", "script": "Devanagari"},
    "gu": {"name": "Gujarati", "native": "ગુજરાતી", "script": "Gujarati"},
    "pa": {"name": "Punjabi", "native": "ਪੰਜਾਬੀ", "script": "Gurmukhi"},
    "or": {"name": "Odia", "native": "ଓଡ଼ିଆ", "script": "Odia"},
    "as": {"name": "Assamese", "native": "অসমীয়া", "script": "Bengali-Assamese"},
    "ur": {"name": "Urdu", "native": "اردو", "script": "Perso-Arabic"},
    "ks": {"name": "Kashmiri", "native": "कॉशुर", "script": "Devanagari"},
}


def normalize_lang(lang: Optional[str]) -> str:
    code = (lang or "en").strip().lower().split("-")[0]
    return code if code in SUPPORTED_LANGUAGE_META else "en"


@lru_cache(maxsize=1)
def _load_bundle() -> Dict[str, Any]:
    gz_path = BACKEND_DIR / "assets" / "condition_translations_14lang.json.gz"
    json_path = BACKEND_DIR / "assets" / "condition_translations_14lang.json"
    try:
        if gz_path.exists():
            with gzip.open(gz_path, "rt", encoding="utf-8") as fh:
                return json.load(fh)
        if json_path.exists():
            return json.loads(json_path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return {}


def get_lang_pack(lang: Optional[str]) -> Dict[str, Any]:
    code = normalize_lang(lang)
    bundle = _load_bundle()
    return bundle.get(code) or bundle.get("en") or {}


def get_localized_ui(lang: Optional[str]) -> Dict[str, str]:
    pack = get_lang_pack(lang)
    return dict(pack.get("ui") or {})


def get_localized_suggested_prompts(lang: Optional[str]) -> List[str]:
    pack = get_lang_pack(lang)
    prompts = pack.get("suggested_prompts")
    if isinstance(prompts, list) and prompts:
        return list(prompts)
    return [
        "Explain my latest skin scan result in simple everyday words",
        "What are the symptoms and next steps for psoriasis or eczema?",
        "What are the ABCDE warning signs of skin cancer (melanoma)?",
        "How do I recognize ringworm, shingles, or scabies simply?",
        "How can I care for acne, dry skin, or daily sun protection (SPF)?",
        "When should I see a dermatologist urgently for a rash or changing mole?",
    ]


def get_localized_condition(code: str, lang: Optional[str]) -> Optional[Dict[str, Any]]:
    pack = get_lang_pack(lang)
    conds = pack.get("conditions") or {}
    return conds.get(code.lower())


def apply_condition_localization(
    code: str,
    base_dict: Dict[str, Any],
    lang: Optional[str],
) -> Dict[str, Any]:
    """Overlay plain-language native-script translations onto any condition/result dict."""
    norm = normalize_lang(lang)
    out = dict(base_dict)
    tr = get_localized_condition(code, norm)
    if not tr:
        return out

    # Always provide a friendly everyday name alongside clinical meaning
    simple_name = tr.get("simple_name") or out.get("name", code)
    out["simple_name"] = simple_name
    if norm != "en":
        out["name"] = simple_name
        out["clinical_group"] = tr.get("clinical_group") or out.get("clinical_group", "")
        out["description"] = tr.get("description") or out.get("description", "")
        out["triage_note"] = tr.get("triage_note") or out.get("triage_note", "")
        if "when_to_see_doctor" in out:
            out["when_to_see_doctor"] = tr.get("triage_note") or out["when_to_see_doctor"]
        if tr.get("symptoms"):
            out["symptoms"] = list(tr["symptoms"])
        if tr.get("possible_causes"):
            out["possible_causes"] = list(tr["possible_causes"])
        if tr.get("diagnostic_methods_used_by_doctors"):
            out["diagnostic_methods_used_by_doctors"] = list(tr["diagnostic_methods_used_by_doctors"])
        if tr.get("recommended_next_steps"):
            out["recommended_next_steps"] = list(tr["recommended_next_steps"])
        if tr.get("when_to_seek_urgent_care"):
            out["when_to_seek_urgent_care"] = list(tr["when_to_seek_urgent_care"])
    else:
        # Even in English, keep simple_name clear so ordinary users understand medical names easily
        out["simple_name"] = simple_name
    return out


def find_condition_codes_by_localized_text(query: str, lang: Optional[str] = None) -> List[str]:
    """Match user text written in ANY of the 14 languages against localized condition names & symptoms."""
    q = (query or "").strip().lower()
    if len(q) < 2:
        return []
    bundle = _load_bundle()
    langs_to_check = [normalize_lang(lang)] if lang else []
    for lc in SUPPORTED_LANGUAGE_META.keys():
        if lc not in langs_to_check:
            langs_to_check.append(lc)

    matched: List[str] = []
    seen = set()
    tokens = [tok for tok in q.split() if len(tok) >= 2]
    for lc in langs_to_check:
        conds = (bundle.get(lc) or {}).get("conditions") or {}
        for code, tr in conds.items():
            if code in seen:
                continue
            hay = " ".join([
                tr.get("simple_name", ""),
                tr.get("description", ""),
                " ".join(tr.get("symptoms") or []),
            ]).lower()
            if q in hay or (len(tokens) >= 2 and sum(1 for t in tokens if t in hay) >= 2):
                matched.append(code)
                seen.add(code)
                if len(matched) >= 5:
                    return matched
    return matched
