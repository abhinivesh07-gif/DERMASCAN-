"""
100% Offline 14-Language Plain-Language Condition, Symptom & Bot Localization Loader.

Reads the static pre-built asset `backend/assets/condition_translations_14lang.json.gz`
once into memory (ZERO external network calls at runtime) so every user sees
disease names, simple everyday explanations, symptoms, causes, doctor diagnostic
methods, differential diagnoses, self-care guidance, recommended next steps, urgent
warning signs, report/SBAR templates, and AI Bot replies in their own chosen language
across all 14 supported languages.
"""

from __future__ import annotations

import gzip
import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

BACKEND_DIR = Path(__file__).resolve().parents[1]
TRANSLATIONS_GZ_PATH = BACKEND_DIR / "assets" / "condition_translations_14lang.json.gz"
TRANSLATIONS_PATH = (
    TRANSLATIONS_GZ_PATH
    if TRANSLATIONS_GZ_PATH.exists()
    else (BACKEND_DIR / "assets" / "condition_translations_14lang.json")
)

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

GROUP_KEYS: tuple[str, ...] = (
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
)

DEFAULT_EN_GROUP_PROFILES: Dict[str, Dict[str, Any]] = {
    "malignant": {
        "clinical_group_label": "Malignant / Pre-Malignant Skin Growth",
        "possible_causes": [
            "Cumulative ultraviolet (UV) sun damage to skin cell DNA over time",
            "Genetic susceptibility, fair skin burning easily, or prior severe sunburns",
            "Chronic immunosuppression or non-healing damaged skin sites",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Full-body skin exam and dermoscopy by a qualified dermatologist",
            "Skin biopsy with histopathology (the gold standard for confirmation)",
            "Baseline clinical photography and lymph node evaluation when indicated",
        ],
        "differential_diagnoses": [
            "Benign melanocytic nevus (mole)",
            "Seborrheic keratosis",
            "Solar lentigo (sun spot)",
        ],
        "common_body_sites": "Sun-exposed areas (face, ears, scalp, neck, arms, back), though lesions can appear anywhere including palms, soles, and nails.",
        "contagious_status": "Not contagious — cannot be spread to others by touch.",
        "self_care_and_prevention": [
            "Use broad-spectrum SPF 30+ sunscreen daily and protective clothing outdoors",
            "Avoid tanning beds and peak midday UV exposure",
            "Photograph moles monthly to watch for ABCDE changes",
        ],
        "when_to_seek_urgent_care": [
            "Rapidly growing, changing, bleeding, ulcerated, or multi-colored spot",
            "Non-healing sore lasting longer than 3 to 4 weeks",
        ],
        "triage_note": "Arrange prompt in-person evaluation with a qualified dermatologist for dermoscopy and clinical confirmation.",
    },
    "inflammatory": {
        "clinical_group_label": "Inflammatory Skin Condition",
        "possible_causes": [
            "Overactive immune response or weakened protective skin barrier",
            "Environmental triggers such as heat, sweat, harsh soaps, stress, or allergens",
            "Genetic predisposition to sensitive or reactive skin",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Visual skin examination and detailed symptom/trigger history",
            "Dermoscopy or patch testing to exclude allergic contact dermatitis",
            "KOH skin scraping if a fungal rash looks similar",
        ],
        "differential_diagnoses": [
            "Contact dermatitis",
            "Fungal ringworm (tinea corporis)",
            "Psoriasis or seborrheic dermatitis",
        ],
        "common_body_sites": "Face, scalp, neck, inner elbows, behind knees, hands, trunk, or skin folds depending on the subtype.",
        "contagious_status": "Not contagious — driven by skin inflammation rather than an infectious germ.",
        "self_care_and_prevention": [
            "Use lukewarm water and mild, fragrance-free cleansers",
            "Apply a plain moisturizer regularly to protect the skin barrier",
            "Avoid scratching, harsh scrubs, and unprescribed steroid creams",
        ],
        "when_to_seek_urgent_care": [
            "Spreading redness, warmth, pus, yellow crusting, or fever",
            "Severe pain, swelling, or rapid worsening despite gentle care",
        ],
        "triage_note": "Schedule a routine dermatology visit if persistent, painful, spreading, or disrupting sleep or daily comfort.",
    },
    "fungal": {
        "clinical_group_label": "Fungal Skin Infection",
        "possible_causes": [
            "Superficial dermatophyte or yeast overgrowth thriving in warm, moist skin",
            "Direct skin-to-skin contact or shared towels, footwear, or bedding",
            "Tight occlusive clothing, heavy sweating, or reduced immunity",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Visual examination of scaly borders and distribution",
            "KOH (potassium hydroxide) microscopic skin scraping",
            "Wood's lamp exam or fungal culture if diagnosis is uncertain",
        ],
        "differential_diagnoses": [
            "Eczema (nummular dermatitis)",
            "Psoriasis",
            "Pityriasis rosea",
        ],
        "common_body_sites": "Groin, feet, between toes, scalp, nails, skin folds, trunk, and arms.",
        "contagious_status": "Often mildly to moderately contagious via direct contact or shared personal items.",
        "self_care_and_prevention": [
            "Keep affected areas clean and thoroughly dry after bathing or sweating",
            "Avoid sharing towels, socks, shoes, combs, or clothing",
            "Wear loose, breathable cotton fabrics",
        ],
        "when_to_seek_urgent_care": [
            "Severe swelling, spreading warmth, pus, or fever suggesting secondary bacterial infection",
            "Rapidly spreading rash in someone with diabetes or weakened immunity",
        ],
        "triage_note": "Consult a doctor or dermatologist for accurate confirmation before applying steroid creams, which can worsen fungal infections.",
    },
    "bacterial": {
        "clinical_group_label": "Bacterial Skin Infection",
        "possible_causes": [
            "Bacteria (such as Staphylococcus or Streptococcus) entering tiny breaks in the skin",
            "Scratching itchy rashes, insect bites, cuts, or ingrown hairs",
            "Warm humid conditions or close skin-to-skin contact",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Clinical exam checking warmth, swelling, tenderness, and pus/crusting",
            "Bacterial swab and culture when infection is recurrent or severe",
            "Blood tests or imaging if deep tissue spread is suspected",
        ],
        "differential_diagnoses": [
            "Allergic contact dermatitis",
            "Fungal infection",
            "Viral rash (herpes or shingles)",
        ],
        "common_body_sites": "Face, around mouth/nose, legs, arms, scalp, skin folds, or hair-bearing regions.",
        "contagious_status": "Can be contagious through direct contact with fluid or crusts from active sores.",
        "self_care_and_prevention": [
            "Wash gently with mild soap and water; pat dry with a clean towel",
            "Keep sores clean and avoid squeezing or picking bumps",
            "Wash hands thoroughly and avoid sharing towels or razors",
        ],
        "when_to_seek_urgent_care": [
            "Fever, chills, red streaks spreading from the area, or severe worsening pain",
            "Rapidly expanding swelling, warmth, or involvement near the eyes",
        ],
        "triage_note": "Prompt medical evaluation is recommended to confirm whether targeted clinical treatment is needed.",
    },
    "viral": {
        "clinical_group_label": "Viral Skin Condition",
        "possible_causes": [
            "Local viral infection of the skin cells or reactivation of a dormant virus",
            "Direct skin-to-skin contact or contact with contaminated surfaces",
            "Stress, illness, or lowered immunity triggering flare-ups",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Clinical inspection of characteristic bumps, clusters, or blisters",
            "Dermoscopy or viral PCR swab when atypical",
            "Blood evaluation if widespread systemic viral illness is suspected",
        ],
        "differential_diagnoses": [
            "Allergic contact dermatitis",
            "Insect bite reaction",
            "Bacterial folliculitis or impetigo",
        ],
        "common_body_sites": "Hands, feet, face, lips, trunk, or along a single nerve band on one side of the body.",
        "contagious_status": "Often contagious during active blister or bump stages through direct contact.",
        "self_care_and_prevention": [
            "Avoid scratching, popping blisters, or picking warts/bumps",
            "Wash hands frequently and keep active sores covered and clean",
            "Avoid close contact with newborns, pregnant people, or immunocompromised individuals if blisters are active",
        ],
        "when_to_seek_urgent_care": [
            "Blisters near the eye, nose tip, ear, or spreading across the face",
            "High fever, severe nerve pain, confusion, or signs of secondary infection",
        ],
        "triage_note": "See a healthcare professional promptly, especially for painful blistering rashes or spots near the eyes.",
    },
    "parasitic": {
        "clinical_group_label": "Parasitic Infestation / Bite",
        "possible_causes": [
            "Tiny mites, lice, or biting insects irritating or infesting the outer skin",
            "Close skin-to-skin contact or shared bedding, clothing, or seating",
            "Hypersensitivity reaction to insect saliva",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Clinical exam for characteristic burrows, welts, or bite groupings",
            "Dermoscopy or microscopic skin scraping to confirm mites or eggs",
            "Review of household contacts with similar nighttime itching",
        ],
        "differential_diagnoses": [
            "Eczema or dry skin itch",
            "Urticaria (hives)",
            "Contact dermatitis",
        ],
        "common_body_sites": "Finger webs, wrists, waistline, ankles, scalp, folds, or exposed arms and legs.",
        "contagious_status": "Infestations like scabies or lice spread easily via close contact; simple insect bites do not.",
        "self_care_and_prevention": [
            "Wash bedding, towels, and worn clothing in hot water and dry thoroughly",
            "Avoid scratching to lower the risk of bacterial infection",
            "Use gentle cool compresses to calm temporary itching",
        ],
        "when_to_seek_urgent_care": [
            "Spreading redness, pus, warmth, or fever",
            "Trouble breathing, lip/face swelling, or dizziness after a bite or sting",
        ],
        "triage_note": "Consult a doctor for accurate confirmation and household guidance when itching persists or spreads.",
    },
    "autoimmune": {
        "clinical_group_label": "Autoimmune / Blistering Skin Condition",
        "possible_causes": [
            "Immune system mistakenly targeting healthy skin cells or structural proteins",
            "Genetic susceptibility interacting with infections, stress, or medications",
            "Environmental triggers such as UV sunlight exposure",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Comprehensive dermatology exam including mouth, eyes, and nails",
            "Skin biopsy with direct immunofluorescence (DIF)",
            "Specialized blood antibody tests and systemic screening",
        ],
        "differential_diagnoses": [
            "Drug eruption",
            "Severe eczema or contact dermatitis",
            "Viral blistering rash",
        ],
        "common_body_sites": "Face, scalp, trunk, limbs, skin folds, and sometimes mucous membranes (mouth or eyes).",
        "contagious_status": "Not contagious — caused by immune regulation rather than germs.",
        "self_care_and_prevention": [
            "Protect skin carefully from friction, trauma, and UV sunlight",
            "Use ultra-gentle, fragrance-free cleansing and barrier care",
            "Never pop blisters or remove peeling skin layers",
        ],
        "when_to_seek_urgent_care": [
            "Widespread painful blisters, raw peeling skin, or fever",
            "Sores involving the eyes, mouth, throat, or genital area",
        ],
        "triage_note": "Prompt in-person dermatology evaluation is strongly recommended for suspected autoimmune or blistering conditions.",
    },
    "pigment": {
        "clinical_group_label": "Pigmentation / Skin Tone Condition",
        "possible_causes": [
            "Changes in melanin pigment production (excess or reduced pigment)",
            "UV sunlight exposure, hormonal shifts, or inflammation after a rash/blemish",
            "Autoimmune pigment loss or genetic factors",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Visual exam and dermoscopy to check pigment uniformity",
            "Wood's lamp examination to highlight pigment depth",
            "Biopsy or lab checks only if atypical or rapidly changing",
        ],
        "differential_diagnoses": [
            "Tinea versicolor (fungal patch)",
            "Post-inflammatory marks",
            "Seborrheic keratosis or solar lentigo",
        ],
        "common_body_sites": "Face, forehead, cheeks, neck, hands, back, arms, or sites of prior inflammation.",
        "contagious_status": "Not contagious — reflects pigment cell activity inside the skin.",
        "self_care_and_prevention": [
            "Apply broad-spectrum SPF 30+ sunscreen daily (including tinted mineral SPF for visible light)",
            "Avoid harsh unregulated lightening creams or abrasive scrubbing",
            "Track any uneven, dark, or evolving spot using ABCDE checks",
        ],
        "when_to_seek_urgent_care": [
            "Rapidly darkening, asymmetrical, multi-colored, or bleeding pigmented spot",
            "Sudden widespread pigment changes accompanied by systemic symptoms",
        ],
        "triage_note": "Schedule a routine dermatologist check for accurate diagnosis and safe pigment care options.",
    },
    "hair_nail": {
        "clinical_group_label": "Hair, Scalp & Nail Condition",
        "possible_causes": [
            "Follicular inflammation, fungal nail/scalp infection, or physical friction",
            "Hormonal, nutritional, stress-related, or autoimmune influences",
            "Tight hairstyles, harsh chemical treatments, or frequent wet-dry exposure",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Close inspection and trichoscopy (scalp/hair dermoscopy) or nail dermoscopy",
            "Nail clipping or scalp scraping for fungal KOH/culture testing",
            "Targeted blood panels (iron, thyroid, vitamins) when shedding is widespread",
        ],
        "differential_diagnoses": [
            "Scalp/nail psoriasis",
            "Alopecia areata or telogen effluvium",
            "Fungal infection (tinea capitis or onychomycosis)",
        ],
        "common_body_sites": "Scalp, eyebrows, beard area, fingernails, and toenails.",
        "contagious_status": "Most hair/nail conditions are non-contagious unless caused by fungi or parasites.",
        "self_care_and_prevention": [
            "Keep scalp and nails clean, gently trimmed, and dry",
            "Avoid harsh chemical dyes, tight pulling, or picking around cuticles",
            "Use gentle, non-irritating hair and nail care products",
        ],
        "when_to_seek_urgent_care": [
            "Painful throbbing swelling, pus around a nail fold, or fever",
            "Sudden patchy scalp pain, crusting, or rapid scarring hair loss",
        ],
        "triage_note": "Consult a dermatologist for confirmation before starting long-term hair or nail treatments.",
    },
    "benign_growth": {
        "clinical_group_label": "Benign Skin Growth / Normal Variant",
        "possible_causes": [
            "Harmless overgrowth of ordinary outer skin cells, fibrous tissue, or oil glands",
            "Natural aging, skin friction, genetics, or benign sun exposure",
            "Normal anatomical skin structures and variations",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Visual clinical inspection and dermoscopy",
            "Comparison against surrounding skin growths (ugly duckling check)",
            "Biopsy only if a growth looks atypical, irritated, or changes over time",
        ],
        "differential_diagnoses": [
            "Melanocytic nevus (common mole)",
            "Seborrheic keratosis",
            "Early skin cancer if irregular or changing",
        ],
        "common_body_sites": "Face, neck, trunk, underarms, limbs, or anywhere on the skin.",
        "contagious_status": "Not contagious — harmless structural tissue variation.",
        "self_care_and_prevention": [
            "Never cut, pick, burn, or attempt home removal of any skin growth",
            "Protect skin with daily SPF 30+ sunscreen",
            "Monitor periodically for ABCDE changes in size, shape, color, or bleeding",
        ],
        "when_to_seek_urgent_care": [
            "Sudden rapid growth, bleeding, crusting, pain, or color change",
            "A new spot that looks distinctly different from all your other spots",
        ],
        "triage_note": "Usually harmless, but have any changing, irritated, or uncertain growth checked in person by a dermatologist.",
    },
    "vascular": {
        "clinical_group_label": "Vascular / Circulation-Related Skin Condition",
        "possible_causes": [
            "Dilated, fragile, or inflamed superficial blood vessels under the skin",
            "Cold/heat exposure, venous pressure changes, or minor trauma",
            "Underlying inflammatory or circulatory conditions",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Visual exam and gentle blanching test / dermoscopy",
            "Blood pressure, circulation, or Doppler check if legs are swollen",
            "Blood tests or biopsy if small-vessel inflammation (vasculitis) is suspected",
        ],
        "differential_diagnoses": [
            "Bruising or minor trauma",
            "Hemangioma or cherry angioma",
            "Pigmented lesion or inflammatory rash",
        ],
        "common_body_sites": "Face, cheeks, nose, lower legs, ankles, fingers, toes, or trunk.",
        "contagious_status": "Not contagious — relates to blood vessels and circulation.",
        "self_care_and_prevention": [
            "Protect sensitive areas from extreme heat, cold, and friction",
            "Elevate swollen legs when resting and avoid prolonged standing if comfortable",
            "Use gentle skincare and daily broad-spectrum sun protection",
        ],
        "when_to_seek_urgent_care": [
            "Non-blanching purple spots appearing rapidly with fever, headache, or stiff neck",
            "Severe calf swelling/pain, dark skin ulcers, or sudden cold/numb fingers or toes",
        ],
        "triage_note": "Consult a physician or dermatologist promptly for new purplish rashes, painful swelling, or non-healing sores.",
    },
    "genetic": {
        "clinical_group_label": "Genetic / Inherited Skin Condition",
        "possible_causes": [
            "Inherited gene variants affecting skin barrier proteins, keratin, or pigment",
            "Often begins in infancy or childhood and persists or recurs over time",
            "Environmental dryness or friction can trigger symptom flares",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Clinical examination and detailed family skin history",
            "Skin biopsy when microscopic structure needs confirmation",
            "Genetic counseling or targeted testing when appropriate",
        ],
        "differential_diagnoses": [
            "Severe chronic eczema",
            "Chronic xerosis (dry skin)",
            "Psoriasis or acquired keratin disorder",
        ],
        "common_body_sites": "Arms, legs, palms, soles, trunk, or widespread skin depending on the condition.",
        "contagious_status": "Not contagious — caused by inherited genetic factors.",
        "self_care_and_prevention": [
            "Keep skin deeply moisturized with gentle, fragrance-free emollients",
            "Avoid harsh soaps, hot baths, and skin friction",
            "Protect fragile skin from sunburn and minor injuries",
        ],
        "when_to_seek_urgent_care": [
            "Extensive blistering, painful cracking, bleeding, or signs of infection (pus, warmth, fever)",
            "Difficulty regulating body temperature or poor feeding/lethargy in infants",
        ],
        "triage_note": "Regular follow-up with a dermatologist helps build a safe, personalized long-term skin care plan.",
    },
    "other": {
        "clinical_group_label": "Dermatological Condition",
        "possible_causes": [
            "Irritation, inflammation, metabolic factors, or structural skin changes",
            "Environmental exposures, friction, or medication/product reactions",
            "Systemic health factors requiring clinical evaluation",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Detailed medical history and full skin examination",
            "Dermoscopy to inspect surface and subsurface skin patterns",
            "Skin scraping, swab, lab work, or biopsy if needed to confirm",
        ],
        "differential_diagnoses": [
            "Eczema or contact dermatitis",
            "Benign skin growth",
            "Fungal or bacterial rash",
        ],
        "common_body_sites": "Can appear on the face, scalp, trunk, limbs, skin folds, hands, or feet.",
        "contagious_status": "Depends on exact cause — confirm with a dermatologist before assuming contagiousness.",
        "self_care_and_prevention": [
            "Keep the area clean, dry, and protected from friction and scratching",
            "Use mild fragrance-free skincare and daily broad-spectrum SPF 30+",
            "Document size, color, and symptoms with clear daylight photos",
        ],
        "when_to_seek_urgent_care": [
            "Rapidly spreading redness, swelling, warmth, severe pain, pus, or fever",
            "Fast-growing, bleeding, or non-healing spot",
        ],
        "triage_note": "Consult a qualified dermatologist for an accurate in-person examination and personalized advice.",
    },
}

