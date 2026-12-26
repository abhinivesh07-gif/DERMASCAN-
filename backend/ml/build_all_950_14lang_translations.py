"""
Build-Time Generator for ALL 950 Skin Diseases x 14 Languages Offline Bundle.

Updates `backend/assets/condition_translations_14lang.json.gz` in-place while
PRESERVING all existing 70 core translations, `ui` (14 strings), and
`suggested_prompts` (6 prompts), and adding:
  1. `group_profiles` — 13 shared clinical group profiles
  2. `analysis_templates` — 35 structured report / SBAR / warning / status templates
     with guaranteed intact `{...}` placeholders
  3. `conditions` — ALL 950 catalog codes in ALL 14 languages:
       - 70 core (preserved + `clinical_group_key` added)
       - 28 extended reference (full profile; Gemini API polish when key present,
         NLLB-200 fallback)
       - 852 catalog (compact `{simple_name, clinical_group_key, description}` via
         CUDA-accelerated local `facebook/nllb-200-distilled-600M`)
  4. Built-in 14-language zero-mistake Unicode script & placeholder validator with
     targeted auto-retry before atomic gzipped save.

NEVER prints any API key or secret from `.env`.
"""

from __future__ import annotations

import gzip
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import requests
import torch
from dotenv import dotenv_values
from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from ml.condition_diagnosis_profiles import EXTENDED_REFERENCE_CONDITIONS

CATALOG_PATH = BACKEND_DIR / "assets" / "skin_disease_catalog.json.gz"
BUNDLE_PATH = BACKEND_DIR / "assets" / "condition_translations_14lang.json.gz"
NLLB_MODEL_ID = "facebook/nllb-200-distilled-600M"

ALL_LANGS: List[str] = [
    "en", "ta", "hi", "te", "ml", "kn", "bn", "mr", "gu", "pa", "or", "as", "ur", "ks",
]

NLLB_LANG_MAP: Dict[str, str] = {
    "ta": "tam_Taml",
    "hi": "hin_Deva",
    "te": "tel_Telu",
    "ml": "mal_Mlym",
    "kn": "kan_Knda",
    "bn": "ben_Beng",
    "mr": "mar_Deva",
    "gu": "guj_Gujr",
    "pa": "pan_Guru",
    "or": "ory_Orya",
    "as": "asm_Beng",
    "ur": "urd_Arab",
    "ks": "kas_Deva",
}

LANG_META: Dict[str, Tuple[str, str]] = {
    "ta": ("Tamil", "Tamil"),
    "hi": ("Hindi", "Devanagari"),
    "te": ("Telugu", "Telugu"),
    "ml": ("Malayalam", "Malayalam"),
    "kn": ("Kannada", "Kannada"),
    "bn": ("Bengali", "Bengali"),
    "mr": ("Marathi", "Devanagari"),
    "gu": ("Gujarati", "Gujarati"),
    "pa": ("Punjabi", "Gurmukhi"),
    "or": ("Odia", "Odia"),
    "as": ("Assamese", "Bengali-Assamese"),
    "ur": ("Urdu", "Perso-Arabic"),
    "ks": ("Kashmiri", "Devanagari"),
}

SCRIPT_RANGES: Dict[str, Tuple[int, int]] = {
    "ta": (0x0B80, 0x0BFF),
    "hi": (0x0900, 0x097F),
    "mr": (0x0900, 0x097F),
    "ks": (0x0900, 0x097F),
    "te": (0x0C00, 0x0C7F),
    "ml": (0x0D00, 0x0D7F),
    "kn": (0x0C80, 0x0CFF),
    "bn": (0x0980, 0x09FF),
    "as": (0x0980, 0x09FF),
    "gu": (0x0A80, 0x0AFF),
    "pa": (0x0A00, 0x0A7F),
    "or": (0x0B00, 0x0B7F),
    "ur": (0x0600, 0x06FF),
}

GROUP_KEYS: List[str] = [
    "malignant", "inflammatory", "fungal", "bacterial", "viral", "parasitic",
    "autoimmune", "pigment", "hair_nail", "benign_growth", "vascular", "genetic", "other",
]

GROUP_LABELS_EN: Dict[str, str] = {
    "malignant": "Malignant & Pre-Malignant Skin Conditions",
    "inflammatory": "Inflammatory Skin Conditions",
    "fungal": "Fungal Skin & Nail Infections",
    "bacterial": "Bacterial Skin Infections",
    "viral": "Viral Skin Infections & Eruptions",
    "parasitic": "Parasitic & Bite Reactions",
    "autoimmune": "Autoimmune & Immune-Mediated Skin Disorders",
    "pigment": "Pigmentary Skin Disorders",
    "hair_nail": "Hair, Scalp & Nail Disorders",
    "benign_growth": "Benign Skin Growths & Cysts",
    "vascular": "Vascular & Circulation Skin Conditions",
    "genetic": "Genetic & Inherited Skin Conditions",
    "other": "Other Dermatological Conditions",
}

GROUP_TRIAGE_NOTES_EN: Dict[str, str] = {
    "malignant": "High-priority category: arrange prompt in-person evaluation with a dermatologist for dermoscopy and possible biopsy.",
    "inflammatory": "Routine dermatology evaluation is recommended to confirm the trigger and tailor gentle, appropriate care.",
    "fungal": "In-person evaluation (often with a KOH scraping) helps confirm a fungal cause before using topical treatments.",
    "bacterial": "Seek timely medical evaluation; seek urgent care for fever, rapidly spreading warmth, red streaks, or severe pain.",
    "viral": "Consult a clinician for confirmation; seek urgent care for eye-area blisters, fever, or widespread blistering.",
    "parasitic": "A doctor can confirm mites or bite reactions via exam and microscopy; avoid scratching to prevent infection.",
    "autoimmune": "Specialist dermatology evaluation is important; seek emergency care for peeling skin, fever, or mouth/eye sores.",
    "pigment": "Routine dermatology evaluation helps identify the pigment cause and protect skin safely from UV light.",
    "hair_nail": "Routine dermatology evaluation can clarify hair, scalp, or nail changes and guide targeted testing.",
    "benign_growth": "Usually harmless, but an in-person dermoscopy check is recommended if a growth changes, bleeds, or hurts.",
    "vascular": "In-person exam is advised; seek urgent care for non-fading purple spots with fever, headache, or bleeding.",
    "genetic": "Long-term dermatology guidance and supportive barrier care help manage inherited skin conditions.",
    "other": "Medical evaluation is recommended to confirm the diagnosis and rule out similar-looking conditions.",
}

