#!/usr/bin/env python3
"""
Harvest and build the authoritative DermaScan AI Skin Disease Encyclopedia seed catalog.

Combines ONLY open, key-free public biomedical APIs:
  1. DermaScan Core Clinical (7 HAM10000 dermoscopic + 65 clinical + 28 extended reference = 98 unique codes)
  2. NIH NLM Clinical Tables ICD-10-CM API (L00-L99, C43-C44, D03-D04, D22-D23, B00-B09, B35-B36, B85-B88, Q80-Q82)
  3. NIH NLM Clinical Tables Conditions API (consumer names, synonyms, ICD-10-CM codes, MedlinePlus URLs)
  4. Wikipedia Action API (List_of_skin_conditions + batch extracts/URLs, CC-BY-SA)
  5. NIH MedlinePlus Health Topics API (official consumer summaries & URLs for major conditions)

Output:
  backend/assets/skin_disease_catalog.json.gz  (target ~750-950 clean, distinct conditions, < 2 MB gzipped)

Usage:
  cd backend
  python ml/harvest_skin_diseases.py
"""

from __future__ import annotations

import concurrent.futures
import gzip
import html
import json
import os
import re
import sys
import threading
import time
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import requests

# Ensure backend/ is importable whether run as script or module
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from ml.categories import CATEGORY_INFO, HAM10000_CLASSES
from ml.clinical_categories import CLINICAL_CATEGORY_INFO, CLINICAL_CLASSES
from ml.condition_diagnosis_profiles import (
    EXTENDED_REFERENCE_CONDITIONS,
    _GROUP_PROFILES,
    get_condition_diagnosis_profile,
)

USER_AGENT = (
    "DermaScanAI/1.0 "
    "(https://github.com/abhinivesh07-gif/DERMASCAN-; educational-health-assistant)"
)
HEADERS = {"User-Agent": USER_AGENT, "Accept": "application/json, text/xml, */*"}

OUTPUT_PATH = BACKEND_DIR / "assets" / "skin_disease_catalog.json.gz"
CATALOG_VERSION = "2.0.0"
TARGET_MAX_CONDITIONS = 950
MIN_EXPECTED_CONDITIONS = 600
CODE_RE = re.compile(r"^[a-z0-9_]{2,60}$")

# Shared thread-local requests.Session for polite connection reuse
_tls = threading.local()


def _session() -> requests.Session:
    s = getattr(_tls, "session", None)
    if s is None:
        s = requests.Session()
        s.headers.update(HEADERS)
        _tls.session = s
    return s


def _get_with_retry(
    url: str,
    params: Optional[Dict[str, Any]] = None,
    timeout: int = 18,
    retries: int = 3,
    backoff: float = 0.8,
) -> Optional[requests.Response]:
    for attempt in range(retries):
        try:
            resp = _session().get(url, params=params, timeout=timeout)
            if resp.status_code == 200:
                return resp
            if resp.status_code in (429, 500, 502, 503, 504):
                time.sleep(backoff * (2 ** attempt))
                continue
            return None
        except requests.RequestException:
            time.sleep(backoff * (2 ** attempt))
    return None


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _strip_accents(text: str) -> str:
    norm = unicodedata.normalize("NFKD", text or "")
    return "".join(ch for ch in norm if not unicodedata.combining(ch))


def _slugify_code(text: str, max_len: int = 60) -> str:
    s = _strip_accents(text).lower()
    # Strip parenthetical notes for cleaner codes
    s = re.sub(r"\([^)]*\)", " ", s)
    s = s.replace("&", " and ").replace("/", " ").replace("-", " ").replace("'", "")
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    s = re.sub(r"_+", "_", s)
    if len(s) > max_len:
        # Trim on word boundary when possible
        cut = s[:max_len]
        if "_" in cut and cut[-1] != "_" and (max_len < len(s) and s[max_len] != "_"):
            head = cut.rsplit("_", 1)[0]
            if len(head) >= 12:
                cut = head
        s = cut.strip("_")
    return s


def _norm_key(text: str) -> str:
    s = _strip_accents(text).lower()
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"\b(of the|of|the|and|disease|syndrome|disorder|condition|skin)\b", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    return re.sub(r"\s+", " ", s)


def _norm_exact(text: str) -> str:
    s = _strip_accents(text).lower()
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    return re.sub(r"\s+", " ", s)


def _clean_text(text: str) -> str:
    if not text:
        return ""
    s = html.unescape(re.sub(r"<[^>]+>", "", text))
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _truncate_sentences(text: str, max_chars: int = 620) -> str:
    s = _clean_text(text)
    if len(s) <= max_chars:
        return s
    cut = s[:max_chars]
    last_dot = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    if last_dot >= 160:
        return cut[: last_dot + 1].strip()
    return cut.rsplit(" ", 1)[0].strip() + "..."


def _dedupe_list(items: Iterable[str], max_items: Optional[int] = None) -> List[str]:
    out: List[str] = []
    seen: Set[str] = set()
    for item in items:
        c = _clean_text(str(item))
        if not c:
            continue
        k = c.lower()
        if k in seen:
            continue
        seen.add(k)
        out.append(c)
        if max_items and len(out) >= max_items:
            break
    return out


# ---------------------------------------------------------------------------
# Clinical group, urgency, and risk normalization
# ---------------------------------------------------------------------------

VALID_GROUPS = {
    "malignant",
    "inflammatory",
    "fungal",
    "bacterial",
    "viral",
    "parasitic",
    "autoimmune",
    "pigment",
    "hair_nail",
    "benign_growth",
    "vascular",
    "genetic",
    "other",
}

_GROUP_TO_PROFILE_KEY = {
    "malignant": "malignant",
    "inflammatory": "inflammatory",
    "fungal": "fungal",
    "bacterial": "bacterial",
    "viral": "viral",
    "parasitic": "parasitic",
    "autoimmune": "autoimmune_emergency",
    "pigment": "pigment_hair_nail",
    "hair_nail": "pigment_hair_nail",
    "benign_growth": "benign_or_rare",
    "vascular": "benign_or_rare",
    "genetic": "benign_or_rare",
    "other": "benign_or_rare",
}

_EMERGENCY_HINTS = (
    "stevens-johnson", "stevens johnson", "toxic epidermal necrolysis",
    "necrotizing", "staphylococcal scalded skin", "purpura fulminans",
    "meningococc", "anthrax", "anaphylax", "angioedema", "cellulitis",
    "gas gangrene", "scalded skin", "toxic shock",
)

_HIGH_RISK_HINTS = (
    "melanoma", "carcinoma", "sarcoma", "lymphoma", "mycosis fungoides",
    "sezary", "merkel cell", "paget disease", "bowen", "malignan",
    "pemphigus", "pemphigoid", "bullous", "lupus", "dermatomyositis",
    "vasculitis", "pyoderma gangrenosum", "calciphylaxis", "dress syndrome",
    "erythroderma", "kaposi", "xeroderma pigmentosum", "epidermolysis bullosa",
    "erythema multiforme", "leprosy", "cutaneous anthrax", "erysipelas",
    "impetigo", "shingles", "herpes zoster", "eczema herpeticum",
    "hemorrhagic", "meningit", "sepsis",
)


