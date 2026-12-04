"""
Structured Offline Clinical Assessment & Differential Reference Profiles
for ALL 65 Clinical Dermatology Conditions + 7 HAM10000 Dermoscopic Categories.

Provides medically responsible, non-diagnostic clinical reference information:
  - possible_causes: Primary clinical etiologies & risk factors
  - diagnostic_methods_used_by_doctors: How a dermatologist confirms/rules out the condition in person
  - self_care_and_prevention: Safe, non-prescription supportive measures
  - when_to_seek_urgent_care: Specific red-flag symptoms requiring prompt/emergency care
  - clinical_assessment_summary: Plain-language educational assessment summary

100% OFFLINE — zero external API calls required.
NEVER claims a confirmed medical diagnosis or prescribes medications/dosages.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from ml.categories import CATEGORY_INFO as DERM_CATEGORY_INFO
from ml.clinical_categories import CLINICAL_CATEGORY_INFO, CLINICAL_CLASSES
from ml.condition_translations import (
    apply_condition_localization,
    find_condition_codes_by_localized_text,
    get_localized_ui,
    normalize_lang,
)

# Group-level clinical reference templates refined by exact condition overrides below
_GROUP_PROFILES: Dict[str, Dict[str, Any]] = {
    "malignant": {
        "possible_causes": [
            "Cumulative ultraviolet (UV) radiation exposure from sunlight or tanning beds",
            "Genetic predisposition, fair or UV-sensitive skin, or history of blistering sunburns",
            "Immunosuppression, chronic non-healing wounds, or pre-existing atypical lesions",
        ],
        "diagnostic_methods_used_by_doctors": [
            "In-person dermoscopy (polarized magnified optical evaluation)",
            "Definitive skin biopsy (excisional, punch, or shave) with histopathology review",
            "Full-body skin exam and regional lymph node check when indicated",
        ],
        "self_care_and_prevention": [
            "Do NOT pick, scratch, burn, or attempt home removal of any suspicious lesion.",
            "Document the lesion next to a millimeter ruler under even light to show your dermatologist.",
            "Use daily broad-spectrum sunscreen (SPF 30–50+), protective clothing, and shade.",
        ],
        "when_to_seek_urgent_care": [
            "Rapid enlargement, spontaneous bleeding, ulceration, or firm raised nodularity",
            "New dark pigment spreading into surrounding skin or beneath a nail plate",
            "Swollen, firm nearby lymph nodes or persistent pain",
        ],
    },
    "inflammatory": {
        "possible_causes": [
            "Immune-mediated skin inflammation and epidermal skin-barrier dysfunction",
            "Genetic susceptibility combined with environmental triggers (dry air, stress, allergens, irritants)",
            "Microbiome imbalance or localized hypersensitivity reactions",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Comprehensive clinical history and full-skin visual/dermoscopic examination",
            "Patch testing (for allergic contact dermatitis) or KOH scraping to rule out fungal mimics",
            "Skin biopsy if plaques are atypical, refractory, or mimic cutaneous lymphoma",
        ],
        "self_care_and_prevention": [
            "Use gentle, fragrance-free cleansers and apply thick barrier moisturizers right after lukewarm bathing.",
            "Avoid scratching, harsh scrubs, and suspected soaps, fragrances, or contact triggers.",
            "Keep a brief flare diary noting new products, foods, weather shifts, or stress.",
        ],
        "when_to_seek_urgent_care": [
            "Yellow honey-colored crusting, pus, spreading warmth, or fever (signs of secondary infection)",
            "Widespread body redness (>90% skin surface), chills, or severe painful blistering",
            "Swelling of the lips, tongue, eyelids, or difficulty breathing",
        ],
    },
    "fungal": {
        "possible_causes": [
            "Superficial dermatophyte fungi (Trichophyton, Microsporum, Epidermophyton) or Malassezia yeast",
            "Warm, moist skin environments, sweating, tight footwear, or shared towels/gym surfaces",
            "Direct skin-to-skin contact with infected individuals or pets",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Clinical inspection of scaling borders, toe webs, or nail plates",
            "Potassium hydroxide (KOH) microscopy scraping or fungal culture / PAS nail clipping test",
            "Wood's lamp UV examination (useful in tinea versicolor and certain scalp infections)",
        ],
        "self_care_and_prevention": [
            "Keep affected skin clean and thoroughly dry; change socks and breathable clothing daily.",
            "Avoid sharing towels, combs, hats, razors, or footwear, and wash linens in hot water.",
            "Avoid applying unprescribed steroid creams to suspected fungal rashes (can worsen spread).",
        ],
        "when_to_seek_urgent_care": [
            "Spreading warmth, red streaks, pus, severe swelling, or fever (secondary bacterial cellulitis)",
            "Foot skin breakdown or nail infection in a person with diabetes or poor circulation",
            "Painful boggy scalp swelling or widespread involvement not improving with clinician guidance",
        ],
    },
    "bacterial": {
        "possible_causes": [
            "Cutaneous bacterial colonization/invasion (commonly Staphylococcus aureus or Group A Streptococcus)",
            "Minor skin breaks, scrapes, insect bites, shaving nicks, ingrown hairs, or cracked skin",
            "Warmth, friction, occlusion, or impaired local circulation / immunity",
        ],
        "diagnostic_methods_used_by_doctors": [
            "In-person clinical exam assessing warmth, tenderness, border expansion, and fluctuance",
            "Wound swab bacterial culture & antibiotic sensitivity testing if draining or recurrent",
            "Blood tests or bedside ultrasound when deep abscess or systemic cellulitis is suspected",
        ],
        "self_care_and_prevention": [
            "Wash gently with mild soap and clean water; cover oozing areas with clean sterile gauze.",
            "Do NOT squeeze, pop, or cut boils, pustules, or abscesses at home.",
            "Wash hands thoroughly and avoid sharing razors, towels, or pillowcases.",
        ],
        "when_to_seek_urgent_care": [
            "Rapidly expanding redness/warmth, red streaks up a limb, fever, chills, or rapid heartbeat",
            "Infection located on the central face, around the eye, or over the spine",
            "Severe pain out of proportion to surface appearance, confusion, or dizziness",
        ],
    },
    "viral": {
        "possible_causes": [
            "Cutaneous viral infection (HSV, Varicella-Zoster Virus, HPV, Poxvirus/Molluscum, or systemic viral exanthem)",
            "Direct skin-to-skin contact, droplet transmission, or reactivation of dormant nerve-ganglion virus",
            "Stress, UV light, illness, or lowered immunity triggering reactivation",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Clinical pattern evaluation (grouped vesicles, unilateral dermatomal stripe, central dimple, rough verrucous surface)",
            "Viral PCR swab of blister fluid (gold standard for HSV / Herpes Zoster / Varicella)",
            "Dermoscopy (pinpoint thrombosed capillaries in warts; central pore in molluscum)",
        ],
        "self_care_and_prevention": [
            "Avoid touching, scratching, shaving over, or popping blisters or bumps to prevent autoinoculation.",
            "Keep active lesions clean and covered; wash hands frequently and avoid sharing personal items.",
            "Protect vulnerable contacts (newborns, pregnant individuals, immunocompromised people) until crusted.",
        ],
        "when_to_seek_urgent_care": [
            "Blisters on the forehead, nose tip, eyelid, or any eye pain / blurred vision (ocular emergency)",
            "High fever, stiff neck, confusion, breathing difficulty, or widespread painful blistering",
            "Suspected shingles or chickenpox in pregnancy or immunocompromised patients",
        ],
    },
    "parasitic": {
        "possible_causes": [
            "Infestation by microscopic Sarcoptes scabiei mites or localized arthropod/insect bites",
            "Prolonged skin-to-skin contact, shared bedding, or outdoor insect exposure",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Clinical exam of classic sites (finger webs, wrists, waist) and dermoscopy ('delta-wing' mite sign)",
            "Mineral-oil skin scraping examined under microscopy to confirm mites, eggs, or scybala",
            "Household contact history review",
        ],
        "self_care_and_prevention": [
            "Avoid scratching to prevent secondary bacterial impetigo; use cool compresses for itch relief.",
            "Once a doctor confirms scabies, coordinate simultaneous evaluation/treatment for close household contacts.",
            "Launder recently worn clothes and bedding in hot water and high-heat drying as directed by a clinician.",
        ],
        "when_to_seek_urgent_care": [
            "Signs of anaphylaxis after a bite (throat/lip swelling, wheezing, dizziness — call emergency services)",
            "Spreading warm redness, pus, fever, or expanding bull's-eye target rash",
        ],
    },
    "pigment_hair_nail": {
        "possible_causes": [
            "Autoimmune melanocyte or hair-follicle targeting, UV/visible light stimulation, or hormonal factors",
            "Metabolic/endocrine influences (such as insulin resistance in acanthosis nigricans) or genetic traits",
            "Post-inflammatory pigment shifts following prior eczema, acne, or trauma",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Clinical exam with Wood's lamp UV lighting (vitiligo & melasma depth) or scalp trichoscopy (alopecia)",
            "Targeted blood tests (thyroid, glucose/HbA1c, iron/ferritin, or autoimmune markers) when indicated",
            "Nail clipping microscopy/culture or small biopsy if diagnosis is uncertain",
        ],
        "self_care_and_prevention": [
            "Use daily broad-spectrum sunscreen (SPF 30–50+, tinted iron-oxide sunscreen for melasma).",
            "Avoid unregulated skin-bleaching creams, harsh chemical peels, or tight hair traction.",
            "Protect depigmented skin and exposed scalp areas carefully from sunburn.",
        ],
        "when_to_seek_urgent_care": [
            "Rapidly darkening, asymmetrical, or bleeding dark spot (evaluate promptly to rule out melanoma)",
            "Scalp pus, severe pain, crusting, or rapid widespread velvety darkening in skin folds",
        ],
    },
    "autoimmune_emergency": {
        "possible_causes": [
            "Autoimmune antibody or immune-complex attack on skin, blood vessels, connective tissue, or mucosa",
            "Adverse medication reactions (antibiotics, anticonvulsants, NSAIDs, allopurinol) or post-infectious triggers",
            "Ultraviolet sunlight sensitivity triggering cutaneous lupus or dermatomyositis flares",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Urgent specialist dermatology/hospital evaluation and detailed medication timeline review",
            "Skin biopsy with routine histopathology and Direct Immunofluorescence (DIF) staining",
            "Targeted laboratory panels (CBC, kidney/liver function, urinalysis, ANA/autoantibodies, muscle enzymes)",
        ],
        "self_care_and_prevention": [
            "Bring an exact list of every prescription, OTC medication, and supplement started in the past 8 weeks.",
            "Protect intact blisters with sterile non-stick dressings and practice strict UV sun protection.",
            "Never abruptly stop essential medications without physician guidance unless in an emergency department.",
        ],
        "when_to_seek_urgent_care": [
            "Painful spreading rash, skin blistering/peeling, fever, or mouth/eye/genital sores (GO TO ER IMMEDIATELY)",
            "Non-blanching purple spots with fever, headache, stiff neck, abdominal pain, or blood in urine",
            "Difficulty swallowing, shortness of breath, or rapid muscle weakness",
        ],
    },
    "benign_or_rare": {
        "possible_causes": [
            "Benign localized skin cell, keratin, vascular, fibrous, or collagen proliferation",
            "Inherited genetic keratinization or neurocutaneous traits (e.g., ichthyosis, NF1, Hailey-Hailey)",
            "Minor skin trauma, sun exposure, or chronic friction",
        ],
        "diagnostic_methods_used_by_doctors": [
            "In-person dermatological inspection and polarized dermoscopy to rule out malignant mimics",
            "Targeted skin biopsy when a lesion is atypical, rapidly growing, bleeding, or rare",
            "Periodic clinical surveillance or genetic/systemic counseling where relevant",
        ],
        "self_care_and_prevention": [
            "Avoid squeezing, picking, shaving over, or attempting home removal of bumps, cysts, or growths.",
            "Use gentle daily moisturizers and broad-spectrum SPF 30+ sun protection.",
            "Monitor for any new growth, bleeding, color irregularity, or tenderness.",
        ],
        "when_to_seek_urgent_care": [
            "Rapidly enlarging, bleeding, painful, or ulcerating growth",
            "Signs of acute infection (heat, throbbing pain, pus, red streaks, or fever)",
            "Widespread body redness or systemic symptoms (fever, unexplained weight loss)",
        ],
    },
}

# Exact per-condition overrides for highest-value clinical accuracy
_CONDITION_OVERRIDES: Dict[str, Dict[str, Any]] = {
    "acne": {
        "possible_causes": [
            "Excess sebum (oil) production and clogged hair follicles (hyperkeratinization)",
            "Overgrowth of Cutibacterium acnes bacteria and local follicular inflammation",
            "Hormonal fluctuations (puberty, menstrual cycle, PCOS), genetics, or comedogenic products",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Clinical dermatological grading of comedones, papules, pustules, nodules, and scarring",
            "Hormonal lab workup only when accompanied by irregular cycles or signs of androgen excess",
        ],
    },
    "psoriasis": {
        "possible_causes": [
            "Immune-mediated acceleration of skin cell turnover (IL-17/IL-23/TNF pathways)",
            "Genetic susceptibility combined with triggers (strep infection, skin injury, stress, certain medications)",
        ],
        "diagnostic_methods_used_by_doctors": [
            "In-person clinical exam of plaques, scalp, and nails (checking for nail pitting and joint symptoms)",
            "Skin biopsy if atypical or overlapping with eczema, fungal tinea, or cutaneous lymphoma",
        ],
    },
    "urticaria": {
        "possible_causes": [
            "Mast-cell histamine release triggered by foods, medications, viral infections, or insect stings",
            "Physical triggers (pressure, cold, heat, exercise, sunlight) or chronic spontaneous autoimmunity",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Clinical history & duration check (individual wheals resolving within 24 hours without bruising)",
            "Allergy testing or targeted labs if recurrent, chronic (>6 weeks), or associated with systemic symptoms",
        ],
        "when_to_seek_urgent_care": [
            "CALL EMERGENCY SERVICES IMMEDIATELY for lip/tongue/throat swelling, wheezing, hoarseness, or dizziness (anaphylaxis)",
            "Hives lasting >24 hours in the exact same spot with bruising or fever (possible urticarial vasculitis)",
        ],
    },
    "stevens_johnson_syndrome": {
        "possible_causes": [
            "Severe immune-mediated adverse reaction most commonly to medications (sulfonamides, anticonvulsants, allopurinol, NSAIDs, certain antibiotics)",
            "Occasionally triggered by Mycoplasma pneumoniae or viral infections",
        ],
        "diagnostic_methods_used_by_doctors": [
            "IMMEDIATE emergency hospital evaluation, mucosal exam (mouth, eyes, genitals), and SCORTEN severity assessment",
            "Urgent skin biopsy showing full-thickness epidermal necrosis plus complete medication audit",
        ],
        "when_to_seek_urgent_care": [
            "EMERGENCY: Go to the nearest Emergency Department IMMEDIATELY for painful skin, blistering/peeling, fever, or mouth/eye/genital sores",
        ],
    },
    "bkl": {
        "possible_causes": [
            "Normal skin aging and benign epidermal keratinocyte overgrowth (seborrheic keratosis)",
            "Cumulative lifetime sun exposure causing solar lentigines (sun/age spots)",
            "Genetic tendency to develop harmless stuck-on, waxy, or scaly surface growths",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Polarized dermoscopy looking for classic milia-like cysts, comedo-like openings, and sharply demarcated borders",
            "Shave or punch skin biopsy only if pigmented features overlap with melanoma or squamous cell carcinoma",
        ],
        "when_to_seek_urgent_care": [
            "Rapid change in size, dark irregular color shifts, spontaneous bleeding, or crusted non-healing ulceration",
            "Sudden eruption of many new itchy seborrheic keratoses over weeks (warrants prompt physician evaluation)",
        ],
    },
    "mel": {
        "possible_causes": [
            "DNA damage to melanocytes from intense intermittent or cumulative UV exposure",
            "Genetic predisposition, numerous atypical moles, fair skin, or personal/family history of melanoma",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Polarized dermoscopy by a board-certified dermatologist (evaluating pigment network, blue-white veil, atypical vessels)",
            "Full-thickness excisional skin biopsy & Breslow depth histopathology (only method to confirm melanoma)",
        ],
    },
}


def _select_group_bucket(code: str, info: Dict[str, Any]) -> str:
    c = code.lower()
    grp = (info.get("clinical_group") or "").lower()
    urg = (info.get("urgency") or "routine").lower()

    if c in {"mel", "bcc", "scc", "akiec", "ack", "kaposi_sarcoma", "mycosis_fungoides"} or "malignant" in grp or "lymphoma" in grp:
        return "malignant"
    if c in {"stevens_johnson_syndrome", "drug_eruption", "erythema_multiforme", "cutaneous_lupus", "dermatomyositis", "scleroderma", "autoimmune_bullous", "vasculitis"} or "emergency" in grp or "connective" in grp or "bullous" in grp:
        return "autoimmune_emergency"
    if c in {"tinea_ringworm", "tinea_versicolor", "nail_fungus", "fungal_infection"} or "fungal" in grp or "mycosis" in grp:
        return "fungal"
    if c in {"cellulitis", "impetigo", "folliculitis", "boils_abscess", "paronychia", "bacterial_infection"} or "bacterial" in grp:
        return "bacterial"
    if c in {"cold_sores", "shingles", "chickenpox_viral_exanthem", "warts", "molluscum_contagiosum", "herpes_viral"} or "viral" in grp:
        return "viral"
    if c in {"scabies", "insect_bite"} or "parasitic" in grp or "arthropod" in grp:
        return "parasitic"
    if c in {"vitiligo", "melasma", "alopecia_areata", "acanthosis_nigricans"} or "pigment" in grp or "hair" in grp:
        return "pigment_hair_nail"
    if any(w in grp for w in ["inflammatory", "dermatitis", "allergic", "pruritic", "papulosquamous", "photosensitive", "panniculitis", "pilosebaceous"]) or urg == "moderate":
        return "inflammatory"
    return "benign_or_rare"


def get_condition_diagnosis_profile(code: str, info: Dict[str, Any]) -> Dict[str, Any]:
    """Return full offline structured clinical assessment profile for ANY of the 65+7 conditions."""
    bucket = _select_group_bucket(code, info)
    base = dict(_GROUP_PROFILES[bucket])
    override = _CONDITION_OVERRIDES.get(code.lower(), {})
    for k, v in override.items():
        base[k] = v

    name = info.get("name", code)
    grp = info.get("clinical_group", "Dermatological Condition")
    urg = info.get("urgency", "routine")
    urgency_banner = {
        "emergency": "URGENT / EMERGENCY SCREENING ALERT — Seek immediate in-person emergency medical evaluation if symptoms match.",
        "high": "HIGH-PRIORITY CLINICAL REVIEW — Schedule prompt in-person evaluation with a qualified dermatologist or physician.",
        "moderate": "CLINICAL CONFIRMATION ADVISED — Consult a dermatologist or healthcare provider to confirm and guide safe care.",
        "routine": "EDUCATIONAL SCREENING SUMMARY — Discuss with a dermatologist if persistent, changing, or concerning.",
    }.get(urg, "EDUCATIONAL SCREENING SUMMARY — Consult a qualified dermatologist for confirmed medical diagnosis.")

    summary = (
        f"{name} ({grp}): {info.get('description', '')} "
        f"{urgency_banner} Note: DermaScan AI provides educational screening support only — "
        f"a confirmed medical diagnosis requires in-person physician evaluation."
    ).strip()

    return {
        "clinical_assessment_summary": summary,
        "possible_causes": list(base["possible_causes"]),
        "diagnostic_methods_used_by_doctors": list(base["diagnostic_methods_used_by_doctors"]),
        "self_care_and_prevention": list(base["self_care_and_prevention"]),
        "when_to_seek_urgent_care": list(base["when_to_seek_urgent_care"]),
    }


# Common user synonyms / lay names -> canonical condition code for text-based assessment
_SYNONYMS: Dict[str, str] = {
    "hives": "urticaria",
    "ringworm": "tinea_ringworm",
    "athlete's foot": "tinea_ringworm",
    "athletes foot": "tinea_ringworm",
    "tinea pedis": "tinea_ringworm",
    "jock itch": "tinea_ringworm",
    "boil": "boils_abscess",
    "boils": "boils_abscess",
    "furuncle": "boils_abscess",
    "abscess": "boils_abscess",
    "cold sore": "cold_sores",
    "cold sores": "cold_sores",
    "herpes simplex": "cold_sores",
    "hsv": "cold_sores",
    "shingles": "shingles",
    "herpes zoster": "shingles",
    "chickenpox": "chickenpox_viral_exanthem",
    "chicken pox": "chickenpox_viral_exanthem",
    "varicella": "chickenpox_viral_exanthem",
    "nail fungus": "nail_fungus",
    "onychomycosis": "nail_fungus",
    "wart": "warts",
    "warts": "warts",
    "verruca": "warts",
    "hair loss": "alopecia_areata",
    "alopecia": "alopecia_areata",
    "mole": "nev",
    "nevus": "nev",
    "pimple": "acne",
    "pimples": "acne",
    "blackheads": "acne",
    "whiteheads": "acne",
    "dandruff": "seborrheic_dermatitis",
    "lupus": "cutaneous_lupus",
    "sjs": "stevens_johnson_syndrome",
    "bowen": "scc",
    "skin cancer": "mel",
    "basal cell": "bcc",
    "squamous cell": "scc",
    "blisters": "autoimmune_bullous",
    "pemphigus": "autoimmune_bullous",
    "pemphigoid": "autoimmune_bullous",
    "chicken skin": "keratosis_pilaris",
    "neurodermatitis": "lichen_simplex_chronicus",
    "prp": "pityriasis_rubra_pilaris",
    "sun rash": "photodermatitis",
    "cyst": "epidermal_pilar_cyst",
    "scar": "keloid",
}


def assess_user_condition_input(query: str, max_results: int = 3, lang: str = "en") -> Dict[str, Any]:
    """
    100% offline text-input clinical assessment engine across ALL 14 languages.
    Accepts ANY skin disease name, lay term, or symptom description typed in English
    or any of the 13 Indian languages and returns matching structured clinical screening
    assessments localized in simple everyday words.
    """
    lang_code = normalize_lang(lang)
    clean_q = (query or "").strip()
    q_low = clean_q.lower()
    tokens = [t for t in re.findall(r"[a-z0-9']+", q_low) if len(t) >= 3]

    scores: Dict[str, float] = {}

    # 1. Native-script localized search across all 14 languages (e.g. Tamil, Hindi, Malayalam, Urdu...)
    for rank_idx, loc_code in enumerate(find_condition_codes_by_localized_text(clean_q, lang=lang_code)):
        if loc_code in CLINICAL_CATEGORY_INFO:
            scores[loc_code] = max(scores.get(loc_code, 0.0), 120.0 - rank_idx * 5.0)

    # 2. Exact English synonym / lay-name matches
    for phrase, code in _SYNONYMS.items():
        if phrase in q_low and code in CLINICAL_CATEGORY_INFO:
            scores[code] = max(scores.get(code, 0.0), 100.0 + len(phrase))

    # 3. Direct code / name / short_name / symptom / description scoring across all 65 clinical conditions
    for code in CLINICAL_CLASSES:
        info = CLINICAL_CATEGORY_INFO[code]
        name_l = info["name"].lower()
        short_l = info["short_name"].lower()
        desc_l = info["description"].lower()
        syms_l = " ".join(info.get("symptoms", [])).lower()
        grp_l = info["clinical_group"].lower()

        s = scores.get(code, 0.0)
        if q_low == code or q_low == short_l or q_low == name_l:
            s += 150.0
        elif short_l in q_low or code.replace("_", " ") in q_low:
            s += 95.0
        elif q_low in name_l and len(q_low) >= 4:
            s += 85.0

        for tok in tokens:
            if tok in name_l or tok in short_l:
                s += 22.0
            if tok in syms_l:
                s += 12.0
            if tok in desc_l or tok in grp_l:
                s += 6.0

        if s > 0:
            scores[code] = s

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)[:max_results]
    matches: List[Dict[str, Any]] = []
    for code, sc in ranked:
        info = dict(CLINICAL_CATEGORY_INFO[code])
        prof = get_condition_diagnosis_profile(code, info)
        entry = {
            "code": code,
            "name": info["name"],
            "short_name": info["short_name"],
            "clinical_group": info["clinical_group"],
            "urgency": info.get("urgency", "routine"),
            "source_dataset": info.get("source_dataset", ""),
            "match_score": round(sc, 1),
            "description": info["description"],
            "triage_note": info["triage_note"],
            "symptoms": info.get("symptoms", []),
            "recommended_next_steps": info.get("recommended_next_steps", []),
            **prof,
        }
        matches.append(apply_condition_localization(code, entry, lang_code))

    return {
        "query": clean_q,
        "language": lang_code,
        "offline_mode": True,
        "matched_count": len(matches),
        "total_supported_conditions": len(CLINICAL_CLASSES),
        "matches": matches,
        "ui": get_localized_ui(lang_code),
        "uncertainty_note": (
            "No close match found among the 65 trained skin conditions for your text input. "
            "Please try entering a specific condition name or symptoms (e.g., acne, psoriasis, shingles, ringworm, vitiligo, melanoma) "
            "or consult a qualified dermatologist for in-person evaluation."
            if not matches
            else "Educational screening summary only — visually and symptomatically similar skin diseases overlap significantly. "
            "Always confirm any skin diagnosis in person with a qualified dermatologist."
        ),
    }
