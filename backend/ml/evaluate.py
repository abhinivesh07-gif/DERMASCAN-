"""
Offline Held-Out Test Set Evaluation for DermaScan AI (HAM10000).

Evaluates the locally saved EfficientNet-B0 checkpoint on the strictly disjoint
lesion-grouped test split (`splits.csv`, split == 'test') and computes genuine,
unfabricated metrics:
  - Accuracy & Balanced Accuracy
  - Macro & Weighted Precision, Recall, F1-score
  - Per-class Precision, Recall, F1-score, Support
  - 7x7 Confusion Matrix (JSON + PNG figure)
  - Expected Calibration Error (ECE) before & after temperature scaling
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    classification_report,
    confusion_matrix,
    precision_recall_fscore_support,
)
import torch
from torch.utils.data import DataLoader
from torchvision import transforms

from ml.categories import CATEGORY_INFO, HAM10000_CLASSES
from ml.preprocess import IMAGE_SIZE, IMAGENET_MEAN, IMAGENET_STD
from ml.train import (
    DEFAULT_DATA_DIR,
    DEFAULT_OUTPUT_DIR,
    HAM10000Dataset,
    MODEL_FILENAME,
    build_efficientnet_b0,
)


def compute_ece(probs: np.ndarray, labels: np.ndarray, n_bins: int = 15) -> float:
    confidences = np.max(probs, axis=1)
    predictions = np.argmax(probs, axis=1)
    accuracies = (predictions == labels).astype(np.float64)

    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = len(labels)
    for i in range(n_bins):
        mask = (confidences > bins[i]) & (confidences <= bins[i + 1])
        if np.any(mask):
            ece += (np.sum(mask) / n) * abs(np.mean(accuracies[mask]) - np.mean(confidences[mask]))
    return float(ece)


def plot_confusion_matrix(cm: np.ndarray, class_names: list[str], out_path: Path) -> None:
    fig, ax = plt.subplots(figsize=(8.5, 7))
    im = ax.imshow(cm, interpolation="nearest", cmap="Blues")
    ax.figure.colorbar(im, ax=ax, fraction=0.046, pad=0.04)

    ax.set(
        xticks=np.arange(len(class_names)),
        yticks=np.arange(len(class_names)),
        xticklabels=[c.upper() for c in class_names],
        yticklabels=[c.upper() for c in class_names],
        ylabel="True Lesion Category",
        xlabel="Predicted Lesion Category",
        title="DermaScan AI — HAM10000 Held-Out Test Confusion Matrix",
    )

    thresh = cm.max() / 2.0 if cm.max() > 0 else 1.0
    for i in range(cm.shape[0]):
        for j in range(cm.shape[1]):
            ax.text(
                j,
                i,
                format(int(cm[i, j]), "d"),
                ha="center",
                va="center",
                color="white" if cm[i, j] > thresh else "#0f172a",
                fontsize=10,
                fontweight="bold",
            )

    fig.tight_layout()
    fig.savefig(out_path, dpi=180)
    plt.close(fig)


def evaluate_model(
    data_dir: Path = DEFAULT_DATA_DIR,
    model_dir: Path = DEFAULT_OUTPUT_DIR,
    batch_size: int = 64,
    num_workers: int = 2,
) -> Dict:
    checkpoint_path = model_dir / MODEL_FILENAME
    splits_path = model_dir / "splits.csv"
    images_dir = data_dir / "images"

    if not checkpoint_path.exists():
        raise FileNotFoundError(f"Trained checkpoint not found at {checkpoint_path}")
    if not splits_path.exists():
        raise FileNotFoundError(f"Splits file not found at {splits_path}")

    splits_df = pd.read_csv(splits_path)
    test_df = splits_df[splits_df["split"] == "test"].reset_index(drop=True)

    # Re-verify zero lesion overlap between train and test
    train_lesions = set(splits_df[splits_df["split"] == "train"]["lesion_id"])
    test_lesions = set(test_df["lesion_id"])
    assert train_lesions.isdisjoint(test_lesions), "Test split shares lesion_id with train!"

    checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=False)
    classes = checkpoint["classes"]
    temperature = float(checkpoint.get("temperature", 1.0))

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = build_efficientnet_b0(num_classes=len(classes), pretrained=False)
    model.load_state_dict(checkpoint["state_dict"])
    model.to(device)
    model.eval()

    eval_transform = transforms.Compose([
        transforms.Resize((IMAGE_SIZE, IMAGE_SIZE)),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN.tolist(), std=IMAGENET_STD.tolist()),
    ])

    test_ds = HAM10000Dataset(test_df, images_dir, transform=eval_transform)
    test_loader = DataLoader(test_ds, batch_size=batch_size, shuffle=False, num_workers=num_workers)

    all_logits = []
    all_labels = []
    with torch.no_grad():
        for images, labels in test_loader:
            images = images.to(device)
            logits = model(images)
            all_logits.append(logits.cpu())
            all_labels.append(labels.cpu())

    logits_cat = torch.cat(all_logits, dim=0)
    y_true = torch.cat(all_labels, dim=0).numpy()

    raw_probs = torch.softmax(logits_cat, dim=1).numpy()
    cal_probs = torch.softmax(logits_cat / temperature, dim=1).numpy()
    y_pred = np.argmax(cal_probs, axis=1)

    acc = float(accuracy_score(y_true, y_pred))
    bal_acc = float(balanced_accuracy_score(y_true, y_pred))
    macro_p, macro_r, macro_f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average="macro", zero_division=0
    )
    weighted_p, weighted_r, weighted_f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average="weighted", zero_division=0
    )

    cm = confusion_matrix(y_true, y_pred, labels=list(range(len(classes))))
    report_dict = classification_report(
        y_true,
        y_pred,
        labels=list(range(len(classes))),
        target_names=classes,
        output_dict=True,
        zero_division=0,
    )

    per_class = {}
    total_samples = int(cm.sum())
    sensitivities = []
    specificities = []
    for idx, c in enumerate(classes):
        c_stats = report_dict[c]
        tp = int(cm[idx, idx])
        fn = int(cm[idx, :].sum() - tp)
        fp = int(cm[:, idx].sum() - tp)
        tn = int(total_samples - tp - fn - fp)
        sens = float(tp / (tp + fn)) if (tp + fn) > 0 else 0.0
        spec = float(tn / (tn + fp)) if (tn + fp) > 0 else 0.0
        sensitivities.append(sens)
        specificities.append(spec)
        per_class[c] = {
            "name": CATEGORY_INFO[c]["name"],
            "short_name": CATEGORY_INFO[c]["short_name"],
            "precision": round(float(c_stats["precision"]), 4),
            "recall": round(float(c_stats["recall"]), 4),
            "sensitivity": round(sens, 4),
            "specificity": round(spec, 4),
            "f1_score": round(float(c_stats["f1-score"]), 4),
            "support": int(c_stats["support"]),
        }

    ece_raw = compute_ece(raw_probs, y_true)
    ece_cal = compute_ece(cal_probs, y_true)

    metrics = {
        "model_version": checkpoint.get("model_version", "efficientnet_b0_ham10000_v1.0"),
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "test_samples": int(len(test_df)),
        "test_unique_lesions": int(test_df["lesion_id"].nunique()),
        "leakage_verified_disjoint_lesions": True,
        "temperature_scaling": temperature,
        "overall": {
            "accuracy": round(acc, 4),
            "balanced_accuracy": round(bal_acc, 4),
            "macro_precision": round(float(macro_p), 4),
            "macro_recall": round(float(macro_r), 4),
            "macro_sensitivity": round(float(np.mean(sensitivities)), 4),
            "macro_specificity": round(float(np.mean(specificities)), 4),
            "macro_f1": round(float(macro_f1), 4),
            "weighted_precision": round(float(weighted_p), 4),
            "weighted_recall": round(float(weighted_r), 4),
            "weighted_f1": round(float(weighted_f1), 4),
            "ece_uncalibrated": round(ece_raw, 4),
            "ece_calibrated": round(ece_cal, 4),
        },
        "classes": classes,
        "per_class": per_class,
        "confusion_matrix": cm.tolist(),
    }

    metrics_path = model_dir / "evaluation_metrics.json"
    metrics_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")

    cm_png_path = model_dir / "confusion_matrix.png"
    plot_confusion_matrix(cm, classes, cm_png_path)

    print("\n=== HELD-OUT TEST EVALUATION RESULTS (HAM10000) ===", flush=True)
    print(f"Test Samples      : {len(test_df)} ({test_df['lesion_id'].nunique()} unique lesions)", flush=True)
    print(f"Accuracy          : {acc * 100:.2f}%", flush=True)
    print(f"Balanced Accuracy : {bal_acc * 100:.2f}%", flush=True)
    print(f"Macro Precision   : {macro_p * 100:.2f}%", flush=True)
    print(f"Macro Recall      : {macro_r * 100:.2f}%", flush=True)
    print(f"Macro F1-Score    : {macro_f1 * 100:.2f}%", flush=True)
    print(f"Weighted F1-Score : {weighted_f1 * 100:.2f}%", flush=True)
    print(f"Calibration ECE   : {ece_raw:.4f} (raw) -> {ece_cal:.4f} (T={temperature})", flush=True)
    print("\nPer-class metrics:", flush=True)
    for c in classes:
        pc = per_class[c]
        print(
            f"  {c:6s} ({pc['support']:4d}) | P={pc['precision']:.3f} | Sens/R={pc['sensitivity']:.3f} | Spec={pc['specificity']:.3f} | F1={pc['f1_score']:.3f}",
            flush=True,
        )
    print(f"\nSaved metrics to {metrics_path} and {cm_png_path}", flush=True)
    return metrics


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Evaluate DermaScan AI model on HAM10000 test split")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--model-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()
    evaluate_model(data_dir=args.data_dir, model_dir=args.model_dir)
