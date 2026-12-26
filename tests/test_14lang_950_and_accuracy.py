"""
Comprehensive verification suite for:
  1. 950 Diseases × 14 Languages Offline Bundle Integrity (size, codes, group_profiles,
     analysis_templates, Unicode script ranges, zero empty strings, placeholder parity)
  2. 14 Frontend Locale JSON Parity (key parity, {{...}} placeholder parity, native script)
  3. Full 14-Language Analyze Serialization (core & expanded catalog diseases)
  4. 14-Language /api/diseases endpoints & native-script search
  5. Local PyTorch Model Fixture Accuracy Sanity
"""

from __future__ import annotations

import gzip
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
LOCALES_DIR = PROJECT_ROOT / "frontend" / "src" / "locales"
FIXTURES_DIR = PROJECT_ROOT / "tests" / "fixtures"
CATALOG_PATH = BACKEND_DIR / "assets" / "skin_disease_catalog.json.gz"
TRANSLATIONS_GZ_PATH = BACKEND_DIR / "assets" / "condition_translations_14lang.json.gz"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402
from app.models.tables import AnalysisRecord, PredictionDetail  # noqa: E402
from app.services.analysis_service import serialize_analysis_record  # noqa: E402
from ml import condition_translations  # noqa: E402
from ml.predict import DermaScanPredictor  # noqa: E402

ALL_14_LANGS: List[str] = [
    "en", "ta", "hi", "te", "ml", "kn", "bn", "mr", "gu", "pa", "or", "as", "ur", "ks",
]
NON_EN_LANGS: List[str] = [lc for lc in ALL_14_LANGS if lc != "en"]

SCRIPT_RANGES: Dict[str, re.Pattern[str]] = {
    "ta": re.compile(r"[\u0B80-\u0BFF]"),
    "hi": re.compile(r"[\u0900-\u097F]"),
    "mr": re.compile(r"[\u0900-\u097F]"),
    "ks": re.compile(r"[\u0900-\u097F]"),
    "te": re.compile(r"[\u0C00-\u0C7F]"),
    "ml": re.compile(r"[\u0D00-\u0D7F]"),
    "kn": re.compile(r"[\u0C80-\u0CFF]"),
    "bn": re.compile(r"[\u0980-\u09FF]"),
    "as": re.compile(r"[\u0980-\u09FF]"),
    "gu": re.compile(r"[\u0A80-\u0AFF]"),
    "pa": re.compile(r"[\u0A00-\u0A7F]"),
    "or": re.compile(r"[\u0B00-\u0B7F]"),
    "ur": re.compile(r"[\u0600-\u06FF]"),
}

REQUIRED_GROUP_KEYS: List[str] = [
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
]

REQUIRED_GROUP_PROFILE_FIELDS: List[str] = [
    "clinical_group_label",
    "possible_causes",
    "diagnostic_methods_used_by_doctors",
    "differential_diagnoses",
    "common_body_sites",
    "contagious_status",
    "self_care_and_prevention",
    "when_to_seek_urgent_care",
    "triage_note",
]

REQUIRED_TEMPLATE_KEYS: List[str] = [
    "obs_top_category",
    "obs_runner_up",
    "obs_quality_warning",
    "obs_quality_good",
    "obs_gradcam_focus",
    "educational_recommendations",
    "precaution_high_risk",
    "precaution_standard",
    "precaution_abcde",
    "precaution_no_self_diagnose",
    "sbar_situation",
    "sbar_bg_none",
    "sbar_bg_symptoms",
    "sbar_bg_trend",
    "sbar_bg_size",
    "sbar_bg_fitz",
    "sbar_assess_normal",
    "sbar_assess_inconclusive",
    "sbar_assess_lesion",
    "sbar_rec_red_flag",
    "sbar_rec_normal",
    "sbar_rec_routine",
    "sbar_red_flag_prefix",
    "sbar_red_flag_suffix",
    "doctor_questions",
    "warning_normal_skin",
    "warning_inconclusive",
    "warning_non_skin",
    "mode_clinical",
    "mode_dermoscopic",
    "status_normal",
    "status_possible_lesion",
    "status_inconclusive",
    "title_normal_skin",
    "title_inconclusive",
]