def classify_clinical_group(
    name: str,
    raw_group: str = "",
    description: str = "",
    icd10_codes: Optional[List[str]] = None,
) -> str:
    txt = f"{raw_group} {name} {description[:220]}".lower()
    icds = [c.upper() for c in (icd10_codes or [])]

    # Strong explicit name-first overrides so descriptions mentioning "hair follicles"
    # or "rhinophyma" never misclassify classic conditions like acne, rosacea, or keratoacanthoma.
    nl = f"{name} {raw_group}".lower()
    if any(k in nl for k in ("pyoderma gangrenosum",)):
        return "autoimmune"
    if any(k in nl for k in ("angioedema", "urticaria", "hives")):
        return "inflammatory"
    if any(k in nl for k in ("acne", "rosacea", "folliculitis", "hidradenitis", "pseudofolliculitis", "miliaria")):
        return "inflammatory"
    if any(k in nl for k in ("keratoacanthoma",)):
        return "benign_growth"
    if any(k in nl for k in ("erysipelas",)):
        return "bacterial"
    if any(k in nl for k in ("erythema nodosum", "lichen sclerosus", "perioral dermatitis", "eczema", "psoriasis")):
        return "inflammatory"

    # ICD-10 prefix strong signals
    if any(c.startswith(("C43", "C44", "D03", "D04", "C84")) for c in icds):
        return "malignant"
    if any(c.startswith(("B35", "B36", "B37", "B38", "B39", "B40", "B41", "B42", "B43", "B44", "B45", "B46", "B47", "B48")) for c in icds):
        return "fungal"
    if any(c.startswith(("B85", "B86", "B87", "B88")) for c in icds):
        return "parasitic"
    if any(c.startswith(("B00", "B01", "B02", "B03", "B04", "B05", "B06", "B07", "B08", "B09")) for c in icds):
        return "viral"
    if any(c.startswith(("Q80", "Q81", "Q82", "Q84")) for c in icds):
        return "genetic"
    if any(c.startswith(("D22", "D23")) for c in icds):
        return "benign_growth"
    if any(c.startswith(("L00", "L01", "L02", "L03", "L04", "L05", "L08")) for c in icds):
        return "bacterial"
    if any(c.startswith(("L10", "L11", "L12", "L13", "L14", "L93", "L94", "L95")) for c in icds):
        return "autoimmune"
    if any(c.startswith(("L60", "L62", "L63", "L64", "L65", "L66", "L67", "L68", "L75")) for c in icds):
        return "hair_nail"
    if any(c.startswith(("L80", "L81")) for c in icds):
        return "pigment"

    # Keyword classification
    if any(k in txt for k in (
        "melanoma", "carcinoma", "sarcoma", "lymphoma", "mycosis fungoides",
        "sezary", "malignan", "cancer", "neoplasm of skin", "merkel cell",
        "pre-malignant", "premalignant", "bowen", "actinic keratosis", "lentigo maligna",
        "extramammary paget", "angiosarcoma", "dermatofibrosarcoma",
    )):
        return "malignant"
    if any(k in txt for k in (
        "tinea", "fungal", "mycos", "candida", "candidias", "yeast", "dermatophyt",
        "ringworm", "onychomycos", "aspergill", "sporotrich", "chromoblast",
        "mycetoma", "malassezia", "piedra", "favus", "blastomycos", "histoplasmos",
    )):
        return "fungal"
    if any(k in txt for k in (
        "scabies", "lice", "louse", "pediculos", "infestation", "parasit",
        "larva migrans", "myiasis", "tick", "flea", "bedbug", "mite",
        "leishmanias", "insect bite", "arthropod", "tungias", "onchocerc",
        "dracuncul", "gnathostom", "trombicul", "chigger", "demodex",
    )):
        return "parasitic"
    if any(k in txt for k in (
        "herpes", "shingles", "zoster", "varicella", "chickenpox", "measles",
        "rubella", "molluscum", "wart", "verruca", "hpv", "papillomavirus",
        "viral", "pox", "monkeypox", "mpox", "roseola", "erythema infectiosum",
        "hand, foot", "hand foot", "coxsackie", "orf", "milker", "exanthem",
        "condyloma", "parvovirus", "enterovirus",
    )):
        return "viral"
    if any(k in txt for k in (
        "bacterial", "staphylococc", "streptococc", "impetigo", "cellulitis",
        "erysipelas", "abscess", "furuncle", "carbuncle", "boil", "folliculitis",
        "ecthyma", "erythrasma", "anthrax", "leprosy", "hansen", "mycobacter",
        "necrotizing fasciitis", "syphilis", "lyme", "bartonella", "tularemia",
        "nocardia", "actinomycos", "pyoderma", "paronychia", "pitted keratolysis",
        "trichomycosis", "scalded skin", "ritter", "buruli", "yaws", "pinta",
    )):
        return "bacterial"
    if any(k in txt for k in (
        "pemphigus", "pemphigoid", "bullous", "autoimmune", "lupus",
        "dermatomyositis", "scleroderma", "morphea", "stevens-johnson",
        "stevens johnson", "toxic epidermal", "epidermolysis bullosa acquisita",
        "dermatitis herpetiformis", "behcet", "graft-versus-host",
        "erythema multiforme", "drug eruption", "drug reaction", "dress syndrome",
        "sarcoidos", "polyarteritis", "sjogren", "mixed connective",
    )):
        return "autoimmune"
    if any(k in txt for k in (
        "angioma", "hemangioma", "haemangioma", "vascular", "vasculitis",
        "purpura", "petechi", "telangiectas", "raynaud", "chilblain", "pernio",
        "stasis", "venous ulcer", "livedo", "erythema ab igne", "erythromelalgia",
        "frostbite", "acrocyanosis", "spider nevus", "port-wine", "lymphangioma",
        "pyogenic granuloma", "angiokeratoma", "glomangioma", "glomus tumor",
        "thrombophlebitis", "arterial ulcer", "calciphylaxis",
    )):
        return "vascular"
    if any(k in txt for k in (
        "alopecia", "hair", "hirsutism", "hypertrichos", "trichotilloman",
        "effluvium", "baldness", "canities", "nail", "onych", "koilonych",
        "beau's", "clubbing", "leuconych", "leukonych", "melanonych",
        "pachyonych", "ingrown", "trichorrhexis", "monilethrix", "folliculitis decalvans",
        "pseudopelade", "frontal fibrosing", "hyperhidrosis", "anhidrosis",
        "bromhidrosis", "chromhidrosis", "miliaria",
    )):
        return "hair_nail"
    if any(k in txt for k in (
        "vitiligo", "melasma", "pigment", "hyperpigment", "hypopigment",
        "albinism", "lentigo", "freckle", "ephelid", "chloasma", "ochronos",
        "ashy dermatosis", "acanthosis nigricans", "dyschromia", "leukoderma",
        "piebaldism", "poikiloderma", "argyria", "carotenemia", "cafe au lait",
        "café au lait", "nevus of ota", "nevus of ito", "mongolian spot",
        "pityriasis alba", "idiopathic guttate hypomelanosis", "depigment",
    )):
        return "pigment"
    if any(k in txt for k in (
        "ichthyosis", "congenital", "hereditary", "genetic", "syndrome",
        "neurofibromatos", "tuberous sclerosis", "ehlers-danlos", "darier",
        "hailey-hailey", "keratoderma", "incontinentia pigmenti", "porokeratos",
        "epidermolysis bullosa", "pseudoxanthoma", "progeria", "dyskeratosis congenita",
        "netherton", "peutz-jeghers", "gardner", "cowden", "gorlin", "rothmund",
        "bloom", "ataxia telangiectasia", "waardenburg", "albright", "cutis laxa",
        "aplasia cutis", "ectodermal dysplasia", "pachydermoperiostos",
    )):
        return "genetic"
    if any(k in txt for k in (
        "keratosis", "nevus", "naevus", "mole", "cyst", "lipoma", "fibroma",
        "dermatofibroma", "keloid", "scar", "skin tag", "acrochordon",
        "xanthoma", "xanthelasma", "syringoma", "milia", "milium", "corn",
        "callus", "polyp", "papilloma", "pilomatricoma", "trichoepithelioma",
        "sebaceous hyperplasia", "fordyce", "keratoacanthoma", "benign",
        "neuroma", "schwannoma", "leiomyoma", "osteoma cutis", "rhinophyma",
        "chondrodermatitis", "ganglion", "mucocele", "digital mucous",
    )):
        return "benign_growth"
    if any(k in txt for k in (
        "dermatitis", "eczema", "psoriasis", "rosacea", "acne", "urticaria",
        "hives", "lichen", "pruritus", "prurigo", "erythema", "pityriasis",
        "intertrigo", "rash", "cheilitis", "granuloma", "hidradenitis",
        "sunburn", "photodermat", "polymorphous light", "inflammatory",
        "psoriatic", "seborrheic", "nummular", "dyshidrotic", "pompholyx",
        "perioral", "pustulosis", "sneddon", "sweet", "wells", "panniculitis",
        "erythema nodosum", "necrobiosis", "elastosis", "exfoliative", "xerosis",
    )):
        return "inflammatory"

    return "other"


def infer_urgency_and_risk(
    name: str,
    clinical_group: str,
    description: str = "",
    existing_urgency: Optional[str] = None,
) -> Tuple[str, str]:
    if existing_urgency in ("emergency", "high", "moderate", "routine"):
        urgency = existing_urgency
    else:
        txt = f"{name} {description[:220]}".lower()
        if any(h in txt for h in _EMERGENCY_HINTS):
            urgency = "emergency"
        elif clinical_group == "malignant" or any(h in txt for h in _HIGH_RISK_HINTS):
            urgency = "high"
        elif clinical_group in ("autoimmune", "bacterial", "viral", "fungal", "parasitic", "inflammatory", "vascular"):
            urgency = "moderate"
        else:
            urgency = "routine"

    risk_level = (
        "high"
        if urgency in ("emergency", "high") or clinical_group == "malignant"
        else "standard"
    )
    return urgency, risk_level


def _build_group_fallback_fields(clinical_group: str, name: str, urgency: str) -> Dict[str, Any]:
    prof_key = _GROUP_TO_PROFILE_KEY.get(clinical_group, "benign_or_rare")
    tpl = _GROUP_PROFILES[prof_key]

    # Slightly tailor vascular/genetic/hair_nail where generic template could feel off
    common_sites = tpl["common_body_sites"]
    contagious = tpl["contagious_status"]
    if clinical_group == "vascular":
        common_sites = "Face, trunk, lower legs, ankles, hands, feet, and mucosal or nail-fold areas."
        contagious = "Not contagious — vascular or circulatory skin condition."
    elif clinical_group == "hair_nail":
        common_sites = "Scalp, eyebrows, eyelashes, beard area, fingernails, and toenails."
        contagious = "Usually not contagious (except infectious causes such as tinea capitis or fungal nail infections)."
    elif clinical_group == "genetic":
        common_sites = "May affect widespread skin surfaces, palms/soles, scalp, skin folds, or nails depending on the inherited trait."
        contagious = "Not contagious — inherited genetic skin condition."

    triage_map = {
        "emergency": f"POTENTIALLY URGENT/SERIOUS CONDITION ({name}). Seek same-day urgent or emergency medical care — especially with fever, rapid spread, blistering, or systemic symptoms.",
        "high": f"High-priority dermatological condition ({name}). Prompt in-person evaluation by a qualified dermatologist or physician is strongly recommended.",
        "moderate": f"Medical evaluation is recommended for {name} to confirm the diagnosis and rule out similar-looking conditions.",
        "routine": f"{name} is typically evaluated during a routine dermatology or primary care visit; seek earlier care if rapidly changing, painful, or infected.",
    }

    return {
        "possible_causes": list(tpl["possible_causes"]),
        "diagnostic_methods_used_by_doctors": list(tpl["diagnostic_methods_used_by_doctors"]),
        "differential_diagnoses": list(tpl["differential_diagnoses"]),
        "common_body_sites": common_sites,
        "contagious_status": contagious,
        "self_care_and_prevention": list(tpl["self_care_and_prevention"]),
        "when_to_seek_urgent_care": list(tpl["when_to_seek_urgent_care"]),
        "triage_note": triage_map.get(urgency, triage_map["routine"]),
    }


def _default_symptoms_for_group(clinical_group: str) -> List[str]:
    mapping = {
        "malignant": ["New, asymmetric, or evolving skin spot or growth", "Irregular borders, varied color, bleeding, or non-healing sore"],
        "inflammatory": ["Localized or widespread redness, discoloration, or scaling", "Itching, burning, dryness, or mild skin swelling"],
        "fungal": ["Scaly, peeling, or ring-shaped itchy skin patches", "Worsening with warmth, sweating, or moisture"],
        "bacterial": ["Warm, tender, red or swollen skin area", "Possible pustules, crusting, oozing, or abscess formation"],
        "viral": ["Grouped bumps, vesicles, blisters, or wart-like growths", "Possible tingling, itching, soreness, or mild systemic malaise"],
        "parasitic": ["Intensely itchy bumps or tracks, often worse at night", "Localized bites or irritation in exposed areas or skin folds"],
        "autoimmune": ["Persistent plaques, blisters, erosions, or mottled rash", "Possible mucosal involvement, photosensitivity, or systemic symptoms"],
        "pigment": ["Noticeable lighter (hypopigmented) or darker (hyperpigmented) patches", "Usually flat without bleeding or rapid nodularity"],
        "hair_nail": ["Changes in hair density, shedding, scalp scale, or follicle bumps", "Nail discoloration, thickening, brittleness, or lifting"],
        "benign_growth": ["Well-defined slow-growing bump, plaque, cyst, or skin-colored growth", "Typically stable and painless unless irritated or traumatized"],
        "vascular": ["Red, purple, blue, or blanching/non-blanching skin discoloration", "Possible visible small vessels, swelling, or sensitivity to cold/heat"],
        "genetic": ["Early-onset or persistent scaling, blistering, pigment, or skin-structure changes", "Often lifelong course with possible family history"],
        "other": ["Visible change in skin color, texture, or surface integrity", "May vary in appearance across skin tones"],
    }
    return list(mapping.get(clinical_group, mapping["other"]))


# ---------------------------------------------------------------------------
# Known ICD-10-CM & canonical hints for core 98 DermaScan classes
# ---------------------------------------------------------------------------

