"""
Structured Offline Clinical Assessment & Differential Reference Profiles
for ALL 65 Clinical Dermatology Conditions + 7 HAM10000 Dermoscopic Categories.

Provides medically responsible, non-diagnostic clinical reference information:
  - possible_causes: Primary clinical etiologies & risk factors
  - diagnostic_methods_used_by_doctors: How a dermatologist confirms/rules out the condition in person
  - differential_diagnoses: Similar-looking conditions clinicians commonly rule out
  - common_body_sites: Typical anatomical locations where the condition appears
  - contagious_status: Whether the condition spreads from person to person
  - self_care_and_prevention: Safe, non-prescription supportive measures
  - when_to_seek_urgent_care: Specific red-flag symptoms requiring prompt/emergency care
  - clinical_assessment_summary: Plain-language educational assessment summary

100% OFFLINE — zero external API calls required.
NEVER claims a confirmed medical diagnosis or prescribes medications/dosages.
"""

from __future__ import annotations

import re
import threading
from typing import Any, Dict, List, Optional

_CATALOG_GUARD = threading.local()

from ml.categories import CATEGORY_INFO as DERM_CATEGORY_INFO, HAM10000_CLASSES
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
        "common_body_sites": "Sun-exposed face, ears, scalp, neck, upper trunk, forearms, backs of hands, and lower legs (can appear anywhere, including palms, soles, and nails).",
        "contagious_status": "Not contagious — cannot spread from person to person.",
        "differential_diagnoses": [
            "Benign melanocytic nevus (common mole) or atypical dysplastic nevus",
            "Seborrheic keratosis (benign waxy age/sun spot)",
            "Solar lentigo, dermatofibroma, or pigmented actinic keratosis",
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
        "common_body_sites": "Face, scalp, neck, flexural creases (inner elbows/behind knees), extensor surfaces (elbows/knees), hands, and trunk.",
        "contagious_status": "Not contagious — driven by immune/barrier response rather than infection.",
        "differential_diagnoses": [
            "Tinea corporis (fungal ringworm — ruled out with KOH scraping)",
            "Allergic or irritant contact dermatitis",
            "Psoriasis, seborrheic dermatitis, or nummular eczema",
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
        "common_body_sites": "Skin folds (groin, underarms, under breasts), trunk, neck, feet/toe webs, scalp, and nails.",
        "contagious_status": "Often contagious (dermatophyte tinea spreads via skin contact, pets, or shared towels/floors); Malassezia yeast (tinea versicolor) is NOT contagious.",
        "differential_diagnoses": [
            "Nummular eczema or contact dermatitis",
            "Pityriasis rosea (herald patch mimics ringworm)",
            "Psoriasis (especially inverse/fold or nail psoriasis) or granuloma annulare",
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
        "common_body_sites": "Face (around nose/mouth), beard area, scalp, neck, armpits, groin, buttocks, thighs, nail folds, and lower legs.",
        "contagious_status": "Potentially contagious via direct contact with open fluid/pus or shared razors and towels (impetigo is highly contagious; deep cellulitis is rarely spread directly).",
        "differential_diagnoses": [
            "Herpes simplex (viral blisters) or herpes zoster (shingles)",
            "Contact dermatitis, insect bite reaction, or stasis dermatitis",
            "Inflamed epidermoid cyst, acne nodule, or hidradenitis suppurativa",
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
        "common_body_sites": "Lips/mouth, hands, fingers, feet/soles, trunk (dermatomal band in shingles), face, and skin folds.",
        "contagious_status": "Contagious during active blister/lesion phases via direct skin contact, fluid, or droplets (note: shingles transmits varicella/chickenpox to non-immune contacts).",
        "differential_diagnoses": [
            "Impetigo (bacterial honey-crusted sores)",
            "Allergic contact dermatitis (e.g., plant or topical reaction)",
            "Callus/corn (vs plantar wart) or syringoma/milia (vs molluscum)",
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
        "common_body_sites": "Finger webs, wrists, elbows, armpits, waistline, buttocks, ankles, and exposed arms/legs.",
        "contagious_status": "Scabies is highly contagious via prolonged skin-to-skin contact or shared bedding; insect bites are NOT contagious.",
        "differential_diagnoses": [
            "Atopic or allergic contact dermatitis",
            "Papular urticaria (hives from bites) or folliculitis",
            "Prurigo nodularis or early bullous pemphigoid",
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
        "common_body_sites": "Face (cheeks, forehead, upper lip, periorbital), neck, hands, wrists, scalp, elbows, knees, and skin folds.",
        "contagious_status": "Not contagious — cannot spread by touch or shared items.",
        "differential_diagnoses": [
            "Tinea versicolor (yeast-related light/dark scaling patches)",
            "Post-inflammatory hyper- or hypopigmentation after prior rash/injury",
            "Solar lentigo, lichen planus pigmentosus, or pityriasis alba",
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
        "common_body_sites": "Mucosal surfaces (mouth, lips, eyes, genitals), sun-exposed face/chest/arms, trunk, palms/soles, and lower legs.",
        "contagious_status": "Not contagious — immune-mediated or medication-triggered reaction.",
        "differential_diagnoses": [
            "Severe viral exanthem or disseminated herpes simplex",
            "Erythema multiforme vs drug eruption vs SJS/TEN spectrum",
            "Psoriasis, rosacea, or systemic bacterial sepsis (with non-blanching purpura)",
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
        "common_body_sites": "Face, scalp, upper back, chest, arms, lower legs, and areas of minor trauma or friction.",
        "contagious_status": "Not contagious — benign cellular or genetic skin variation.",
        "differential_diagnoses": [
            "Basal cell carcinoma, squamous cell carcinoma, or amelanotic melanoma (ruled out via dermoscopy)",
            "Epidermoid cyst, lipoma, or benign nevus",
            "Hypertrophic scar, dermatofibroma, or seborrheic keratosis",
        ],
    },
}

# Exact per-condition overrides for highest-value clinical accuracy
_CONDITION_OVERRIDES: Dict[str, Dict[str, Any]] = {
    "acne": {
        "common_body_sites": "Face (forehead, cheeks, chin, jawline), upper chest, shoulders, and upper back.",
        "contagious_status": "Not contagious — follicular oil/inflammation condition.",
        "possible_causes": [
            "Excess sebum (oil) production and clogged hair follicles (hyperkeratinization)",
            "Overgrowth of Cutibacterium acnes bacteria and local follicular inflammation",
            "Hormonal fluctuations (puberty, menstrual cycle, PCOS), genetics, or comedogenic products",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Clinical dermatological grading of comedones, papules, pustules, nodules, and scarring",
            "Hormonal lab workup only when accompanied by irregular cycles or signs of androgen excess",
        ],
        "differential_diagnoses": ["Rosacea", "Perioral dermatitis", "Folliculitis (bacterial or Malassezia)", "Milia"],
    },
    "eczema": {
        "common_body_sites": "Hands, wrists, neck, inner elbows, behind knees, ankles, and eyelids.",
        "contagious_status": "Not contagious.",
        "differential_diagnoses": ["Allergic contact dermatitis", "Tinea corporis (ringworm)", "Psoriasis", "Scabies"],
    },
    "atopic_dermatitis": {
        "common_body_sites": "Infants: cheeks and outer limbs. Children/adults: inner elbows, behind knees, wrists, ankles, neck, and eyelids.",
        "contagious_status": "Not contagious — inherited barrier/immune sensitivity (often linked to asthma or allergic rhinitis).",
        "possible_causes": [
            "Inherited skin-barrier deficiency (e.g., filaggrin gene variation) causing transepidermal water loss",
            "Th2 immune dysregulation with heightened itch-scratch sensitivity",
            "Triggers: dry weather, dust mites, harsh soaps, fragrances, wool, sweat, and stress",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Clinical diagnostic criteria (chronic pruritus, flexural distribution, personal/family atopy history)",
            "Patch testing or KOH microscopy if contact allergy or fungal infection is suspected",
        ],
        "differential_diagnoses": ["Seborrheic dermatitis", "Allergic contact dermatitis", "Scabies", "Psoriasis"],
    },
    "psoriasis": {
        "common_body_sites": "Elbows, knees, scalp, lower back, navel, skin folds, palms/soles, and fingernails/toenails.",
        "contagious_status": "Not contagious — chronic autoimmune skin condition.",
        "possible_causes": [
            "Immune-mediated acceleration of skin cell turnover (IL-17/IL-23/TNF pathways)",
            "Genetic susceptibility combined with triggers (strep infection, skin injury, stress, certain medications)",
        ],
        "diagnostic_methods_used_by_doctors": [
            "In-person clinical exam of plaques, scalp, and nails (checking for nail pitting and joint symptoms)",
            "Skin biopsy if atypical or overlapping with eczema, fungal tinea, or cutaneous lymphoma",
        ],
        "differential_diagnoses": ["Seborrheic dermatitis (especially scalp)", "Nummular eczema", "Tinea corporis (ringworm)", "Pityriasis rubra pilaris"],
    },
    "seborrheic_dermatitis": {
        "common_body_sites": "Scalp, eyebrows, eyelashes, creases beside the nose, behind ears, central chest, and beard area.",
        "contagious_status": "Not contagious — common inflammatory reaction to natural skin yeast (Malassezia).",
        "possible_causes": [
            "Heightened skin sensitivity to normal commensal Malassezia yeast on oil-rich areas",
            "Active sebaceous gland activity, cold/dry weather, stress, fatigue, or harsh cleansing",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Visual clinical exam checking for greasy yellowish/white scales on sebaceous zones",
            "KOH scraping or biopsy rarely needed to distinguish from scalp psoriasis or tinea capitis",
        ],
        "differential_diagnoses": ["Scalp psoriasis", "Atopic or contact dermatitis", "Rosacea", "Tinea capitis / tinea faciei"],
    },
    "rosacea": {
        "common_body_sites": "Central face — cheeks, nose, chin, and forehead (occasionally eyes/eyelids).",
        "contagious_status": "Not contagious.",
        "possible_causes": [
            "Neurovascular hyper-reactivity causing flushing and persistent facial blood vessel dilation",
            "Innate immune inflammation and Demodex mite sensitivity",
            "Triggers: sun/UV, heat, spicy food, hot beverages, alcohol, wind, and harsh skincare",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Clinical facial exam assessing persistent erythema, telangiectasia, and absence of blackheads",
            "Dermoscopy or slit-lamp eye exam if ocular rosacea symptoms (gritty/red eyes) exist",
        ],
        "differential_diagnoses": ["Acne vulgaris (has blackheads/whiteheads)", "Seborrheic dermatitis", "Cutaneous lupus (malar rash)", "Perioral dermatitis"],
    },
    "contact_dermatitis": {
        "common_body_sites": "Exact site touching the trigger: hands, eyelids, neck (jewelry/perfume), waist, feet, or face.",
        "contagious_status": "Not contagious (though oil from plants like poison ivy can transfer before washing).",
        "differential_diagnoses": ["Atopic dermatitis", "Tinea infection", "Dyshidrotic eczema", "Photodermatitis"],
    },
    "tinea_ringworm": {
        "common_body_sites": "Body/arms/legs (tinea corporis), groin (jock itch), feet/toe webs (athlete's foot), and scalp.",
        "contagious_status": "Contagious via direct skin-to-skin contact, infected pets, or shared towels, combs, and gym floors.",
        "possible_causes": [
            "Dermatophyte fungal invasion of dead outer keratin (Trichophyton, Microsporum, Epidermophyton)",
            "Warmth, sweating, tight clothing, humid climate, or contact with infected persons/animals",
        ],
        "diagnostic_methods_used_by_doctors": [
            "KOH microscopy of skin scraping from the active scaly ring border",
            "Fungal culture or Wood's lamp exam (especially for scalp involvement)",
        ],
        "differential_diagnoses": ["Nummular eczema", "Pityriasis rosea (herald patch)", "Granuloma annulare", "Psoriasis"],
    },
    "tinea_versicolor": {
        "common_body_sites": "Upper chest, back, shoulders, neck, and upper arms (occasionally face in humid climates).",
        "contagious_status": "Not contagious — caused by overgrowth of your own normal skin yeast (Malassezia).",
        "possible_causes": [
            "Overgrowth of lipophilic Malassezia yeast triggered by heat, humidity, oily skin, or sweating",
            "Produces azelaic acid that temporarily alters pigment production (lighter or darker patches)",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Clinical inspection of fine-scaling macules coalescing on trunk/neck",
            "Wood's lamp (yellow-green fluorescence) and KOH microscopy ('spaghetti and meatballs' pattern)",
        ],
        "differential_diagnoses": ["Vitiligo (sharp chalk-white, non-scaly)", "Pityriasis alba", "Seborrheic dermatitis", "Post-inflammatory pigment change"],
    },
    "nail_fungus": {
        "common_body_sites": "Toenails (most common, especially big toe) and occasionally fingernails.",
        "contagious_status": "Mildly contagious via shared nail clippers, moist locker floors, or untreated athlete's foot.",
        "differential_diagnoses": ["Nail psoriasis (pitting/oil-drop sign)", "Chronic shoe trauma/thickening", "Lichen planus of nail", "Subungual melanoma (if dark streak)"],
    },
    "vitiligo": {
        "common_body_sites": "Hands, wrists, face (around mouth/eyes), elbows, knees, ankles, armpits, and skin folds.",
        "contagious_status": "Not contagious — autoimmune loss of pigment-producing melanocytes.",
        "possible_causes": [
            "Autoimmune T-cell attack targeting melanocytes in genetically predisposed individuals",
            "Oxidative stress and occasional association with thyroid or other autoimmune conditions",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Wood's lamp UV examination revealing bright chalk-white sharply bordered patches",
            "Screening thyroid function (TSH) or autoimmune history when clinically indicated",
        ],
        "differential_diagnoses": ["Tinea versicolor", "Pityriasis alba", "Idiopathic guttate hypomelanosis", "Post-inflammatory hypopigmentation"],
    },
    "melasma": {
        "common_body_sites": "Symmetrical cheeks, bridge of nose, forehead, upper lip, and jawline.",
        "contagious_status": "Not contagious.",
        "possible_causes": [
            "Stimulation of facial melanocytes by UVA, UVB, visible blue light, and infrared heat",
            "Hormonal triggers (pregnancy, oral contraceptives, hormone therapy) plus genetic predisposition",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Visual facial symmetry exam and Wood's lamp depth check (epidermal vs dermal pigment)",
            "Dermoscopy to exclude ochronosis (from unsafe bleaching creams) or lentigo",
        ],
        "differential_diagnoses": ["Post-inflammatory hyperpigmentation", "Lichen planus pigmentosus", "Solar lentigines", "Drug-induced pigmentation"],
    },
    "alopecia_areata": {
        "common_body_sites": "Scalp (most common), beard, eyebrows, eyelashes, and occasionally body hair.",
        "contagious_status": "Not contagious — autoimmune hair follicle condition.",
        "differential_diagnoses": ["Tinea capitis (scaly/fungal)", "Trichotillomania", "Traction alopecia", "Androgenetic hair thinning"],
    },
    "acanthosis_nigricans": {
        "common_body_sites": "Back/sides of neck, armpits, groin, knuckles, elbows, and under breasts.",
        "contagious_status": "Not contagious — metabolic/skin-growth signal.",
        "possible_causes": [
            "Insulin resistance / elevated insulin levels stimulating epidermal keratinocyte growth",
            "Associated with obesity, PCOS, prediabetes/Type 2 diabetes, certain medications, or rarely internal causes",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Clinical inspection of symmetrical velvety thickened hyperpigmented skin folds",
            "Fasting glucose / HbA1c, lipid panel, and insulin-resistance metabolic screening",
        ],
        "differential_diagnoses": ["Confluent and reticulated papillomatosis", "Post-inflammatory hyperpigmentation", "Friction darkening", "Seborrheic dermatitis"],
    },
    "warts": {
        "common_body_sites": "Hands, fingers, around nails, knees, soles of feet (plantar warts), and face.",
        "contagious_status": "Contagious via direct skin contact, minor cuts, or shared damp floors/razors (HPV).",
        "differential_diagnoses": ["Callus or corn (no black pinpoint dots)", "Molluscum contagiosum", "Seborrheic keratosis", "Squamous cell carcinoma (if persistent/bleeding)"],
    },
    "shingles": {
        "common_body_sites": "Unilateral stripe (one side only) on chest/back/ribcage, waist, neck, or one side of face/forehead.",
        "contagious_status": "Cannot give another person shingles, but fluid from open blisters can cause chickenpox in non-immune contacts.",
        "possible_causes": [
            "Reactivation of dormant Varicella-Zoster Virus (chickenpox virus) along a sensory nerve root",
            "Triggered by advancing age, stress, illness, or lowered cellular immunity",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Clinical recognition of painful grouped blisters restricted strictly to one side of the body",
            "PCR swab of blister fluid if presentation is atypical or disseminated",
        ],
        "differential_diagnoses": ["Herpes simplex (HSV)", "Allergic contact dermatitis", "Acute urticaria", "Impetigo"],
    },
    "cold_sores": {
        "common_body_sites": "Lip border (vermilion border), corners of mouth, nostrils, chin, or cheeks.",
        "contagious_status": "Contagious via saliva, kissing, or shared lip balm/utensils during tingling and blister stages (HSV-1).",
        "differential_diagnoses": ["Angular cheilitis", "Impetigo", "Aphthous ulcer (inside mouth)", "Contact cheilitis"],
    },
    "molluscum_contagiosum": {
        "common_body_sites": "Trunk, armpits, inner thighs, face, neck, and behind knees (children & adults).",
        "contagious_status": "Contagious via direct skin-to-skin contact, scratching/autoinoculation, or shared towels.",
        "differential_diagnoses": ["Flat warts", "Closed comedones / milia", "Folliculitis", "Basal cell carcinoma (solitary adult bump)"],
    },
    "chickenpox_viral_exanthem": {
        "common_body_sites": "Starts on face/scalp/trunk and spreads to limbs (blisters in multiple healing stages).",
        "contagious_status": "Highly contagious via airborne respiratory droplets and blister fluid until every blister has crusted.",
        "differential_diagnoses": ["Hand-foot-and-mouth disease", "Disseminated herpes zoster", "Insect bites / papular urticaria", "Drug eruption"],
    },
    "scabies": {
        "common_body_sites": "Finger webs, inner wrists, elbows, armpits, waistline, belly button, buttocks, and ankles.",
        "contagious_status": "Highly contagious through prolonged skin-to-skin contact and shared bedding/clothing.",
        "differential_diagnoses": ["Atopic or contact dermatitis", "Insect bites", "Folliculitis", "Bullous pemphigoid (elderly)"],
    },
    "impetigo": {
        "common_body_sites": "Around nose and mouth, chin, hands, arms, and minor scrapes/bites.",
        "contagious_status": "Highly contagious via direct contact with oozing fluid or honey-colored crusts.",
        "differential_diagnoses": ["Cold sores (HSV)", "Allergic contact dermatitis", "Excoriated eczema", "Tinea faciei"],
    },
    "cellulitis": {
        "common_body_sites": "Lower legs/shins (most common), feet, arms, hands, and occasionally face around the eye.",
        "contagious_status": "Generally NOT contagious from person to person (enters through a local skin break).",
        "differential_diagnoses": ["Stasis dermatitis (usually bilateral)", "Deep vein thrombosis (DVT)", "Contact dermatitis", "Gout flare"],
    },
    "folliculitis": {
        "common_body_sites": "Beard area, scalp, neck, chest, back, buttocks, thighs, and shaved legs.",
        "contagious_status": "Mildly contagious only when caused by bacteria shared via razors, towels, or unchlorinated hot tubs.",
        "differential_diagnoses": ["Acne vulgaris", "Pseudofolliculitis barbae (razor bumps)", "Keratosis pilaris", "Malassezia (fungal) folliculitis"],
    },
    "boils_abscess": {
        "common_body_sites": "Neck, armpits, buttocks, thighs, groin, face, and hair-bearing friction zones.",
        "contagious_status": "Drainage fluid is contagious — avoid squeezing and keep covered to prevent MRSA/staph spread.",
        "differential_diagnoses": ["Inflamed epidermoid cyst", "Hidradenitis suppurativa (recurrent folds)", "Cystic acne", "Spider/insect bite"],
    },
    "paronychia": {
        "common_body_sites": "Skin fold along the sides or base of fingernails (or toenails after ingrown nail/pedicure).",
        "contagious_status": "Acute bacterial paronychia fluid can carry bacteria; chronic moisture/yeast paronychia is usually not contagious.",
        "differential_diagnoses": ["Herpetic whitlow (viral blisters — do not incise)", "Nail psoriasis", "Fungal nail infection", "Felon (deep pulp infection)"],
    },
    "keloid": {
        "common_body_sites": "Earlobes, jawline, central chest (sternum), upper back, shoulders, and surgical/piercing scars.",
        "contagious_status": "Not contagious.",
        "differential_diagnoses": ["Hypertrophic scar (stays within wound border)", "Dermatofibroma", "Lobular capillary hemangioma", "Rare fibrosarcoma (if rapidly growing)"],
    },
    "keratosis_pilaris": {
        "common_body_sites": "Outer upper arms, front thighs, buttocks, and cheeks (children/young adults).",
        "contagious_status": "Not contagious — harmless genetic keratin plug build-up.",
        "differential_diagnoses": ["Folliculitis", "Eczema / follicular atopic dermatitis", "Acne", "Lichen spinulosus"],
    },
    "lichen_planus": {
        "common_body_sites": "Inner wrists, forearms, ankles, lower back, inside cheeks (lacy white streaks), scalp, and nails.",
        "contagious_status": "Not contagious — T-cell-mediated inflammatory condition.",
        "differential_diagnoses": ["Psoriasis", "Eczema", "Drug eruption (lichenoid)", "Cutaneous lupus"],
    },
    "pityriasis_rosea": {
        "common_body_sites": "Trunk (chest/back in 'Christmas-tree' pattern), upper arms, and upper thighs (rarely face/palms).",
        "contagious_status": "Generally NOT contagious — self-limiting post-viral-type rash lasting 6–10 weeks.",
        "differential_diagnoses": ["Tinea corporis (ringworm)", "Guttate psoriasis", "Secondary syphilis (check palms/soles)", "Nummular eczema"],
    },
    "hidradenitis_suppurativa": {
        "common_body_sites": "Armpits, groin, inner thighs, under breasts, and buttock crease.",
        "contagious_status": "Not contagious — chronic inflammatory hair-follicle condition (not caused by poor hygiene).",
        "differential_diagnoses": ["Recurrent boils/abscesses", "Folliculitis", "Ingrown hairs / pilonidal cyst", "Crohn's cutaneous disease"],
    },
    "urticaria": {
        "common_body_sites": "Anywhere on body — trunk, limbs, neck, lips, eyelids (wheals migrate and fade within 24 h).",
        "contagious_status": "Not contagious.",
        "possible_causes": [
            "Mast-cell histamine release triggered by foods, medications, viral infections, or insect stings",
            "Physical triggers (pressure, cold, heat, exercise, sunlight) or chronic spontaneous autoimmunity",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Clinical history & duration check (individual wheals resolving within 24 hours without bruising)",
            "Allergy testing or targeted labs if recurrent, chronic (>6 weeks), or associated with systemic symptoms",
        ],
        "differential_diagnoses": ["Urticarial vasculitis (lasts >24 h, bruises)", "Erythema multiforme", "Contact dermatitis", "Insect bite reactions"],
        "when_to_seek_urgent_care": [
            "CALL EMERGENCY SERVICES IMMEDIATELY for lip/tongue/throat swelling, wheezing, hoarseness, or dizziness (anaphylaxis)",
            "Hives lasting >24 hours in the exact same spot with bruising or fever (possible urticarial vasculitis)",
        ],
    },
    "stevens_johnson_syndrome": {
        "common_body_sites": "Eyes, mouth/lips, genitals, chest, back, face, palms, and soles.",
        "contagious_status": "Not contagious — life-threatening immune drug/infection reaction.",
        "possible_causes": [
            "Severe immune-mediated adverse reaction most commonly to medications (sulfonamides, anticonvulsants, allopurinol, NSAIDs, certain antibiotics)",
            "Occasionally triggered by Mycoplasma pneumoniae or viral infections",
        ],
        "diagnostic_methods_used_by_doctors": [
            "IMMEDIATE emergency hospital evaluation, mucosal exam (mouth, eyes, genitals), and SCORTEN severity assessment",
            "Urgent skin biopsy showing full-thickness epidermal necrosis plus complete medication audit",
        ],
        "differential_diagnoses": ["Erythema multiforme major", "Staphylococcal scalded skin syndrome", "Pemphigus vulgaris", "Severe drug eruption"],
        "when_to_seek_urgent_care": [
            "EMERGENCY: Go to the nearest Emergency Department IMMEDIATELY for painful skin, blistering/peeling, fever, or mouth/eye/genital sores",
        ],
    },
    "bcc": {
        "common_body_sites": "Sun-exposed face (nose, cheeks, eyelids, ears), scalp, neck, upper shoulders, and chest.",
        "contagious_status": "Not contagious.",
        "differential_diagnoses": ["Benign intradermal nevus", "Sebaceous hyperplasia", "Squamous cell carcinoma", "Amelanotic melanoma"],
    },
    "scc": {
        "common_body_sites": "Sun-exposed face, ears, lower lip, bald scalp, forearms, and backs of hands.",
        "contagious_status": "Not contagious.",
        "differential_diagnoses": ["Actinic keratosis (precancerous)", "Keratoacanthoma", "Basal cell carcinoma", "Hypertrophic seborrheic keratosis"],
    },
    "ack": {
        "common_body_sites": "Sun-exposed forehead, temples, bald scalp, ears, nose, forearms, and backs of hands.",
        "contagious_status": "Not contagious — precancerous sun-damage lesion.",
        "differential_diagnoses": ["Squamous cell carcinoma in situ", "Seborrheic keratosis", "Eczema/psoriasis patch", "Solar lentigo"],
    },
    "akiec": {
        "common_body_sites": "Chronically sun-exposed face, ears, scalp, neck, forearms, and backs of hands.",
        "contagious_status": "Not contagious — precancerous/early intraepidermal keratinocyte lesion.",
        "differential_diagnoses": ["Invasive squamous cell carcinoma", "Pigmented seborrheic keratosis", "Basal cell carcinoma", "Solar lentigo"],
    },
    "bkl": {
        "common_body_sites": "Face, temples, chest, back, shoulders, and sun-exposed forearms/hands.",
        "contagious_status": "Not contagious — benign age/sun keratinocyte growth.",
        "possible_causes": [
            "Normal skin aging and benign epidermal keratinocyte overgrowth (seborrheic keratosis)",
            "Cumulative lifetime sun exposure causing solar lentigines (sun/age spots)",
            "Genetic tendency to develop harmless stuck-on, waxy, or scaly surface growths",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Polarized dermoscopy looking for classic milia-like cysts, comedo-like openings, and sharply demarcated borders",
            "Shave or punch skin biopsy only if pigmented features overlap with melanoma or squamous cell carcinoma",
        ],
        "differential_diagnoses": ["Pigmented melanoma", "Pigmented basal cell carcinoma", "Solar lentigo vs lentigo maligna", "Common wart"],
        "when_to_seek_urgent_care": [
            "Rapid change in size, dark irregular color shifts, spontaneous bleeding, or crusted non-healing ulceration",
            "Sudden eruption of many new itchy seborrheic keratoses over weeks (warrants prompt physician evaluation)",
        ],
    },
    "mel": {
        "common_body_sites": "Men: upper back, chest, face. Women: lower legs, back. Darker skin tones: palms, soles, nail beds, mucosa.",
        "contagious_status": "Not contagious — high-priority malignant melanocyte tumor.",
        "possible_causes": [
            "DNA damage to melanocytes from intense intermittent or cumulative UV exposure",
            "Genetic predisposition, numerous atypical moles, fair skin, or personal/family history of melanoma",
        ],
        "diagnostic_methods_used_by_doctors": [
            "Polarized dermoscopy by a board-certified dermatologist (evaluating pigment network, blue-white veil, atypical vessels)",
            "Full-thickness excisional skin biopsy & Breslow depth histopathology (only method to confirm melanoma)",
        ],
        "differential_diagnoses": ["Dysplastic (atypical) nevus", "Pigmented seborrheic keratosis", "Pigmented basal cell carcinoma", "Blue nevus or subungual hematoma"],
    },
    "nev": {
        "common_body_sites": "Anywhere on body — trunk, arms, legs, face, scalp, palms, and soles.",
        "contagious_status": "Not contagious — common benign mole.",
        "differential_diagnoses": ["Atypical/dysplastic nevus", "Early melanoma", "Seborrheic keratosis", "Dermatofibroma"],
    },
    "nv": {
        "common_body_sites": "Anywhere on body — trunk, arms, legs, face, scalp, palms, and soles.",
        "contagious_status": "Not contagious — common benign melanocytic mole.",
        "differential_diagnoses": ["Dysplastic nevus", "Melanoma", "Seborrheic keratosis", "Solar lentigo"],
    },
    "dermatofibroma": {
        "common_body_sites": "Lower legs/shins, arms, and upper back (often follows minor insect bite or ingrown hair).",
        "contagious_status": "Not contagious — harmless fibrous skin nodule.",
        "differential_diagnoses": ["Melanocytic nevus", "Keloid/hypertrophic scar", "Basal cell carcinoma", "Amelanotic melanoma"],
    },
    "df": {
        "common_body_sites": "Lower legs/calves, forearms, and shoulders.",
        "contagious_status": "Not contagious — benign fibrous bump ('dimple sign' when gently pinched).",
        "differential_diagnoses": ["Melanocytic nevus", "Keloid scar", "Pigmented BCC", "Dermatofibrosarcoma protuberans (rare)"],
    },
    "vasc": {
        "common_body_sites": "Trunk, arms, legs, face, lips, and fingers.",
        "contagious_status": "Not contagious — benign blood-vessel growth (angioma/angiokeratoma).",
        "differential_diagnoses": ["Pyogenic granuloma", "Amelanotic/vascular melanoma", "Petechiae/bruise", "Kaposi sarcoma (rare)"],
    },
    "cutaneous_lupus": {
        "common_body_sites": "Sun-exposed cheeks & nose bridge ('butterfly rash'), ears, scalp, V-neck chest, and upper arms.",
        "contagious_status": "Not contagious — autoimmune UV-sensitive skin condition.",
        "differential_diagnoses": ["Rosacea", "Seborrheic dermatitis", "Photodermatitis / polymorphous light eruption", "Dermatomyositis"],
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
    """Return full offline structured clinical assessment profile for ANY core or expanded catalog condition."""
    code_low = (code or "").strip().lower()
    catalog_entry: Optional[Dict[str, Any]] = None
    if code_low and not getattr(_CATALOG_GUARD, "in_lookup", False):
        _CATALOG_GUARD.in_lookup = True
        try:
            from app.services import disease_catalog_service

            catalog_entry = disease_catalog_service.get_condition_by_code(code_low)
        except Exception:
            catalog_entry = None
        finally:
            _CATALOG_GUARD.in_lookup = False

    core_codes = (
        set(CLINICAL_CLASSES)
        | set(EXTENDED_REFERENCE_CONDITIONS.keys())
        | set(HAM10000_CLASSES)
    )
    urgency_banner_map = {
        "emergency": "URGENT / EMERGENCY SCREENING ALERT — Seek immediate in-person emergency medical evaluation if symptoms match.",
        "high": "HIGH-PRIORITY CLINICAL REVIEW — Schedule prompt in-person evaluation with a qualified dermatologist or physician.",
        "moderate": "CLINICAL CONFIRMATION ADVISED — Consult a dermatologist or healthcare provider to confirm and guide safe care.",
        "routine": "EDUCATIONAL SCREENING SUMMARY — Discuss with a dermatologist if persistent, changing, or concerning.",
    }

    if catalog_entry and code_low not in core_codes:
        name = str(catalog_entry.get("name") or info.get("name") or code)
        grp = str(catalog_entry.get("clinical_group") or info.get("clinical_group") or "Dermatological Condition")
        urg = str(catalog_entry.get("urgency") or info.get("urgency") or "routine")
        desc = str(catalog_entry.get("description") or info.get("description") or "")
        urgency_banner = urgency_banner_map.get(
            urg, "EDUCATIONAL SCREENING SUMMARY — Consult a qualified dermatologist for confirmed medical diagnosis."
        )
        summary = (
            f"{name} ({grp}): {desc} "
            f"{urgency_banner} Note: DermaScan AI provides educational screening support only — "
            f"a confirmed medical diagnosis requires in-person physician evaluation."
        ).strip()
        bucket = _select_group_bucket(code_low, {"clinical_group": grp, "urgency": urg})
        fallback_base = _GROUP_PROFILES[bucket]
        return {
            "clinical_assessment_summary": summary,
            "possible_causes": list(catalog_entry.get("possible_causes") or fallback_base["possible_causes"]),
            "diagnostic_methods_used_by_doctors": list(
                catalog_entry.get("diagnostic_methods_used_by_doctors")
                or fallback_base["diagnostic_methods_used_by_doctors"]
            ),
            "differential_diagnoses": list(
                catalog_entry.get("differential_diagnoses") or fallback_base.get("differential_diagnoses", [])
            ),
            "common_body_sites": str(
                catalog_entry.get("common_body_sites") or fallback_base.get("common_body_sites", "")
            ),
            "contagious_status": str(
                catalog_entry.get("contagious_status") or fallback_base.get("contagious_status", "")
            ),
            "self_care_and_prevention": list(
                catalog_entry.get("self_care_and_prevention") or fallback_base["self_care_and_prevention"]
            ),
            "when_to_seek_urgent_care": list(
                catalog_entry.get("when_to_seek_urgent_care") or fallback_base["when_to_seek_urgent_care"]
            ),
            "icd10_codes": list(catalog_entry.get("icd10_codes") or []),
            "source_urls": list(catalog_entry.get("source_urls") or []),
            "source_dataset": str(catalog_entry.get("source_dataset") or info.get("source_dataset") or ""),
            "tier": str(catalog_entry.get("tier") or "catalog"),
            "live_update_summary": catalog_entry.get("live_update_summary"),
            "live_sources": list(catalog_entry.get("live_sources") or []),
            "last_live_refresh_at": catalog_entry.get("last_live_refresh_at"),
        }

    bucket = _select_group_bucket(code, info)
    base = dict(_GROUP_PROFILES[bucket])
    override = _CONDITION_OVERRIDES.get(code_low, {})
    for k, v in override.items():
        base[k] = v

    name = info.get("name", code)
    grp = info.get("clinical_group", "Dermatological Condition")
    urg = info.get("urgency", "routine")
    urgency_banner = urgency_banner_map.get(
        urg, "EDUCATIONAL SCREENING SUMMARY — Consult a qualified dermatologist for confirmed medical diagnosis."
    )

    summary = (
        f"{name} ({grp}): {info.get('description', '')} "
        f"{urgency_banner} Note: DermaScan AI provides educational screening support only — "
        f"a confirmed medical diagnosis requires in-person physician evaluation."
    ).strip()

    profile: Dict[str, Any] = {
        "clinical_assessment_summary": summary,
        "possible_causes": list(base["possible_causes"]),
        "diagnostic_methods_used_by_doctors": list(base["diagnostic_methods_used_by_doctors"]),
        "differential_diagnoses": list(base.get("differential_diagnoses", [])),
        "common_body_sites": str(base.get("common_body_sites", "")),
        "contagious_status": str(base.get("contagious_status", "")),
        "self_care_and_prevention": list(base["self_care_and_prevention"]),
        "when_to_seek_urgent_care": list(base["when_to_seek_urgent_care"]),
    }
    if catalog_entry:
        profile["icd10_codes"] = list(catalog_entry.get("icd10_codes") or [])
        profile["source_urls"] = list(catalog_entry.get("source_urls") or [])
        profile["source_dataset"] = str(catalog_entry.get("source_dataset") or info.get("source_dataset") or "")
        profile["tier"] = str(catalog_entry.get("tier") or "")
        profile["live_update_summary"] = catalog_entry.get("live_update_summary")
        profile["live_sources"] = list(catalog_entry.get("live_sources") or [])
        profile["last_live_refresh_at"] = catalog_entry.get("last_live_refresh_at")
    return profile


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
    "dad": "tinea_ringworm",
    "daad": "tinea_ringworm",
    "ring worm": "tinea_ringworm",
    "fungal": "tinea_ringworm",
    "yeast rash": "tinea_versicolor",
    "sehuwa": "tinea_versicolor",
    "white patch": "vitiligo",
    "white patches": "vitiligo",
    "safed daag": "vitiligo",
    "leucoderma": "vitiligo",
    "chloasma": "melasma",
    "dark patches": "melasma",
    "melasma": "melasma",
    "jhaiya": "melasma",
    "dark neck": "acanthosis_nigricans",
    "velvet neck": "acanthosis_nigricans",
    "khujli": "scabies",
    "itch mite": "scabies",
    "bug bite": "insect_bite",
    "mosquito bite": "insect_bite",
    "bedbug": "insect_bite",
    "allergic rash": "contact_dermatitis",
    "poison ivy": "contact_dermatitis",
    "cradle cap": "seborrheic_dermatitis",
    "patchy hair": "alopecia_areata",
    "bald spot": "alopecia_areata",
    "molluscum": "molluscum_contagiosum",
    "skin redness": "rosacea",
    "red face": "rosacea",
    "flushing": "rosacea",
    "swollen nail": "paronychia",
    "hangnail infection": "paronychia",
    "thick scar": "keloid",
    "raised scar": "keloid",
    "age spot": "bkl",
    "sun spot": "bkl",
    "seborrheic keratosis": "bkl",
    "vascular": "vasc",
    # Extended 28 clinical reference synonyms (most specific match wins)
    "ghamauri": "miliaria_prickly_heat",
    "prickly heat": "miliaria_prickly_heat",
    "heat rash": "miliaria_prickly_heat",
    "miliaria": "miliaria_prickly_heat",
    "dry skin": "xerosis_dry_skin",
    "flaky skin": "xerosis_dry_skin",
    "xerosis": "xerosis_dry_skin",
    "dark spot": "pih_dark_spots",
    "dark spots": "pih_dark_spots",
    "acne marks": "pih_dark_spots",
    "pih": "pih_dark_spots",
    "hyperpigmentation": "pih_dark_spots",
    "skin tag": "acrochordons_skin_tags",
    "skin tags": "acrochordons_skin_tags",
    "acrochordon": "acrochordons_skin_tags",
    "corn": "corns_calluses",
    "corns": "corns_calluses",
    "callus": "corns_calluses",
    "calluses": "corns_calluses",
    "pityriasis alba": "pityriasis_alba",
    "pale cheek": "pityriasis_alba",
    "yeast infection": "cutaneous_candidiasis",
    "candida": "cutaneous_candidiasis",
    "candidiasis": "cutaneous_candidiasis",
    "thrush": "cutaneous_candidiasis",
    "cracked lip corners": "angular_cheilitis",
    "mouth corner": "angular_cheilitis",
    "angular cheilitis": "angular_cheilitis",
    "stretch marks": "striae_stretch_marks",
    "stretch mark": "striae_stretch_marks",
    "striae": "striae_stretch_marks",
    "sunburn": "sunburn",
    "sun burn": "sunburn",
    "razor bump": "pseudofolliculitis_razor_bumps",
    "razor bumps": "pseudofolliculitis_razor_bumps",
    "ingrown hair": "pseudofolliculitis_razor_bumps",
    "ingrown hairs": "pseudofolliculitis_razor_bumps",
    "pseudofolliculitis": "pseudofolliculitis_razor_bumps",
    "fatty lump": "lipoma",
    "lipoma": "lipoma",
    "cherry angioma": "cherry_angioma",
    "red dot": "cherry_angioma",
    "lpp": "lichen_planus_pigmentosus",
    "hand foot mouth": "hand_foot_mouth",
    "hfmd": "hand_foot_mouth",
    "erythrasma": "erythrasma",
    "chafing": "intertrigo",
    "intertrigo": "intertrigo",
    "pompholyx": "dyshidrotic_eczema",
    "dyshidrotic": "dyshidrotic_eczema",
    "coin eczema": "nummular_eczema",
    "nummular": "nummular_eczema",
    "chilblains": "chilblains_pernio",
    "pernio": "chilblains_pernio",
    "fordyce": "fordyce_spots",
    "sebaceous hyperplasia": "sebaceous_hyperplasia",
    "xanthelasma": "xanthelasma",
    "eyelid bump": "xanthelasma",
    "sweaty palms": "hyperhidrosis",
    "excessive sweating": "hyperhidrosis",
    "hyperhidrosis": "hyperhidrosis",
    "brittle nails": "onycholysis_brittle_nails",
    "onycholysis": "onycholysis_brittle_nails",
    "lifting nail": "onycholysis_brittle_nails",
    "sun allergy": "polymorphous_light_eruption",
    "pmle": "polymorphous_light_eruption",
    "cracked heels": "cracked_heels_fissures",
    "cracked heel": "cracked_heels_fissures",
    "heel fissures": "cracked_heels_fissures",
    "medication pigment": "drug_induced_pigmentation",
}

_REF_SOURCE = "DermaScan Curated Dermatology Reference (AAD / DermNet NZ / ICD-11 Taxonomy)"


def _ref_entry(
    code: str,
    name: str,
    short_name: str,
    clinical_group: str,
    urgency: str,
    description: str,
    triage_note: str,
    symptoms: List[str],
    recommended_next_steps: List[str],
    possible_causes: List[str],
    diagnostic_methods_used_by_doctors: List[str],
    differential_diagnoses: List[str],
    common_body_sites: str,
    contagious_status: str,
    self_care_and_prevention: List[str],
    when_to_seek_urgent_care: List[str],
) -> Dict[str, Any]:
    return {
        "code": code,
        "name": name,
        "short_name": short_name,
        "clinical_group": clinical_group,
        "urgency": urgency,
        "source_dataset": _REF_SOURCE,
        "description": description,
        "triage_note": triage_note,
        "symptoms": symptoms,
        "recommended_next_steps": recommended_next_steps,
        "possible_causes": possible_causes,
        "diagnostic_methods_used_by_doctors": diagnostic_methods_used_by_doctors,
        "differential_diagnoses": differential_diagnoses,
        "common_body_sites": common_body_sites,
        "contagious_status": contagious_status,
        "self_care_and_prevention": self_care_and_prevention,
        "when_to_seek_urgent_care": when_to_seek_urgent_care,
    }


EXTENDED_REFERENCE_CONDITIONS: Dict[str, Dict[str, Any]] = {
    "miliaria_prickly_heat": _ref_entry(
        "miliaria_prickly_heat",
        "Prickly Heat / Heat Rash (Miliaria)",
        "Prickly Heat",
        "Sweat-Duct Inflammatory Condition",
        "routine",
        "Tiny itchy or prickling red/clear bumps caused by blocked sweat ducts in hot, humid weather.",
        "Usually resolves in cool, airy environments within days; seek care if pus, fever, or spreading warmth appears.",
        ["Clusters of tiny red bumps or clear pinhead blisters", "Prickling, stinging, or itchy sensation", "Flares during heat, humidity, or exercise"],
        ["Move to a cool, air-conditioned or well-ventilated space and wear loose cotton clothing.", "Rinse with cool water and pat dry; avoid heavy occlusive ointments.", "Consult a doctor if rash persists beyond a week or develops yellow crusting."],
        ["Temporary blockage of eccrine sweat ducts", "Hot humid climate, heavy sweating, or tight synthetic clothing", "Fever bedrest or thick greasy creams trapping sweat"],
        ["Clinical visual exam in context of heat/humidity exposure", "Dermoscopy or ruling out bacterial folliculitis if pustules occur"],
        ["Folliculitis", "Contact dermatitis", "Viral exanthem", "Atopic eczema"],
        "Neck, upper chest, upper back, underarms, elbow creases, waistband, and groin.",
        "Not contagious.",
        ["Stay cool and wear loose breathable fabrics.", "Take cool showers and gently pat skin dry.", "Avoid heavy oil-based lotions in hot weather."],
        ["Pus, spreading redness, or throbbing warmth", "Fever, chills, dizziness, or signs of heat exhaustion"],
    ),
    "xerosis_dry_skin": _ref_entry(
        "xerosis_dry_skin",
        "Severe Dry Skin (Xerosis Cutis)",
        "Dry Skin",
        "Skin-Barrier Condition",
        "routine",
        "Rough, tight, flaky, or finely cracked skin from depleted natural barrier lipids and moisture.",
        "Usually managed with gentle barrier care; see a doctor if deep fissures bleed or become infected.",
        ["Tight, rough, or scaly texture", "Fine white flaking or dull ashy appearance", "Itching that worsens after hot showers"],
        ["Apply a thick, fragrance-free moisturizer within 3 minutes of bathing.", "Switch to lukewarm water and mild soap-free cleansers.", "Discuss with a clinician if severe dryness is sudden or persistent despite moisturizing."],
        ["Low humidity, cold weather, or indoor air-conditioning", "Frequent hot baths, harsh soaps, or aging-related lipid loss", "Underlying eczema, thyroid imbalance, or nutritional factors"],
        ["Clinical exam of skin texture and distribution", "Blood tests (e.g., thyroid/glucose) only if widespread and unexplained"],
        ["Atopic dermatitis (eczema)", "Ichthyosis vulgaris", "Tinea corporis", "Contact dermatitis"],
        "Lower legs/shins, hands, forearms, elbows, heels, and cheeks.",
        "Not contagious.",
        ["Use fragrance-free cream or ointment moisturizers twice daily.", "Limit bathing to 5–10 minutes in lukewarm water.", "Use a cool-mist humidifier in dry rooms."],
        ["Deep painful cracks with bleeding or pus", "Redness, warmth, swelling, or fever"],
    ),
    "pih_dark_spots": _ref_entry(
        "pih_dark_spots",
        "Post-Inflammatory Hyperpigmentation (PIH / Dark Marks)",
        "Dark Marks (PIH)",
        "Pigmentary Condition",
        "routine",
        "Flat brown, tan, or dark marks left behind after acne, eczema, insect bites, scrapes, or irritation heal.",
        "Benign and gradual to fade; consult a dermatologist for persistent spots or any new changing dark mole.",
        ["Flat brown, grey-brown, or dark spots matching prior injury/breakout sites", "No raised bump, bleeding, or rapid irregular expansion"],
        ["Use broad-spectrum SPF 30–50+ sunscreen daily (tinted formulas protect visible light too).", "Avoid picking pimples or scrubbing dark marks, which worsens pigment.", "Ask a dermatologist about safe, evidence-based brightening routines."],
        ["Inflammation stimulating excess melanin production in healing skin", "Common and more persistent in Fitzpatrick III–VI skin tones", "UV sunlight darkening existing marks"],
        ["Clinical history linking marks to prior rash/acne", "Wood's lamp or dermoscopy to exclude melanoma or ochronosis"],
        ["Melasma", "Solar lentigo", "Lichen planus pigmentosus", "Melanoma (if solitary, asymmetric, or evolving)"],
        "Face (cheeks, forehead, chin), chest, back, arms, and lower legs.",
        "Not contagious.",
        ["Wear daily SPF 30–50+ and protective hats.", "Hands off healing breakouts or bites.", "Avoid unregulated mercury or harsh steroid bleaching creams."],
        ["Any dark spot that grows, bleeds, becomes asymmetric, or develops multiple colors"],
    ),
    "acrochordons_skin_tags": _ref_entry(
        "acrochordons_skin_tags",
        "Skin Tags (Acrochordons)",
        "Skin Tags",
        "Benign Skin Growth",
        "routine",
        "Soft, harmless flesh-colored or slightly dark stalked growths commonly appearing in skin friction folds.",
        "Benign; seek dermatology review if irritated, bleeding, rapidly changing, or unusually numerous.",
        ["Soft tiny dangling flap or stalked bump", "Flesh-colored to light brown", "Usually painless unless rubbed by collars or jewelry"],
        ["Do NOT cut, tie off, or apply harsh home acids to skin tags.", "Reduce friction from tight collars, necklaces, or clothing.", "Have a doctor evaluate rapidly appearing clusters or irritated tags."],
        ["Chronic skin-on-skin or clothing friction", "Genetic tendency and normal aging", "Often associated with pregnancy or insulin resistance"],
        ["Clinical visual inspection and dermoscopy", "HbA1c / glucose screening if sudden widespread tags appear"],
        ["Filiform wart", "Intradermal nevus (mole)", "Seborrheic keratosis", "Neurofibroma"],
        "Neck, armpits, eyelids, under breasts, and groin folds.",
        "Not contagious.",
        ["Avoid scratching or twisting growths.", "Wear soft, non-chafing collars and fabrics.", "Seek professional removal only if bothersome."],
        ["Spontaneous bleeding, sudden black color change, rapid growth, or severe pain"],
    ),
    "corns_calluses": _ref_entry(
        "corns_calluses",
        "Corns & Calluses (Hyperkeratosis)",
        "Corns & Calluses",
        "Mechanical Friction Condition",
        "routine",
        "Thickened, hardened patches of outer skin formed to protect against repeated pressure or rubbing.",
        "Usually harmless; people with diabetes or poor foot circulation MUST seek clinician care rather than self-treating.",
        ["Thick rough yellowish skin plaque (callus)", "Small firm bump with tender dense central core (corn)", "Pain on direct walking or shoe pressure"],
        ["Switch to cushioned, properly fitting footwear with a wide toe box.", "Use soft protective foam or silicone pads to offload pressure.", "Consult a podiatrist or doctor if diabetic, painful, or persistent."],
        ["Tight, ill-fitting shoes or prolonged barefoot walking", "Repetitive hand friction (tools, weights, instruments)", "Foot alignment or gait pressure points"],
        ["Visual inspection distinguishing from plantar warts (which show black pinpoint dots)", "Diabetic foot neurovascular exam when relevant"],
        ["Plantar wart (verruca)", "Porokeratosis", "Foreign body splinter", "Palmoplantar psoriasis"],
        "Toes, soles/balls of feet, heels, and palms/fingers.",
        "Not contagious.",
        ["Wear cushioned socks and well-fitted shoes.", "Moisturize thick dry areas gently.", "Never use sharp blades at home—especially with diabetes."],
        ["Redness, warmth, pus, bleeding, severe pain, or ANY foot sore in diabetes"],
    ),
    "pityriasis_alba": _ref_entry(
        "pityriasis_alba",
        "Pityriasis Alba (Pale Dry Cheek Patches)",
        "Pityriasis Alba",
        "Mild Eczematous / Pigment Condition",
        "routine",
        "Harmless faint pale, slightly scaly oval patches commonly seen on children's and young adults' cheeks.",
        "Self-limiting and benign; see a doctor to differentiate from fungal tinea or vitiligo.",
        ["Ill-defined pale/hypopigmented oval patches", "Subtle dry fine surface scale", "More noticeable after sun tanning surrounding skin"],
        ["Apply gentle fragrance-free moisturizer twice daily.", "Use daily broad-spectrum sunscreen so surrounding skin does not tan unevenly.", "Consult a dermatologist if patches turn chalk-white or spread."],
        ["Mild low-grade eczema causing temporary pigment reduction", "UV contrast with surrounding tanned skin", "Common in individuals with sensitive or atopic skin"],
        ["Clinical exam of blurred pale scaly borders", "Wood's lamp (does not glow bright chalk-white like vitiligo) & KOH scraping if needed"],
        ["Vitiligo", "Tinea versicolor", "Post-inflammatory hypopigmentation", "Nevus depigmentosus"],
        "Cheeks, forehead, chin, neck, and upper arms.",
        "Not contagious.",
        ["Moisturize gently every day.", "Use daily SPF 30+ sun protection.", "Avoid harsh scrubs or unprescribed bleaching creams."],
        ["Sharp chalk-white expanding borders or itching/pus/spreading redness"],
    ),
    "cutaneous_candidiasis": _ref_entry(
        "cutaneous_candidiasis",
        "Skin-Fold Yeast Infection (Cutaneous Candidiasis)",
        "Candida Yeast Rash",
        "Superficial Fungal / Yeast Infection",
        "moderate",
        "Bright red, damp, irritated rash with small surrounding 'satellite' bumps in warm skin folds.",
        "Needs clinical confirmation to avoid worsening with steroid creams; see a doctor if diabetic or recurring.",
        ["Beefy-red moist rash in skin creases", "Small red 'satellite' pimples outside main patch", "Itching, burning, or soreness"],
        ["Keep folds clean, cool, and thoroughly dry (pat dry—do not rub).", "Wear loose breathable cotton fabrics to reduce moisture.", "Consult a clinician for accurate antifungal care and rule out other causes."],
        ["Overgrowth of Candida yeast in warm, damp, occluded folds", "Recent antibiotics, heat/sweating, diabetes, or lowered immunity", "Skin-on-skin friction"],
        ["Clinical exam identifying satellite lesions", "KOH microscopy scraping or fungal culture if recurrent"],
        ["Intertrigo", "Inverse psoriasis", "Tinea cruris (ringworm)", "Erythrasma"],
        "Under breasts, groin, armpits, abdominal folds, diaper area, and finger/toe webs.",
        "Generally NOT strongly contagious (yeast is normally present on skin), though direct contact with open moist rashes should be avoided.",
        ["Dry folds gently after bathing or sweating.", "Change damp clothes promptly.", "Do not apply unprescribed steroid creams to suspected yeast rashes."],
        ["Fever, spreading cellulitis warmth, pus, or persistent rash in diabetes/immunocompromise"],
    ),
    "angular_cheilitis": _ref_entry(
        "angular_cheilitis",
        "Cracked Mouth Corners (Angular Cheilitis)",
        "Angular Cheilitis",
        "Inflammatory / Opportunistic Fold Condition",
        "routine",
        "Painful red, cracked, scaly, or crusted inflammation at one or both corners of the mouth.",
        "Commonly treatable once triggers are identified; consult a doctor/dentist if recurring or unilateral.",
        ["Redness and painful splitting at lip corners", "Mild crusting, flaking, or bleeding when opening mouth", "Stinging with acidic or salty foods"],
        ["Apply a plain bland barrier ointment (e.g., petroleum jelly) to protect corners from saliva.", "Avoid licking lip corners repeatedly.", "See a doctor or dentist if persistent past 2 weeks or linked to dentures/deficiencies."],
        ["Saliva pooling at mouth corners causing maceration", "Secondary Candida yeast or mild bacterial overgrowth", "Iron, B-vitamin, or zinc deficiency, dry weather, or ill-fitting dentures"],
        ["Clinical oral/perioral examination", "Swab for yeast/bacteria or blood check (iron, B12, glucose) if recurrent"],
        ["Cold sore (HSV)", "Contact lip dermatitis", "Atopic eczema", "Nutritional deficiency stomatitis"],
        "Left and/or right corners (commissures) of the lips.",
        "Not contagious unless secondary bacterial/viral infection is present.",
        ["Avoid licking lips.", "Protect corners with plain fragrance-free barrier balm.", "Ensure clean, properly fitted dental appliances."],
        ["Spreading facial swelling, fever, pus, or a single non-healing crack lasting >3 weeks"],
    ),
    "striae_stretch_marks": _ref_entry(
        "striae_stretch_marks",
        "Stretch Marks (Striae Distensae)",
        "Stretch Marks",
        "Benign Dermal Connective Tissue Change",
        "routine",
        "Linear wavy streaks that start pink/red/purple and gradually fade to pale silvery-white lines.",
        "Harmless cosmetic change; seek physician review if sudden wide dark-purple marks appear without growth/pregnancy.",
        ["Parallel pink, red, purple, or pale sunken streaks", "Mild itching as skin stretches", "Gradual lightening over months to years"],
        ["Moisturize daily to keep skin supple and protect exposed marks with SPF 30+.", "Consult a dermatologist early if appearance bothers you.", "See a doctor if sudden wide purple marks occur with unexplained weight gain or blood pressure changes."],
        ["Rapid stretching of dermal collagen and elastin fibers", "Puberty growth spurts, pregnancy, rapid weight change, or bodybuilding", "Prolonged oral/topical corticosteroid use"],
        ["Clinical visual exam", "Endocrine screening only if accompanied by Cushingoid features"],
        ["Linear scarring", "Anisodermatosis", "Mid-dermal elastolysis (rare)"],
        "Abdomen, thighs, hips, buttocks, upper arms, shoulders, lower back, and breasts.",
        "Not contagious.",
        ["Maintain gradual healthy weight shifts.", "Keep skin moisturized and sun-protected.", "Avoid potent steroid creams on thin fold skin without doctor supervision."],
        ["Sudden wide dark-purple striae with rapid central weight gain, easy bruising, or muscle weakness"],
    ),
    "sunburn": _ref_entry(
        "sunburn",
        "Sunburn (Acute UV Erythema)",
        "Sunburn",
        "UV Radiation Injury",
        "moderate",
        "Red, warm, tender, inflamed skin appearing hours after excessive ultraviolet sun exposure.",
        "Mild burns heal in 3–7 days; seek urgent medical care for large blisters, fever, chills, or dehydration.",
        ["Warm, tender, pink-to-red (or darkened) skin", "Stinging, tightness, or swelling peaking at 24–36 hours", "Peeling days later; blisters in deeper burns"],
        ["Get out of direct sun immediately and cool skin with damp cool compresses.", "Apply gentle fragrance-free aloe or moisturizing lotion and drink extra water.", "Do NOT pop blisters; seek urgent care for fever, severe blistering, or confusion."],
        ["Overexposure to UVB/UVA rays from sun or tanning beds", "Photosensitizing medications or high-altitude/water reflection", "Insufficient sunscreen reapplication"],
        ["Clinical history of recent UV exposure & visual exam", "Burn-depth assessment if blistering covers wide surface area"],
        ["Photodermatitis / sun allergy", "Allergic contact dermatitis", "Cellulitis (if unilateral/feverish)", "Rosacea flare"],
        "Face, nose, ears, neck, shoulders, chest, arms, back, and tops of feet.",
        "Not contagious.",
        ["Use SPF 30–50+ broad-spectrum sunscreen every 2 hours outdoors.", "Wear UV-protective clothing, hats, and sunglasses.", "Avoid peak midday UV index when possible."],
        ["Large blisters, severe swelling, fever/chills, nausea, dizziness, headache, or eye pain"],
    ),
    "pseudofolliculitis_razor_bumps": _ref_entry(
        "pseudofolliculitis_razor_bumps",
        "Razor Bumps / Ingrown Hairs (Pseudofolliculitis Barbae)",
        "Razor Bumps",
        "Hair-Follicle Inflammatory Condition",
        "routine",
        "Tender curved-hair bumps occurring when freshly shaved hairs curl back into surrounding skin.",
        "Common and non-infectious; consult a dermatologist if dark marks, pustules, or keloid bumps form.",
        ["Small firm red or dark bumps around shaved follicles", "Visible trapped curved hair under skin", "Itching, stinging, or dark spots after shaving"],
        ["Pause close shaving when inflamed and trim slightly above skin level.", "Shave strictly in the direction of hair growth with warm water and gentle gel.", "See a dermatologist if firm scars or persistent dark bumps develop."],
        ["Tightly curled hairs re-entering the skin after close blade shaving", "Multi-blade razors pulling hairs below skin level", "Tight collars, waxing, or friction"],
        ["Clinical exam showing curved hairs inside follicular papules", "Rule out bacterial folliculitis if pus-filled crusts appear"],
        ["Bacterial folliculitis", "Acne vulgaris", "Keloid / acne keloidalis nuchae", "Tinea barbae"],
        "Beard area, neck, underarms, bikini/groin line, and legs.",
        "Not contagious.",
        ["Use warm water prep and single-blade or electric trimmers.", "Never shave dry or pull skin taut.", "Avoid picking or digging out ingrown hairs."],
        ["Spreading warm redness, pus drainage, throbbing pain, or fever"],
    ),
    "lipoma": _ref_entry(
        "lipoma",
        "Lipoma (Soft Benign Fatty Lump)",
        "Lipoma",
        "Benign Subcutaneous Growth",
        "routine",
        "Slow-growing, soft, rubbery, painless lump of harmless fat cells sitting just beneath the skin.",
        "Usually benign; have ANY new, firm, painful, or growing lump checked in person by a doctor.",
        ["Soft doughy movable lump under normal-colored skin", "Slow steady growth over months or years", "Usually painless unless pressing on a nerve"],
        ["Avoid squeezing or attempting home drainage.", "Ask a physician to confirm any new lump under the skin.", "Track size gently over time with notes."],
        ["Harmless localized encapsulation of mature fat cells", "Often genetic/familial tendency", "Minor prior trauma in some cases"],
        ["Physical palpation (soft, mobile, non-tender)", "Ultrasound/MRI or biopsy if deep, firm, large (>5 cm), or rapidly growing"],
        ["Epidermal/pilar cyst", "Swollen lymph node", "Dermatofibroma", "Liposarcoma (rare — ruled out if firm/fast-growing)"],
        "Shoulders, upper back, neck, chest, arms, and thighs.",
        "Not contagious.",
        ["Do not massage aggressively or try to pop.", "Have any new subcutaneous lump evaluated at least once."],
        ["Hard fixed lump, rapid growth, unexplained pain, skin ulceration, or lump >5 cm"],
    ),
    "cherry_angioma": _ref_entry(
        "cherry_angioma",
        "Cherry Angioma (Bright Red Benign Vascular Spot)",
        "Cherry Angioma",
        "Benign Vascular Growth",
        "routine",
        "Harmless bright cherry-red or ruby-colored small smooth dome formed by tiny clustered blood vessels.",
        "Benign; see a dermatologist if bleeding repeatedly, changing color, or appearing suddenly in large numbers.",
        ["Pinpoint to 5 mm bright red/purple smooth bump", "Sharply rounded border", "Painless unless bumped or scratched"],
        ["Leave alone unless catching on clothing or bleeding.", "Do NOT pick, scratch, or burn off at home.", "Consult a doctor if a red spot grows rapidly or changes shape."],
        ["Normal skin aging and tiny superficial blood vessel dilation", "Genetic tendency and hormonal shifts (e.g., pregnancy)"],
        ["Polarized dermoscopy showing classic red vascular lacunae", "Biopsy only if atypical or mimicking amelanotic melanoma"],
        ["Pyogenic granuloma (bleeds easily)", "Petechiae (flat non-blanching)", "Amelanotic melanoma", "Spider angioma"],
        "Chest, back, stomach, shoulders, arms, and thighs.",
        "Not contagious.",
        ["Protect from shaving nicks or friction.", "Use routine sun protection."],
        ["Spontaneous persistent bleeding, dark irregular color shifts, or rapid enlargement"],
    ),
    "lichen_planus_pigmentosus": _ref_entry(
        "lichen_planus_pigmentosus",
        "Lichen Planus Pigmentosus (Slate-Grey/Brown Patches)",
        "Lichen Planus Pigmentosus",
        "Pigmentary / Inflammatory Condition",
        "moderate",
        "Persistent flat slate-grey, dark-brown, or violet-brown patches commonly affecting sun-exposed face and neck in darker skin tones.",
        "Requires dermatologist evaluation to confirm and distinguish from melasma or drug-induced darkening.",
        ["Symmetrical slate-grey, smoky-brown, or purple-brown flat patches", "Occasional mild itch or burning", "Very gradual widening over months"],
        ["Practice strict daily broad-spectrum + tinted visible-light SPF 50+ sun protection.", "Avoid harsh scrubs, fragrances, mustard/amla hair oils on face if irritating.", "Consult a dermatologist for confirmation and gentle safe care plan."],
        ["Chronic T-cell inflammatory pigment drop into deeper dermis", "UV light, fragrance/hair-dye contact triggers, and genetic predisposition", "Common in South Asian and Fitzpatrick III–VI skin types"],
        ["Clinical distribution + polarized dermoscopy (grey/brown pigment dots)", "Skin biopsy if diagnosis overlaps with melasma or ochronosis"],
        ["Melasma", "Erythema dyschromicum perstans (ashy dermatosis)", "Exogenous ochronosis", "Drug-induced pigmentation"],
        "Forehead, temples, cheeks, jawline, sides of neck, armpits, and upper back.",
        "Not contagious.",
        ["Wear tinted iron-oxide sunscreen and hats daily.", "Avoid unregulated bleaching creams or strong home peels."],
        ["Rapid darkening, ulceration, scarring, or new raised bleeding nodules"],
    ),
    "hand_foot_mouth": _ref_entry(
        "hand_foot_mouth",
        "Hand, Foot & Mouth Disease (Viral Exanthem)",
        "Hand, Foot & Mouth",
        "Viral Infection",
        "moderate",
        "Common mild viral illness causing sore mouth ulcers plus small flat red spots or blisters on palms and soles.",
        "Usually resolves in 7–10 days with hydration; seek care if child refuses fluids or has high fever.",
        ["Painful tiny mouth sores on tongue/gums", "Flat red spots or oval blisters on palms, soles, or buttocks", "Mild fever, sore throat, and reduced appetite"],
        ["Maintain plenty of cool fluids to prevent dehydration.", "Keep blisters intact and clean; isolate from school/daycare until fever resolves.", "Consult a doctor promptly if swallowing becomes too painful to drink."],
        ["Enterovirus infection (most commonly Coxsackievirus A16)", "Direct contact with saliva, blister fluid, or droplets"],
        ["Classic triad clinical exam (mouth ulcers + palm/sole spots)", "Viral PCR swab rarely needed unless atypical"],
        ["Chickenpox (varicella)", "Cold sores (herpetic gingivostomatitis)", "Erythema multiforme", "Measles/viral exanthem"],
        "Inside mouth, palms of hands, soles of feet, and occasionally buttocks/knees.",
        "Contagious — spreads via saliva, nasal droplets, stool, and blister fluid (most contagious in first week).",
        ["Wash hands frequently with soap.", "Disinfect shared toys/utensils.", "Offer cool soft foods and fluids."],
        ["No wet diapers/urination for >6–8 hours, high fever, stiff neck, lethargy, or trouble breathing"],
    ),
    "erythrasma": _ref_entry(
        "erythrasma",
        "Erythrasma (Reddish-Brown Fold Bacterial Rash)",
        "Erythrasma",
        "Superficial Bacterial Fold Condition",
        "routine",
        "Well-defined reddish-brown, slightly scaly patches in warm skin creases that mimic fungal ringworm.",
        "Harmless and easily misdiagnosed as fungus — a dermatologist's Wood's lamp exam identifies it cleanly.",
        ["Smooth, sharply bordered reddish-brown flat patches", "Fine wrinkling or dry light scaling", "Mild itching or completely painless"],
        ["Keep folds clean, cool, and dry after sweating.", "Consult a doctor if a 'ringworm' rash fails to clear — it may be erythrasma.", "Wear breathable cotton clothing."],
        ["Overgrowth of harmless Corynebacterium minutissimum bacteria", "Warmth, sweating, humidity, diabetes, or obesity"],
        ["Wood's lamp UV light showing classic coral-red fluorescence", "KOH scraping negative (rules out fungal tinea)"],
        ["Tinea cruris (ringworm)", "Candidal intertrigo", "Inverse psoriasis", "Tinea versicolor"],
        "Groin, armpits, spaces between toes, and under breasts.",
        "Not generally contagious.",
        ["Wash gently and dry folds thoroughly.", "Change out of sweaty garments promptly."],
        ["Spreading hot swelling, pus, red streaks, or fever"],
    ),
    "intertrigo": _ref_entry(
        "intertrigo",
        "Skin-Fold Chafing Rash (Intertrigo)",
        "Intertrigo",
        "Friction & Moisture Dermatitis",
        "routine",
        "Red, raw, chafed, or sore skin occurring where warm moist skin surfaces rub together repeatedly.",
        "Common and preventable; see a doctor if bright red satellite dots, foul odor, or oozing develop.",
        ["Symmetrical red, tender skin inside creases", "Burning, chafing, or raw soreness", "Occasional damp cracking or odor if infected"],
        ["Clean gently with mild water, pat thoroughly dry, and separate skin folds with soft cotton.", "Reduce friction during workouts with gentle barrier ointment or loose clothing.", "Consult a clinician if secondary yeast or bacterial infection is suspected."],
        ["Repeated skin-on-skin friction plus trapped heat and sweat", "Humidity, tight clothing, or moisture retention", "Secondary Candida or bacterial overgrowth"],
        ["Clinical inspection of mirror-image skin-fold redness", "KOH scraping / swab if persistent or oozing"],
        ["Cutaneous candidiasis", "Inverse psoriasis", "Erythrasma", "Contact dermatitis"],
        "Groin, armpits, under breasts, neck folds, inner thighs, and abdominal creases.",
        "Not contagious (unless secondary infection develops).",
        ["Keep creases clean, cool, and dry.", "Wear breathable moisture-wicking layers.", "Use gentle barrier protection before exercise."],
        ["Pus, spreading hot redness, fever, severe pain, or deep ulceration"],
    ),
    "dyshidrotic_eczema": _ref_entry(
        "dyshidrotic_eczema",
        "Dyshidrotic Eczema / Pompholyx (Itchy Hand/Foot Blisters)",
        "Dyshidrotic Eczema",
        "Chronic Inflammatory Dermatitis",
        "moderate",
        "Deep-seated, intensely itchy tiny clear 'tapioca-like' blisters along palms, fingers, or soles.",
        "Recurrent and very itchy; consult a dermatologist for relief and to rule out fungal blisters.",
        ["Tiny firm clear blisters on finger sides, palms, or soles", "Intense itching or burning before blisters appear", "Dry cracking and peeling as blisters fade"],
        ["Use cool wet compresses for 10–15 minutes to soothe itch.", "Moisturize generously with fragrance-free thick ointment and wear cotton-lined gloves for wet chores.", "See a dermatologist to confirm and discuss safe flare control."],
        ["Allergic metal/product contact sensitivity, stress, or seasonal heat/sweat", "Personal or family history of atopic eczema"],
        ["Clinical pattern exam of deep palmar/plantar vesicles", "KOH scraping (rules out bullous tinea pedis) & patch testing if chronic"],
        ["Bullous tinea (fungal foot/hand)", "Contact dermatitis", "Palmoplantar pustulosis", "Scabies"],
        "Sides of fingers, palms, sides of toes, and soles of feet.",
        "Not contagious.",
        ["Avoid popping blisters (prevents infection).", "Wash hands with lukewarm water and mild cleanser.", "Wear protective gloves when handling detergents."],
        ["Yellow honey crusting, pus, spreading warmth, red streaks, or fever"],
    ),
    "nummular_eczema": _ref_entry(
        "nummular_eczema",
        "Nummular Eczema (Coin-Shaped Dry Plaques)",
        "Nummular Eczema",
        "Chronic Inflammatory Dermatitis",
        "moderate",
        "Distinct round, coin-shaped itchy scaly or crusted patches frequently confused with fungal ringworm.",
        "Often stubborn without medical guidance; consult a doctor to confirm it is NOT ringworm before treating.",
        ["Round/oval coin-shaped red, pink, or brown patches", "Uniformly scaly or slightly oozing (unlike clear-center ringworm)", "Intense itching, especially at night"],
        ["Apply thick fragrance-free moisturizing ointments right after brief lukewarm baths.", "Avoid scratching, harsh soaps, and wool clothing.", "See a dermatologist for accurate KOH check vs ringworm."],
        ["Dry skin barrier dysfunction triggered by cold weather, soaps, or minor injury", "Sensitivity or contact irritation"],
        ["Clinical inspection + KOH scraping to distinguish from tinea corporis", "Patch testing if localized or recurrent"],
        ["Tinea corporis (ringworm)", "Psoriasis plaque", "Contact dermatitis", "Pityriasis rosea"],
        "Lower legs/shins, forearms, hands, hips, and trunk.",
        "Not contagious.",
        ["Moisturize liberally twice daily.", "Use a mild soap-free wash and lukewarm water.", "Keep nails trimmed to reduce scratch injury."],
        ["Yellow pus crusts, rapidly spreading hot redness, or fever"],
    ),
    "chilblains_pernio": _ref_entry(
        "chilblains_pernio",
        "Chilblains / Pernio (Cold-Induced Toe/Finger Swelling)",
        "Chilblains",
        "Cold-Sensitive Vascular Condition",
        "moderate",
        "Painful, itchy red or bluish-purple swollen bumps on toes or fingers after cold, damp exposure.",
        "Usually settles in 1–3 weeks when kept warm; consult a doctor if blistering, ulcers, or diabetes exist.",
        ["Itchy or burning red/purple patches on toes or fingers", "Mild swelling and tenderness after rewarming", "Occasional small blisters in severe flares"],
        ["Rewarm cold fingers/toes GRADUALLY—never place directly against heaters or hot water.", "Keep extremities dry and insulated with warm loose socks/gloves.", "Consult a doctor if recurrent, severe, or accompanied by ulcers."],
        ["Abnormal small blood-vessel constriction followed by rapid rewarming", "Cold damp climates, thin body habitus, or Raynaud's tendency"],
        ["Clinical history of cold exposure & symmetric acral exam", "Autoimmune blood tests only if persistent outside cold seasons"],
        ["Raynaud's phenomenon", "Frostbite", "Lupus pernio / vasculitis", "Insect bites"],
        "Toes, fingers, ears, nose tip, and heels.",
        "Not contagious.",
        ["Dress in warm layered dry gloves/socks.", "Avoid smoking/caffeine excess which constrict vessels.", "Never apply direct heat to chilled skin."],
        ["Open sores/ulcers, dark black tissue, severe spreading pain, pus, or diabetes"],
    ),
    "fordyce_spots": _ref_entry(
        "fordyce_spots",
        "Fordyce Spots (Normal Sebaceous Bumps)",
        "Fordyce Spots",
        "Normal Skin Variant",
        "routine",
        "Completely harmless tiny pale-white or yellowish oil-gland dots visible on lips or thin skin.",
        "Normal anatomical variation — requires NO medical treatment; see a doctor only if uncertain or changing.",
        ["Tiny 1–3 mm painless pale-yellow or white flat/raised dots", "Often clustered along upper lip border or inner cheeks", "No crusting, bleeding, or rapid change"],
        ["Do NOT squeeze or pop (they are normal oil glands, not pimples).", "Reassurance and gentle lip balm only if dry.", "Ask a dermatologist or dentist if unsure about a spot on the lip."],
        ["Normal sebaceous (oil) glands sitting visibly near thin skin surface", "Natural variation present in most adults"],
        ["Clinical visual inspection — usually unmistakable", "Biopsy never needed for typical spots"],
        ["Cold sores (HSV — painful blisters)", "Milia", "Molluscum contagiosum", "Sebaceous hyperplasia"],
        "Upper/lower lip border, inside cheeks, and thin genital skin.",
        "Not contagious — normal human anatomy.",
        ["Hands off — squeezing causes bruising or scarring.", "No removal needed."],
        ["Pain, bleeding, open ulcer, or rapid growth (rules out infection or lip lesion)"],
    ),
    "sebaceous_hyperplasia": _ref_entry(
        "sebaceous_hyperplasia",
        "Sebaceous Hyperplasia (Small Yellowish Oil-Gland Bumps)",
        "Sebaceous Hyperplasia",
        "Benign Adnexal Growth",
        "routine",
        "Harmless small soft yellowish or skin-colored bumps with a tiny central dimple on oily facial skin.",
        "Benign; consult a dermatologist because single pearly bumps can resemble early basal cell carcinoma.",
        ["2–4 mm soft yellowish/pale bumps with tiny central dip", "Often multiple on forehead, nose, or cheeks", "Slow-growing and completely painless"],
        ["Do NOT squeeze or pick at bumps.", "Use gentle non-comedogenic cleanser and daily sunscreen.", "Have a dermatologist check any new solitary pearly bump via dermoscopy."],
        ["Enlarged benign oil glands linked to aging, genetics, and sun exposure", "More common in oily skin types and adults over 40"],
        ["Polarized dermoscopy showing yellow 'crown' lobules without irregular branching vessels", "Biopsy only if indistinguishable from early BCC"],
        ["Basal cell carcinoma (BCC)", "Molluscum contagiosum", "Milia", "Syringoma"],
        "Forehead, cheeks, nose, and temples.",
        "Not contagious.",
        ["Daily SPF 30+ sun protection.", "Gentle non-comedogenic skincare."],
        ["Bleeding, crusting, rapid enlargement, or ulcerated center"],
    ),
    "xanthelasma": _ref_entry(
        "xanthelasma",
        "Xanthelasma (Soft Yellowish Eyelid Plaques)",
        "Xanthelasma",
        "Benign Lipid-Deposit Skin Sign",
        "moderate",
        "Soft flat yellowish plaques near the inner corners of eyelids caused by cholesterol deposits under thin skin.",
        "Harmless to the eye itself, but warrants a routine doctor visit to check blood cholesterol/lipid levels.",
        ["Soft painless yellowish flat or slightly raised plaques", "Often symmetrical near inner upper/lower eyelids", "Slowly widens if untreated"],
        ["Schedule a routine fasting lipid/cholesterol blood test with your doctor.", "Never apply home acids or try to cut eyelid plaques yourself.", "Adopt heart-healthy diet and exercise habits."],
        ["Localized cholesterol accumulation inside eyelid macrophages", "Associated with elevated LDL/cholesterol in ~50% of cases (can also be normal)"],
        ["Visual eyelid exam", "Fasting lipid profile (cholesterol, LDL, HDL, triglycerides) & thyroid check"],
        ["Syringoma", "Milia", "Sebaceous hyperplasia", "Cholesterol granuloma"],
        "Inner corners of upper and lower eyelids.",
        "Not contagious.",
        ["Heart-healthy nutrition and regular checkups.", "Protect delicate eyelid skin."],
        ["Sudden chest pain/shortness of breath (emergency), or rapid vision/eyelid swelling"],
    ),
    "hyperhidrosis": _ref_entry(
        "hyperhidrosis",
        "Excessive Sweating (Hyperhidrosis)",
        "Excessive Sweating",
        "Sweat-Gland Regulation Condition",
        "routine",
        "Excessive localized or generalized sweating beyond what heat or exercise normally requires.",
        "Treatable; consult a doctor if sudden night sweats, weight loss, or heart racing occur.",
        ["Damp/dripping palms, soles, or armpits even when cool", "Visible sweat stains interfering with daily life", "Frequent skin maceration or fungal flares"],
        ["Wear breathable cotton/moisture-wicking fabrics and change socks daily.", "Track triggers (stress, heat, spicy foods) and discuss medical options with a dermatologist.", "Seek prompt review if night sweats or unexplained weight loss appear."],
        ["Overactive sympathetic nerve signals to sweat glands (primary)", "Underlying thyroid, glucose, medication, or infection causes (secondary)"],
        ["Clinical history (symmetrical localized vs sudden generalized)", "Targeted labs (TSH, HbA1c, CBC) if secondary cause suspected"],
        ["Hyperthyroidism", "Fever/systemic infection", "Medication side effect", "Anxiety-triggered sweating"],
        "Underarms, palms, soles of feet, face/forehead, and scalp.",
        "Not contagious.",
        ["Daily gentle washing and thorough drying to prevent fungal/odor flares.", "Keep spare breathable socks/shirts."],
        ["Sudden drenching night sweats, fever, unexplained weight loss, or chest pain"],
    ),
    "onycholysis_brittle_nails": _ref_entry(
        "onycholysis_brittle_nails",
        "Nail Separation / Brittle Nails (Onycholysis)",
        "Nail Separation",
        "Nail-Plate Disorder",
        "routine",
        "Painless lifting of the fingernail or toenail plate away from the nail bed, turning the separated tip white or yellow.",
        "Commonly due to trauma, moisture, or fungus; consult a dermatologist to confirm cause before treating.",
        ["White, opaque, or greenish-yellow separated tip of nail", "Brittle splitting or easy snagging", "Usually painless unless bumped or infected"],
        ["Trim separated nail gently short and avoid digging underneath it.", "Keep nails dry; wear cotton-lined gloves for dishes/cleaning.", "Consult a dermatologist for clipping microscopy if multiple nails are involved."],
        ["Repeated water/detergent exposure, trauma, or harsh manicures", "Fungal infection (onychomycosis) or nail psoriasis", "Thyroid imbalance, iron deficiency, or certain medications"],
        ["Clinical inspection of nail bed & skin/scalp for psoriasis", "Nail clipping KOH/PAS microscopy to rule out fungus"],
        ["Onychomycosis (nail fungus)", "Nail psoriasis", "Chronic trauma", "Subungual tumor/melanoma (if dark streak)"],
        "Fingernails and toenails (especially thumbs and big toes).",
        "Not contagious unless caused by fungal infection.",
        ["Keep nails dry and trimmed straight.", "Avoid harsh acetone or aggressive cuticle pushing.", "Wear protective gloves during wet chores."],
        ["Throbbing pain, pus, swelling, spreading redness, or a new dark vertical stripe under the nail"],
    ),
    "polymorphous_light_eruption": _ref_entry(
        "polymorphous_light_eruption",
        "Sun Allergy Rash (Polymorphous Light Eruption)",
        "Sun Allergy (PMLE)",
        "Photosensitive Inflammatory Condition",
        "routine",
        "Itchy red bumps, plaques, or tiny blisters appearing hours to days after sun exposure on newly exposed skin.",
        "Common benign sun sensitivity; consult a dermatologist to differentiate from cutaneous lupus.",
        ["Itchy clustered red bumps or plaques on sun-exposed areas", "Flares in spring/early summer or bright vacations", "Spares areas covered by clothing"],
        ["Apply broad-spectrum UVA+UVB SPF 50+ sunscreen generously every 2 hours outdoors.", "Use UPF clothing, wide-brimmed hats, and shade during peak sun.", "See a dermatologist if accompanied by joint pain, fever, or facial butterfly rash."],
        ["Delayed immune sensitivity reaction triggered by UVA (and sometimes UVB) sunlight", "More noticeable after first strong sun exposure of the season"],
        ["Clinical timing & sun-exposed pattern exam", "ANA blood screen or phototesting if lupus needs to be ruled out"],
        ["Cutaneous lupus erythematosus", "Solar urticaria", "Phototoxic drug eruption", "Contact dermatitis"],
        "V-neck chest, forearms, backs of hands, neck sides, and lower legs (often spares face).",
        "Not contagious.",
        ["Gradual shade-first sun habits + daily SPF 50+.", "Cool compresses for itchy flares."],
        ["Fever, joint pain, oral ulcers, severe blistering, or butterfly rash on cheeks/nose"],
    ),
    "cracked_heels_fissures": _ref_entry(
        "cracked_heels_fissures",
        "Cracked Heels (Plantar Fissures)",
        "Cracked Heels",
        "Mechanical / Barrier Foot Condition",
        "routine",
        "Dry, thickened callus rims along the heel that split into shallow or painful deep cracks.",
        "Manageable with consistent moisture; people with diabetes MUST consult a clinician to prevent ulcers.",
        ["Dry yellow-white thick skin rim on heels", "Visible vertical splits or painful fissures", "Bleeding or stinging when walking barefoot"],
        ["Apply thick fragrance-free heel balm twice daily and wear soft cotton socks at night.", "Wear supportive closed-back cushioned shoes instead of open sandals.", "Seek medical care if deep cracks bleed, ooze, or if you have diabetes."],
        ["Dry thick plantar skin stretching under standing weight", "Open-backed footwear, prolonged standing, dry weather, or obesity", "Occasionally psoriasis, eczema, or fungal infection (tinea pedis)"],
        ["Clinical foot exam", "KOH scraping if unilateral scaly moccasin distribution suggests fungus"],
        ["Tinea pedis (moccasin athlete's foot)", "Plantar psoriasis", "Keratoderma", "Venous/diabetic fissure"],
        "Back and outer edges of heels.",
        "Not contagious (unless secondary fungal/bacterial infection exists).",
        ["Avoid walking barefoot on hard rough floors.", "Moisturize heels daily.", "Never cut deep cracks with razors."],
        ["Bleeding, pus, swelling, warmth, spreading redness, or ANY crack in a diabetic foot"],
    ),
    "drug_induced_pigmentation": _ref_entry(
        "drug_induced_pigmentation",
        "Medication-Induced Skin Pigmentation",
        "Drug Pigmentation",
        "Pigmentary / Medication Reaction",
        "moderate",
        "Gradual blue-grey, slate, brown, or yellowish patches linked to certain long-term medications.",
        "Bring a complete medication list to your doctor — NEVER stop essential prescriptions abruptly on your own.",
        ["Gradual flat grey, blue-black, brown, or dusky patches", "Often starts weeks to months after a new medication", "Commonly worsened by sun exposure"],
        ["Review every prescription, supplement, and over-the-counter product with your prescribing doctor.", "Protect skin strictly with daily SPF 50+ sunscreen and clothing.", "Consult a dermatologist for confirmation before changing any medication."],
        ["Medication metabolites binding melanin or depositing in dermis (e.g., minocycline, antimalarials, amiodarone, heavy metals, chemo)", "UV light triggering pigment fixation"],
        ["Detailed medication start-date timeline", "Dermoscopy and occasional skin biopsy confirming dermal pigment granules"],
        ["Melasma", "Lichen planus pigmentosus", "Ochronosis", "Systemic metabolic darkening"],
        "Face, shins, forearms, scars, gums/mucosa, or sun-exposed areas.",
        "Not contagious.",
        ["Use strict daily sun protection.", "Keep an accurate updated medication diary."],
        ["Sudden painful rash, blistering, fever, mucosal sores, or shortness of breath (ER immediately)"],
    ),
}

EXTENDED_REFERENCE_CLASSES: List[str] = list(EXTENDED_REFERENCE_CONDITIONS.keys())


def get_all_reference_conditions() -> Dict[str, Dict[str, Any]]:
    """Return copy of all 28 extended curated dermatology reference conditions."""
    return dict(EXTENDED_REFERENCE_CONDITIONS)


def assess_user_condition_input(query: str, max_results: int = 3, lang: str = "en") -> Dict[str, Any]:
    """
    100% offline text-input clinical assessment engine across ALL 14 languages.
    Searches 65 AI-trained clinical classes + 28 extended curated reference conditions
    + 7 HAM10000 dermoscopic classes (100 total conditions).
    """
    lang_code = normalize_lang(lang)
    clean_q = (query or "").strip()
    q_low = clean_q.lower()
    tokens = [t for t in re.findall(r"[a-z0-9']+", q_low) if len(t) >= 3]

    # Build unified searchable index across all 100 conditions
    all_catalog: Dict[str, Tuple[Dict[str, Any], str]] = {}
    for code in CLINICAL_CLASSES:
        all_catalog[code] = (CLINICAL_CATEGORY_INFO[code], "ai_trained")
    for code, ref in EXTENDED_REFERENCE_CONDITIONS.items():
        all_catalog[code] = (ref, "clinical_reference")
    for code in HAM10000_CLASSES:
        if code not in all_catalog:
            all_catalog[code] = (DERM_CATEGORY_INFO[code], "ai_trained_dermoscopic")

    scores: Dict[str, float] = {}

    # 1. Native-script localized search across all 14 languages
    for rank_idx, loc_code in enumerate(find_condition_codes_by_localized_text(clean_q, lang=lang_code)):
        if loc_code in all_catalog:
            scores[loc_code] = max(scores.get(loc_code, 0.0), 120.0 - rank_idx * 5.0)

    # 2. Exact English / Indian lay synonym matches
    for phrase, code in _SYNONYMS.items():
        if phrase in q_low and code in all_catalog:
            scores[code] = max(scores.get(code, 0.0), 100.0 + len(phrase))

    # 3. Direct code / name / short_name / symptom / description / differential scoring
    for code, (info, _src_type) in all_catalog.items():
        name_l = info["name"].lower()
        short_l = info.get("short_name", code).lower()
        desc_l = info.get("description", "").lower()
        syms_l = " ".join(info.get("symptoms", [])).lower()
        grp_l = info.get("clinical_group", "").lower()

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
        raw_info, src_type = all_catalog[code]
        info = dict(raw_info)
        if src_type == "clinical_reference":
            entry = {
                "code": code,
                "name": info["name"],
                "short_name": info["short_name"],
                "clinical_group": info["clinical_group"],
                "urgency": info.get("urgency", "routine"),
                "source_dataset": info.get("source_dataset", _REF_SOURCE),
                "source_type": "clinical_reference",
                "match_score": round(sc, 1),
                "description": info["description"],
                "triage_note": info["triage_note"],
                "symptoms": info.get("symptoms", []),
                "recommended_next_steps": info.get("recommended_next_steps", []),
                "clinical_assessment_summary": f"{info['name']} ({info['clinical_group']}): {info['description']}",
                "possible_causes": info.get("possible_causes", []),
                "diagnostic_methods_used_by_doctors": info.get("diagnostic_methods_used_by_doctors", []),
                "differential_diagnoses": info.get("differential_diagnoses", []),
                "common_body_sites": info.get("common_body_sites", ""),
                "contagious_status": info.get("contagious_status", ""),
                "self_care_and_prevention": info.get("self_care_and_prevention", []),
                "when_to_seek_urgent_care": info.get("when_to_seek_urgent_care", []),
            }
            matches.append(entry)
        else:
            prof = get_condition_diagnosis_profile(code, info)
            entry = {
                "code": code,
                "name": info["name"],
                "short_name": info["short_name"],
                "clinical_group": info["clinical_group"],
                "urgency": info.get("urgency", "routine"),
                "source_dataset": info.get("source_dataset", ""),
                "source_type": src_type,
                "match_score": round(sc, 1),
                "description": info["description"],
                "triage_note": info["triage_note"],
                "symptoms": info.get("symptoms", []),
                "recommended_next_steps": info.get("recommended_next_steps", []),
                **prof,
            }
            matches.append(apply_condition_localization(code, entry, lang_code))

    total_supported = len(CLINICAL_CLASSES) + len(EXTENDED_REFERENCE_CONDITIONS) + len(HAM10000_CLASSES)
    if clean_q:
        try:
            from app.services import disease_catalog_service

            stats = disease_catalog_service.get_catalog_stats()
            if isinstance(stats, dict) and int(stats.get("total_conditions") or 0) > total_supported:
                total_supported = int(stats["total_conditions"])

            cat_res = disease_catalog_service.search_conditions(clean_q, limit=max_results)
            cat_items = (cat_res or {}).get("items") or []
            seen_match_codes = {m.get("code") for m in matches}
            promoted: List[Dict[str, Any]] = []
            appended: List[Dict[str, Any]] = []
            q_up = clean_q.upper()

            for item in cat_items:
                c_code = str(item.get("code") or "").strip().lower()
                if not c_code or c_code in seen_match_codes:
                    continue
                c_name_l = str(item.get("name") or "").lower()
                c_short_l = str(item.get("short_name") or "").lower()
                c_icds = [str(x).upper() for x in (item.get("icd10_codes") or [])]
                c_syns = [str(x).lower() for x in (item.get("synonyms") or [])]

                is_exact_full = (
                    q_low == c_code
                    or q_low == c_name_l
                    or q_low == c_short_l
                    or q_low == c_code.replace("_", " ")
                    or (len(q_up) >= 3 and q_up in c_icds)
                )
                is_strong_cat = is_exact_full or (
                    q_low in c_syns
                    or (len(q_up) >= 3 and any(icd.startswith(q_up) for icd in c_icds))
                    or (len(q_low) >= 5 and (c_short_l in q_low or q_low in c_name_l))
                )
                cat_score = 155.0 if is_exact_full else (135.0 if is_strong_cat else 40.0)

                triage = str(
                    item.get("triage_note")
                    or "Consult a qualified dermatologist for professional medical evaluation."
                )
                self_care = list(item.get("self_care_and_prevention") or [])
                entry = {
                    "code": c_code,
                    "name": item.get("name", c_code),
                    "short_name": item.get("short_name", item.get("name", c_code)),
                    "clinical_group": item.get("clinical_group", "Dermatological Condition"),
                    "urgency": item.get("urgency", "routine"),
                    "source_dataset": item.get("source_dataset", ""),
                    "source_type": item.get("tier", "catalog"),
                    "tier": item.get("tier", "catalog"),
                    "match_score": round(cat_score, 1),
                    "icd10_codes": list(item.get("icd10_codes") or []),
                    "source_urls": list(item.get("source_urls") or []),
                    "description": item.get("description", ""),
                    "triage_note": triage,
                    "symptoms": list(item.get("symptoms") or []),
                    "recommended_next_steps": list(item.get("recommended_next_steps") or self_care[:3] or [triage]),
                    "clinical_assessment_summary": (
                        f"{item.get('name', c_code)} ({item.get('clinical_group', 'Dermatological Condition')}): "
                        f"{item.get('description', '')}"
                    ),
                    "possible_causes": list(item.get("possible_causes") or []),
                    "diagnostic_methods_used_by_doctors": list(item.get("diagnostic_methods_used_by_doctors") or []),
                    "differential_diagnoses": list(item.get("differential_diagnoses") or []),
                    "common_body_sites": str(item.get("common_body_sites") or ""),
                    "contagious_status": str(item.get("contagious_status") or ""),
                    "self_care_and_prevention": self_care,
                    "when_to_seek_urgent_care": list(item.get("when_to_seek_urgent_care") or []),
                }
                seen_match_codes.add(c_code)
                if is_strong_cat:
                    promoted.append(entry)
                else:
                    appended.append(entry)

            if promoted or (len(matches) < max_results and appended):
                combined = matches + promoted + appended
                combined.sort(key=lambda m: float(m.get("match_score") or 0.0), reverse=True)
                matches = combined[:max_results]
        except Exception:
            pass

    return {
        "query": clean_q,
        "language": lang_code,
        "offline_mode": True,
        "matched_count": len(matches),
        "total_supported_conditions": total_supported,
        "matches": matches,
        "ui": get_localized_ui(lang_code),
        "uncertainty_note": (
            f"No close match found among the {total_supported} dermatology conditions for your text input. "
            "Please try entering a specific condition name or symptoms (e.g., acne, psoriasis, shingles, ringworm, vitiligo, prickly heat, skin tags) "
            "or consult a qualified dermatologist for in-person evaluation."
            if not matches
            else "Educational screening summary only — visually and symptomatically similar skin diseases overlap significantly. "
            "Always confirm any skin diagnosis in person with a qualified dermatologist."
        ),
    }