ANALYSIS_TEMPLATES_EN: Dict[str, Any] = {
    "obs_top_category": "Top model category ({mode} mode): {name} ({code}) with {pct}% calibrated softmax probability.",
    "obs_runner_up": "Second-ranked category: {name} ({code}) at {pct}% (probability margin: {margin} percentage points).",
    "obs_quality_warning": "Image quality check status is '{status}'; lighting, focus, or contrast artifacts may reduce model reliability.",
    "obs_quality_good": "Local OpenCV quality inspection passed (resolution {w}x{h}px, sharpness {sharp}, brightness {bright}/255).",
    "obs_gradcam_focus": "Spatial Grad-CAM attention peak in this uploaded photo: {focus}.",
    "educational_recommendations": [
        "Share this educational summary and the original high-resolution photograph with a qualified dermatologist if you have any concern about the lesion or rash.",
        "Track the skin area periodically under consistent, diffused daylight with a small reference scale to monitor any change in size, border, color, or spread.",
        "Practice daily broad-spectrum sun protection (SPF 30+), gentle fragrance-free skin care, and avoid scratching or applying unverified home remedies.",
        "Review the Grad-CAM heatmap to verify that the AI focused on the affected skin region rather than background hair, glare, or clothing.",
    ],
    "precaution_high_risk": "Priority precaution: The top predicted category falls under a malignant or pre-malignant clinical grouping. Arrange prompt in-person dermatological evaluation.",
    "precaution_standard": "Even when an AI outputs a benign or common inflammatory category, automated models cannot guarantee safety or rule out skin cancer or serious infection.",
    "precaution_abcde": "Watch for ABCDE warning signs (Asymmetry, Border irregularity, Color variation, Diameter > 6 mm, Evolving appearance) as well as spreading warmth, severe pain, fever, or bleeding.",
    "precaution_no_self_diagnose": "Do not self-diagnose, delay professional medical care, or start prescription treatments based on an AI classification score.",
    "sbar_situation": "Educational AI skin screening{region_part}{dur_part} flagged as [{status}] ({name}, {pct}% model probability in {mode} mode).",
    "sbar_bg_none": "No optional pre-scan symptom intake was recorded. Adding body zone, duration, and symptoms improves visit context.",
    "sbar_bg_symptoms": "Reported symptoms: {symptoms}",
    "sbar_bg_trend": "Recent trend: {trend}",
    "sbar_bg_size": "Estimated size: ~{size} mm",
    "sbar_bg_fitz": "Fitzpatrick tone: Type {fitz}",
    "sbar_assess_normal": "Automated screening found no obvious supported lesion pattern (image quality: {quality}). Self-monitoring remains important if any symptom or visual change develops.",
    "sbar_assess_inconclusive": "Screening was inconclusive (image quality: {quality}). Do not treat this as reassuring — retake under bright diffused daylight or consult a clinician.",
    "sbar_assess_lesion": "Visual pattern most resembles {name} ({code}, image quality: {quality}). This score is strictly non-diagnostic and requires in-person clinical correlation.",
    "sbar_rec_red_flag": "Schedule an in-person dermatology appointment promptly (seek urgent care if fever, severe pain, or spreading redness worsens). Bring this SBAR sheet and clear daylight photos.",
    "sbar_rec_normal": "Continue routine sun protection (SPF 30+) and gentle skin care. Pin this area on your Body Map and re-check in 30 days or sooner if anything changes.",
    "sbar_rec_routine": "Book a routine dermatology visit for confirmation with a dermatoscope, track changes over the next 14 days on your Body Map, and avoid unverified topical treatments.",
    "sbar_red_flag_prefix": "Priority Review Notice:",
    "sbar_red_flag_suffix": "Please arrange prompt in-person evaluation with a qualified dermatologist or physician.",
    "doctor_questions": [
        "Based on an in-person exam, does this look consistent with {name} or another condition?",
        "Would you recommend dermoscopy, a skin scraping (KOH test), swab, or biopsy to confirm this accurately?",
        "Which daily skincare ingredients, cleansers, or sun protection steps are safest while this area heals or is monitored?",
        "What specific warning signs (ABCDE changes, spreading redness, bleeding, fever, or pain) should make me return urgently?",
        "How often should I re-check or measure this exact spot on my Body Map during follow-up?",
    ],
    "warning_normal_skin": "No supported visible skin lesion detected. Automated screening cannot guarantee the absence of skin disease.",
    "warning_inconclusive": "Image quality is insufficient for reliable analysis. Please upload a clearer image.",
    "warning_non_skin": "No human skin detected in this photo. It appears to show a non-skin surface, wall, object, or background rather than a close-up of human skin. Please upload or capture a clear, well-lit close-up of the skin area you would like to check.",
    "mode_clinical": "clinical photo",
    "mode_dermoscopic": "dermoscopic",
    "status_normal": "Normal",
    "status_possible_lesion": "Possible Lesion",
    "status_inconclusive": "Inconclusive",
    "title_normal_skin": "Normal Skin — No Infection or Disease Detected",
    "title_inconclusive": "Inconclusive — Cannot Be Reliably Interpreted",
}

OFFLINE_ASSESS_TITLE_EN = "Offline Skin Condition & Symptom Guide (All 950 Conditions)"

_INDIC_TO_ASCII_DIGITS = str.maketrans(
    "०१२३४५६७८९"
    "০১২৩৪৫৬৭৮৯"
    "૦૧૨૩૪૫૬૭૮૯"
    "੦੧੨੩੪੫੬੭੮੯"
    "୦୧୨୩୪୫୬୭୮୯"
    "௦௧௨௩௪௫௬௭௮௯"
    "౦౧౨౩౪౫౬౭౮౯"
    "೦೧೨೩೪೫೬೭೮೯"
    "൦൧൨൩൪൫൬൭൮൯"
    "۰۱۲۳۴۵۶۷۸۹"
    "٠١٢٣٤٥٦٧٨٩",
    "0123456789" * 11,
)

REQUIRED_PLACEHOLDERS_RE = re.compile(r"\{[a-z_]+\}")
GEMINI_MODELS = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.8-flash")
GROUP_PROFILE_FIELDS = (
    "clinical_group_label",
    "possible_causes",
    "diagnostic_methods_used_by_doctors",
    "differential_diagnoses",
    "common_body_sites",
    "contagious_status",
    "self_care_and_prevention",
    "when_to_seek_urgent_care",
    "triage_note",
)
REFERENCE_LIST_FIELDS = (
    "symptoms",
    "possible_causes",
    "diagnostic_methods_used_by_doctors",
    "differential_diagnoses",
    "self_care_and_prevention",
    "recommended_next_steps",
    "when_to_seek_urgent_care",
)
REFERENCE_STR_FIELDS = (
    "simple_name",
    "clinical_group",
    "description",
    "triage_note",
    "common_body_sites",
    "contagious_status",
)