DEFAULT_EN_ANALYSIS_TEMPLATES: Dict[str, Any] = {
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
    "sbar_red_flag_prefix": "Priority Review Notice: ",
    "sbar_red_flag_suffix": ". Please arrange prompt in-person evaluation with a qualified dermatologist or physician.",
    "doctor_questions": [
        "Based on an in-person exam, does this look consistent with {name} or another condition?",
        "Would you recommend dermoscopy, a skin scraping (KOH test), swab, or biopsy to confirm this accurately?",
        "Which daily skincare ingredients, cleansers, or sun protection steps are safest while this area heals or is monitored?",
        "What specific warning signs (ABCDE changes, spreading redness, bleeding, fever, or pain) should make me return urgently?",
        "How often should I re-check or measure this exact spot on my Body Map during follow-up?",
    ],
    "warning_normal_skin": "No supported visible skin lesion detected. Automated screening cannot guarantee the absence of skin disease.",
    "warning_inconclusive": "This photo does not have sufficient clarity or skin focus for a reliable screening. Please retake a clear, well-lit close-up of the skin area.",
    "warning_non_skin": "No human skin detected in this photo. It appears to show a non-skin surface, object, or background rather than a close-up of human skin. Please upload or capture a clear, well-lit close-up of the skin area you would like to check.",
    "mode_clinical": "clinical",
    "mode_dermoscopic": "dermoscopic",
    "status_normal": "NORMAL",
    "status_possible_lesion": "POSSIBLE LESION",
    "status_inconclusive": "INCONCLUSIVE",
    "title_normal_skin": "Normal Skin — No Infection or Disease Detected",
    "title_inconclusive": "Inconclusive — Cannot Be Reliably Interpreted",
}