SINGLE_BRACE_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")
DOUBLE_BRACE_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_.-]+)\s*\}\}")


def _has_native_script(text: str, lang: str) -> bool:
    if lang == "en":
        return bool(text and text.strip())
    pat = SCRIPT_RANGES[lang]
    return bool(pat.search(text or ""))


def _load_bundle() -> Dict[str, Any]:
    assert TRANSLATIONS_GZ_PATH.exists(), f"Missing translations bundle: {TRANSLATIONS_GZ_PATH}"
    with gzip.open(TRANSLATIONS_GZ_PATH, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def _load_catalog_codes() -> Set[str]:
    assert CATALOG_PATH.exists(), f"Missing catalog: {CATALOG_PATH}"
    with gzip.open(CATALOG_PATH, "rt", encoding="utf-8") as fh:
        data = json.load(fh)
    return {str(c["code"]).lower() for c in data["conditions"]}


def _flatten_json(obj: Any, prefix: str = "") -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            full = f"{prefix}.{k}" if prefix else str(k)
            out.update(_flatten_json(v, full))
    else:
        out[prefix] = obj
    return out


def _assert_text_or_list_has_script(
    value: Any,
    lang: str,
    context: str,
    errors: List[str],
) -> None:
    if isinstance(value, str):
        if not value.strip():
            errors.append(f"{context}: empty string")
        elif lang != "en" and not _has_native_script(value, lang):
            errors.append(f"{context}: missing {lang} script in {value[:70]!r}")
    elif isinstance(value, list):
        if not value:
            errors.append(f"{context}: empty list")
            return
        for idx, item in enumerate(value):
            s = str(item or "")
            if not s.strip():
                errors.append(f"{context}[{idx}]: empty list item")
            elif lang != "en" and not _has_native_script(s, lang):
                errors.append(f"{context}[{idx}]: missing {lang} script in {s[:70]!r}")
    else:
        errors.append(f"{context}: unexpected type {type(value).__name__}")


def _extract_placeholders_from_val(val: Any) -> Set[str]:
    if isinstance(val, str):
        return set(SINGLE_BRACE_RE.findall(val))
    if isinstance(val, list):
        found: Set[str] = set()
        for item in val:
            found.update(SINGLE_BRACE_RE.findall(str(item or "")))
        return found
    return set()


# ---------------------------------------------------------------------------
# 1. 950 Diseases × 14 Languages Bundle Integrity
# ---------------------------------------------------------------------------
def test_bundle_950_diseases_14_languages_integrity():
    size_bytes = TRANSLATIONS_GZ_PATH.stat().st_size
    assert 0 < size_bytes < 5 * 1024 * 1024, (
        f"Translations bundle size {size_bytes / (1024 * 1024):.2f} MB exceeds 5 MB limit"
    )

    bundle = _load_bundle()
    catalog_codes = _load_catalog_codes()
    assert len(catalog_codes) >= 950, f"Expected >=950 catalog codes, got {len(catalog_codes)}"

    missing_langs = [lc for lc in ALL_14_LANGS if lc not in bundle]
    assert not missing_langs, f"Missing languages in bundle: {missing_langs}"

    en_templates = bundle["en"].get("analysis_templates") or {}
    errors: List[str] = []

    for lc in ALL_14_LANGS:
        pack = bundle[lc]
        conds = pack.get("conditions") or {}
        missing_codes = catalog_codes - {str(k).lower() for k in conds.keys()}
        if missing_codes:
            errors.append(f"[{lc}] missing {len(missing_codes)} condition codes (e.g. {sorted(missing_codes)[:5]})")

        # Validate group_profiles
        gps = pack.get("group_profiles") or {}
        missing_groups = [g for g in REQUIRED_GROUP_KEYS if g not in gps]
        if missing_groups:
            errors.append(f"[{lc}] missing group_profiles: {missing_groups}")
        else:
            for g in REQUIRED_GROUP_KEYS:
                gp = gps[g] or {}
                for field in REQUIRED_GROUP_PROFILE_FIELDS:
                    if field not in gp:
                        errors.append(f"[{lc}] group_profiles[{g}] missing field {field}")
                    else:
                        _assert_text_or_list_has_script(
                            gp[field], lc, f"[{lc}] group_profiles.{g}.{field}", errors
                        )

        # Validate analysis_templates
        tpls = pack.get("analysis_templates") or {}
        missing_tpls = [k for k in REQUIRED_TEMPLATE_KEYS if k not in tpls]
        if missing_tpls:
            errors.append(f"[{lc}] missing analysis_templates keys: {missing_tpls}")
        else:
            for k in REQUIRED_TEMPLATE_KEYS:
                _assert_text_or_list_has_script(
                    tpls[k], lc, f"[{lc}] analysis_templates.{k}", errors
                )
                if lc != "en" and k in en_templates:
                    en_ph = _extract_placeholders_from_val(en_templates[k])
                    lc_ph = _extract_placeholders_from_val(tpls[k])
                    if en_ph != lc_ph:
                        errors.append(
                            f"[{lc}] analysis_templates.{k} placeholder mismatch: expected {sorted(en_ph)}, got {sorted(lc_ph)}"
                        )
                    if isinstance(en_templates[k], list) and isinstance(tpls[k], list):
                        if len(en_templates[k]) != len(tpls[k]):
                            errors.append(
                                f"[{lc}] analysis_templates.{k} list length mismatch: expected {len(en_templates[k])}, got {len(tpls[k])}"
                            )

        # Validate ui.offline_assess_title references 950 (not stale 65)
        ui_map = pack.get("ui") or {}
        offline_title = str(ui_map.get("offline_assess_title") or "")
        if not offline_title.strip():
            errors.append(f"[{lc}] ui.offline_assess_title is empty")
        else:
            if "950" not in offline_title:
                errors.append(f"[{lc}] ui.offline_assess_title missing '950': {offline_title!r}")
            if any(stale in offline_title for stale in ("65", "६५", "৬৫", "୬୫")):
                errors.append(f"[{lc}] ui.offline_assess_title contains stale '65': {offline_title!r}")
            if lc != "en" and not _has_native_script(offline_title, lc):
                errors.append(f"[{lc}] ui.offline_assess_title missing {lc} script: {offline_title!r}")

        # Validate all 950 conditions (simple_name + description)
        lc_cond_errors = 0
        for code in sorted(catalog_codes):
            entry = conds.get(code)
            if not isinstance(entry, dict):
                if lc_cond_errors < 5:
                    errors.append(f"[{lc}] condition {code} missing or not dict")
                lc_cond_errors += 1
                continue
            for field in ("simple_name", "description"):
                val = str(entry.get(field) or "")
                if not val.strip():
                    if lc_cond_errors < 5:
                        errors.append(f"[{lc}] conditions.{code}.{field} is empty")
                    lc_cond_errors += 1
                elif lc != "en" and not _has_native_script(val, lc):
                    if lc_cond_errors < 5:
                        errors.append(
                            f"[{lc}] conditions.{code}.{field} missing {lc} script: {val[:60]!r}"
                        )
                    lc_cond_errors += 1
        if lc_cond_errors > 5:
            errors.append(f"[{lc}] ... ({lc_cond_errors - 5} more condition errors omitted)")

    assert not errors, f"Bundle integrity failures ({len(errors)}):\n" + "\n".join(errors[:40])


# ---------------------------------------------------------------------------
# 2. 14 Frontend Locale JSON Parity
# ---------------------------------------------------------------------------
def test_frontend_14_locale_json_parity():
    en_path = LOCALES_DIR / "en.json"
    assert en_path.exists(), f"Missing {en_path}"
    en_flat = _flatten_json(json.loads(en_path.read_text(encoding="utf-8")))
    en_keys = set(en_flat.keys())

    required_sweep_keys = (
        "home.statClinicalGuides",
        "home.bentoDualTitle",
        "home.bentoChittiDesc",
        "install.bannerTitle",
        "nav.privacyPolicy",
        "knowledge.verifiedMedicalSource",
        "assistant.liveWebActive",
    )

    errors: List[str] = []
    missing_req_en = [k for k in required_sweep_keys if k not in en_keys]
    if missing_req_en:
        errors.append(f"[en] missing required sweep keys: {missing_req_en}")

    for lc in ALL_14_LANGS:
        p = LOCALES_DIR / f"{lc}.json"
        if not p.exists():
            errors.append(f"[{lc}] missing locale file {p.name}")
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        lc_flat = _flatten_json(data)
        lc_keys = set(lc_flat.keys())

        missing_req = [k for k in required_sweep_keys if k not in lc_keys]
        if missing_req:
            errors.append(f"[{lc}] missing required sweep keys: {missing_req}")

        # Stale count & mixed-English leak checks across all 14 locales
        for stale_key in ("home.heroBadgeScreening", "home.bentoChittiDesc"):
            sval = str(lc_flat.get(stale_key) or "")
            if re.search(r"(?<!\d)100(?!\d)", sval):
                errors.append(f"[{lc}] {stale_key} contains stale '100': {sval!r}")

        if lc == "en":
            continue

        view_mono = str(lc_flat.get("knowledge.viewMonograph") or "")
        if "monograph" in view_mono.lower():
            errors.append(f"[{lc}] knowledge.viewMonograph leaks English 'Monograph': {view_mono!r}")

        missing = sorted(en_keys - lc_keys)
        extra = sorted(lc_keys - en_keys)
        if missing:
            errors.append(f"[{lc}] missing {len(missing)} keys: {missing[:10]}")
        if extra:
            errors.append(f"[{lc}] has {len(extra)} extra keys not in en.json: {extra[:10]}")

        script_checked = 0
        script_matched = 0
        for k in sorted(en_keys & lc_keys):
            ev = en_flat[k]
            lv = lc_flat[k]
            if isinstance(ev, str) and isinstance(lv, str):
                en_ph = set(DOUBLE_BRACE_RE.findall(ev))
                lc_ph = set(DOUBLE_BRACE_RE.findall(lv))
                if en_ph != lc_ph:
                    errors.append(
                        f"[{lc}] {k} placeholder mismatch: expected {sorted(en_ph)}, got {sorted(lc_ph)}"
                    )
                if not lv.strip() and ev.strip():
                    errors.append(f"[{lc}] {k} is empty string")
                # Count native script presence across non-trivial prose values
                stripped = DOUBLE_BRACE_RE.sub("", ev).strip()
                if len(re.findall(r"[A-Za-z]{3,}", stripped)) >= 2 and not stripped.startswith(("http://", "https://")):
                    script_checked += 1
                    if _has_native_script(lv, lc):
                        script_matched += 1
        if script_checked > 0 and (script_matched / script_checked) < 0.90:
            errors.append(
                f"[{lc}] low native-script coverage in locale prose: {script_matched}/{script_checked}"
            )

    assert not errors, f"Frontend locale parity failures ({len(errors)}):\n" + "\n".join(errors[:40])


# ---------------------------------------------------------------------------
# 3. Full 14-Language Analyze Serialization (Core + Expanded Catalog)
# ---------------------------------------------------------------------------
def _make_record(code: str, runner_up: str, mode: str = "clinical", status: str = "POSSIBLE LESION") -> AnalysisRecord:
    model_ver = "efficientnet_b0_clinical_50plus_v2.0" if mode == "clinical" else "efficientnet_b0_ham10000_v1.0"
    meta = {
        "prediction_status": status,
        "warning_message": "",
        "ai_summary_lang": "en",
        "clinical_intake": {
            "body_region": "forearm",
            "duration": "2 weeks",
            "symptoms": ["itchy"],
            "trend": "spreading",
        },
        "quality_assessment": {
            "status": "good",
            "warnings": [],
            "metrics": {"width": 640, "height": 640, "sharpness_laplacian_var": 180.5, "brightness_mean": 135.2},
        },
        "screening_assessment": {
            "status": status,
            "normal_probability": 0.05,
            "lesion_probability": 0.92,
            "unrelated_probability": 0.03,
        },
        "ood_assessment": {"is_unrelated_non_skin": False, "ood_score": 0.05},
    }
    rec = AnalysisRecord(
        id=99901,
        user_id=1,
        image_path="",
        gradcam_path=None,
        original_filename=f"{code}.jpg",
        predicted_category=code,
        confidence_score=0.84,
        analysis_date=datetime.now(timezone.utc),
        model_version=model_ver,
        image_quality_status="good",
        quality_details_json=json.dumps(meta),
        unsuitable_flag=0,
    )
    rec.prediction_details = [
        PredictionDetail(analysis_id=99901, category=code, probability=0.84),
        PredictionDetail(analysis_id=99901, category=runner_up, probability=0.11),
        PredictionDetail(analysis_id=99901, category="psoriasis" if code != "psoriasis" else "eczema", probability=0.05),
    ]
    return rec


@pytest.mark.parametrize(
    "code,runner_up",
    [
        ("eczema", "psoriasis"),              # Core clinical class
        ("erythema_nodosum", "cellulitis"),   # Core / reference class
        ("pemphigus_vulgaris", "eczema"),     # Expanded catalog (tier=="catalog")
    ],
)
def test_serialize_analysis_record_all_14_languages(code: str, runner_up: str):
    if hasattr(condition_translations, "reload_translations_bundle"):
        condition_translations.reload_translations_bundle()

    rec = _make_record(code, runner_up)
    errors: List[str] = []

    str_fields = ("predicted_category_name", "description", "triage_note")
    list_fields = (
        "possible_causes",
        "diagnostic_methods_used_by_doctors",
        "differential_diagnoses",
        "general_observations",
        "educational_recommendations",
        "precautions",
        "doctor_questions",
    )

    for lc in ALL_14_LANGS:
        payload = serialize_analysis_record(rec, lang=lc)
        assert payload["predicted_category"] == code

        for field in str_fields:
            val = str(payload.get(field) or "")
            if not val.strip():
                errors.append(f"[{code}][{lc}] {field} is empty")
            elif lc != "en" and not _has_native_script(val, lc):
                errors.append(f"[{code}][{lc}] {field} missing {lc} script: {val[:70]!r}")

        for field in list_fields:
            vals = payload.get(field) or []
            if not isinstance(vals, list) or not vals:
                errors.append(f"[{code}][{lc}] {field} is empty list")
                continue
            for idx, item in enumerate(vals):
                s = str(item or "")
                if not s.strip():
                    errors.append(f"[{code}][{lc}] {field}[{idx}] is empty")
                elif lc != "en" and not _has_native_script(s, lc):
                    errors.append(f"[{code}][{lc}] {field}[{idx}] missing {lc} script: {s[:70]!r}")

        sbar = payload.get("sbar_summary") or {}
        for sk in ("situation", "background", "assessment", "recommendation"):
            sv = str(sbar.get(sk) or "")
            if not sv.strip():
                errors.append(f"[{code}][{lc}] sbar_summary.{sk} is empty")
            elif lc != "en" and not _has_native_script(sv, lc):
                errors.append(f"[{code}][{lc}] sbar_summary.{sk} missing {lc} script: {sv[:70]!r}")

    assert not errors, (
        f"14-language serialization leaks for {code} ({len(errors)}):\n" + "\n".join(errors[:35])
    )


@pytest.mark.parametrize(
    "code,status,is_non_skin",
    [
        ("normal_skin", "NORMAL", False),
        ("inconclusive", "INCONCLUSIVE", False),
        ("inconclusive", "INCONCLUSIVE", True),
    ],
)
def test_serialize_analysis_record_status_titles_all_14_languages(
    code: str, status: str, is_non_skin: bool
):
    if hasattr(condition_translations, "reload_translations_bundle"):
        condition_translations.reload_translations_bundle()

    meta = {
        "prediction_status": status,
        "warning_message": "",
        "ai_summary_lang": "en",
        "clinical_intake": {},
        "quality_assessment": {
            "status": "good",
            "warnings": [],
            "metrics": {"width": 640, "height": 640, "sharpness_laplacian_var": 180.5, "brightness_mean": 135.2},
        },
        "screening_assessment": {
            "status": status,
            "normal_probability": 0.91 if status == "NORMAL" else 0.12,
            "lesion_probability": 0.05 if status == "NORMAL" else 0.25,
            "unrelated_probability": 0.04 if status == "NORMAL" else (0.93 if is_non_skin else 0.15),
        },
        "ood_assessment": {"is_unrelated_non_skin": is_non_skin, "ood_score": 0.93 if is_non_skin else 0.15},
    }
    rec = AnalysisRecord(
        id=99902,
        user_id=1,
        image_path="",
        gradcam_path=None,
        original_filename=f"{code}.jpg",
        predicted_category=code,
        confidence_score=0.91 if status == "NORMAL" else 0.45,
        analysis_date=datetime.now(timezone.utc),
        model_version="efficientnet_b0_clinical_50plus_v2.0",
        image_quality_status="good",
        quality_details_json=json.dumps(meta),
        unsuitable_flag=1 if is_non_skin else 0,
    )
    rec.prediction_details = [
        PredictionDetail(analysis_id=99902, category=code, probability=0.91 if status == "NORMAL" else 0.45),
    ]

    errors: List[str] = []
    for lc in ALL_14_LANGS:
        payload = serialize_analysis_record(rec, lang=lc)
        cat_name = str(payload.get("predicted_category_name") or "")
        if not cat_name.strip():
            errors.append(f"[{code}/{status}/nonskin={is_non_skin}][{lc}] predicted_category_name is empty")
        elif lc != "en" and not _has_native_script(cat_name, lc):
            errors.append(
                f"[{code}/{status}/nonskin={is_non_skin}][{lc}] predicted_category_name missing {lc} script: {cat_name!r}"
            )

    assert not errors, (
        f"Status title localization leaks for {code}/{status} ({len(errors)}):\n" + "\n".join(errors)
    )


def _strip_js_comments(source: str) -> str:
    # Strip JSX block comments {/* ... */}, multi-line /* ... */, and single-line // ...
    no_block = re.sub(r"\{/\*[\s\S]*?\*/\}", "", source)
    no_block = re.sub(r"/\*[\s\S]*?\*/", "", no_block)
    no_line = re.sub(r"(?<!:)//.*$", "", no_block, flags=re.MULTILINE)
    return no_line


def test_frontend_no_hardcoded_english_and_sw_v5():
    frontend_dir = PROJECT_ROOT / "frontend"
    files_to_check = [
        frontend_dir / "src" / "pages" / "HomePage.jsx",
        frontend_dir / "src" / "components" / "HomeIllustrations.jsx",
        frontend_dir / "src" / "components" / "AppInstallBanner.jsx",
        frontend_dir / "src" / "components" / "Layout.jsx",
        frontend_dir / "src" / "pages" / "KnowledgePage.tsx",
    ]
    forbidden_strings = (
        "Clinical Guides",
        "Designed for clear, private skin checks",
        "Download DermaScan App",
        "Privacy Policy",
        "Cultural-Marking Guard Active",
        "Stored Raw Photos",
        "Screening Overview",
    )

    errors: List[str] = []
    for path in files_to_check:
        assert path.exists(), f"Missing frontend file: {path}"
        cleaned = _strip_js_comments(path.read_text(encoding="utf-8"))
        for needle in forbidden_strings:
            if needle in cleaned:
                errors.append(f"{path.name} still contains hardcoded string {needle!r}")

    sw_path = frontend_dir / "public" / "sw.js"
    assert sw_path.exists(), f"Missing service worker: {sw_path}"
    sw_text = sw_path.read_text(encoding="utf-8")
    assert "dermascan-offline-v5" in sw_text, "frontend/public/sw.js must use 'dermascan-offline-v5'"

    assert not errors, "Frontend hardcoded English leaks:\n" + "\n".join(errors)


# ---------------------------------------------------------------------------
# 4. 14-Language /api/diseases & Native-Script Search
# ---------------------------------------------------------------------------
def test_diseases_api_14lang_and_native_script_search():
    if hasattr(condition_translations, "reload_translations_bundle"):
        condition_translations.reload_translations_bundle()

    bundle = _load_bundle()
    # Extract a real Tamil simple_name token for native-script search
    ta_target_code = "psoriasis"
    ta_simple = str(bundle["ta"]["conditions"][ta_target_code]["simple_name"])
    ta_tokens = [tok.strip("()[].,;:'\"") for tok in ta_simple.split() if _has_native_script(tok, "ta")]
    assert ta_tokens, f"No Tamil token found in {ta_simple!r}"
    ta_query = max(ta_tokens, key=len)

    with TestClient(app) as tc:
        # Tamil list
        r_ta = tc.get("/api/diseases?lang=ta&limit=10")
        assert r_ta.status_code == 200, r_ta.text
        ta_body = r_ta.json()
        ta_items = ta_body.get("items") or []
        assert len(ta_items) == 10
        for item in ta_items:
            name_val = str(item.get("simple_name") or item.get("name") or "")
            desc_val = str(item.get("description") or "")
            assert _has_native_script(name_val, "ta"), f"Missing Tamil script in name: {name_val!r} ({item.get('code')})"
            assert _has_native_script(desc_val, "ta"), f"Missing Tamil script in desc: {desc_val!r} ({item.get('code')})"

        # Hindi detail (erythema_nodosum)
        r_hi = tc.get("/api/diseases/erythema_nodosum?lang=hi&auto_refresh=false")
        assert r_hi.status_code == 200, r_hi.text
        hi_body = r_hi.json()
        assert _has_native_script(str(hi_body.get("simple_name") or hi_body.get("name") or ""), "hi")
        assert _has_native_script(str(hi_body.get("description") or ""), "hi")

        # Urdu detail (pemphigus_vulgaris — expanded catalog)
        r_ur = tc.get("/api/diseases/pemphigus_vulgaris?lang=ur&auto_refresh=false")
        assert r_ur.status_code == 200, r_ur.text
        ur_body = r_ur.json()
        assert _has_native_script(str(ur_body.get("simple_name") or ur_body.get("name") or ""), "ur")
        assert _has_native_script(str(ur_body.get("description") or ""), "ur")

        # Kashmiri detail (lichen_sclerosus — expanded catalog)
        r_ks = tc.get("/api/diseases/lichen_sclerosus?lang=ks&auto_refresh=false")
        assert r_ks.status_code == 200, r_ks.text
        ks_body = r_ks.json()
        assert _has_native_script(str(ks_body.get("simple_name") or ks_body.get("name") or ""), "ks")
        assert _has_native_script(str(ks_body.get("description") or ""), "ks")

        # Native-script search in Tamil
        r_search = tc.get("/api/diseases", params={"q": ta_query, "lang": "ta", "limit": 20})
        assert r_search.status_code == 200, r_search.text
        s_body = r_search.json()
        assert s_body.get("total", 0) >= 1, f"Native Tamil search {ta_query!r} returned 0 results"
        s_codes = {item.get("code") for item in (s_body.get("items") or [])}
        assert ta_target_code in s_codes, (
            f"Expected {ta_target_code!r} in Tamil search results for {ta_query!r}, got {sorted(s_codes)}"
        )


# ---------------------------------------------------------------------------
# 5. Local PyTorch Model Fixture Accuracy Sanity
# ---------------------------------------------------------------------------
def test_local_predictor_fixture_accuracy_sanity():
    with TestClient(app):
        predictor = getattr(app.state, "predictor", None)
        if predictor is None:
            predictor = DermaScanPredictor(BACKEND_DIR / "saved_model", lazy=False)

        # Normal skin -> NORMAL
        res_norm = predictor.predict(FIXTURES_DIR / "sample_normal_skin.jpg", mode="clinical")
        assert res_norm["prediction_status"] == "NORMAL", (
            f"sample_normal_skin.jpg expected NORMAL, got {res_norm['prediction_status']} ({res_norm.get('predicted_category')})"
        )

        # Unrelated non-skin -> INCONCLUSIVE & non-skin flagged
        res_unrel = predictor.predict(FIXTURES_DIR / "sample_unrelated.jpg", mode="clinical")
        ood = res_unrel.get("ood_assessment") or {}
        assert res_unrel["prediction_status"] == "INCONCLUSIVE", (
            f"sample_unrelated.jpg expected INCONCLUSIVE, got {res_unrel['prediction_status']}"
        )
        assert ood.get("is_unrelated_non_skin") is True, f"sample_unrelated.jpg not flagged non-skin: {ood}"

        # Lesion fixtures -> POSSIBLE LESION (not missed as NORMAL!)
        for fname in ("sample_lesion_bkl.jpg", "sample_lesion_vasc.jpg"):
            res_les = predictor.predict(FIXTURES_DIR / fname, mode="dermoscopic")
            assert res_les["prediction_status"] == "POSSIBLE LESION", (
                f"{fname} expected POSSIBLE LESION, got {res_les['prediction_status']} ({res_les.get('predicted_category')})"
            )