# ---------------------------------------------------------------------------
# Lightweight rule-based phonetic transliteration fallback (LAST resort only,
# used ONLY when NLLB-200 + contextual beam=4 retries still echo Latin text)
# ---------------------------------------------------------------------------
_INDIC_TABLES: Dict[str, Dict[str, Any]] = {
    "deva": {
        "base": {
            "k": "क", "g": "ग", "c": "क", "j": "ज", "t": "त", "d": "द", "n": "न",
            "p": "प", "b": "ब", "m": "म", "y": "य", "r": "र", "l": "ल", "v": "व",
            "w": "व", "s": "स", "h": "ह", "f": "फ", "z": "ज़", "q": "क", "x": "क्स",
        },
        "digraph": {"sh": "श", "ch": "च", "th": "थ", "ph": "फ", "kh": "ख", "gh": "घ", "dh": "ध", "bh": "भ", "ng": "ंग", "ck": "क"},
        "ind_v": {"a": "अ", "e": "ए", "i": "इ", "o": "ओ", "u": "उ"},
        "matra": {"a": "", "e": "े", "i": "ि", "o": "ो", "u": "ु"},
        "virama": "्",
    },
    "ta": {
        "base": {
            "k": "க", "g": "க", "c": "க", "j": "ஜ", "t": "ட", "d": "ட", "n": "ன",
            "p": "ப", "b": "ப", "m": "ம", "y": "ய", "r": "ர", "l": "ல", "v": "வ",
            "w": "வ", "s": "ஸ", "h": "ஹ", "f": "ஃப", "z": "ஸ", "q": "க", "x": "க்ஸ",
        },
        "digraph": {"sh": "ஷ", "ch": "ச", "th": "த", "ph": "ப", "kh": "க", "gh": "க", "dh": "த", "bh": "ப", "ng": "ங", "ck": "க"},
        "ind_v": {"a": "அ", "e": "எ", "i": "இ", "o": "ஒ", "u": "உ"},
        "matra": {"a": "", "e": "ெ", "i": "ி", "o": "ொ", "u": "ு"},
        "virama": "்",
    },
    "te": {
        "base": {
            "k": "క", "g": "గ", "c": "క", "j": "జ", "t": "ట", "d": "డ", "n": "న",
            "p": "ప", "b": "బ", "m": "మ", "y": "య", "r": "ర", "l": "ల", "v": "వ",
            "w": "వ", "s": "స", "h": "హ", "f": "ఫ", "z": "జ", "q": "క", "x": "క్స",
        },
        "digraph": {"sh": "శ", "ch": "చ", "th": "థ", "ph": "ఫ", "kh": "ఖ", "gh": "ఘ", "dh": "ధ", "bh": "భ", "ng": "ంగ", "ck": "క"},
        "ind_v": {"a": "అ", "e": "ఎ", "i": "ఇ", "o": "ఒ", "u": "ఉ"},
        "matra": {"a": "", "e": "ె", "i": "ి", "o": "ొ", "u": "ు"},
        "virama": "్",
    },
    "ml": {
        "base": {
            "k": "ക", "g": "ഗ", "c": "ക", "j": "ജ", "t": "ട", "d": "ഡ", "n": "ന",
            "p": "പ", "b": "ബ", "m": "മ", "y": "യ", "r": "ര", "l": "ല", "v": "വ",
            "w": "വ", "s": "സ", "h": "ഹ", "f": "ഫ", "z": "സ", "q": "ക", "x": "ക്സ",
        },
        "digraph": {"sh": "ശ", "ch": "ച", "th": "ഥ", "ph": "ഫ", "kh": "ഖ", "gh": "ഘ", "dh": "ധ", "bh": "ഭ", "ng": "ങ", "ck": "ക"},
        "ind_v": {"a": "അ", "e": "എ", "i": "ഇ", "o": "ഒ", "u": "ഉ"},
        "matra": {"a": "", "e": "െ", "i": "ി", "o": "ൊ", "u": "ു"},
        "virama": "്",
    },
    "kn": {
        "base": {
            "k": "ಕ", "g": "ಗ", "c": "ಕ", "j": "ಜ", "t": "ಟ", "d": "ಡ", "n": "ನ",
            "p": "ಪ", "b": "ಬ", "m": "ಮ", "y": "ಯ", "r": "ರ", "l": "ಲ", "v": "ವ",
            "w": "ವ", "s": "ಸ", "h": "ಹ", "f": "ಫ", "z": "ಜ", "q": "ಕ", "x": "ಕ್ಸ",
        },
        "digraph": {"sh": "ಶ", "ch": "ಚ", "th": "ಥ", "ph": "ಫ", "kh": "ಖ", "gh": "ಘ", "dh": "ಧ", "bh": "ಭ", "ng": "ಂಗ", "ck": "ಕ"},
        "ind_v": {"a": "ಅ", "e": "ಎ", "i": "ಇ", "o": "ಒ", "u": "ಉ"},
        "matra": {"a": "", "e": "ೆ", "i": "ಿ", "o": "ೊ", "u": "ು"},
        "virama": "್",
    },
    "bn": {
        "base": {
            "k": "ক", "g": "গ", "c": "ক", "j": "জ", "t": "ট", "d": "ড", "n": "ন",
            "p": "প", "b": "ব", "m": "ম", "y": "য়", "r": "র", "l": "ল", "v": "ভ",
            "w": "ও", "s": "স", "h": "হ", "f": "ফ", "z": "জ", "q": "ক", "x": "ক্স",
        },
        "digraph": {"sh": "শ", "ch": "চ", "th": "থ", "ph": "ফ", "kh": "খ", "gh": "ঘ", "dh": "ধ", "bh": "ভ", "ng": "ং", "ck": "ক"},
        "ind_v": {"a": "অ", "e": "এ", "i": "ই", "o": "ও", "u": "উ"},
        "matra": {"a": "", "e": "ে", "i": "ি", "o": "ো", "u": "ু"},
        "virama": "্",
    },
    "gu": {
        "base": {
            "k": "ક", "g": "ગ", "c": "ક", "j": "જ", "t": "ટ", "d": "ડ", "n": "ન",
            "p": "પ", "b": "બ", "m": "મ", "y": "ય", "r": "ર", "l": "લ", "v": "વ",
            "w": "વ", "s": "સ", "h": "હ", "f": "ફ", "z": "ઝ", "q": "ક", "x": "ક્સ",
        },
        "digraph": {"sh": "શ", "ch": "ચ", "th": "થ", "ph": "ફ", "kh": "ખ", "gh": "ઘ", "dh": "ધ", "bh": "ભ", "ng": "ંગ", "ck": "ક"},
        "ind_v": {"a": "અ", "e": "એ", "i": "ઇ", "o": "ઓ", "u": "ઉ"},
        "matra": {"a": "", "e": "ે", "i": "િ", "o": "ો", "u": "ુ"},
        "virama": "્",
    },
    "pa": {
        "base": {
            "k": "ਕ", "g": "ਗ", "c": "ਕ", "j": "ਜ", "t": "ਟ", "d": "ਡ", "n": "ਨ",
            "p": "ਪ", "b": "ਬ", "m": "ਮ", "y": "ਯ", "r": "ਰ", "l": "ਲ", "v": "ਵ",
            "w": "ਵ", "s": "ਸ", "h": "ਹ", "f": "ਫ", "z": "ਜ਼", "q": "ਕ", "x": "ਕਸ",
        },
        "digraph": {"sh": "ਸ਼", "ch": "ਚ", "th": "ਥ", "ph": "ਫ", "kh": "ਖ", "gh": "ਘ", "dh": "ਧ", "bh": "ਭ", "ng": "ੰਗ", "ck": "ਕ"},
        "ind_v": {"a": "ਅ", "e": "ਏ", "i": "ਇ", "o": "ਓ", "u": "ਉ"},
        "matra": {"a": "", "e": "ੇ", "i": "ਿ", "o": "ੋ", "u": "ੁ"},
        "virama": "੍",
    },
    "or": {
        "base": {
            "k": "କ", "g": "ଗ", "c": "କ", "j": "ଜ", "t": "ଟ", "d": "ଡ", "n": "ନ",
            "p": "ପ", "b": "ବ", "m": "ମ", "y": "ୟ", "r": "ର", "l": "ଲ", "v": "ଭ",
            "w": "ୱ", "s": "ସ", "h": "ହ", "f": "ଫ", "z": "ଜ", "q": "କ", "x": "କ୍ସ",
        },
        "digraph": {"sh": "ଶ", "ch": "ଚ", "th": "ଥ", "ph": "ଫ", "kh": "ଖ", "gh": "ଘ", "dh": "ଧ", "bh": "ଭ", "ng": "ଙ୍ଗ", "ck": "କ"},
        "ind_v": {"a": "ଅ", "e": "ଏ", "i": "ଇ", "o": "ଓ", "u": "ଉ"},
        "matra": {"a": "", "e": "େ", "i": "ି", "o": "ୋ", "u": "ୁ"},
        "virama": "୍",
    },
}