class _SafeFormatDict(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def safe_format_template(template: str, **kwargs: Any) -> str:
    """Format a localized template string safely without ever raising KeyError."""
    if not isinstance(template, str):
        return str(template or "")
    try:
        return template.format_map(_SafeFormatDict(**kwargs))
    except Exception:
        return template


def normalize_lang(lang: Optional[str]) -> str:
    code = (lang or "en").strip().lower().split("-")[0]
    return code if code in SUPPORTED_LANGUAGE_META else "en"


def normalize_group_key(raw_group: Optional[str]) -> str:
    """Map any raw clinical_group label to one of the 13 canonical group_profiles keys."""
    g = (raw_group or "").strip().lower()
    if g in GROUP_KEYS:
        return g
    if g == "bullous":
        return "autoimmune"
    if any(k in g for k in ("malignant", "melanoma", "carcinoma", "pre-malignant", "cancer", "sarcoma", "lymphoma")):
        return "malignant"
    if any(k in g for k in ("fungal", "tinea", "yeast", "candida", "dermatophyte", "mycosis")):
        return "fungal"
    if any(k in g for k in ("bacterial", "pyoderma", "impetigo", "cellulitis", "staph", "strep")):
        return "bacterial"
    if any(k in g for k in ("viral", "herpes", "hpv", "wart", "pox", "molluscum", "zoster")):
        return "viral"
    if any(k in g for k in ("parasit", "scabies", "mite", "lice", "pedicul", "infest", "bite")):
        return "parasitic"
    if any(k in g for k in ("bullous", "blister", "pemphig", "autoimmune", "lupus", "connective", "sclero", "dermatomyositis")):
        return "autoimmune"
    if any(k in g for k in ("pigment", "melasma", "vitiligo", "lentig", "dyschrom")):
        return "pigment"
    if any(k in g for k in ("hair", "nail", "alopecia", "onycho", "follicul")):
        return "hair_nail"
    if any(k in g for k in ("vascular", "hemangioma", "angioma", "purpura", "vessel", "stasis", "cold-sensitive")):
        return "vascular"
    if any(k in g for k in ("genetic", "congenital", "hereditary", "ichthyos", "keratoderma")):
        return "genetic"
    if any(k in g for k in ("benign", "fibrous", "keratosis", "nevus", "cyst", "lipoma", "adnexal", "normal skin")):
        return "benign_growth"
    if any(
        k in g
        for k in (
            "inflamm", "dermatitis", "eczema", "psoriasis", "acne", "rosacea",
            "urticaria", "lichen", "pilosebaceous", "friction", "photosensit", "prurit",
            "panniculitis", "barrier",
        )
    ):
        return "inflammatory"
    return "other"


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


def reload_translations_bundle() -> None:
    """Clear the cached translations bundle so newly regenerated .json.gz assets load immediately."""
    _load_bundle.cache_clear()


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


def get_localized_group_profile(group_key: str, lang: Optional[str]) -> Dict[str, Any]:
    """Return the localized shared clinical group profile (all 9 keys) with clean English fallbacks."""
    norm = normalize_lang(lang)
    gk = normalize_group_key(group_key)
    base = DEFAULT_EN_GROUP_PROFILES.get(gk) or DEFAULT_EN_GROUP_PROFILES["other"]
    out: Dict[str, Any] = {
        k: (list(v) if isinstance(v, list) else v)
        for k, v in base.items()
    }
    bundle = _load_bundle()
    en_gp = ((bundle.get("en") or {}).get("group_profiles") or {}).get(gk)
    if isinstance(en_gp, dict):
        for k, v in en_gp.items():
            if v:
                out[k] = list(v) if isinstance(v, list) else v
    if norm != "en":
        loc_gp = ((bundle.get(norm) or {}).get("group_profiles") or {}).get(gk)
        if isinstance(loc_gp, dict):
            for k, v in loc_gp.items():
                if v:
                    out[k] = list(v) if isinstance(v, list) else v
    return out


def get_analysis_templates(lang: Optional[str]) -> Dict[str, Any]:
    """Return localized analysis/report/SBAR templates with guaranteed English fallbacks for missing keys."""
    norm = normalize_lang(lang)
    out: Dict[str, Any] = {
        k: (list(v) if isinstance(v, list) else v)
        for k, v in DEFAULT_EN_ANALYSIS_TEMPLATES.items()
    }
    bundle = _load_bundle()
    en_tpl = (bundle.get("en") or {}).get("analysis_templates")
    if isinstance(en_tpl, dict):
        for k, v in en_tpl.items():
            if v:
                out[k] = list(v) if isinstance(v, list) else v
    if norm != "en":
        loc_tpl = (bundle.get(norm) or {}).get("analysis_templates")
        if isinstance(loc_tpl, dict):
            for k, v in loc_tpl.items():
                if v:
                    out[k] = list(v) if isinstance(v, list) else v
    return out


def get_localized_condition(code: str, lang: Optional[str]) -> Optional[Dict[str, Any]]:
    pack = get_lang_pack(lang)
    conds = pack.get("conditions") or {}
    return conds.get((code or "").strip().lower())


def apply_condition_localization(
    code: str,
    base_dict: Dict[str, Any],
    lang: Optional[str],
) -> Dict[str, Any]:
    """Overlay plain-language native-script translations (condition + group profile defaults) onto any dict."""
    norm = normalize_lang(lang)
    out = dict(base_dict)
    tr = get_localized_condition(code, norm) or {}

    group_key = (
        str(tr.get("clinical_group_key") or "").strip().lower()
        or normalize_group_key(base_dict.get("clinical_group") or tr.get("clinical_group"))
    )
    gp = get_localized_group_profile(group_key, norm)

    # Always provide a friendly everyday name alongside clinical meaning
    simple_name = tr.get("simple_name") or out.get("simple_name") or out.get("name", code)
    out["simple_name"] = simple_name

    if norm != "en":
        out["name"] = simple_name
        out["short_name"] = tr.get("short_name") or simple_name
        out["clinical_group"] = tr.get("clinical_group") or gp.get("clinical_group_label") or out.get("clinical_group", "")
        out["clinical_group_key"] = group_key
        out["description"] = tr.get("description") or out.get("description", "")

        triage_val = tr.get("triage_note") or gp.get("triage_note") or out.get("triage_note", "")
        out["triage_note"] = triage_val
        if "when_to_see_doctor" in out:
            out["when_to_see_doctor"] = triage_val or out["when_to_see_doctor"]

        if tr.get("symptoms"):
            out["symptoms"] = list(tr["symptoms"])

        for list_field in (
            "possible_causes",
            "diagnostic_methods_used_by_doctors",
            "differential_diagnoses",
            "self_care_and_prevention",
            "when_to_seek_urgent_care",
        ):
            val = tr.get(list_field) or gp.get(list_field)
            if isinstance(val, list) and val:
                out[list_field] = list(val)

        for str_field in ("common_body_sites", "contagious_status"):
            val = tr.get(str_field) or gp.get(str_field)
            if isinstance(val, str) and val.strip():
                out[str_field] = val

        rec_steps = tr.get("recommended_next_steps") or gp.get("self_care_and_prevention")
        if isinstance(rec_steps, list) and rec_steps:
            out["recommended_next_steps"] = list(rec_steps)
    else:
        # Even in English, keep simple_name clear so ordinary users understand medical names easily
        out["simple_name"] = simple_name
        out.setdefault("clinical_group_key", group_key)
    return out


def find_condition_codes_by_localized_text(
    query: str,
    lang: Optional[str] = None,
    max_results: int = 10,
) -> List[str]:
    """Match user text written in ANY of the 14 languages across all 950 localized condition names & descriptions."""
    q = (query or "").strip().lower()
    if len(q) < 2:
        return []
    cap = max(1, int(max_results or 10))
    bundle = _load_bundle()
    langs_to_check: List[str] = [normalize_lang(lang)] if lang else []
    for lc in SUPPORTED_LANGUAGE_META.keys():
        if lc not in langs_to_check:
            langs_to_check.append(lc)

    exact_name_hits: List[str] = []
    text_hits: List[str] = []
    token_hits: List[str] = []
    seen: set[str] = set()
    tokens = [tok for tok in q.split() if len(tok) >= 2]
    total_found = 0

    for lc in langs_to_check:
        conds = (bundle.get(lc) or {}).get("conditions") or {}
        for code, tr in conds.items():
            if code in seen or not isinstance(tr, dict):
                continue
            s_name = str(tr.get("simple_name") or "").lower()
            if q == s_name or (s_name and q in s_name):
                exact_name_hits.append(code)
                seen.add(code)
                total_found += 1
                continue
            desc = str(tr.get("description") or "").lower()
            syms = " ".join(str(x) for x in (tr.get("symptoms") or [])).lower()
            hay = f"{s_name} {desc} {syms}"
            if q in hay:
                text_hits.append(code)
                seen.add(code)
                total_found += 1
            elif len(tokens) >= 2 and sum(1 for t in tokens if t in hay) >= 2:
                token_hits.append(code)
                seen.add(code)
                total_found += 1
            if total_found >= cap * 3:
                break
        if len(exact_name_hits) >= cap:
            break

    ranked = exact_name_hits + text_hits + token_hits
    return ranked[:cap]
