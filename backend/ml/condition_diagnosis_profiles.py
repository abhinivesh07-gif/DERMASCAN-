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
        "differential_diagnoses": list(base.get("differential_diagnoses", [])),
        "common_body_sites": str(base.get("common_body_sites", "")),
        "contagious_status": str(base.get("contagious_status", "")),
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
    "prickly heat": "photodermatitis",
    "sunburn": "photodermatitis",
    "heat rash": "photodermatitis",
    "razor bump": "folliculitis",
    "razor bumps": "folliculitis",
    "ingrown hair": "folliculitis",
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
    "cherry angioma": "vasc",
    "vascular": "vasc",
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