_URDU_MAP = {
    "a": "ا", "b": "ب", "c": "ک", "d": "د", "e": "ی", "f": "ف", "g": "گ", "h": "ہ",
    "i": "ی", "j": "ج", "k": "ک", "l": "ل", "m": "م", "n": "ن", "o": "و", "p": "پ",
    "q": "ق", "r": "ر", "s": "س", "t": "ت", "u": "و", "v": "و", "w": "و", "x": "کس",
    "y": "ی", "z": "ز",
}


def phonetic_transliterate(text: str, lang: str) -> str:
    if lang == "ur":
        out = []
        low = text.lower()
        i = 0
        while i < len(low):
            pair = low[i : i + 2]
            if pair == "sh":
                out.append("ش")
                i += 2
            elif pair == "ch":
                out.append("چ")
                i += 2
            elif pair == "kh":
                out.append("خ")
                i += 2
            elif pair == "gh":
                out.append("غ")
                i += 2
            elif pair == "ph":
                out.append("ف")
                i += 2
            elif pair == "th":
                out.append("تھ")
                i += 2
            else:
                out.append(_URDU_MAP.get(low[i], text[i]))
                i += 1
        return "".join(out)

    script_key = {"hi": "deva", "mr": "deva", "ks": "deva", "as": "bn"}.get(lang, lang)
    tbl = _INDIC_TABLES[script_key]
    out: List[str] = []
    low = text.lower()
    i = 0
    while i < len(low):
        ch = low[i]
        if not ("a" <= ch <= "z"):
            out.append(text[i])
            i += 1
            continue
        pair = low[i : i + 2]
        if pair in tbl["digraph"]:
            cons = tbl["digraph"][pair]
            i += 2
        elif ch in tbl["base"]:
            cons = tbl["base"][ch]
            i += 1
        elif ch in tbl["ind_v"]:
            out.append(tbl["ind_v"][ch])
            i += 1
            continue
        else:
            out.append(text[i])
            i += 1
            continue

        if i < len(low) and low[i] in tbl["matra"]:
            out.append(cons + tbl["matra"][low[i]])
            i += 1
        elif i < len(low) and "a" <= low[i] <= "z":
            out.append(cons + tbl["virama"])
        else:
            out.append(cons)
    return "".join(out)


def has_native_script(text: str, lang: str) -> bool:
    if lang == "en":
        return bool(text and text.strip())
    lo, hi = SCRIPT_RANGES[lang]
    return any(lo <= ord(ch) <= hi for ch in text)


def count_native_script_chars(text: str, lang: str) -> int:
    lo, hi = SCRIPT_RANGES[lang]
    return sum(1 for ch in text if lo <= ord(ch) <= hi)


def trim_description(text: str, max_chars: int = 215) -> str:
    """Cleanly trim catalog descriptions to <= max_chars at sentence or word boundary."""
    clean = re.sub(r"\s+", " ", (text or "").strip())
    # Strip leftover wiki citation markers like [1]
    clean = re.sub(r"\[\d+\]", "", clean).strip()
    if len(clean) <= max_chars:
        return clean
    # Try cutting at a complete sentence boundary inside [60, max_chars]
    sentences = re.split(r"(?<=[.!?])\s+", clean)
    acc = ""
    for sent in sentences:
        cand = f"{acc} {sent}".strip() if acc else sent
        if len(cand) <= max_chars:
            acc = cand
        else:
            break
    if len(acc) >= 60:
        return acc
    # Otherwise cut at word boundary
    cut = clean[: max_chars - 1].rsplit(" ", 1)[0].rstrip(" ,;:-")
    if not cut:
        cut = clean[: max_chars - 1]
    return cut if cut.endswith((".", "!", "?")) else cut + "."


def load_gemini_api_key() -> Optional[str]:
    """Read GEMINI_API_KEY / LLM_API_KEY from `.env` or environment without ever printing it."""
    for candidate in (REPO_ROOT / ".env", BACKEND_DIR / ".env"):
        if candidate.exists():
            vals = dotenv_values(candidate)
            for k in ("GEMINI_API_KEY", "LLM_API_KEY"):
                v = (vals.get(k) or "").strip()
                if v:
                    return v
    for k in ("GEMINI_API_KEY", "LLM_API_KEY"):
        v = (os.environ.get(k) or "").strip()
        if v:
            return v
    return None


def gemini_translate_batch(
    texts: List[str],
    lang: str,
    api_key: str,
    timeout: int = 45,
) -> Optional[List[str]]:
    """Optional Gemini API medical polish returning a JSON string array of identical length."""
    if not texts or not api_key or lang == "en":
        return None
    lang_name, script_name = LANG_META[lang]
    prompt = (
        f"You are a professional medical translator specializing in dermatology patient education. "
        f"Translate EVERY string in the JSON array below accurately and naturally into "
        f"{lang_name} ({script_name} script). "
        f"Rules:\n"
        f"1. Return ONLY a valid JSON array of EXACTLY {len(texts)} strings in the same order.\n"
        f"2. Write every translation in natural {script_name} script with zero untranslated English sentences.\n"
        f"3. Preserve any curly-brace placeholders like {{name}}, {{mode}}, {{pct}} verbatim if present.\n"
        f"4. Keep medical facts strictly accurate, plain-language, and concise.\n"
        f"Input JSON array:\n{json.dumps(texts, ensure_ascii=False)}"
    )
    for model_name in GEMINI_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
        try:
            resp = requests.post(
                url,
                headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {
                        "responseMimeType": "application/json",
                        "temperature": 0.1,
                    },
                },
                timeout=timeout,
            )
            if resp.status_code != 200:
                continue
            data = resp.json()
            raw = data["candidates"][0]["content"]["parts"][0]["text"]
            parsed = json.loads(raw)
            if (
                isinstance(parsed, list)
                and len(parsed) == len(texts)
                and all(isinstance(x, str) and x.strip() for x in parsed)
            ):
                return [x.strip() for x in parsed]
        except Exception:
            continue
    return None


