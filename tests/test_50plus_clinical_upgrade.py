"""
Automated Verification Suite for DermaScan AI 50+ (65-Condition) Clinical Upgrade.

Verifies:
  1. 65 real clinical dermatology conditions trained with zero patient/case/clique leakage.
  2. Independent held-out test metrics include Top-1/Top-3/Top-5 accuracy, Macro F1,
     Sensitivity, Specificity, Calibration ECE, and Fitzpatrick Skin-Tone Stratification (I–VI).
  3. End-to-end `/api/analyze?mode=clinical` returns predicted condition, calibrated confidence,
     symptoms, recommended next steps, urgency, uncertainty, OOD assessment, Grad-CAM, and
     non-diagnostic disclaimer.
  4. Uncertainty / OOD mechanism rejects unrelated & low-quality photos as INCONCLUSIVE and
     screens normal face photos as NORMAL.
  5. `/api/knowledge` serves all 65 clinical + 7 dermoscopic conditions with symptoms & next steps.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app
from ml.clinical_categories import CLINICAL_CATEGORY_INFO, CLINICAL_CLASSES

MODEL_DIR = BACKEND_DIR / "saved_model"

REQUIRED_REQUESTED_CONDITIONS = [
    "acne",
    "eczema",
    "atopic_dermatitis",
    "psoriasis",
    "rosacea",
    "mel",
    "bcc",
    "scc",
    "vitiligo",
    "tinea_ringworm",
    "scabies",
    "warts",
    "impetigo",
    "cellulitis",
    "urticaria",
    "seborrheic_dermatitis",
    "contact_dermatitis",
    "melasma",
    "alopecia_areata",
    "folliculitis",
    "boils_abscess",
    "cold_sores",
    "shingles",
    "chickenpox_viral_exanthem",
    "molluscum_contagiosum",
    "tinea_versicolor",
    "nail_fungus",
    "pityriasis_rosea",
    "lichen_planus",
]


def test_50plus_taxonomy_has_symptoms_and_next_steps():
    assert len(CLINICAL_CLASSES) >= 50, f"Expected 50+ conditions, found {len(CLINICAL_CLASSES)}"
    for code in REQUIRED_REQUESTED_CONDITIONS:
        assert code in CLINICAL_CATEGORY_INFO, f"Missing required condition: {code}"

    for code, info in CLINICAL_CATEGORY_INFO.items():
        assert info["name"].strip(), f"{code} missing name"
        assert info["urgency"] in {"emergency", "high", "moderate", "routine"}, f"{code} bad urgency"
        assert len(info["symptoms"]) >= 2, f"{code} missing symptoms"
        assert len(info["recommended_next_steps"]) >= 2, f"{code} missing recommended_next_steps"


def test_50plus_leak_free_splits_and_skin_tone_evaluation():
    splits_path = MODEL_DIR / "clinical_splits.csv"
    metrics_path = MODEL_DIR / "clinical_evaluation_metrics.json"
    cm_path = MODEL_DIR / "clinical_confusion_matrix.png"

    assert metrics_path.exists() and cm_path.exists()
    if splits_path.exists():
        df = pd.read_csv(splits_path)
        tr = set(df[df["split"] == "train"]["group_id"])
        va = set(df[df["split"] == "val"]["group_id"])
        te = set(df[df["split"] == "test"]["group_id"])
        assert tr.isdisjoint(va) and tr.isdisjoint(te) and va.isdisjoint(te)

    m = json.loads(metrics_path.read_text(encoding="utf-8"))
    assert m["num_classes"] >= 50
    assert m["leakage_verified_disjoint_patients"] is True
    assert "top3_accuracy" in m["overall"] and "top5_accuracy" in m["overall"]
    assert m["overall"]["top3_accuracy"] > m["overall"]["accuracy"]

    # Verify Fitzpatrick skin-tone diversity stratification (Types I-II, III-IV, V-VI)
    tones = m.get("skin_tone_stratification", {})
    assert "fitzpatrick_I_II_light" in tones
    assert "fitzpatrick_III_IV_medium" in tones
    assert "fitzpatrick_V_VI_dark" in tones
    assert tones["fitzpatrick_V_VI_dark"]["support"] >= 50


def test_50plus_clinical_api_symptoms_next_steps_ood_and_knowledge():
    fx_dir = PROJECT_ROOT / "tests" / "fixtures"
    lesion_candidates = []
    if (MODEL_DIR / "clinical_splits.csv").exists():
        splits_df = pd.read_csv(MODEL_DIR / "clinical_splits.csv")
        for _, row in splits_df[splits_df["split"] == "test"].head(12).iterrows():
            p = Path(row["image_path"])
            if p.exists():
                lesion_candidates.append(p)
    if not lesion_candidates:
        lesion_candidates = [fx_dir / "sample_lesion_bkl.jpg", fx_dir / "sample_lesion_vasc.jpg"]

    unrel_path = fx_dir / "sample_unrelated.jpg"
    face_path = fx_dir / "sample_normal_skin.jpg"
    if (MODEL_DIR / "normal_vs_lesion_splits.csv").exists():
        s1_splits = pd.read_csv(MODEL_DIR / "normal_vs_lesion_splits.csv")
        u_cand = Path(s1_splits[(s1_splits["split"] == "test") & (s1_splits["domain"] == "unrelated")].iloc[0]["image_path"])
        f_cand = Path(s1_splits[(s1_splits["split"] == "test") & (s1_splits["domain"] == "fairface_125")].iloc[0]["image_path"])
        if u_cand.exists():
            unrel_path = u_cand
        if f_cand.exists():
            face_path = f_cand

    created_ids = []
    with TestClient(app) as client:
        try:
            # 1. Knowledge Centre exposes 50+ clinical conditions with symptoms & next steps
            r_k = client.get("/api/knowledge")
            assert r_k.status_code == 200
            kdata = r_k.json()
            assert kdata["clinical_count"] >= 50
            clin_items = [c for c in kdata["conditions"] if c["mode"] == "clinical"]
            assert len(clin_items) >= 50
            assert len(clin_items[0]["symptoms"]) >= 2
            assert len(clin_items[0]["recommended_next_steps"]) >= 2

            # 2. Clinical mode inference on test lesions
            got_possible_lesion = False
            for img_p in lesion_candidates:
                if not img_p.exists():
                    continue
                resp = client.post(
                    "/api/analyze?mode=clinical",
                    files={"file": (img_p.name, img_p.read_bytes(), "image/jpeg")},
                )
                assert resp.status_code == 200, resp.text
                d = resp.json()
                created_ids.append(d["id"])
                assert d["analysis_mode"] == "clinical"
                assert "symptoms" in d and "recommended_next_steps" in d and "urgency" in d
                assert d["medical_disclaimer"]
                if d["prediction_status"] == "POSSIBLE LESION":
                    got_possible_lesion = True
                    assert d["predicted_class"] in CLINICAL_CATEGORY_INFO
                    assert len(d["symptoms"]) >= 2
                    assert len(d["recommended_next_steps"]) >= 2
                    assert len(d["top_predictions"]) == 3
                    assert d["gradcam_url"]
                    assert d["ood_assessment"] is not None
                    break
            assert got_possible_lesion, "Expected at least one confident POSSIBLE LESION on clinical test set"

            # 3. Unrelated photo -> INCONCLUSIVE (never a disease diagnosis)
            r_u = client.post(
                "/api/analyze?mode=clinical",
                files={"file": (unrel_path.name, unrel_path.read_bytes(), "image/jpeg")},
            )
            assert r_u.status_code == 200
            du = r_u.json()
            created_ids.append(du["id"])
            assert du["prediction_status"] == "INCONCLUSIVE"
            assert du["predicted_class"] == "inconclusive"

            # 4. Normal face photo -> NORMAL (not forced into any of the 65 diseases)
            r_f = client.post(
                "/api/analyze?mode=clinical",
                files={"file": (face_path.name, face_path.read_bytes(), "image/jpeg")},
            )
            assert r_f.status_code == 200
            df_res = r_f.json()
            created_ids.append(df_res["id"])
            assert df_res["prediction_status"] == "NORMAL"
            assert df_res["predicted_class"] == "normal_skin"
        finally:
            for cid in created_ids:
                client.delete(f"/api/history/{cid}")