CORE_ICD10_HINTS: Dict[str, List[str]] = {
    "akiec": ["L57.0", "D04.9"],
    "bcc": ["C44.91"],
    "bkl": ["L82.1", "L81.4"],
    "df": ["D23.9"],
    "mel": ["C43.9"],
    "nv": ["D22.9"],
    "vasc": ["D18.01", "I78.1"],
    "acne": ["L70.0"],
    "eczema": ["L30.9", "L30.1"],
    "atopic_dermatitis": ["L20.9"],
    "psoriasis": ["L40.0"],
    "rosacea": ["L71.9"],
    "seborrheic_dermatitis": ["L21.9"],
    "contact_dermatitis": ["L25.9", "L23.9", "L24.9"],
    "urticaria": ["L50.9"],
    "pityriasis_rosea": ["L42"],
    "lichen_planus": ["L43.9"],
    "lichen_simplex_chronicus": ["L28.0"],
    "perioral_dermatitis": ["L71.0"],
    "stasis_dermatitis": ["I87.2"],
    "prurigo_nodularis": ["L28.1"],
    "scc": ["C44.92"],
    "ack": ["L57.0"],
    "sek": ["L82.1"],
    "nev": ["D22.9"],
    "dermatofibroma": ["D23.9"],
    "kaposi_sarcoma": ["C46.0"],
    "mycosis_fungoides": ["C84.00"],
    "pyogenic_granuloma": ["L98.0"],
    "keloid": ["L91.0"],
    "epidermal_pilar_cyst": ["L72.0", "L72.1"],
    "tinea_ringworm": ["B35.4", "B35.3"],
    "tinea_versicolor": ["B36.0"],
    "nail_fungus": ["B35.1"],
    "folliculitis": ["L73.9"],
    "impetigo": ["L01.00"],
    "cellulitis": ["L03.90"],
    "boils_abscess": ["L02.91", "L02.92"],
    "paronychia": ["L03.019"],
    "cold_sores": ["B00.1"],
    "shingles": ["B02.9"],
    "chickenpox_viral_exanthem": ["B01.9"],
    "warts": ["B07.9"],
    "molluscum_contagiosum": ["B08.1"],
    "scabies": ["B86"],
    "insect_bite": ["W57.XXXA", "T14.8"],
    "vitiligo": ["L80"],
    "melasma": ["L81.1"],
    "alopecia_areata": ["L63.9"],
    "acanthosis_nigricans": ["L83"],
    "keratosis_pilaris": ["L11.0"],
    "milia": ["L72.0"],
    "hidradenitis_suppurativa": ["L73.2"],
    "drug_eruption": ["L27.0"],
    "erythema_multiforme": ["L51.9"],
    "stevens_johnson_syndrome": ["L51.1", "L51.2"],
    "erythema_nodosum": ["L52"],
    "granuloma_annulare": ["L92.0"],
    "cutaneous_lupus": ["L93.0", "L93.1"],
    "dermatomyositis": ["M33.10"],
    "scleroderma": ["L94.0", "M34.9"],
    "autoimmune_bullous": ["L10.9", "L12.0"],
    "vasculitis": ["L95.9"],
    "ichthyosis_vulgaris": ["Q80.0"],
    "pityriasis_rubra_pilaris": ["L44.0"],
    "hailey_hailey_disease": ["Q82.8"],
    "neurofibromatosis": ["Q85.00"],
    "necrobiosis_lipoidica": ["L92.1"],
    "porokeratosis": ["L85.8"],
    "photodermatitis": ["L56.9"],
    "miliaria_prickly_heat": ["L74.3"],
    "xerosis_dry_skin": ["L85.3"],
    "pih_dark_spots": ["L81.0"],
    "acrochordons_skin_tags": ["L91.8"],
    "corns_calluses": ["L84"],
    "pityriasis_alba": ["L30.5"],
    "cutaneous_candidiasis": ["B37.2"],
    "angular_cheilitis": ["K13.0"],
    "striae_stretch_marks": ["L90.6"],
    "sunburn": ["L55.9"],
    "pseudofolliculitis_razor_bumps": ["L73.1"],
    "lipoma": ["D17.9"],
    "cherry_angioma": ["D18.01"],
    "lichen_planus_pigmentosus": ["L43.8"],
    "hand_foot_mouth": ["B08.4"],
    "erythrasma": ["L08.1"],
    "intertrigo": ["L30.4"],
    "dyshidrotic_eczema": ["L30.1"],
    "nummular_eczema": ["L30.0"],
    "chilblains_pernio": ["T69.1XXA"],
    "fordyce_spots": ["Q38.6"],
    "sebaceous_hyperplasia": ["L72.8"],
    "xanthelasma": ["H02.60"],
    "hyperhidrosis": ["L74.519", "R61"],
    "onycholysis_brittle_nails": ["L60.1"],
    "polymorphous_light_eruption": ["L56.4"],
    "cracked_heels_fissures": ["L85.9"],
    "drug_induced_pigmentation": ["L81.8"],
}

# Alias map so harvested duplicates merge into core DermaScan codes cleanly
CORE_SYNONYM_ALIASES: Dict[str, str] = {
    "acne vulgaris": "acne",
    "acne": "acne",
    "basal cell carcinoma": "bcc",
    "squamous cell carcinoma": "scc",
    "squamous cell carcinoma of skin": "scc",
    "bowen disease": "scc",
    "bowens disease": "scc",
    "melanoma": "mel",
    "malignant melanoma": "mel",
    "actinic keratosis": "ack",
    "solar keratosis": "ack",
    "seborrheic keratosis": "sek",
    "seborrhoeic keratosis": "sek",
    "melanocytic nevus": "nev",
    "melanocytic naevus": "nev",
    "mole": "nev",
    "nevus": "nev",
    "dermatofibroma": "dermatofibroma",
    "atopic dermatitis": "atopic_dermatitis",
    "atopic eczema": "atopic_dermatitis",
    "eczema": "eczema",
    "dermatitis": "eczema",
    "psoriasis": "psoriasis",
    "plaque psoriasis": "psoriasis",
    "rosacea": "rosacea",
    "seborrheic dermatitis": "seborrheic_dermatitis",
    "seborrhoeic dermatitis": "seborrheic_dermatitis",
    "dandruff": "seborrheic_dermatitis",
    "contact dermatitis": "contact_dermatitis",
    "allergic contact dermatitis": "contact_dermatitis",
    "irritant contact dermatitis": "contact_dermatitis",
    "urticaria": "urticaria",
    "hives": "urticaria",
    "pityriasis rosea": "pityriasis_rosea",
    "lichen planus": "lichen_planus",
    "lichen simplex chronicus": "lichen_simplex_chronicus",
    "neurodermatitis": "lichen_simplex_chronicus",
    "perioral dermatitis": "perioral_dermatitis",
    "stasis dermatitis": "stasis_dermatitis",
    "venous eczema": "stasis_dermatitis",
    "prurigo nodularis": "prurigo_nodularis",
    "kaposi sarcoma": "kaposi_sarcoma",
    "kaposis sarcoma": "kaposi_sarcoma",
    "mycosis fungoides": "mycosis_fungoides",
    "pyogenic granuloma": "pyogenic_granuloma",
    "lobular capillary hemangioma": "pyogenic_granuloma",
    "keloid": "keloid",
    "hypertrophic scar": "keloid",
    "epidermoid cyst": "epidermal_pilar_cyst",
    "epidermal cyst": "epidermal_pilar_cyst",
    "pilar cyst": "epidermal_pilar_cyst",
    "trichilemmal cyst": "epidermal_pilar_cyst",
    "sebaceous cyst": "epidermal_pilar_cyst",
    "tinea corporis": "tinea_ringworm",
    "ringworm": "tinea_ringworm",
    "tinea pedis": "tinea_ringworm",
    "athletes foot": "tinea_ringworm",
    "tinea cruris": "tinea_ringworm",
    "jock itch": "tinea_ringworm",
    "tinea versicolor": "tinea_versicolor",
    "pityriasis versicolor": "tinea_versicolor",
    "onychomycosis": "nail_fungus",
    "tinea unguium": "nail_fungus",
    "nail fungus": "nail_fungus",
    "folliculitis": "folliculitis",
    "impetigo": "impetigo",
    "cellulitis": "cellulitis",
    "boil": "boils_abscess",
    "furuncle": "boils_abscess",
    "carbuncle": "boils_abscess",
    "cutaneous abscess": "boils_abscess",
    "skin abscess": "boils_abscess",
    "paronychia": "paronychia",
    "herpes labialis": "cold_sores",
    "cold sore": "cold_sores",
    "cold sores": "cold_sores",
    "herpes simplex": "cold_sores",
    "shingles": "shingles",
    "herpes zoster": "shingles",
    "chickenpox": "chickenpox_viral_exanthem",
    "varicella": "chickenpox_viral_exanthem",
    "wart": "warts",
    "warts": "warts",
    "verruca": "warts",
    "verruca vulgaris": "warts",
    "plantar wart": "warts",
    "molluscum contagiosum": "molluscum_contagiosum",
    "scabies": "scabies",
    "vitiligo": "vitiligo",
    "melasma": "melasma",
    "chloasma": "melasma",
    "alopecia areata": "alopecia_areata",
    "acanthosis nigricans": "acanthosis_nigricans",
    "keratosis pilaris": "keratosis_pilaris",
    "milia": "milia",
    "milium": "milia",
    "hidradenitis suppurativa": "hidradenitis_suppurativa",
    "acne inversa": "hidradenitis_suppurativa",
    "drug eruption": "drug_eruption",
    "erythema multiforme": "erythema_multiforme",
    "stevens johnson syndrome": "stevens_johnson_syndrome",
    "erythema nodosum": "erythema_nodosum",
    "granuloma annulare": "granuloma_annulare",
    "cutaneous lupus erythematosus": "cutaneous_lupus",
    "discoid lupus erythematosus": "cutaneous_lupus",
    "subacute cutaneous lupus erythematosus": "cutaneous_lupus",
    "dermatomyositis": "dermatomyositis",
    "scleroderma": "scleroderma",
    "ichthyosis vulgaris": "ichthyosis_vulgaris",
    "pityriasis rubra pilaris": "pityriasis_rubra_pilaris",
    "hailey hailey disease": "hailey_hailey_disease",
    "familial benign chronic pemphigus": "hailey_hailey_disease",
    "neurofibromatosis": "neurofibromatosis",
    "necrobiosis lipoidica": "necrobiosis_lipoidica",
    "porokeratosis": "porokeratosis",
    "photodermatitis": "photodermatitis",
    "miliaria": "miliaria_prickly_heat",
    "heat rash": "miliaria_prickly_heat",
    "prickly heat": "miliaria_prickly_heat",
    "xerosis": "xerosis_dry_skin",
    "xerosis cutis": "xerosis_dry_skin",
    "dry skin": "xerosis_dry_skin",
    "post inflammatory hyperpigmentation": "pih_dark_spots",
    "acrochordon": "acrochordons_skin_tags",
    "skin tag": "acrochordons_skin_tags",
    "corns and calluses": "corns_calluses",
    "callus": "corns_calluses",
    "pityriasis alba": "pityriasis_alba",
    "cutaneous candidiasis": "cutaneous_candidiasis",
    "angular cheilitis": "angular_cheilitis",
    "stretch marks": "striae_stretch_marks",
    "striae": "striae_stretch_marks",
    "striae distensae": "striae_stretch_marks",
    "sunburn": "sunburn",
    "pseudofolliculitis barbae": "pseudofolliculitis_razor_bumps",
    "ingrown hair": "pseudofolliculitis_razor_bumps",
    "lipoma": "lipoma",
    "cherry angioma": "cherry_angioma",
    "campbell de morgan spot": "cherry_angioma",
    "lichen planus pigmentosus": "lichen_planus_pigmentosus",
    "hand foot and mouth disease": "hand_foot_mouth",
    "erythrasma": "erythrasma",
    "intertrigo": "intertrigo",
    "dyshidrotic eczema": "dyshidrotic_eczema",
    "pompholyx": "dyshidrotic_eczema",
    "dyshidrosis": "dyshidrotic_eczema",
    "nummular eczema": "nummular_eczema",
    "nummular dermatitis": "nummular_eczema",
    "discoid eczema": "nummular_eczema",
    "chilblains": "chilblains_pernio",
    "pernio": "chilblains_pernio",
    "fordyce spots": "fordyce_spots",
    "fordyce spot": "fordyce_spots",
    "sebaceous hyperplasia": "sebaceous_hyperplasia",
    "xanthelasma": "xanthelasma",
    "hyperhidrosis": "hyperhidrosis",
    "onycholysis": "onycholysis_brittle_nails",
    "polymorphous light eruption": "polymorphous_light_eruption",
    "polymorphic light eruption": "polymorphous_light_eruption",
    "cracked heels": "cracked_heels_fissures",
    "insect bite": "insect_bite",
    "arthropod bite": "insect_bite",
    "cutaneous vasculitis": "vasculitis",
    "leukocytoclastic vasculitis": "vasculitis",
    "hypersensitivity vasculitis": "vasculitis",
}


# ---------------------------------------------------------------------------
# Stage 1: Load the 98 unique DermaScan Core Conditions
# ---------------------------------------------------------------------------