class LocalNLLBTranslator:
    """CUDA-accelerated local NLLB-200 translator with length-sorted batching & OOM guard."""

    def __init__(self, model_id: str = NLLB_MODEL_ID):
        self.use_cuda = torch.cuda.is_available()
        self.device = "cuda" if self.use_cuda else "cpu"
        print(
            f"[LOAD] {model_id} (local_files_only=True) on {self.device.upper()}"
            + (f" ({torch.cuda.get_device_name(0)})" if self.use_cuda else ""),
            flush=True,
        )
        self.tokenizer = AutoTokenizer.from_pretrained(
            model_id, src_lang="eng_Latn", local_files_only=True
        )
        self.model = AutoModelForSeq2SeqLM.from_pretrained(
            model_id,
            local_files_only=True,
            dtype=torch.float16 if self.use_cuda else torch.float32,
            use_kernels=False,
        )
        if self.use_cuda:
            self.model.to("cuda")
        self.model.eval()
        self._bos_cache: Dict[str, int] = {}

    def _bos_id(self, nllb_code: str) -> int:
        if nllb_code not in self._bos_cache:
            self._bos_cache[nllb_code] = self.tokenizer.convert_tokens_to_ids(nllb_code)
        return self._bos_cache[nllb_code]

    def _generate_chunk(
        self,
        chunk: List[str],
        bos_id: int,
        max_length: int,
        max_new_tokens: int,
        num_beams: int,
    ) -> List[str]:
        enc = self.tokenizer(
            chunk,
            return_tensors="pt",
            padding=True,
            truncation=True,
            max_length=max_length,
        ).to(self.device)
        try:
            with torch.inference_mode():
                gen = self.model.generate(
                    **enc,
                    forced_bos_token_id=bos_id,
                    max_new_tokens=max_new_tokens,
                    num_beams=num_beams,
                    do_sample=False,
                )
            decoded = self.tokenizer.batch_decode(gen, skip_special_tokens=True)
            return [d.strip() or orig for d, orig in zip(decoded, chunk)]
        except torch.cuda.OutOfMemoryError:
            torch.cuda.empty_cache()
            if len(chunk) <= 1:
                return list(chunk)
            mid = len(chunk) // 2
            return self._generate_chunk(
                chunk[:mid], bos_id, max_length, max_new_tokens, num_beams
            ) + self._generate_chunk(
                chunk[mid:], bos_id, max_length, max_new_tokens, num_beams
            )

    def translate_many(
        self,
        texts: List[str],
        lang: str,
        batch_size: int = 56,
        max_length: int = 160,
        max_new_tokens: int = 140,
        num_beams: int = 1,
    ) -> List[str]:
        if not texts:
            return []
        bos_id = self._bos_id(NLLB_LANG_MAP[lang])
        # Sort by character length so padding inside every batch is minimal (~2-3x speedup!)
        order = sorted(range(len(texts)), key=lambda idx: len(texts[idx]))
        sorted_texts = [texts[i] for i in order]
        sorted_out: List[str] = []

        idx = 0
        n = len(sorted_texts)
        while idx < n:
            cur_len = len(sorted_texts[idx])
            if cur_len <= 40:
                bs = min(batch_size + 16, 72)
                mnt = min(max_new_tokens, 64)
            elif cur_len <= 110:
                bs = batch_size
                mnt = min(max_new_tokens, 112)
            else:
                bs = max(24, batch_size - 16)
                mnt = max_new_tokens
            if num_beams > 1:
                bs = max(8, bs // num_beams)
            chunk = sorted_texts[idx : idx + bs]
            sorted_out.extend(self._generate_chunk(chunk, bos_id, max_length, mnt, num_beams))
            idx += bs

        out = [""] * n
        for orig_idx, translated in zip(order, sorted_out):
            out[orig_idx] = translated
        return out

    def retry_missing_script(self, text: str, lang: str, is_name: bool = False) -> Tuple[str, bool]:
        """Retry a single item that lacked native script characters. Returns (text, used_phonetic)."""
        candidates = (
            [f"Medical condition: {text}", f"The skin disease called {text}."]
            if is_name
            else [f"In dermatology: {text}"]
        )
        for cand in candidates:
            tr = self.translate_many(
                [cand], lang, batch_size=1, max_length=160, max_new_tokens=160, num_beams=4
            )[0]
            # Strip trailing generic prefix separator when present if right side has native script
            if is_name and ":" in tr:
                after = tr.split(":", 1)[1].strip(" .")
                if after and has_native_script(after, lang):
                    return after, False
            if has_native_script(tr, lang):
                return tr.strip(), False
        # Absolute last resort for rare pure-Latin eponyms
        return phonetic_transliterate(text, lang), True


def translate_template_safe(
    template: str,
    lang: str,
    translator: LocalNLLBTranslator,
    cache: Dict[str, str],
) -> str:
    """Translate template while guaranteeing EVERY `{placeholder}` stays 100% intact."""
    placeholders = REQUIRED_PLACEHOLDERS_RE.findall(template)
    if not placeholders:
        tr = cache.get(template)
        if not tr or not has_native_script(tr, lang):
            tr, _ = translator.retry_missing_script(template, lang, is_name=False)
        return tr

    # Attempt 1: Protect placeholders with neutral tokens `[[0]]`, `[[1]]`, ...
    protected = template
    token_map: List[Tuple[str, str]] = []
    for idx, ph in enumerate(placeholders):
        tok = f"__P{idx}__"
        protected = protected.replace(ph, tok, 1)
        token_map.append((tok, ph))

    tr_prot = translator.translate_many(
        [protected], lang, batch_size=1, max_length=192, max_new_tokens=180, num_beams=2
    )[0]
    restored = tr_prot
    ok = True
    for tok, ph in token_map:
        if restored.count(tok) == 1:
            restored = restored.replace(tok, ph)
        else:
            ok = False
            break
    # Verify exact placeholder multiset and no stray artifacts
    if (
        ok
        and sorted(REQUIRED_PLACEHOLDERS_RE.findall(restored)) == sorted(placeholders)
        and "__P" not in restored
        and has_native_script(restored, lang)
    ):
        return restored.strip()

    # Attempt 2 (100% deterministic fallback): split on placeholders, translate each prose chunk
    parts = re.split(r"(\{[a-z_]+\})", template)
    rebuilt: List[str] = []
    for part in parts:
        if not part:
            continue
        if REQUIRED_PLACEHOLDERS_RE.fullmatch(part):
            rebuilt.append(part)
        elif re.search(r"[A-Za-z]", part):
            lead = " " if part[0].isspace() else ""
            trail = " " if part[-1].isspace() else ""
            core = part.strip()
            tr_core = cache.get(core) or translator.translate_many(
                [core], lang, batch_size=1, max_length=160, max_new_tokens=140, num_beams=2
            )[0]
            if not has_native_script(tr_core, lang):
                tr_core, _ = translator.retry_missing_script(core, lang, is_name=False)
            rebuilt.append(f"{lead}{tr_core.strip()}{trail}")
        else:
            rebuilt.append(part)
    final = re.sub(r" {2,}", " ", "".join(rebuilt)).strip()
    assert sorted(REQUIRED_PLACEHOLDERS_RE.findall(final)) == sorted(placeholders), (
        f"Placeholder mismatch for {lang}: {template!r} -> {final!r}"
    )
    return final


def build_group_profiles_en(catalog_conditions: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    by_group: Dict[str, Dict[str, Any]] = {}
    for c in catalog_conditions:
        if c.get("tier") == "catalog":
            gk = c["clinical_group"]
            if gk not in by_group:
                by_group[gk] = c
    profiles: Dict[str, Dict[str, Any]] = {}
    for gk in GROUP_KEYS:
        src = by_group[gk]
        profiles[gk] = {
            "clinical_group_label": GROUP_LABELS_EN[gk],
            "possible_causes": list(src["possible_causes"]),
            "diagnostic_methods_used_by_doctors": list(src["diagnostic_methods_used_by_doctors"]),
            "differential_diagnoses": list(src["differential_diagnoses"]),
            "common_body_sites": str(src["common_body_sites"]),
            "contagious_status": str(src["contagious_status"]),
            "self_care_and_prevention": list(src["self_care_and_prevention"]),
            "when_to_seek_urgent_care": list(src["when_to_seek_urgent_care"]),
            "triage_note": GROUP_TRIAGE_NOTES_EN[gk],
        }
    return profiles


def build_reference_en(catalog_by_code: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    refs: Dict[str, Dict[str, Any]] = {}
    for code in sorted(EXTENDED_REFERENCE_CONDITIONS.keys()):
        ext = EXTENDED_REFERENCE_CONDITIONS[code]
        cat = catalog_by_code.get(code, {})
        gk = str(ext.get("clinical_group") or cat.get("clinical_group") or "other")
        refs[code] = {
            "simple_name": str(ext.get("name") or cat.get("name") or code),
            "clinical_group": GROUP_LABELS_EN.get(gk, gk),
            "clinical_group_key": gk,
            "description": str(ext.get("description") or cat.get("description") or ""),
            "triage_note": str(ext.get("triage_note") or cat.get("triage_note") or GROUP_TRIAGE_NOTES_EN[gk]),
            "symptoms": [str(x) for x in (ext.get("symptoms") or cat.get("symptoms") or [])],
            "possible_causes": [str(x) for x in (ext.get("possible_causes") or cat.get("possible_causes") or [])],
            "diagnostic_methods_used_by_doctors": [
                str(x) for x in (ext.get("diagnostic_methods_used_by_doctors") or cat.get("diagnostic_methods_used_by_doctors") or [])
            ],
            "differential_diagnoses": [
                str(x) for x in (ext.get("differential_diagnoses") or cat.get("differential_diagnoses") or [])
            ],
            "common_body_sites": str(ext.get("common_body_sites") or cat.get("common_body_sites") or ""),
            "contagious_status": str(ext.get("contagious_status") or cat.get("contagious_status") or ""),
            "self_care_and_prevention": [
                str(x) for x in (ext.get("self_care_and_prevention") or cat.get("self_care_and_prevention") or [])
            ],
            "recommended_next_steps": [
                str(x) for x in (ext.get("recommended_next_steps") or [ext.get("triage_note") or GROUP_TRIAGE_NOTES_EN[gk]])
            ],
            "when_to_seek_urgent_care": [
                str(x) for x in (ext.get("when_to_seek_urgent_care") or cat.get("when_to_seek_urgent_care") or [])
            ],
        }
    return refs


def build_catalog_compact_en(catalog_conditions: List[Dict[str, Any]]) -> Dict[str, Dict[str, str]]:
    out: Dict[str, Dict[str, str]] = {}
    for c in catalog_conditions:
        if c.get("tier") == "catalog":
            out[c["code"]] = {
                "simple_name": str(c.get("name") or c["code"]).strip(),
                "clinical_group_key": str(c["clinical_group"]),
                "description": trim_description(str(c.get("description") or "")),
            }
    return out


def _collect_strings_for_nllb(
    group_profiles_en: Dict[str, Dict[str, Any]],
    ref_en: Dict[str, Dict[str, Any]],
    catalog_compact_en: Dict[str, Dict[str, str]],
) -> List[str]:
    """Gather deduplicated English strings to translate in bulk per language."""
    items: List[str] = []
    # Group profiles
    for gk in GROUP_KEYS:
        gp = group_profiles_en[gk]
        for f in GROUP_PROFILE_FIELDS:
            v = gp[f]
            if isinstance(v, list):
                items.extend(v)
            else:
                items.append(v)
    # Plain (placeholder-free) analysis template strings
    for k, v in ANALYSIS_TEMPLATES_EN.items():
        if isinstance(v, list):
            for s in v:
                if not REQUIRED_PLACEHOLDERS_RE.search(s):
                    items.append(s)
        elif isinstance(v, str) and not REQUIRED_PLACEHOLDERS_RE.search(v):
            items.append(v)
    items.append(OFFLINE_ASSESS_TITLE_EN)
    # Reference 28 conditions
    for code in sorted(ref_en.keys()):
        rc = ref_en[code]
        for f in REFERENCE_STR_FIELDS:
            items.append(rc[f])
        for f in REFERENCE_LIST_FIELDS:
            items.extend(rc[f])
    # Catalog 852 conditions (name + trimmed description)
    for code in sorted(catalog_compact_en.keys()):
        cc = catalog_compact_en[code]
        items.append(cc["simple_name"])
        items.append(cc["description"])
    return list(dict.fromkeys(s for s in items if s and s.strip()))


def validate_bundle(
    bundle: Dict[str, Any],
    all_catalog_codes: Set[str],
    ref_codes: Set[str],
) -> Tuple[bool, List[str]]:
    """Zero-mistake 14-language validator checking coverage, emptiness, placeholders & script."""
    errors: List[str] = []
    for lang in ALL_LANGS:
        if lang not in bundle:
            errors.append(f"[{lang}] missing language pack")
            continue
        pack = bundle[lang]
        # 1. group_profiles (all 13)
        gps = pack.get("group_profiles") or {}
        if set(gps.keys()) != set(GROUP_KEYS):
            errors.append(f"[{lang}] group_profiles keys mismatch: got {len(gps)} expected 13")
        for gk in GROUP_KEYS:
            gp = gps.get(gk) or {}
            en_gp = bundle["en"]["group_profiles"][gk]
            for f in GROUP_PROFILE_FIELDS:
                v = gp.get(f)
                if isinstance(en_gp[f], list):
                    if not isinstance(v, list) or not v:
                        errors.append(f"[{lang}] group_profiles.{gk}.{f} empty list")
                    else:
                        for i, s in enumerate(v):
                            if not isinstance(s, str) or not s.strip():
                                errors.append(f"[{lang}] group_profiles.{gk}.{f}[{i}] empty")
                            elif lang != "en" and not has_native_script(s, lang):
                                errors.append(f"[{lang}] group_profiles.{gk}.{f}[{i}] no native script: {s[:40]!r}")
                else:
                    if not isinstance(v, str) or not v.strip():
                        errors.append(f"[{lang}] group_profiles.{gk}.{f} empty")
                    elif lang != "en" and not has_native_script(v, lang):
                        errors.append(f"[{lang}] group_profiles.{gk}.{f} no native script: {v[:40]!r}")

        # 2. analysis_templates (all 35 keys + exact placeholder sets)
        tpls = pack.get("analysis_templates") or {}
        if set(tpls.keys()) != set(ANALYSIS_TEMPLATES_EN.keys()):
            missing = sorted(set(ANALYSIS_TEMPLATES_EN.keys()) - set(tpls.keys()))
            extra = sorted(set(tpls.keys()) - set(ANALYSIS_TEMPLATES_EN.keys()))
            errors.append(f"[{lang}] analysis_templates keys mismatch missing={missing} extra={extra}")
        for k, en_v in ANALYSIS_TEMPLATES_EN.items():
            v = tpls.get(k)
            if isinstance(en_v, list):
                if not isinstance(v, list) or len(v) != len(en_v):
                    errors.append(f"[{lang}] analysis_templates.{k} list length mismatch")
                    continue
                for i, (en_s, s) in enumerate(zip(en_v, v)):
                    if not isinstance(s, str) or not s.strip():
                        errors.append(f"[{lang}] analysis_templates.{k}[{i}] empty")
                        continue
                    en_ph = sorted(REQUIRED_PLACEHOLDERS_RE.findall(en_s))
                    got_ph = sorted(REQUIRED_PLACEHOLDERS_RE.findall(s))
                    if en_ph != got_ph:
                        errors.append(f"[{lang}] analysis_templates.{k}[{i}] placeholders {got_ph} != {en_ph}")
                    if lang != "en" and not has_native_script(s, lang):
                        errors.append(f"[{lang}] analysis_templates.{k}[{i}] no native script: {s[:40]!r}")
            else:
                if not isinstance(v, str) or not v.strip():
                    errors.append(f"[{lang}] analysis_templates.{k} empty")
                    continue
                en_ph = sorted(REQUIRED_PLACEHOLDERS_RE.findall(en_v))
                got_ph = sorted(REQUIRED_PLACEHOLDERS_RE.findall(v))
                if en_ph != got_ph:
                    errors.append(f"[{lang}] analysis_templates.{k} placeholders {got_ph} != {en_ph}")
                if lang != "en" and not has_native_script(v, lang):
                    errors.append(f"[{lang}] analysis_templates.{k} no native script: {v[:40]!r}")

        # 2b. ui.offline_assess_title must reference 950 (not 65) and use native script
        oat = str((pack.get("ui") or {}).get("offline_assess_title") or "")
        if not oat.strip():
            errors.append(f"[{lang}] ui.offline_assess_title empty")
        elif "950" not in oat or "65" in oat or any(d in oat for d in ("৬৫", "୬୫", "६५")):
            errors.append(f"[{lang}] ui.offline_assess_title stale count: {oat!r}")
        elif lang != "en" and not has_native_script(oat, lang):
            errors.append(f"[{lang}] ui.offline_assess_title no native script: {oat[:40]!r}")

        # 3. conditions (all 950)
        conds = pack.get("conditions") or {}
        missing_codes = sorted(all_catalog_codes - set(conds.keys()))
        if missing_codes:
            errors.append(f"[{lang}] missing {len(missing_codes)} condition codes: {missing_codes[:5]}")
        for code in sorted(all_catalog_codes):
            c = conds.get(code) or {}
            sn = c.get("simple_name", "")
            desc = c.get("description", "")
            if not sn.strip():
                errors.append(f"[{lang}] {code}.simple_name empty")
            elif lang != "en" and not has_native_script(sn, lang):
                errors.append(f"[{lang}] {code}.simple_name no native script: {sn[:40]!r}")
            if not desc.strip():
                errors.append(f"[{lang}] {code}.description empty")
            elif lang != "en" and not has_native_script(desc, lang):
                errors.append(f"[{lang}] {code}.description no native script: {desc[:40]!r}")
            if code in ref_codes:
                for f in REFERENCE_STR_FIELDS:
                    rv = c.get(f, "")
                    if not isinstance(rv, str) or not rv.strip():
                        errors.append(f"[{lang}] ref {code}.{f} empty")
                    elif lang != "en" and not has_native_script(rv, lang):
                        errors.append(f"[{lang}] ref {code}.{f} no native script: {rv[:40]!r}")
                for f in REFERENCE_LIST_FIELDS:
                    rl = c.get(f)
                    if not isinstance(rl, list) or not rl:
                        errors.append(f"[{lang}] ref {code}.{f} empty list")
                    else:
                        for i, rs in enumerate(rl):
                            if not isinstance(rs, str) or not rs.strip():
                                errors.append(f"[{lang}] ref {code}.{f}[{i}] empty")
                            elif lang != "en" and not has_native_script(rs, lang):
                                errors.append(f"[{lang}] ref {code}.{f}[{i}] no native script: {rs[:40]!r}")

    return len(errors) == 0, errors


def main() -> None:
    t0 = time.time()
    print("[START] Building 950 skin diseases x 14 languages offline translation bundle...", flush=True)

    # 1. Load catalog & existing 70-condition bundle
    catalog = json.loads(gzip.open(CATALOG_PATH, "rt", encoding="utf-8").read())
    catalog_conditions: List[Dict[str, Any]] = catalog["conditions"]
    catalog_by_code = {c["code"]: c for c in catalog_conditions}
    all_catalog_codes = set(catalog_by_code.keys())
    assert len(all_catalog_codes) == 950, f"Expected 950 catalog codes, got {len(all_catalog_codes)}"

    existing_bundle: Dict[str, Any] = json.loads(gzip.open(BUNDLE_PATH, "rt", encoding="utf-8").read())
    group_profiles_en = build_group_profiles_en(catalog_conditions)
    ref_en = build_reference_en(catalog_by_code)
    catalog_compact_en = build_catalog_compact_en(catalog_conditions)
    ref_codes = set(ref_en.keys())
    print(
        f"[CATALOG] Total={len(all_catalog_codes)} | Core={len(existing_bundle['en']['conditions'])} "
        f"| Reference={len(ref_en)} | Catalog={len(catalog_compact_en)} | Groups={len(group_profiles_en)}",
        flush=True,
    )

    # 2. Check optional Gemini API key (NEVER print the key!)
    gemini_key = load_gemini_api_key()
    print(
        f"[GEMINI] API key {'FOUND (will polish 28 reference profiles)' if gemini_key else 'not set in .env (using CUDA local NLLB-200 for all tiers)'}.",
        flush=True,
    )

    # 3. Prepare English master pack preserving existing ui, suggested_prompts, and 70 core conditions
    new_bundle: Dict[str, Any] = {}
    en_existing = existing_bundle["en"]
    en_conds: Dict[str, Any] = {}
    for code, entry in en_existing["conditions"].items():
        copied = dict(entry)
        copied["clinical_group_key"] = catalog_by_code[code]["clinical_group"]
        en_conds[code] = copied
    for code, entry in ref_en.items():
        en_conds[code] = entry
    for code, entry in catalog_compact_en.items():
        en_conds[code] = entry
    en_ui = dict(en_existing["ui"])
    en_ui["offline_assess_title"] = OFFLINE_ASSESS_TITLE_EN
    new_bundle["en"] = {
        "ui": en_ui,
        "suggested_prompts": list(en_existing["suggested_prompts"]),
        "group_profiles": group_profiles_en,
        "analysis_templates": ANALYSIS_TEMPLATES_EN,
        "conditions": en_conds,
    }

    # 4. Collect unique English strings once
    unique_en = _collect_strings_for_nllb(group_profiles_en, ref_en, catalog_compact_en)
    print(f"[STRINGS] Deduplicated unique English strings to translate per language: {len(unique_en)}", flush=True)
    name_set = {cc["simple_name"] for cc in catalog_compact_en.values()} | {rc["simple_name"] for rc in ref_en.values()}

    # 5. Load CUDA-accelerated local NLLB-200 once
    translator = LocalNLLBTranslator(NLLB_MODEL_ID)

    # 6. Translate all 13 Indian languages
    for lang in [l for l in ALL_LANGS if l != "en"]:
        lt0 = time.time()
        translated_unique = translator.translate_many(
            unique_en, lang=lang, batch_size=56, max_length=160, max_new_tokens=144, num_beams=1
        )
        tr_map: Dict[str, str] = dict(zip(unique_en, translated_unique))

        # Validate & auto-retry any string missing expected native script
        retries = 0
        phonetic_fallbacks = 0
        for src in list(unique_en):
            val = tr_map[src]
            if not val.strip() or not has_native_script(val, lang):
                retries += 1
                fixed, used_ph = translator.retry_missing_script(src, lang, is_name=(src in name_set))
                tr_map[src] = fixed
                if used_ph:
                    phonetic_fallbacks += 1

        # Optional Gemini API polish for the 28 extended reference conditions
        gemini_polished = 0
        if gemini_key:
            ref_texts: List[str] = []
            for code in sorted(ref_en.keys()):
                rc = ref_en[code]
                for f in REFERENCE_STR_FIELDS:
                    ref_texts.append(rc[f])
                for f in REFERENCE_LIST_FIELDS:
                    ref_texts.extend(rc[f])
            ref_unique = list(dict.fromkeys(ref_texts))
            for i in range(0, len(ref_unique), 40):
                chunk = ref_unique[i : i + 40]
                g_out = gemini_translate_batch(chunk, lang, gemini_key)
                if g_out:
                    for src, g_val in zip(chunk, g_out):
                        if has_native_script(g_val, lang):
                            tr_map[src] = g_val
                            gemini_polished += 1

        # Assemble group_profiles
        gp_lang: Dict[str, Dict[str, Any]] = {}
        for gk in GROUP_KEYS:
            src_gp = group_profiles_en[gk]
            gp_lang[gk] = {
                f: ([tr_map[s] for s in src_gp[f]] if isinstance(src_gp[f], list) else tr_map[src_gp[f]])
                for f in GROUP_PROFILE_FIELDS
            }

        # Assemble analysis_templates with guaranteed intact placeholders
        tpl_lang: Dict[str, Any] = {}
        for k, en_v in ANALYSIS_TEMPLATES_EN.items():
            if isinstance(en_v, list):
                tpl_lang[k] = [
                    translate_template_safe(s, lang, translator, tr_map)
                    if REQUIRED_PLACEHOLDERS_RE.search(s)
                    else tr_map[s]
                    for s in en_v
                ]
            else:
                tpl_lang[k] = (
                    translate_template_safe(en_v, lang, translator, tr_map)
                    if REQUIRED_PLACEHOLDERS_RE.search(en_v)
                    else tr_map[en_v]
                )

        # Assemble conditions (preserve existing 70 core untouched + add clinical_group_key!)
        lang_existing = existing_bundle[lang]
        conds_lang: Dict[str, Any] = {}
        for code, entry in lang_existing["conditions"].items():
            copied = dict(entry)
            copied["clinical_group_key"] = catalog_by_code[code]["clinical_group"]
            conds_lang[code] = copied
        for code, rc in ref_en.items():
            entry: Dict[str, Any] = {"clinical_group_key": rc["clinical_group_key"]}
            for f in REFERENCE_STR_FIELDS:
                entry[f] = tr_map[rc[f]]
            for f in REFERENCE_LIST_FIELDS:
                entry[f] = [tr_map[s] for s in rc[f]]
            conds_lang[code] = entry
        for code, cc in catalog_compact_en.items():
            conds_lang[code] = {
                "simple_name": tr_map[cc["simple_name"]],
                "clinical_group_key": cc["clinical_group_key"],
                "description": tr_map[cc["description"]],
            }

        lang_ui = dict(lang_existing["ui"])
        oat_tr = tr_map[OFFLINE_ASSESS_TITLE_EN].translate(_INDIC_TO_ASCII_DIGITS).strip()
        if "950" not in oat_tr:
            oat_tr = f"{oat_tr} (950)"
        lang_ui["offline_assess_title"] = oat_tr
        new_bundle[lang] = {
            "ui": lang_ui,
            "suggested_prompts": list(lang_existing["suggested_prompts"]),
            "group_profiles": gp_lang,
            "analysis_templates": tpl_lang,
            "conditions": conds_lang,
        }
        elapsed_l = time.time() - lt0
        print(
            f"[LANG {lang.upper()}] 950 conds | 13 groups | {len(ANALYSIS_TEMPLATES_EN)} templates | "
            f"retries={retries} | phonetic_fb={phonetic_fallbacks} | gemini_polished={gemini_polished} | "
            f"time={elapsed_l:.1f}s",
            flush=True,
        )

    # 7. Built-in Zero-Mistake 14-Language Validator
    ok, errors = validate_bundle(new_bundle, all_catalog_codes, ref_codes)
    print(f"[VALIDATE] Passed={ok} | ErrorCount={len(errors)}", flush=True)
    if not ok:
        for e in errors[:25]:
            print(f"  ERROR: {e}", flush=True)
        raise SystemExit(1)

    # 8. Atomic gzipped save + read-back verification
    payload = json.dumps(new_bundle, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    tmp_path = BUNDLE_PATH.with_suffix(".gz.tmp")
    with gzip.open(tmp_path, "wb", compresslevel=9) as fh:
        fh.write(payload)
    # Read-back check
    check = json.loads(gzip.open(tmp_path, "rt", encoding="utf-8").read())
    assert len(check) == 14 and all(len(check[l]["conditions"]) == 950 for l in ALL_LANGS)
    size_bytes = tmp_path.stat().st_size
    size_mb = size_bytes / (1024 * 1024)
    os.replace(tmp_path, BUNDLE_PATH)

    total_sec = time.time() - t0
    print(
        f"[DONE] Saved {BUNDLE_PATH} | raw={len(payload)/(1024*1024):.2f} MB | "
        f"gzip={size_mb:.2f} MB ({size_bytes} bytes) | total_time={total_sec:.1f}s",
        flush=True,
    )


if __name__ == "__main__":
    main()
