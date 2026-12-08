"""
One-Time Build-Time Generator for 14-Language Plain-Language Condition, Symptom & Bot Translations.

Generates `backend/assets/condition_translations_14lang.json` containing natural,
easy-to-understand native-script translations across ALL 14 supported languages
(en, ta, hi, te, ml, kn, bn, mr, gu, pa, or, as, ur, ks) for:
  - All 65 clinical dermatology conditions + 7 HAM10000 dermoscopic categories
    (everyday simple name, plain-language overview, symptoms, possible causes,
    how doctors confirm diagnosis, recommended next steps, urgent warning signs)
  - Assistant suggested prompts, medical safety refusal guardrails, and UI headings

Once built, the entire application runs 100% OFFLINE directly from the static JSON file.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Dict, List

import torch
from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from ml.categories import CATEGORY_INFO as DERM_CATEGORY_INFO
from ml.clinical_categories import CLINICAL_CATEGORY_INFO
from ml.condition_diagnosis_profiles import get_condition_diagnosis_profile

OUT_PATH = BACKEND_DIR / "assets" / "condition_translations_14lang.json"
NLLB_MODEL_ID = "facebook/nllb-200-distilled-600M"

# Exact FLORES-200 codes for ALL 13 Indian languages (including Kashmiri Devanagari!)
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

# Plain-language everyday subtitles so ordinary patients immediately grasp medical terms
PLAIN_ENGLISH_SIMPLE_NAMES: Dict[str, str] = {
    "acne": "Acne (Pimples, Blackheads & Whiteheads)",
    "eczema": "Eczema (Itchy, Dry, Inflamed Skin Patches)",
    "atopic_dermatitis": "Atopic Dermatitis (Chronic Allergy-Linked Eczema)",
    "psoriasis": "Psoriasis (Thick Red/Dark Scaly Skin Patches)",
    "rosacea": "Rosacea (Persistent Facial Redness & Flushing)",
    "seborrheic_dermatitis": "Seborrheic Dermatitis (Greasy Scalp/Face Flaking & Dandruff)",
    "contact_dermatitis": "Contact Dermatitis (Allergic or Irritant Skin Rash)",
    "urticaria": "Hives / Urticaria (Sudden Itchy Raised Skin Welts)",
    "pityriasis_rosea": "Pityriasis Rosea (Oval Scaly Trunk Rash)",
    "lichen_planus": "Lichen Planus (Flat Itchy Purple/Dark Bumps)",
    "lichen_simplex_chronicus": "Thickened Itchy Skin Patch (From Repeated Scratching)",
    "perioral_dermatitis": "Rash Around Mouth, Nose or Eyes (Perioral Dermatitis)",
    "stasis_dermatitis": "Lower-Leg Circulation Rash (Stasis Dermatitis)",
    "prurigo_nodularis": "Firm Very Itchy Skin Bumps (Prurigo Nodularis)",
    "mel": "Melanoma (Serious Pigmented Skin Cancer)",
    "bcc": "Basal Cell Carcinoma (Common Slow-Growing Skin Cancer)",
    "scc": "Squamous Cell Carcinoma (Scaly/Sore Skin Cancer)",
    "ack": "Actinic Keratosis (Rough Sun-Damaged Pre-Cancerous Spot)",
    "sek": "Seborrheic Keratosis (Harmless Waxy Stuck-On Skin Growth)",
    "nev": "Common Mole (Benign Pigmented Skin Spot)",
    "dermatofibroma": "Dermatofibroma (Small Firm Harmless Under-Skin Bump)",
    "kaposi_sarcoma": "Kaposi Sarcoma (Purple/Dark Blood-Vessel Skin Tumor)",
    "mycosis_fungoides": "Mycosis Fungoides (Rare Persistent Scaly Skin Lymphoma)",
    "pyogenic_granuloma": "Pyogenic Granuloma (Fast-Growing Easily Bleeding Red Bump)",
    "keloid": "Keloid (Raised Overgrown Scar Tissue)",
    "epidermal_pilar_cyst": "Skin Cyst (Smooth Round Lump Under the Skin)",
    "tinea_ringworm": "Ringworm / Athlete's Foot (Contagious Ring-Shaped Fungal Rash)",
    "tinea_versicolor": "Tinea Versicolor (Light or Dark Scaly Fungal Patches)",
    "nail_fungus": "Nail Fungus (Thick, Yellow or Crumbly Nails)",
    "folliculitis": "Folliculitis (Inflamed or Infected Hair Follicle Bumps)",
    "impetigo": "Impetigo (Contagious Sores with Golden-Yellow Crusts)",
    "cellulitis": "Cellulitis (Urgent Expanding Warm, Swollen Skin Infection)",
    "boils_abscess": "Boil / Skin Abscess (Painful Deep Pus-Filled Lump)",
    "hidradenitis_suppurativa": "Hidradenitis (Recurring Painful Lumps in Armpits or Groin)",
    "paronychia": "Nail Fold Infection (Swollen Painful Skin Beside Nail)",
    "cold_sores": "Cold Sores (Painful Grouped Lip or Face Blisters)",
    "shingles": "Shingles (Painful Nerve Blister Band on One Side of Body)",
    "chickenpox_viral_exanthem": "Chickenpox / Viral Rash (Widespread Itchy Spots or Blisters)",
    "warts": "Warts (Rough Grainy Viral Skin Bumps)",
    "molluscum_contagiosum": "Molluscum (Small Smooth Pearly Bumps with Center Dimple)",
    "scabies": "Scabies (Microscopic Mite Rash with Intense Night Itching)",
    "vitiligo": "Vitiligo (Smooth White Patches from Skin Pigment Loss)",
    "melasma": "Melasma (Brown or Gray-Brown Facial Pigment Patches)",
    "alopecia_areata": "Alopecia Areata (Sudden Smooth Round Hair-Loss Patches)",
    "acanthosis_nigricans": "Acanthosis Nigricans (Dark Velvety Neck or Armpit Skin)",
    "keratosis_pilaris": "Keratosis Pilaris (Tiny Rough 'Chicken-Skin' Bumps)",
    "milia": "Milia (Tiny Harmless White Pearly Under-Eye Bumps)",
    "insect_bite": "Insect Bite Reaction (Itchy Raised Bite Bumps)",
    "drug_eruption": "Medication Skin Rash (Allergic Reaction to a Medicine)",
    "erythema_multiforme": "Erythema Multiforme (Target-Shaped Immune Skin Spots)",
    "stevens_johnson_syndrome": "Stevens-Johnson Syndrome (Severe Medication Emergency Rash)",
    "erythema_nodosum": "Erythema Nodosum (Tender Deep Bruise-Like Shin Bumps)",
    "granuloma_annulare": "Granuloma Annulare (Smooth Non-Scaly Ring of Small Bumps)",
    "cutaneous_lupus": "Cutaneous Lupus (Sun-Sensitive Autoimmune Skin Rash)",
    "dermatomyositis": "Dermatomyositis (Purple Eyelid/Knuckle Rash & Muscle Weakness)",
    "scleroderma": "Scleroderma (Hardened Tight Shiny Skin Patches)",
    "autoimmune_bullous": "Autoimmune Blistering Disease (Large Fluid-Filled Skin Blisters)",
    "vasculitis": "Skin Vasculitis (Non-Fading Purple Blood-Vessel Spots)",
    "ichthyosis_vulgaris": "Ichthyosis Vulgaris (Very Dry Fish-Scale Flaky Skin)",
    "pityriasis_rubra_pilaris": "Pityriasis Rubra Pilaris (Orange-Red Scaly Patches & Thick Palms)",
    "hailey_hailey_disease": "Hailey-Hailey Disease (Painful Cracked Blisters in Skin Folds)",
    "neurofibromatosis": "Neurofibromatosis (Tan Birthmark Spots & Soft Skin Bumps)",
    "necrobiosis_lipoidica": "Necrobiosis Lipoidica (Shiny Yellow-Brown Shin Patches)",
    "porokeratosis": "Porokeratosis (Dry Ring Spots with Fine Raised Rim)",
    "photodermatitis": "Sun Allergy / Photodermatitis (Itchy Rash on Sun-Exposed Skin)",
    "akiec": "Actinic Keratosis / Early Sun-Damaged Skin Cancer",
    "bkl": "Benign Keratosis (Harmless Age Spot / Waxy Growth)",
    "df": "Dermatofibroma (Small Firm Harmless Bump)",
    "nv": "Common Mole (Benign Pigmented Mole)",
    "vasc": "Vascular Spot (Harmless Blood-Vessel Mark / Cherry Angioma)",
}

UI_STRINGS_EN: Dict[str, str] = {
    "common_symptoms": "Common Visual & Clinical Symptoms",
    "recommended_next_steps": "Recommended Next Steps (Not a Diagnosis)",
    "urgent_next_steps": "Urgent / Emergency Recommended Next Steps",
    "possible_causes": "Possible Causes & Risk Factors",
    "how_doctors_confirm": "How Doctors Confirm Diagnosis In Person",
    "urgent_warning_signs": "When to Seek Urgent Medical Care",
    "simple_meaning": "In Simple Words",
    "offline_assess_title": "Offline Skin Condition & Symptom Guide (All 65 Conditions)",
    "offline_assess_desc": "Type any skin disease name or symptom in your own language to understand its meaning, symptoms, causes, and safe next steps — works 100% offline.",
    "offline_assess_placeholder": "Type a skin condition or symptom (e.g. Psoriasis, Shingles, Ringworm, Itchy rash)...",
    "offline_assess_btn": "Explain Simply",
    "teach_bot_title": "Teach My Personal Bot",
    "teach_bot_desc": "Add personal facts or preferences. Your AI bot replies like ChatGPT/Claude in your chosen language to any question — skin-related or everyday topics.",
    "safety_prescription_refusal": (
        "I cannot prescribe medications, dosages, or medical treatments, and DermaScan AI cannot give a confirmed medical diagnosis. "
        "Please visit a qualified dermatologist or doctor in person for proper examination and safe treatment. "
        "Avoid applying unprescribed steroid creams or harsh remedies at home."
    ),
}

SUGGESTED_PROMPTS_EN: List[str] = [
    "Explain my latest skin scan result in simple everyday words",
    "What are the symptoms and next steps for psoriasis or eczema?",
    "What are the ABCDE warning signs of skin cancer (melanoma)?",
    "How do I recognize ringworm, shingles, or scabies simply?",
    "How can I care for acne, dry skin, or daily sun protection (SPF)?",
    "When should I see a dermatologist urgently for a rash or changing mole?",
]


def _translate_all_nllb(texts: List[str], model, tokenizer, tgt_code: str, batch_size: int = 48) -> List[str]:
    """Translate list of English sentences into target Indian language on local GPU using NLLB-200."""
    bos_id = tokenizer.convert_tokens_to_ids(tgt_code)
    out: List[str] = []
    device = model.device
    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        enc = tokenizer(
            batch,
            return_tensors="pt",
            padding=True,
            truncation=True,
            max_length=160,
        ).to(device)
        with torch.no_grad():
            gen = model.generate(
                **enc,
                forced_bos_token_id=bos_id,
                max_new_tokens=160,
                num_beams=1,
            )
        decoded = tokenizer.batch_decode(gen, skip_special_tokens=True)
        out.extend(d.strip() or orig for d, orig in zip(decoded, batch))
    return out


def _collect_english_master() -> Dict:
    conditions_en: Dict[str, Dict] = {}
    all_codes = sorted(set(CLINICAL_CATEGORY_INFO.keys()) | set(DERM_CATEGORY_INFO.keys()))

    for code in all_codes:
        info = CLINICAL_CATEGORY_INFO.get(code) or DERM_CATEGORY_INFO[code]
        prof = get_condition_diagnosis_profile(code, info)
        syms = list(info.get("symptoms") or [])
        if not syms and code in DERM_CATEGORY_INFO:
            syms = [info.get("description", "")]
        steps = list(info.get("recommended_next_steps") or [info.get("triage_note", "")])
        conditions_en[code] = {
            "simple_name": PLAIN_ENGLISH_SIMPLE_NAMES.get(code, info["name"]),
            "clinical_group": info["clinical_group"],
            "description": info["description"],
            "triage_note": info["triage_note"],
            "symptoms": syms[:4],
            "possible_causes": prof["possible_causes"][:3],
            "diagnostic_methods_used_by_doctors": prof["diagnostic_methods_used_by_doctors"][:2],
            "recommended_next_steps": steps[:3],
            "when_to_seek_urgent_care": prof["when_to_seek_urgent_care"][:2],
        }

    return {
        "ui": UI_STRINGS_EN,
        "suggested_prompts": SUGGESTED_PROMPTS_EN,
        "conditions": conditions_en,
    }


def _flatten_master(master: Dict) -> List[str]:
    flat: List[str] = []
    for k in sorted(master["ui"].keys()):
        flat.append(master["ui"][k])
    flat.extend(master["suggested_prompts"])
    for code in sorted(master["conditions"].keys()):
        c = master["conditions"][code]
        flat.extend([c["simple_name"], c["clinical_group"], c["description"], c["triage_note"]])
        for list_key in (
            "symptoms",
            "possible_causes",
            "diagnostic_methods_used_by_doctors",
            "recommended_next_steps",
            "when_to_seek_urgent_care",
        ):
            flat.extend(c[list_key])
    return flat


def _unflatten_master(master: Dict, translated_flat: List[str]) -> Dict:
    idx = 0
    ui = {}
    for k in sorted(master["ui"].keys()):
        ui[k] = translated_flat[idx]
        idx += 1
    n_p = len(master["suggested_prompts"])
    prompts = translated_flat[idx : idx + n_p]
    idx += n_p

    conds = {}
    for code in sorted(master["conditions"].keys()):
        c = master["conditions"][code]
        entry = {
            "simple_name": translated_flat[idx],
            "clinical_group": translated_flat[idx + 1],
            "description": translated_flat[idx + 2],
            "triage_note": translated_flat[idx + 3],
        }
        idx += 4
        for list_key in (
            "symptoms",
            "possible_causes",
            "diagnostic_methods_used_by_doctors",
            "recommended_next_steps",
            "when_to_seek_urgent_care",
        ):
            n_items = len(c[list_key])
            entry[list_key] = translated_flat[idx : idx + n_items]
            idx += n_items
        conds[code] = entry

    assert idx == len(translated_flat)
    return {"ui": ui, "suggested_prompts": prompts, "conditions": conds}


def main() -> None:
    t0 = time.time()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    master_en = _collect_english_master()
    flat_en = _flatten_master(master_en)
    # Deduplicate unique strings so shared causes/methods only translate ONCE (~45% speedup!)
    unique_en = list(dict.fromkeys(flat_en))
    print(
        f"[BUILD] Master English strings: {len(flat_en)} total ({len(unique_en)} unique) across {len(master_en['conditions'])} conditions.",
        flush=True,
    )

    use_cuda = torch.cuda.is_available()
    print(f"[LOAD] Loading {NLLB_MODEL_ID} on {'CUDA' if use_cuda else 'CPU'}...", flush=True)
    tokenizer = AutoTokenizer.from_pretrained(NLLB_MODEL_ID, src_lang="eng_Latn")
    model = AutoModelForSeq2SeqLM.from_pretrained(
        NLLB_MODEL_ID,
        dtype=torch.float16 if use_cuda else torch.float32,
        use_kernels=False,
    )
    if use_cuda:
        model.to("cuda")
    model.eval()

    bundle: Dict[str, Dict] = {"en": master_en}
    for code, nllb_code in NLLB_LANG_MAP.items():
        lt0 = time.time()
        tr_unique = _translate_all_nllb(unique_en, model, tokenizer, nllb_code, batch_size=48)
        lookup = dict(zip(unique_en, tr_unique))
        tr_flat = [lookup[s] for s in flat_en]
        bundle[code] = _unflatten_master(master_en, tr_flat)
        sample = bundle[code]["conditions"]["psoriasis"]["simple_name"]
        print(f"  [OK] {code} ({nllb_code}): {len(tr_unique)} unique translated in {time.time() - lt0:.1f}s | sample: {sample}", flush=True)

    OUT_PATH.write_text(json.dumps(bundle, ensure_ascii=False, indent=1), encoding="utf-8")
    print(
        f"[DONE] Saved 14-language offline condition & symptom pack -> {OUT_PATH} "
        f"({OUT_PATH.stat().st_size / 1e6:.2f} MB in {time.time() - t0:.1f}s)",
        flush=True,
    )


if __name__ == "__main__":
    main()