def load_core_conditions(now_iso: str) -> Dict[str, Dict[str, Any]]:
    records: Dict[str, Dict[str, Any]] = {}

    def _finalize_core(
        code: str,
        tier: str,
        raw_info: Dict[str, Any],
        profile: Dict[str, Any],
        source_dataset: str,
        source_urls: List[str],
    ) -> Dict[str, Any]:
        name = _clean_text(raw_info.get("name", code.replace("_", " ").title()))
        short_name = _clean_text(raw_info.get("short_name", name))
        raw_group = _clean_text(raw_info.get("clinical_group", ""))
        desc = _clean_text(raw_info.get("description", ""))
        icd10 = list(CORE_ICD10_HINTS.get(code, []))
        group = classify_clinical_group(name, raw_group, desc, icd10)
        urgency, risk_level = infer_urgency_and_risk(
            name, group, desc, existing_urgency=raw_info.get("urgency")
        )
        fallback = _build_group_fallback_fields(group, name, urgency)

        symptoms = _dedupe_list(raw_info.get("symptoms", [])) or _default_symptoms_for_group(group)
        causes = _dedupe_list(profile.get("possible_causes", [])) or fallback["possible_causes"]
        diag = _dedupe_list(profile.get("diagnostic_methods_used_by_doctors", [])) or fallback["diagnostic_methods_used_by_doctors"]
        diffs = _dedupe_list(profile.get("differential_diagnoses", [])) or fallback["differential_diagnoses"]
        sites = _clean_text(profile.get("common_body_sites", "")) or fallback["common_body_sites"]
        contag = _clean_text(profile.get("contagious_status", "")) or fallback["contagious_status"]
        care = _dedupe_list(profile.get("self_care_and_prevention", [])) or fallback["self_care_and_prevention"]
        urgent = _dedupe_list(profile.get("when_to_seek_urgent_care", [])) or fallback["when_to_seek_urgent_care"]
        triage = _clean_text(raw_info.get("triage_note", "")) or fallback["triage_note"]

        # Seed clean synonyms from alias map + short_name
        syns = [short_name] if short_name.lower() != name.lower() else []
        for alias, target in CORE_SYNONYM_ALIASES.items():
            if target == code and alias != name.lower() and alias != code:
                syns.append(alias.title())

        return {
            "code": code,
            "name": name,
            "short_name": short_name,
            "tier": tier,
            "clinical_group": group,
            "urgency": urgency,
            "risk_level": risk_level,
            "icd10_codes": _dedupe_list(icd10),
            "synonyms": _dedupe_list(syns, max_items=15),
            "description": desc or f"{name} is a dermatological condition evaluated in DermaScan AI.",
            "symptoms": symptoms,
            "possible_causes": causes,
            "diagnostic_methods_used_by_doctors": diag,
            "differential_diagnoses": diffs,
            "common_body_sites": sites,
            "contagious_status": contag,
            "self_care_and_prevention": care,
            "when_to_seek_urgent_care": urgent,
            "triage_note": triage,
            "source_dataset": source_dataset,
            "source_urls": _dedupe_list(source_urls),
            "last_updated": now_iso,
        }

    # 1. HAM10000 7 dermoscopic classes
    for code in HAM10000_CLASSES:
        info = dict(CATEGORY_INFO[code])
        # Merge richer clinical info for overlapping bcc / mel while keeping tier="dermoscopic"
        src = "DermaScan Core Clinical (HAM10000)"
        urls = ["https://dataverse.harvard.edu/dataset.xhtml?persistentId=doi:10.7910/DVN/DBW86T"]
        if code in CLINICAL_CATEGORY_INFO:
            cinfo = CLINICAL_CATEGORY_INFO[code]
            info["urgency"] = cinfo.get("urgency", info.get("urgency"))
            info["symptoms"] = cinfo.get("symptoms", [])
            info["recommended_next_steps"] = cinfo.get("recommended_next_steps", [])
            if len(cinfo.get("description", "")) > len(info.get("description", "")):
                info["description"] = cinfo["description"]
            src = f"DermaScan Core Clinical (HAM10000 + {cinfo.get('source_dataset', 'Clinical')})"
        prof = get_condition_diagnosis_profile(code, info)
        records[code] = _finalize_core(code, "dermoscopic", info, prof, src, urls)

    # 2. 65 clinical classes (63 new + 2 already merged into HAM10000)
    for code in CLINICAL_CLASSES:
        if code in records:
            continue
        info = dict(CLINICAL_CATEGORY_INFO[code])
        prof = get_condition_diagnosis_profile(code, info)
        src = f"DermaScan Core Clinical ({info.get('source_dataset', 'Clinical')})"
        records[code] = _finalize_core(code, "clinical", info, prof, src, [])

    # 3. 28 extended reference classes
    for code, ref in EXTENDED_REFERENCE_CONDITIONS.items():
        if code in records:
            continue
        info = dict(ref)
        # Reference entries already embed their complete structured profile directly
        records[code] = _finalize_core(
            code,
            "reference",
            info,
            info,
            info.get("source_dataset", "DermaScan Core Clinical Reference"),
            [],
        )

    return records


# ---------------------------------------------------------------------------
# Stage 2: NIH NLM Clinical Tables ICD-10-CM API
# ---------------------------------------------------------------------------

ICD10_PREFIXES: List[str] = (
    [f"L{i:02d}" for i in range(100)]
    + ["C43", "C44", "D03", "D04", "D22", "D23"]
    + [f"B{i:02d}" for i in range(10)]
    + ["B35", "B36", "B85", "B86", "B87", "B88"]
    + ["Q80", "Q81", "Q82"]
)

_NOISE_PATTERNS = re.compile(
    r"\b("
    r"unspecified|other specified|not elsewhere classified|site unspecified|"
    r"in diseases classified elsewhere|other forms of|other congenital|"
    r"due to other|unknown cause|subsequent encounter|initial encounter|"
    r"sequela|without complication|without mention|follow-up|encounter for|"
    r"other and unspecified|type not specified|multiple sites|personal history|"
    r"unspecified site|other types|other noninfective|other follicular|"
    r"other erythematous|other urticaria|other prurigo|other papulosquamous|"
    r"other atopic|other allergic|other irritant|other alopecia|other disorders|"
    r"other superficial|other candidiasis|other specified diseases|"
    r"localized swelling, mass and lump, unspecified|"
    r"disorder of skin and subcutaneous tissue|"
    r"disease of skin and subcutaneous tissue|"
    r"infection of skin and subcutaneous tissue"
    r")\b",
    re.I,
)

# Clean anatomical/laterality tails from ICD-10 descriptions so subcodes group nicely
_ICD_SITE_TAIL_RE = re.compile(
    r",?\s+("
    r"of (right|left|bilateral|unspecified|other|multiple)\b.*|"
    r"(right|left|bilateral) (upper|lower|arm|leg|hand|foot|finger|toe|ear|eye|eyelid|lip|cheek|shoulder|hip|knee|ankle|wrist|elbow|thumb|trunk|buttock|groin|axilla|forearm|thigh|calf|shin|palm|sole)\b.*|"
    r"of (scalp|neck|face|trunk|axilla|groin|buttock|back|chest|abdomen|limb|arm|leg|hand|foot|finger|toe|ear|eyelid|lip|chin|nose|forehead|cheek|wrist|elbow|knee|ankle|shoulder|thigh|hip|perineum|genital|umbilic|nipple|inguinal|lower limb|upper limb|lower leg|upper arm|other part|external ear|skin of).*|"
    r"involving (left|right|bilateral|unspecified|other|multiple|less than|more than)\b.*|"
    r"with (other|unspecified|no|less than|more than|complication)\b.*|"
    r"\[.*\]"
    r")$",
    re.I,
)

# Codes that are purely non-skin systemic or irrelevant inside B00-B09 / D22-D23 / Q80-Q82
_ICD_SKIP_PREFIXES = (
    "B00.5", "B00.4", "B00.7", "B00.8", "B01.0", "B01.1", "B01.2", "B02.0", "B02.1",
    "B02.2", "B02.3", "B05.0", "B05.1", "B05.2", "B05.3", "B05.4", "B06.0", "B06.8",
    "C43.0", "C44.0",
)


def _clean_icd_name(raw_name: str) -> str:
    n = _clean_text(raw_name)
    # Remove trailing site/laterality specifiers iteratively
    for _ in range(2):
        new_n = _ICD_SITE_TAIL_RE.sub("", n).strip(" ,;-:")
        if len(new_n) >= 6:
            n = new_n
    # Drop trailing generic commas like "Psoriasis, other" or "Folliculitis, unspecified"
    n = re.sub(r",\s*(other|unspecified|generalized|localized|acute|chronic|nec|nos)\s*$", "", n, flags=re.I).strip(" ,;-:")
    return n


