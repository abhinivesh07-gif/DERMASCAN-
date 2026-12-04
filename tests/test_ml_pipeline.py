"""
Automated unit & integration tests for the DermaScan AI ML & CV pipeline:
- Real trained EfficientNet-B0 model loading (100% offline, no internet)
- Image preprocessing & normalization
- OpenCV image quality warnings (blurry, dark, low-res, good images)
- Genuine prediction output on real HAM10000 test images (no dummy data)
- Grad-CAM heatmap generation
- Zero lesion-ID data leakage verification on splits.csv
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image, ImageFilter
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from ml.categories import HAM10000_CLASSES
from ml.predict import DermaScanPredictor
from ml.preprocess import InvalidImageError, assess_image_quality, load_and_validate_image, preprocess_for_model

MODEL_DIR = BACKEND_DIR / "saved_model"
DATA_DIR = PROJECT_ROOT / "data" / "ham10000"


def test_leak_free_lesion_splits():
    splits_path = MODEL_DIR / "splits.csv"
    metrics_path = MODEL_DIR / "evaluation_metrics.json"
    assert metrics_path.exists(), "evaluation_metrics.json missing."
    m = json.loads(metrics_path.read_text(encoding="utf-8"))
    assert m["leakage_verified_disjoint_lesions"] is True
    if splits_path.exists():
        df = pd.read_csv(splits_path)
        train_l = set(df[df["split"] == "train"]["lesion_id"])
        val_l = set(df[df["split"] == "val"]["lesion_id"])
        test_l = set(df[df["split"] == "test"]["lesion_id"])
        assert len(train_l) > 0 and len(val_l) > 0 and len(test_l) > 0
        assert train_l.isdisjoint(val_l), "Lesion leakage between train and val!"
        assert train_l.isdisjoint(test_l), "Lesion leakage between train and test!"
        assert val_l.isdisjoint(test_l), "Lesion leakage between val and test!"


def test_evaluation_metrics_exist_and_valid():
    metrics_path = MODEL_DIR / "evaluation_metrics.json"
    cm_path = MODEL_DIR / "confusion_matrix.png"
    assert metrics_path.exists(), "evaluation_metrics.json missing."
    assert cm_path.exists(), "confusion_matrix.png missing."

    data = json.loads(metrics_path.read_text(encoding="utf-8"))
    assert data["leakage_verified_disjoint_lesions"] is True
    assert data["classes"] == HAM10000_CLASSES
    assert 0.0 < data["overall"]["accuracy"] <= 1.0
    assert 0.0 < data["overall"]["macro_f1"] <= 1.0
    assert len(data["confusion_matrix"]) == 7
    assert all(len(row) == 7 for row in data["confusion_matrix"])


def test_image_quality_warnings_blurry_dark_lowres():
    # 1. Severely dark image
    dark_img = Image.fromarray(np.full((256, 256, 3), 10, dtype=np.uint8))
    q_dark = assess_image_quality(dark_img)
    assert q_dark["status"] == "unsuitable"
    assert q_dark["is_suitable"] is False
    assert any("dark" in w.lower() for w in q_dark["warnings"])

    # 2. Heavily blurred / flat image
    grad = np.tile(np.linspace(90, 140, 256, dtype=np.uint8), (256, 1))
    blurry_img = Image.fromarray(np.stack([grad, grad, grad], axis=-1)).filter(
        ImageFilter.GaussianBlur(radius=12)
    )
    q_blur = assess_image_quality(blurry_img)
    assert q_blur["status"] in {"warning", "unsuitable"}
    assert any("blur" in w.lower() for w in q_blur["warnings"])

    # 3. Critically low resolution image
    tiny_img = Image.fromarray(np.random.randint(60, 180, (40, 40, 3), dtype=np.uint8))
    q_tiny = assess_image_quality(tiny_img)
    assert q_tiny["status"] == "unsuitable"
    assert any("resolution" in w.lower() for w in q_tiny["warnings"])


def test_invalid_image_rejected():
    with pytest.raises(InvalidImageError):
        load_and_validate_image(b"this is definitely not an image file")


def test_real_model_inference_and_gradcam(tmp_path):
    predictor = DermaScanPredictor(model_dir=MODEL_DIR)
    assert predictor.is_loaded, "Trained EfficientNet-B0 checkpoint failed to load."

    # Pick a genuine HAM10000 test image (or committed fixture when raw datasets are pruned)
    img_path = PROJECT_ROOT / "tests" / "fixtures" / "sample_lesion_bkl.jpg"
    if (MODEL_DIR / "splits.csv").exists():
        splits_df = pd.read_csv(MODEL_DIR / "splits.csv")
        test_row = splits_df[splits_df["split"] == "test"].iloc[0]
        cand = DATA_DIR / "images" / f"{test_row['image_id']}.jpg"
        if cand.exists():
            img_path = cand
    assert img_path.exists()

    # Check preprocessing tensor shape
    pil_img = load_and_validate_image(img_path)
    tensor, resized_rgb = preprocess_for_model(pil_img)
    assert tuple(tensor.shape) == (1, 3, 224, 224)
    assert resized_rgb.shape == (224, 224, 3)

    # Run real prediction + Grad-CAM
    gradcam_out = tmp_path / "gradcam_test.png"
    res = predictor.predict(img_path, gradcam_output_path=gradcam_out)

    assert res["predicted_category"] in HAM10000_CLASSES
    assert 0.0 < res["confidence_score"] <= 1.0
    assert len(res["top_predictions"]) == 3
    assert len(res["all_predictions"]) == 7
    prob_sum = sum(p["probability"] for p in res["all_predictions"])
    assert abs(prob_sum - 1.0) < 1e-3, f"Probabilities should sum to 1.0, got {prob_sum}"
    assert gradcam_out.exists() and gradcam_out.stat().st_size > 1000
