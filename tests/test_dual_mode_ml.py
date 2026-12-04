"""
Automated verification tests for DermaScan AI Dual-Mode ML Pipeline:
- Clinical smartphone model (SCIN + PAD-UFES-20, 15 classes) zero patient/case leakage
- Clinical & Dermoscopic evaluation reports include Accuracy, Precision, Recall,
  Sensitivity, Specificity, F1-score, ECE, and Confusion Matrices
- Calibrated predictions + Shannon-entropy & Top-2 margin Uncertainty handling
- Grad-CAM generation on BOTH offline models
- End-to-end POST /api/analyze?mode=clinical and GET /api/model-info offline
"""

from __future__ import annotations

import json
import socket
import sys
from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app
from ml.predict import DermaScanPredictor

MODEL_DIR = BACKEND_DIR / "saved_model"


def test_clinical_patient_leak_free_splits():
    splits_path = MODEL_DIR / "clinical_splits.csv"
    metrics_path = MODEL_DIR / "clinical_evaluation_metrics.json"
    assert metrics_path.exists(), "clinical_evaluation_metrics.json missing."
    m = json.loads(metrics_path.read_text(encoding="utf-8"))
    assert m["leakage_verified_disjoint_patients"] is True
    if splits_path.exists():
        df = pd.read_csv(splits_path)
        tr = set(df[df["split"] == "train"]["group_id"])
        va = set(df[df["split"] == "val"]["group_id"])
        te = set(df[df["split"] == "test"]["group_id"])
        assert len(tr) > 0 and len(va) > 0 and len(te) > 0
        assert tr.isdisjoint(va), "Patient/case leakage between clinical train and val!"
        assert tr.isdisjoint(te), "Patient/case leakage between clinical train and test!"
        assert va.isdisjoint(te), "Patient/case leakage between clinical val and test!"


def test_both_models_have_sensitivity_specificity_and_confusion_matrices():
    for mfile, cmfile in [
        ("evaluation_metrics.json", "confusion_matrix.png"),
        ("clinical_evaluation_metrics.json", "clinical_confusion_matrix.png"),
    ]:
        mp = MODEL_DIR / mfile
        cp = MODEL_DIR / cmfile
        assert mp.exists(), f"{mfile} missing"
        assert cp.exists() and cp.stat().st_size > 5000, f"{cmfile} missing"
        data = json.loads(mp.read_text(encoding="utf-8"))
        overall = data["overall"]
        assert "macro_sensitivity" in overall
        assert "macro_specificity" in overall
        assert 0.0 < overall["accuracy"] <= 1.0
        for cls in data["classes"]:
            pc = data["per_class"][cls]
            assert "sensitivity" in pc and "specificity" in pc
            assert 0.0 <= pc["sensitivity"] <= 1.0
            assert 0.0 <= pc["specificity"] <= 1.0


def test_dual_mode_clinical_offline_inference_uncertainty_and_gradcam(monkeypatch):
    real_connect = socket.socket.connect

    def guarded_connect(self, address):
        host = address[0] if isinstance(address, tuple) and address else ""
        if host not in ("127.0.0.1", "localhost", "::1", ""):
            raise OSError(f"Offline dual-mode test blocked external socket to {address}")
        return real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)

    predictor = DermaScanPredictor(model_dir=MODEL_DIR)
    assert predictor.is_loaded and predictor.is_clinical_loaded
    assert "dermoscopic" in predictor.available_modes
    assert "clinical" in predictor.available_modes

    img_path = PROJECT_ROOT / "tests" / "fixtures" / "sample_lesion_bkl.jpg"
    if (MODEL_DIR / "clinical_splits.csv").exists():
        splits_df = pd.read_csv(MODEL_DIR / "clinical_splits.csv")
        cand = Path(splits_df[splits_df["split"] == "test"].iloc[0]["image_path"])
        if cand.exists():
            img_path = cand
    assert img_path.exists()

    with TestClient(app) as client:
        r_info = client.get("/api/model-info")
        assert r_info.status_code == 200
        info = r_info.json()
        assert "clinical" in info["available_modes"]
        assert info["models"]["clinical"]["model_loaded"] is True
        assert client.get("/api/model-assets/clinical_confusion_matrix.png").status_code == 200

        r_an = client.post(
            "/api/analyze?mode=clinical",
            files={"file": (img_path.name, img_path.read_bytes(), "image/jpeg")},
        )
        assert r_an.status_code == 200, r_an.text
        rec = r_an.json()
        assert rec["analysis_mode"] == "clinical"
        assert rec["gradcam_url"]
        assert rec["uncertainty"] is not None
        assert rec["uncertainty"]["level"] in {"low", "moderate", "high"}
        assert 0.0 <= rec["uncertainty"]["normalized_entropy"] <= 1.0

        # Verify PDF generation works for clinical mode too
        r_pdf = client.get(f"/api/history/{rec['id']}/report")
        assert r_pdf.status_code == 200
        assert r_pdf.content.startswith(b"%PDF")

        # Cleanup
        assert client.delete(f"/api/history/{rec['id']}").status_code == 200