def fetch_icd10_candidates() -> Dict[str, Dict[str, Any]]:
    """
    Query NIH NLM Clinical Tables ICD-10-CM API for dermatology prefixes.
    Returns mapping of normalized_key -> {name, icd10_codes, group}.
    """
    url = "https://clinicaltables.nlm.nih.gov/api/icd10cm/v3/search"

    def _fetch_prefix(prefix: str) -> List[Tuple[str, str]]:
        resp = _get_with_retry(
            url,
            params={"sf": "code,name", "terms": prefix, "maxList": 500},
            timeout=15,
        )
        if not resp:
            return []
        try:
            data = resp.json()
            rows = data[3] if isinstance(data, list) and len(data) >= 4 else []
            return [(str(r[0]).strip(), str(r[1]).strip()) for r in rows if len(r) >= 2]
        except Exception:
            return []

    all_rows: List[Tuple[str, str]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        for res in pool.map(_fetch_prefix, ICD10_PREFIXES):
            all_rows.extend(res)

    print(f"[ICD-10-CM] fetched {len(all_rows)} raw rows across {len(ICD10_PREFIXES)} prefixes")

    grouped: Dict[str, Dict[str, Any]] = {}
    for code, raw_name in all_rows:
        code_u = code.upper()
        if not code_u or any(code_u.startswith(p) for p in _ICD_SKIP_PREFIXES):
            continue
        # Only keep prefixes we actually asked for (API searches substring too)
        if not any(code_u.startswith(p) for p in ICD10_PREFIXES):
            continue
        raw_l = raw_name.lower()
        if _NOISE_PATTERNS.search(raw_l):
            # Allow clean top-level 3-char categories only if noise isn't dominant
            if "unspecified" in raw_l or "other specified" in raw_l or "not elsewhere classified" in raw_l or "in diseases classified" in raw_l:
                continue
        if len(raw_name) < 5:
            continue

        # Skip pure sub-anatomical site entries for common cancers/nevi/cellulitis/abscess
        if code_u.startswith(("C43.", "C44.", "D03.", "D04.", "D22.", "D23.", "L02.", "L03.")):
            # Keep only concise named subtype names (e.g., basal cell carcinoma, cutaneous abscess)
            if len(code_u) > 6:
                continue

        clean = _clean_icd_name(raw_name)
        if len(clean) < 4 or len(clean) > 90:
            continue
        if _NOISE_PATTERNS.search(clean):
            continue
        # Avoid generic "Other ..." / "Diseases of ..." / "Disorders of ..."
        if re.match(r"^(other|unspecified|benign neoplasm|malignant neoplasm|carcinoma in situ|congenital|acquired|disorders? of|diseases? of|certain)\b", clean, re.I):
            continue
        # Skip single word generic terms
        if clean.lower() in {"skin", "rash", "nail", "hair", "cyst", "scar", "ulcer", "burn", "bite", "lump", "swelling", "lesion"}:
            continue

        nkey = _norm_exact(clean)
        if not nkey or len(nkey) < 4:
            continue

        # Clean sentence casing if ALL CAPS
        if clean.isupper():
            clean = clean.capitalize()

        entry = grouped.get(nkey)
        if entry is None:
            grouped[nkey] = {
                "name": clean,
                "icd10_codes": [code_u],
                "synonyms": [],
                "raw_names": [raw_name],
            }
        else:
            if code_u not in entry["icd10_codes"] and len(entry["icd10_codes"]) < 10:
                entry["icd10_codes"].append(code_u)
            # Prefer shorter/cleaner parent code name
            if len(clean) < len(entry["name"]) and len(clean) >= 5:
                entry["name"] = clean

    print(f"[ICD-10-CM] grouped into {len(grouped)} clean parent condition candidates")
    return grouped


# ---------------------------------------------------------------------------
# Stage 3: NIH NLM Clinical Tables Conditions API
# ---------------------------------------------------------------------------

NLM_SEARCH_TERMS = [
    "skin", "dermatitis", "eczema", "psoriasis", "acne", "rash", "erythema",
    "lichen", "pemphigus", "pemphigoid", "alopecia", "nail", "keratosis",
    "melanoma", "basal cell", "squamous cell", "tinea", "ringworm", "herpes",
    "wart", "vitiligo", "rosacea", "lupus", "urticaria", "hives", "scabies",
    "impetigo", "cellulitis", "abscess", "ulcer", "nevus", "angioma", "hemangioma",
    "purpura", "vasculitis", "ichthyosis", "scleroderma", "pruritus", "prurigo",
    "folliculitis", "keloid", "bullous", "dermatosis", "hyperhidrosis", "candidiasis",
    "xeroderma", "lentigo", "angioedema", "melasma", "miliaria", "hidradenitis",
    "chilblains", "frostbite", "sunburn", "lipoma", "fibroma", "kaposi", "intertrigo",
    "erythrasma", "pityriasis", "molluscum", "shingles", "chickenpox", "measles",
    "granuloma", "xanthoma", "xanthelasma", "porphyria", "dermatomyositis",
    "epidermolysis", "neurofibromatosis", "acanthosis", "boil", "carbuncle",
    "paronychia", "ingrown", "corn", "callus", "skin tag", "stretch mark",
    "cold sore", "lice", "bedbug", "spider bite", "insect bite", "leprosy",
    "sarcoidosis", "erythema nodosum", "pyoderma", "stasis", "cheilitis",
    "albinism", "freckle", "birthmark", "port wine", "spider vein", "dandruff",
]

_SKIN_KEYWORD_RE = re.compile(
    r"\b("
    r"skin|cutaneous|dermat|rash|lesion|epiderm|derm(al|is)|melano|pigment|"
    r"ulcer|eczema|psoria|fungal|tinea|wart|verruca|boil|abscess|furuncle|carbuncle|"
    r"cyst|carcinoma|melanoma|sarcoma|blister|bulla|bullous|vesicle|pustule|papule|"
    r"plaque|macule|nodule|prurit|itch|hair|alopecia|scalp|nail|onych|keratos|"
    r"nevus|naevus|angioma|hemangioma|sweat|sebaceous|follic|lichen|erythema|"
    r"urticaria|hives|scabies|keloid|scar|vitiligo|melasma|burn|frostbite|"
    r"herpes|zoster|shingles|cellulitis|impetigo|prurigo|acne|rosacea|lupus|"
    r"scleroderma|ichthyos|pemphig|candida|intertrigo|molluscum|chilblain|"
    r"purpura|vasculit|angioedema|pityrias|hidradenit|lipoma|xanthoma|xanthelasma|"
    r"hyperhidros|erythrasma|cheilit|callus|corn|lice|louse|pediculos|bite|sting|"
    r"birthmark|freckle|lentigo|dandruff|albinism|skin tag|stretch mark|leprosy|"
    r"porphyria|neurofibromatos|acanthos|pyoderma|paronychia|photodermat|sunburn"
    r")",
    re.I,
)


def fetch_nlm_conditions() -> List[Dict[str, Any]]:
    url = "https://clinicaltables.nlm.nih.gov/api/conditions/v3/search"

    def _fetch_term(term: str) -> List[Dict[str, Any]]:
        resp = _get_with_retry(
            url,
            params={
                "terms": term,
                "ef": "primary_name,consumer_name,synonyms,icd10cm_codes,info_link_data",
                "maxList": 25,
            },
            timeout=15,
        )
        if not resp:
            return []
        try:
            data = resp.json()
            if not isinstance(data, list) or len(data) < 3 or not isinstance(data[2], dict):
                return []
            ef = data[2]
            prim = ef.get("primary_name", [])
            cons = ef.get("consumer_name", [])
            syns = ef.get("synonyms", [])
            icds = ef.get("icd10cm_codes", [])
            links = ef.get("info_link_data", [])
            out = []
            for i in range(len(prim)):
                pname = _clean_text(str(prim[i] or ""))
                if not pname:
                    continue
                cname = _clean_text(str(cons[i] or "")) if i < len(cons) else ""
                syn_list = syns[i] if i < len(syns) and isinstance(syns[i], list) else []
                icd_raw = str(icds[i] or "") if i < len(icds) else ""
                icd_list = [c.strip().upper() for c in re.split(r"[,;\s]+", icd_raw) if c.strip()]
                link_list = links[i] if i < len(links) and isinstance(links[i], list) else []
                urls = []
                for pair in link_list:
                    if isinstance(pair, list) and pair:
                        u = str(pair[0]).strip()
                        if u.startswith("http"):
                            urls.append(u.replace("http://www.nlm.nih.gov/", "https://medlineplus.gov/").replace("http://", "https://"))
                out.append({
                    "primary_name": pname,
                    "consumer_name": cname,
                    "synonyms": _dedupe_list([str(s) for s in syn_list]),
                    "icd10_codes": icd_list,
                    "source_urls": _dedupe_list(urls, max_items=4),
                })
            return out
        except Exception:
            return []

    seen: Dict[str, Dict[str, Any]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        for batch in pool.map(_fetch_term, NLM_SEARCH_TERMS):
            for item in batch:
                name = item["primary_name"]
                icds = item["icd10_codes"]
                # Keep only dermatology-relevant entries (skin ICD-10 prefix or clear skin keyword)
                is_skin_icd = any(c.startswith(("L", "C43", "C44", "D03", "D04", "D22", "D23", "B00", "B01", "B02", "B05", "B06", "B07", "B08", "B09", "B35", "B36", "B37", "B85", "B86", "B87", "B88", "Q80", "Q81", "Q82", "D17", "D18", "M33", "M34", "T69", "K13.0", "H02.6")) for c in icds)
                is_skin_kw = bool(_SKIN_KEYWORD_RE.search(f"{name} {item['consumer_name']}"))
                if not (is_skin_icd or is_skin_kw):
                    continue
                # Skip obviously non-dermatological matches (internal abscesses, GI/CNS/organ cancers, etc.)
                nl = f"{name} {item['consumer_name']}".lower()
                if any(bad in nl for bad in (
                    "peptic ulcer", "stomach ulcer", "gastric ulcer", "duodenal ulcer", "corneal ulcer",
                    "mouth ulcer", "esophageal ulcer", "genital ulcer",
                    "brain abscess", "ovarian abscess", "pelvic abscess", "lung abscess", "liver abscess",
                    "hepatic abscess", "renal abscess", "kidney abscess", "abdominal abscess",
                    "intra-abdominal", "retropharyngeal", "peritonsillar", "perianal abscess",
                    "anorectal abscess", "breast abscess", "spinal abscess", "epidural abscess",
                    "dental abscess", "tooth abscess", "periodontal abscess", "periapical",
                    "tubo-ovarian", "splenic abscess", "pancreatic abscess", "prostatic abscess",
                    "pulmonary abscess", "cerebral abscess", "barotholin", "bartholin",
                    "lung cancer", "breast cancer", "prostate cancer", "colon cancer", "ovarian cancer",
                    "cervical cancer", "bladder cancer", "liver cancer", "kidney cancer", "brain tumor",
                    "pancreatic", "thyroid cancer", "leukemia", "myeloma", "esophag", "gastric",
                    "hepatic", "renal", "pulmonary embolism", "tooth", "dental", "caries",
                    "periodontal", "menstrual", "pregnancy", "fetal", "asthma", "diabetes",
                    "cataract", "glaucoma", "migraine", "epilepsy", "parkinson", "alzheimer",
                    "arthritis", "fracture", "sprain", "heart failure", "arrhythmia",
                )) and not any(keep in nl for keep in ("skin", "cutaneous", "dermat", "psoriatic", "lip", "mouth corner", "eyelid")):
                    continue

                k = _norm_exact(name)
                if k not in seen:
                    seen[k] = item
                else:
                    seen[k]["synonyms"] = _dedupe_list(seen[k]["synonyms"] + item["synonyms"], max_items=12)
                    seen[k]["icd10_codes"] = _dedupe_list(seen[k]["icd10_codes"] + item["icd10_codes"], max_items=10)
                    seen[k]["source_urls"] = _dedupe_list(seen[k]["source_urls"] + item["source_urls"], max_items=5)

    print(f"[NLM Conditions] collected {len(seen)} verified dermatology condition entries")
    return list(seen.values())


# ---------------------------------------------------------------------------
# Stage 4: Wikipedia Action API (List_of_skin_conditions + batch extracts)
# ---------------------------------------------------------------------------

_WIKI_SKIP_TITLE_RE = re.compile(
    r"("
    r"\(identifier\)|\blanguage\b|^list of|^index of|^outline of|^glossary of|"
    r"^acronym|^american and british|^bracket|^convention \(norm\)|^template:|"
    r"^category:|^wikipedia:|^help:|^portal:|"
    r"^(aids|hiv|dna|rna|antibody|antigen|protein|enzyme|gene|chromosome|"
    r"bacteria|virus|fungus|parasite|edema|oedema|pain|fever|blood|lymph|"
    r"skin|human skin|hair|nail|epidermis|dermis|melanin|melanocyte|"
    r"keratinocyte|collagen|elastin|medicine|dermatology|surgery|biopsy|"
    r"pathology|immunology|inflammation|infection|cancer|tumor|tumour|"
    r"disease|syndrome|disorder|symptom|sign|diagnosis|treatment|therapy|"
    r"icd-10|icd-11|mesh|dsm|snomed|who|nih|cdc|fda|united states|europe|"
    r"world war|century|university|hospital|journal|association|society|"
    r"award|nobel|prize|history|etiology|epidemiology|prognosis|prevention|"
    r"vaccine|antibiotic|steroid|corticosteroid|antifungal|antiviral|"
    r"antihistamine|retinoid|biologic|chemotherapy|radiotherapy|cryotherapy|"
    r"excision|phototherapy|dermoscopy|microscopy|genetics|inheritance|"
    r"autosomal dominant|autosomal recessive|x-linked|mutation|allele|"
    r"pregnancy|infant|child|adult|elderly|male|female|human|mammal|animal|"
    r"dog|cat|horse|cattle|pig|bird|fish|insect|plant|flower|tree|food|water|"
    r"sunlight|ultraviolet|vitamin|mineral|iron|zinc|copper|protein|lipid|"
    r"alcohol|tobacco|smoking|stress|sleep|diet|exercise|hygiene|soap|lotion|"
    r"cream|ointment|sunscreen|bandage|dressing)$"
    r")",
    re.I,
)

_WIKI_REJECT_EXTRACT_RE = re.compile(
    r"\b("
    r"may refer to:|is a genus of|is a species of|are a family of|is a bacterium|"
    r"is a virus |is a fungus |is a medication|is a drug |is a chemical compound|"
    r"is a protein |is an enzyme |is a gene |is a chromosome|is a hormone|"
    r"is a city|is a country|is a journal|is a book|is a medical specialty|"
    r"is a surgical procedure|is a diagnostic|is an anatomical|"
    r"is a type of white blood cell|is a blood vessel|is a layer of|"
    r"is a standardized|is an abbreviation|is a system of|is the outer|"
    r"is an academic|was a (german|french|british|american|swiss|italian)"
    r")",
    re.I,
)

_WIKI_DERM_EXTRACT_RE = re.compile(
    r"\b("
    r"skin|cutaneous|rash|lesion|dermat|hair|nail|epiderm|derm(al|is)|melano|"
    r"pigment|ulcer|eczema|psoria|fungal|tinea|wart|boil|abscess|cyst|tumor|tumour|"
    r"carcinoma|sarcoma|lymphoma|syndrome|disease|infection|inflammation|inflammatory|"
    r"blister|bulla|bullous|vesicle|pustule|papule|plaque|macule|nodule|prurit|itch|"
    r"alopecia|scalp|onych|keratos|nevus|naevus|angioma|hemangioma|mucosa|sweat|"
    r"sebaceous|follic|lichen|erythema|urticaria|hives|scabies|keloid|scar|"
    r"vitiligo|melasma|herpes|zoster|cellulitis|impetigo|acne|rosacea|lupus|"
    r"ichthyos|pemphig|candida|scaly|scaling|crust|ooz|exanthem|burn|frostbite|"
    r"purpura|vasculit|connective tissue|subcutaneous|adipose|fat cell|lipoma"
    r")",
    re.I,
)

_WIKI_CONDITION_TITLE_HINT_RE = re.compile(
    r"("
    r"itis|osis|oma|iasis|pathy|trophy|plasia|algia|emia|penia|uria|rrhea|"
    r"syndrome|disease|disorder|rash|eczema|psoria|acne|rosacea|lichen|"
    r"erythema|pemphig|bull|vesic|pustul|keratos|dermat|alopecia|onych|"
    r"tinea|herpes|zoster|wart|verruca|nevus|naevus|angioma|cyst|ulcer|"
    r"abscess|boil|furunc|carbun|impetigo|cellulit|scabies|lice|pedicul|"
    r"urticar|hives|prurit|prurigo|vitiligo|melasma|lentigo|albinism|"
    r"ichthyos|pityrias|intertrigo|miliaria|keloid|scar|striae|burn|"
    r"frostbite|chilblain|pernio|molluscum|xeroderm|hyperhidros|anhidros|"
    r"porphyria|lupus|scleroderm|morphea|vasculit|purpura|petech|angioedema|"
    r"granuloma|xanthoma|xanthelasma|lipoma|fibroma|melanom|carcinom|sarcom|"
    r"erythrasma|cheilit|candid|fung|mycos|follicul|hidraden|pyoderm|paronych|"
    r"corn|callus|tag|freckle|birthmark|milia|milium|syringoma|fordyce|"
    r"rhinophyma|livedo|raynaud|erythroderm|poikiloderm|ochronos|argyria|"
    r"exanthem|gangrene|necrosis|anthrax|leprosy|yaws|pinta|pox|measles|"
    r"rubella|varicella|chickenpox|shingles|sarcoid|amyloid|calciphylax|"
    r"elastosis|cutis|dermo|trich|ungui|melano|leuko|chrom|dyschrom|"
    r"hypopig|hyperpig|acro|palmoplantar|atopic|contact|photo|solar|actinic"
    r")",
    re.I,
)


def fetch_wikipedia_skin_conditions(priority_titles: Optional[List[str]] = None) -> Dict[str, Dict[str, Any]]:
    """
    Parse Wikipedia's List_of_skin_conditions (ns=0) + batch fetch intro extracts & URLs.
    Returns mapping normalized_exact_title -> {title, extract, url}.
    """
    api_url = "https://en.wikipedia.org/w/api.php"
    resp = _get_with_retry(
        api_url,
        params={
            "action": "parse",
            "page": "List_of_skin_conditions",
            "prop": "links",
            "format": "json",
            "formatversion": "2",
        },
        timeout=20,
    )
    titles: List[str] = []
    if resp:
        try:
            links = resp.json().get("parse", {}).get("links", [])
            for lk in links:
                if lk.get("ns") != 0 or not lk.get("exists"):
                    continue
                t = str(lk.get("title", "")).strip()
                if not t or len(t) < 4 or len(t) > 85:
                    continue
                # Skip non-ASCII titles (mostly foreign redirects like Frambösie)
                try:
                    t.encode("ascii")
                except UnicodeEncodeError:
                    continue
                if _WIKI_SKIP_TITLE_RE.search(t):
                    continue
                if not _WIKI_CONDITION_TITLE_HINT_RE.search(t):
                    continue
                titles.append(t)
        except Exception as exc:
            print(f"[Wikipedia] parse error: {exc}")

    # Prepend priority titles (e.g., core conditions + famous dermatoses)
    all_titles: List[str] = []
    seen_t: Set[str] = set()
    for t in (priority_titles or []) + titles:
        tl = t.lower().strip()
        if not tl or tl in seen_t:
            continue
        seen_t.add(tl)
        all_titles.append(t.strip())

    # Cap total fetched batches to stay super fast and polite (e.g. 900 titles = 45 batch calls)
    all_titles = all_titles[:960]
    batches = [all_titles[i : i + 20] for i in range(0, len(all_titles), 20)]
    print(f"[Wikipedia] fetching extracts for {len(all_titles)} candidate titles in {len(batches)} batches")

    results: Dict[str, Dict[str, Any]] = {}

    def _fetch_batch(batch: List[str]) -> List[Dict[str, Any]]:
        r = _get_with_retry(
            api_url,
            params={
                "action": "query",
                "titles": "|".join(batch),
                "prop": "extracts|info",
                "exintro": 1,
                "explaintext": 1,
                "exsentences": 3,
                "exlimit": 20,
                "inprop": "url",
                "redirects": 1,
                "format": "json",
                "formatversion": "2",
            },
            timeout=20,
        )
        if not r:
            return []
        try:
            pages = r.json().get("query", {}).get("pages", [])
            out = []
            for p in pages:
                if p.get("missing"):
                    continue
                title = str(p.get("title", "")).strip()
                extract = _clean_text(str(p.get("extract", "")))
                page_url = str(p.get("fullurl", "")).strip()
                if not title or len(extract) < 45:
                    continue
                if _WIKI_REJECT_EXTRACT_RE.search(extract):
                    continue
                if not _WIKI_DERM_EXTRACT_RE.search(extract):
                    continue
                # Must actually mention skin/cutaneous/hair/nail/rash/epiderm/derm/ulcer/blister/lesion
                # (avoid systemic diseases that only casually say "disease" or "syndrome")
                if not re.search(
                    r"\b(skin|cutaneous|epiderm|derm(al|is|at)|rash|lesion|blister|bulla|bullous|vesicle|pustule|papule|plaque|macule|hair|scalp|alopecia|nail|onych|pigment|melano|keratos|eczema|psoria|tinea|fungal|scabies|herpes|zoster|shingles|wart|verruca|acne|rosacea|urticaria|hives|vitiligo|melasma|keloid|scar|lipoma|cyst|boil|abscess|cellulit|impetigo|itch|prurit|ulcer|sweat|sebaceous|follic|mucosa|lichen|erythema|nevus|naevus|angioma|hemangioma|ichthyos|pemphig|lupus|scleroderma|burn|frostbite|sunburn|chilblain|intertrigo|purpura|vasculit|angioedema|xanthoma|xanthelasma)\b",
                    extract,
                    re.I,
                ):
                    continue
                # Skip any internal organ abscesses/ulcers in Wikipedia too
                if any(bad in title.lower() for bad in (
                    "brain abscess", "ovarian abscess", "liver abscess", "lung abscess",
                    "pelvic abscess", "kidney abscess", "spinal abscess", "dental abscess",
                    "peptic ulcer", "gastric ulcer", "duodenal ulcer", "corneal ulcer",
                )):
                    continue
                out.append({
                    "title": title,
                    "extract": _truncate_sentences(extract, max_chars=520),
                    "url": page_url,
                })
            return out
        except Exception:
            return []

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for batch_out in pool.map(_fetch_batch, batches):
            for item in batch_out:
                k = _norm_exact(item["title"])
                if k and k not in results:
                    results[k] = item

    print(f"[Wikipedia] verified {len(results)} real dermatology articles with extracts")
    return results


# ---------------------------------------------------------------------------
# Stage 5: NIH MedlinePlus Health Topics API
# ---------------------------------------------------------------------------

def fetch_medlineplus_enrichment(targets: List[Tuple[str, str]]) -> Dict[str, Dict[str, str]]:
    """
    Enrich major conditions with official NIH MedlinePlus Health Topics URLs & summaries.
    targets: list of (code, search_name)
    returns: code -> {url, summary, title}
    """
    api_url = "https://wsearch.nlm.nih.gov/ws/query"

    def _query_one(pair: Tuple[str, str]) -> Optional[Tuple[str, Dict[str, str]]]:
        code, term = pair
        clean_term = re.sub(r"\([^)]*\)", "", term).split("/")[0].strip()
        if len(clean_term) < 3:
            return None
        resp = _get_with_retry(
            api_url,
            params={"db": "healthTopics", "term": clean_term, "retmax": 2},
            timeout=12,
            retries=2,
        )
        if not resp:
            return None
        try:
            root = ET.fromstring(resp.content)
            for doc in root.findall(".//document"):
                doc_url = doc.attrib.get("url", "").strip()
                title = ""
                summary = ""
                for c in doc.findall("content"):
                    cname = c.attrib.get("name", "")
                    if cname == "title":
                        title = _clean_text(c.text or "")
                    elif cname == "FullSummary":
                        summary = _truncate_sentences(_clean_text(c.text or ""), max_chars=420)
                if not doc_url or not title:
                    continue
                # Sanity check relevance: at least one significant word from term appears in title/summary
                term_words = [w for w in re.findall(r"[a-z]{4,}", clean_term.lower()) if w not in ("skin", "disease", "disorder", "syndrome", "condition", "rash", "chronic", "acute")]
                blob = f"{title} {summary}".lower()
                if term_words and not any(w in blob for w in term_words):
                    # Allow exact match when term only had generic words
                    if clean_term.lower() not in blob:
                        continue
                return (code, {"url": doc_url, "title": title, "summary": summary})
        except Exception:
            return None
        return None

    out: Dict[str, Dict[str, str]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for res in pool.map(_query_one, targets):
            if res:
                out[res[0]] = res[1]

    print(f"[MedlinePlus] enriched {len(out)} / {len(targets)} major conditions")
    return out


# ---------------------------------------------------------------------------
# Assembly, Deduplication, Enrichment & Validation
# ---------------------------------------------------------------------------

def _build_catalog_entry(
    code: str,
    name: str,
    description: str,
    icd10_codes: List[str],
    synonyms: List[str],
    source_dataset: str,
    source_urls: List[str],
    now_iso: str,
) -> Dict[str, Any]:
    # Keep only concise named subtype names (exclude anatomical-only subcodes)
    # Also fix known ICD-10-CM code gaps for famous dermatology conditions
    _KNOWN_CATALOG_ICD10 = {
        "lichen_sclerosus": ["L90.0"],
        "erysipelas": ["A46"],
        "keratoacanthoma": ["L85.8"],
        "erythema_chronicum_migrans": ["A69.20"],
        "lyme_disease": ["A69.20"],
    }
    if code in _KNOWN_CATALOG_ICD10 and not icd10_codes:
        icd10_codes = list(_KNOWN_CATALOG_ICD10[code])
    group = classify_clinical_group(name, "", description, icd10_codes)
    urgency, risk_level = infer_urgency_and_risk(name, group, description)
    fb = _build_group_fallback_fields(group, name, urgency)
    short_name = re.sub(r"\s*\([^)]*\)\s*", "", name).strip() or name
    if len(short_name) > 55:
        short_name = short_name[:52].rsplit(" ", 1)[0].strip()

    return {
        "code": code,
        "name": name,
        "short_name": short_name,
        "tier": "catalog",
        "clinical_group": group,
        "urgency": urgency,
        "risk_level": risk_level,
        "icd10_codes": _dedupe_list([c.upper() for c in icd10_codes], max_items=10),
        "synonyms": _dedupe_list(
            [s for s in synonyms if s.lower() != name.lower()],
            max_items=12,
        ),
        "description": _truncate_sentences(description, max_chars=560)
        if description
        else f"{name} is a recognized dermatological condition cataloged in ICD-10-CM / clinical dermatology references. Confirm diagnosis in person with a qualified dermatologist.",
        "symptoms": _default_symptoms_for_group(group),
        "possible_causes": fb["possible_causes"],
        "diagnostic_methods_used_by_doctors": fb["diagnostic_methods_used_by_doctors"],
        "differential_diagnoses": fb["differential_diagnoses"],
        "common_body_sites": fb["common_body_sites"],
        "contagious_status": fb["contagious_status"],
        "self_care_and_prevention": fb["self_care_and_prevention"],
        "when_to_seek_urgent_care": fb["when_to_seek_urgent_care"],
        "triage_note": fb["triage_note"],
        "source_dataset": source_dataset,
        "source_urls": _dedupe_list(source_urls, max_items=6),
        "last_updated": now_iso,
    }


def _make_unique_code(name: str, existing_codes: Set[str]) -> Optional[str]:
    base = _slugify_code(name, max_len=56)
    if not base or len(base) < 2:
        return None
    if base not in existing_codes and CODE_RE.match(base):
        return base
    for i in range(2, 50):
        cand = f"{base[:55]}_{i}"
        if cand not in existing_codes and CODE_RE.match(cand):
            return cand
    return None


def _match_existing_code(
    name: str,
    synonyms: List[str],
    icd10_codes: List[str],
    exact_to_code: Dict[str, str],
    norm_to_code: Dict[str, str],
    icd_to_core_code: Dict[str, str],
) -> Optional[str]:
    # 1. Exact alias / name lookup
    for cand in [name] + synonyms:
        ne = _norm_exact(cand)
        if ne in CORE_SYNONYM_ALIASES:
            return CORE_SYNONYM_ALIASES[ne]
        if ne in exact_to_code:
            return exact_to_code[ne]
    # 2. Loosely normalized key lookup (strips "disease", "skin", etc.)
    nk = _norm_key(name)
    if nk and len(nk) >= 5 and nk in norm_to_code:
        return norm_to_code[nk]
    # 3. Exact 4/5-char ICD-10 match ONLY to core codes when unambiguous
    for ic in icd10_codes:
        icu = ic.upper()
        if icu in icd_to_core_code:
            # Only merge by ICD when name isn't clearly a distinct subtype
            return icd_to_core_code[icu]
    return None


def build_seed_catalog() -> Dict[str, Any]:
    t0 = time.time()
    now_iso = _utc_now_iso()

    # 1. Core 98 unique DermaScan conditions FIRST
    records = load_core_conditions(now_iso)
    print(f"[Core] loaded {len(records)} unique built-in DermaScan conditions")

    exact_to_code: Dict[str, str] = {}
    norm_to_code: Dict[str, str] = {}
    icd_to_core_code: Dict[str, str] = {}

    for code, rec in records.items():
        for txt in [rec["name"], rec["short_name"]] + rec["synonyms"]:
            ne = _norm_exact(txt)
            if ne:
                exact_to_code.setdefault(ne, code)
            nk = _norm_key(txt)
            if nk and len(nk) >= 5:
                norm_to_code.setdefault(nk, code)
        for ic in rec["icd10_codes"]:
            if len(ic) >= 3:
                icd_to_core_code.setdefault(ic.upper(), code)

    # 2. Fetch external open datasets concurrently (ICD-10-CM + NLM Conditions + Wikipedia)
    priority_wiki_titles = [
        "Melanoma", "Basal-cell carcinoma", "Squamous-cell carcinoma", "Actinic keratosis",
        "Seborrheic keratosis", "Melanocytic nevus", "Dermatofibroma", "Acne", "Eczema",
        "Atopic dermatitis", "Psoriasis", "Rosacea", "Seborrheic dermatitis", "Contact dermatitis",
        "Urticaria", "Pityriasis rosea", "Lichen planus", "Lichen simplex chronicus",
        "Perioral dermatitis", "Stasis dermatitis", "Prurigo nodularis", "Kaposi's sarcoma",
        "Mycosis fungoides", "Pyogenic granuloma", "Keloid", "Epidermoid cyst", "Dermatophytosis",
        "Tinea versicolor", "Onychomycosis", "Folliculitis", "Impetigo", "Cellulitis",
        "Furuncle", "Paronychia", "Herpes labialis", "Shingles", "Chickenpox", "Wart",
        "Molluscum contagiosum", "Scabies", "Vitiligo", "Melasma", "Alopecia areata",
        "Acanthosis nigricans", "Keratosis pilaris", "Milium (disease)", "Hidradenitis suppurativa",
        "Drug eruption", "Erythema multiforme", "Stevens–Johnson syndrome", "Erythema nodosum",
        "Granuloma annulare", "Lupus erythematosus", "Dermatomyositis", "Scleroderma",
        "Pemphigus vulgaris", "Bullous pemphigoid", "Dermatitis herpetiformis",
        "Lichen sclerosus", "Pyoderma gangrenosum", "Ichthyosis vulgaris",
        "Pityriasis rubra pilaris", "Hailey–Hailey disease", "Neurofibromatosis",
        "Necrobiosis lipoidica", "Porokeratosis", "Photodermatitis", "Miliaria",
        "Xeroderma", "Acrochordon", "Pityriasis alba", "Cutaneous candidiasis",
        "Angular cheilitis", "Stretch marks", "Sunburn", "Pseudofolliculitis barbae",
        "Lipoma", "Cherry angioma", "Lichen planus pigmentosus", "Hand, foot, and mouth disease",
        "Erythrasma", "Intertrigo", "Dyshidrosis", "Nummular dermatitis", "Chilblains",
        "Fordyce spots", "Sebaceous hyperplasia", "Xanthelasma", "Hyperhidrosis",
        "Onycholysis", "Polymorphous light eruption", "Toxic epidermal necrolysis",
        "Staphylococcal scalded skin syndrome", "Erysipelas", "Angioedema", "Morphea",
        "Porphyria cutanea tarda", "Keratoacanthoma", "Erythema ab igne", "Lyme disease",
        "Tinea capitis", "Tinea corporis", "Tinea cruris", "Tinea pedis", "Tinea faciei",
        "Tinea barbae", "Pityriasis lichenoides chronica", "Sweet's syndrome",
        "Behçet's disease", "Pustular psoriasis", "Inverse psoriasis", "Guttate psoriasis",
        "Alopecia totalis", "Alopecia universalis", "Telogen effluvium", "Androgenic alopecia",
        "Trichotillomania", "Traction alopecia", "Hirsutism", "Hypertrichosis",
        "Ingrown hair", "Pitted keratolysis", "Ecthyma", "Sézary syndrome",
        "Merkel cell carcinoma", "Lentigo maligna", "Blue nevus", "Spitz nevus",
        "Dysplastic nevus", "Solar lentigo", "Cafe au lait macule", "Ochronosis",
        "Piebaldism", "Xeroderma pigmentosum", "Epidermolysis bullosa", "Darier disease",
        "Incontinentia pigmenti", "Cutis laxa", "Ehlers-Danlos syndrome", "Panniculitis",
        "Livedo reticularis", "Erythromelalgia", "Calciphylaxis", "Pilonidal disease",
        "Steatocystoma multiplex", "Syringoma", "Pilomatricoma", "Dermatosis papulosa nigra",
        "Granuloma faciale", "Atypical fibroxanthoma", "Dermatofibrosarcoma protuberans",
        "Extramammary Paget's disease", "Pemphigus foliaceus", "Mucous membrane pemphigoid",
        "Linear IgA bullous dermatosis", "Epidermolysis bullosa acquisita",
    ]

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        f_icd = pool.submit(fetch_icd10_candidates)
        f_nlm = pool.submit(fetch_nlm_conditions)
        f_wiki = pool.submit(fetch_wikipedia_skin_conditions, priority_wiki_titles)
        icd_map = f_icd.result()
        nlm_list = f_nlm.result()
        wiki_map = f_wiki.result()

    # Track catalog candidates with quality scores so we pick the best ~850 catalog entries
    catalog_candidates: Dict[str, Dict[str, Any]] = {}
    cand_exact: Dict[str, str] = dict(exact_to_code)
    cand_norm: Dict[str, str] = dict(norm_to_code)

    def _register_candidate_name(code: str, name: str, synonyms: List[str]) -> None:
        for txt in [name] + synonyms:
            ne = _norm_exact(txt)
            if ne:
                cand_exact.setdefault(ne, code)
            nk = _norm_key(txt)
            if nk and len(nk) >= 5:
                cand_norm.setdefault(nk, code)

    # 3. Merge NLM Conditions (richest synonyms + ICD-10 + MedlinePlus links)
    for item in nlm_list:
        pname = item["primary_name"]
        cname = item["consumer_name"]
        syns = _dedupe_list(([cname] if cname and cname.lower() != pname.lower() else []) + item["synonyms"])
        icds = item["icd10_codes"]
        urls = item["source_urls"]

        matched = _match_existing_code(pname, syns, icds, cand_exact, cand_norm, {})
        if matched and matched in records:
            r = records[matched]
            r["icd10_codes"] = _dedupe_list(r["icd10_codes"] + icds, max_items=10)
            r["synonyms"] = _dedupe_list(r["synonyms"] + syns, max_items=14)
            r["source_urls"] = _dedupe_list(r["source_urls"] + urls, max_items=6)
            continue
        if matched and matched in catalog_candidates:
            c = catalog_candidates[matched]
            c["icd10_codes"] = _dedupe_list(c["icd10_codes"] + icds, max_items=10)
            c["synonyms"] = _dedupe_list(c["synonyms"] + syns, max_items=14)
            c["source_urls"] = _dedupe_list(c["source_urls"] + urls, max_items=6)
            c["sources"].add("NIH NLM Conditions")
            continue

        code = _make_unique_code(pname, set(records.keys()) | set(catalog_candidates.keys()))
        if not code:
            continue
        catalog_candidates[code] = {
            "code": code,
            "name": pname,
            "description": "",
            "icd10_codes": icds,
            "synonyms": syns,
            "source_urls": urls,
            "sources": {"NIH NLM Conditions"},
            "has_medlineplus": any("medlineplus.gov" in u for u in urls),
        }
        _register_candidate_name(code, pname, syns)

    # 4. Merge ICD-10-CM candidates
    for _nkey, item in icd_map.items():
        name = item["name"]
        icds = item["icd10_codes"]
        matched = _match_existing_code(name, [], icds, cand_exact, cand_norm, {})
        if matched and matched in records:
            r = records[matched]
            r["icd10_codes"] = _dedupe_list(r["icd10_codes"] + icds, max_items=10)
            continue
        if matched and matched in catalog_candidates:
            c = catalog_candidates[matched]
            c["icd10_codes"] = _dedupe_list(c["icd10_codes"] + icds, max_items=10)
            c["sources"].add("NIH NLM ICD-10-CM")
            continue

        code = _make_unique_code(name, set(records.keys()) | set(catalog_candidates.keys()))
        if not code:
            continue
        catalog_candidates[code] = {
            "code": code,
            "name": name,
            "description": "",
            "icd10_codes": icds,
            "synonyms": [],
            "source_urls": [],
            "sources": {"NIH NLM ICD-10-CM"},
            "has_medlineplus": False,
        }
        _register_candidate_name(code, name, [])

    # 5. Merge Wikipedia verified extracts (enriches core + catalog AND adds well-known Wiki skin conditions)
    wiki_added = 0
    for _wkey, witem in wiki_map.items():
        title = re.sub(r"\s*\((?:disease|skin|medicine|dermatology|condition)\)\s*$", "", witem["title"], flags=re.I).strip()
        extract = witem["extract"]
        wurl = witem["url"]

        matched = _match_existing_code(title, [], [], cand_exact, cand_norm, {})
        if matched and matched in records:
            r = records[matched]
            if wurl:
                r["source_urls"] = _dedupe_list(r["source_urls"] + [wurl], max_items=6)
            continue
        if matched and matched in catalog_candidates:
            c = catalog_candidates[matched]
            if not c["description"] or len(extract) > len(c["description"]):
                c["description"] = extract
            if wurl:
                c["source_urls"] = _dedupe_list(c["source_urls"] + [wurl], max_items=6)
            c["sources"].add("Wikipedia CC-BY-SA")
            continue

        # Also check exact code slug match
        slug = _slugify_code(title, max_len=56)
        if slug in records:
            if wurl:
                records[slug]["source_urls"] = _dedupe_list(records[slug]["source_urls"] + [wurl], max_items=6)
            continue
        if slug in catalog_candidates:
            c = catalog_candidates[slug]
            if not c["description"] or len(extract) > len(c["description"]):
                c["description"] = extract
            if wurl:
                c["source_urls"] = _dedupe_list(c["source_urls"] + [wurl], max_items=6)
            c["sources"].add("Wikipedia CC-BY-SA")
            continue

        code = _make_unique_code(title, set(records.keys()) | set(catalog_candidates.keys()))
        if not code:
            continue
        catalog_candidates[code] = {
            "code": code,
            "name": title,
            "description": extract,
            "icd10_codes": [],
            "synonyms": [],
            "source_urls": [wurl] if wurl else [],
            "sources": {"Wikipedia CC-BY-SA"},
            "has_medlineplus": False,
        }
        _register_candidate_name(code, title, [])
        wiki_added += 1

    print(f"[Merge] total unique catalog candidates before ranking: {len(catalog_candidates)} (wiki-new={wiki_added})")

    # Rank catalog candidates so we select the highest-authority ~820 conditions (total ~918)
    _MUST_KEEP_CODES = {
        "pemphigus_vulgaris", "bullous_pemphigoid", "dermatitis_herpetiformis",
        "lichen_sclerosus", "pyoderma_gangrenosum", "toxic_epidermal_necrolysis",
        "staphylococcal_scalded_skin_syndrome", "erysipelas", "angioedema", "morphea",
        "porphyria_cutanea_tarda", "keratoacanthoma", "erythema_ab_igne",
        "tinea_capitis", "tinea_corporis", "tinea_cruris", "tinea_pedis", "tinea_faciei",
        "tinea_barbae", "telogen_effluvium", "androgenic_alopecia", "trichotillomania",
        "traction_alopecia", "hirsutism", "hypertrichosis", "pitted_keratolysis",
        "ecthyma", "sezary_syndrome", "merkel_cell_carcinoma", "lentigo_maligna",
        "blue_nevus", "spitz_nevus", "dysplastic_nevus", "solar_lentigo",
        "xeroderma_pigmentosum", "darier_disease", "livedo_reticularis",
        "erythromelalgia", "calciphylaxis", "pilonidal_disease", "syringoma",
        "pilomatricoma", "dermatosis_papulosa_nigra", "sweet_s_syndrome", "sweets_syndrome",
        "pustular_psoriasis", "guttate_psoriasis", "inverse_psoriasis",
        "pemphigus_foliaceus", "mucous_membrane_pemphigoid", "steatocystoma_multiplex",
        "erythema_infectiosum", "roseola", "lyme_disease", "cutaneous_leishmaniasis",
        "sporotrichosis", "epidermolysis_bullosa", "alopecia_totalis", "alopecia_universalis",
    }

    def _quality_score(c: Dict[str, Any]) -> Tuple[int, int, int, str]:
        score = 0
        if c["code"] in _MUST_KEEP_CODES:
            score += 100
        if c["icd10_codes"]:
            score += 30
        if c["description"]:
            score += 35
        if c["has_medlineplus"]:
            score += 25
        if "NIH NLM Conditions" in c["sources"]:
            score += 20
        if "NIH NLM ICD-10-CM" in c["sources"]:
            score += 15
        if "Wikipedia CC-BY-SA" in c["sources"]:
            score += 15
        if len(c["synonyms"]) > 0:
            score += 8
        # Prefer concise readable names
        if 6 <= len(c["name"]) <= 42:
            score += 5
        # Slight penalty for very long ICD-only names with no description
        if not c["description"] and len(c["name"]) > 55:
            score -= 10
        # Slight penalty for obscure parenthetical entries with no ICD & no MedlinePlus
        if not c["icd10_codes"] and "(" in c["name"]:
            score -= 8
        return (score, len(c["description"]), len(c["icd10_codes"]), c["name"])

    max_catalog = TARGET_MAX_CONDITIONS - len(records)
    ranked = sorted(catalog_candidates.values(), key=_quality_score, reverse=True)

    # Filter out bare ICD-only rows with overly verbose or weird names when we already have plenty
    selected: List[Dict[str, Any]] = []
    for c in ranked:
        if len(selected) >= max_catalog:
            break
        name_l = c["name"].lower()
        # Extra cleanliness filter
        if re.search(r"\b(unspecified|not elsewhere classified|other specified|sequela|encounter)\b", name_l):
            continue
        if len(c["name"]) < 4 or c["name"].isdigit():
            continue
        selected.append(c)

    # 6. Enrich core 98 + top 60 selected catalog conditions via NIH MedlinePlus Health Topics API
    mlp_targets: List[Tuple[str, str]] = [(code, rec["name"]) for code, rec in records.items()]
    for c in selected[:60]:
        if not c["has_medlineplus"]:
            mlp_targets.append((c["code"], c["name"]))
    mlp_data = fetch_medlineplus_enrichment(mlp_targets)

    # Apply MedlinePlus enrichment to core records
    for code, m in mlp_data.items():
        if code in records:
            r = records[code]
            if m.get("url"):
                r["source_urls"] = _dedupe_list([m["url"]] + r["source_urls"], max_items=6)

    # Materialize final catalog entries
    final_conditions: List[Dict[str, Any]] = list(records.values())
    for c in selected:
        code = c["code"]
        m = mlp_data.get(code)
        urls = list(c["source_urls"])
        desc = c["description"]
        sources = sorted(c["sources"])
        if m:
            if m.get("url"):
                urls = _dedupe_list([m["url"]] + urls, max_items=6)
            if "NIH MedlinePlus" not in sources:
                sources.append("NIH MedlinePlus")
            if not desc and m.get("summary"):
                desc = m["summary"]
            elif m.get("summary") and len(desc) < 120:
                desc = m["summary"]
        src_label = " + ".join(sources) if sources else "NIH NLM ICD-10-CM"
        final_conditions.append(
            _build_catalog_entry(
                code=code,
                name=c["name"],
                description=desc,
                icd10_codes=c["icd10_codes"],
                synonyms=c["synonyms"],
                source_dataset=src_label,
                source_urls=urls,
                now_iso=now_iso,
            )
        )

    elapsed = round(time.time() - t0, 1)
    print(f"[Done] assembled {len(final_conditions)} total conditions in {elapsed}s")

    return {
        "version": CATALOG_VERSION,
        "generated_at": now_iso,
        "sources": [
            "NIH NLM ICD-10-CM",
            "NIH NLM Conditions",
            "NIH MedlinePlus",
            "Wikipedia CC-BY-SA",
            "DermaScan Core Clinical",
        ],
        "count": len(final_conditions),
        "conditions": final_conditions,
    }


def validate_catalog(catalog: Dict[str, Any]) -> None:
    conditions = catalog.get("conditions", [])
    assert len(conditions) >= MIN_EXPECTED_CONDITIONS, (
        f"Expected >= {MIN_EXPECTED_CONDITIONS} conditions, got {len(conditions)}"
    )
    assert catalog["count"] == len(conditions), "Envelope count mismatch"

    seen: Set[str] = set()
    required_nonempty_lists = (
        "possible_causes",
        "diagnostic_methods_used_by_doctors",
        "differential_diagnoses",
        "self_care_and_prevention",
        "when_to_seek_urgent_care",
    )
    required_nonempty_strs = (
        "code",
        "name",
        "short_name",
        "tier",
        "clinical_group",
        "urgency",
        "risk_level",
        "description",
        "common_body_sites",
        "contagious_status",
        "triage_note",
        "source_dataset",
        "last_updated",
    )
    for c in conditions:
        code = c.get("code", "")
        assert CODE_RE.match(code), f"Invalid code format: {code!r}"
        assert code not in seen, f"Duplicate code: {code!r}"
        seen.add(code)
        assert c["tier"] in ("dermoscopic", "clinical", "reference", "catalog"), f"Invalid tier for {code}"
        assert c["clinical_group"] in VALID_GROUPS, f"Invalid clinical_group {c['clinical_group']} for {code}"
        assert c["urgency"] in ("emergency", "high", "moderate", "routine"), f"Invalid urgency for {code}"
        assert c["risk_level"] in ("high", "standard"), f"Invalid risk_level for {code}"
        for k in required_nonempty_strs:
            assert isinstance(c.get(k), str) and len(c[k].strip()) > 0, f"Empty {k} for {code}"
        for k in required_nonempty_lists:
            assert isinstance(c.get(k), list) and len(c[k]) > 0, f"Empty {k} for {code}"
        for k in ("icd10_codes", "synonyms", "symptoms", "source_urls"):
            assert isinstance(c.get(k), list), f"Non-list {k} for {code}"

    # Verify all core codes present
    expected_core = set(HAM10000_CLASSES) | set(CLINICAL_CLASSES) | set(EXTENDED_REFERENCE_CONDITIONS)
    missing = expected_core - seen
    assert not missing, f"Missing core codes: {sorted(missing)}"


def write_catalog_gzip(catalog: Dict[str, Any], path: Path = OUTPUT_PATH) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(catalog, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with gzip.open(path, "wb", compresslevel=9) as gz:
        gz.write(raw)
    size = path.stat().st_size
    print(f"[Write] {path} ({size:,} bytes = {size / 1024:.1f} KB, raw {len(raw) / 1024:.1f} KB)")
    assert size < 2 * 1024 * 1024, f"Gzipped catalog too large: {size} bytes"
    return size


def main() -> int:
    catalog = build_seed_catalog()
    validate_catalog(catalog)
    write_catalog_gzip(catalog, OUTPUT_PATH)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
