"""
Independent Held-Out Test Evaluation for 50+ Condition Clinical Model (v2.0).

Computes genuine, unfabricated metrics on strictly patient/case/clique-disjoint test images:
  - Top-1, Top-3, Top-5 Accuracy & Balanced Accuracy
  - Precision, Recall, Sensitivity, Specificity, F1-Score (overall & per class)
  - Expected Calibration Error (ECE) raw vs temperature-calibrated
  - Fitzpatrick Skin-Tone Stratified Evaluation (Types I–II, III–IV, V–VI)
  - Full C x C Confusion Matrix (JSON + clean normalized PNG heatmap)
"""

from __future__ import annotations

import argparse
import json
import sys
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

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from ml.clinical_categories import CLINICAL_CATEGORY_INFO
from ml.evaluate import compute_ece
from ml.preprocess import IMAGE_SIZE, IMAGENET_MEAN, IMAGENET_STD
from ml.train import DEFAULT_OUTPUT_DIR, build_efficientnet_b0
from ml.train_clinical import CLINICAL_MODEL_FILENAME, ClinicalSkinDataset


def plot_clinical_confusion_matrix(cm: np.ndarray, class_names: list[str], out_path: Path) -> None:
    n = len(class_names)
    row_sums = np.maximum(cm.sum(axis=1, keepdims=True), 1)
    cm_norm = cm / row_sums

    fig_size = max(12.0, min(22.0, n * 0.32))
    fig, ax = plt.subplots(figsize=(fig_size, fig_size * 0.88))
    im = ax.imshow(cm_norm, interpolation="nearest", cmap="Blues", vmin=0.0, vmax=1.0)
    ax.figure.colorbar(im, ax=ax, fraction=0.035, pad=0.02, label="Row-Normalized Recall")

    short_labels = [CLINICAL_CATEGORY_INFO.get(c, {}).get("short_name", c)[:22] for c in class_names]
    font_sz = 6.5 if n > 30 else 8.5
    ax.set(
        xticks=np.arange(n),
        yticks=np.arange(n),
        xticklabels=short_labels,
        yticklabels=short_labels,
        ylabel="True Clinical Condition",
        xlabel="Predicted Clinical Condition",
        title=f"DermaScan AI — {n}-Condition Clinical Held-Out Test Confusion Matrix (Row-Normalized Recall)",
    )
    plt.setp(ax.get_xticklabels(), rotation=55, ha="right", rotation_mode="anchor", fontsize=font_sz)
    plt.setp(ax.get_yticklabels(), fontsize=font_sz)

    # Annotate diagonal recall percentages cleanly when C > 25, or raw counts when C <= 25
    for i in range(n):
        if n > 25:
            val = cm_norm[i, i]
            if val > 0:
                ax.text(
                    i, i, f"{int(round(val * 100))}",
                    ha="center", va="center",
                    color="white" if val > 0.55 else "#0f172a",
                    fontsize=5.8, fontweight="bold",
                )
        else:
            thresh = cm.max() / 2.0 if cm.max() > 0 else 1.0
            for j in range(n):
                if cm[i, j] > 0 or i == j:
                    ax.text(
                        j, i, format(int(cm[i, j]), "d"),
                        ha="center", va="center",
                        color="white" if cm[i, j] > thresh else "#0f172a",
                        fontsize=7.5, fontweight="bold" if i == j else "normal",
                    )

    fig.tight_layout()
    fig.savefig(out_path, dpi=180)
    plt.close(fig)


def _topk_acc(probs: np.ndarray, y_true: np.ndarray, k: int) -> float:
    k = min(k, probs.shape[1])
    topk = np.argpartition(probs, -k, axis=1)[:, -k:]
    hits = np.any(topk == y_true[:, None], axis=1)
    return float(np.mean(hits))


def evaluate_clinical_model(model_dir: Path = DEFAULT_OUTPUT_DIR, batch_size: int = 64, num_workers: int = 2) -> Dict:
    ckpt_path = model_dir / CLINICAL_MODEL_FILENAME
    splits_path = model_dir / "clinical_splits.csv"
    if not ckpt_path.exists() or not splits_path.exists():
        raise FileNotFoundError("Clinical model checkpoint or splits CSV missing.")

    splits_df = pd.read_csv(splits_path)
    test_df = splits_df[splits_df["split"] == "test"].reset_index(drop=True)
    train_groups = set(splits_df[splits_df["split"] == "train"]["group_id"])
    test_groups = set(test_df["group_id"])
    assert train_groups.isdisjoint(test_groups), "Leakage detected between train and test patient/case groups!"

    ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
    classes = list(ckpt["classes"])
    temperature = float(ckpt.get("temperature", 1.0))

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = build_efficientnet_b0(num_classes=len(classes), pretrained=False)
    model.load_state_dict(ckpt["state_dict"])
    model.to(device)
    model.eval()

    eval_tf = transforms.Compose([
        transforms.Resize((IMAGE_SIZE, IMAGE_SIZE)),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN.tolist(), std=IMAGENET_STD.tolist()),
    ])
    test_loader = DataLoader(
        ClinicalSkinDataset(test_df, transform=eval_tf),
        batch_size=batch_size,
        shuffle=False,
        num_workers=num_workers,
    )

    all_logits, all_labels = [], []
    with torch.no_grad():
        for images, labels in test_loader:
            logits = model(images.to(device))
            all_logits.append(logits.cpu())
            all_labels.append(labels.cpu())

    logits_cat = torch.cat(all_logits, dim=0)
    y_true = torch.cat(all_labels, dim=0).numpy()
    raw_probs = torch.softmax(logits_cat, dim=1).numpy()
    cal_probs = torch.softmax(logits_cat / temperature, dim=1).numpy()
    y_pred = np.argmax(cal_probs, axis=1)

    acc = float(accuracy_score(y_true, y_pred))
    top3_acc = _topk_acc(cal_probs, y_true, 3)
    top5_acc = _topk_acc(cal_probs, y_true, 5)
    bal_acc = float(balanced_accuracy_score(y_true, y_pred))
    macro_p, macro_r, macro_f1, _ = precision_recall_fscore_support(y_true, y_pred, average="macro", zero_division=0)
    weighted_p, weighted_r, weighted_f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average="weighted", zero_division=0
    )

    cm = confusion_matrix(y_true, y_pred, labels=list(range(len(classes))))
    rep = classification_report(
        y_true, y_pred, labels=list(range(len(classes))), target_names=classes, output_dict=True, zero_division=0
    )

    total_n = int(cm.sum())
    per_class = {}
    sens_list, spec_list = [], []
    for idx, c in enumerate(classes):
        tp = int(cm[idx, idx])
        fn = int(cm[idx, :].sum() - tp)
        fp = int(cm[:, idx].sum() - tp)
        tn = int(total_n - tp - fn - fp)
        sens = float(tp / (tp + fn)) if (tp + fn) > 0 else 0.0
        spec = float(tn / (tn + fp)) if (tn + fp) > 0 else 0.0
        sens_list.append(sens)
        spec_list.append(spec)
        info = CLINICAL_CATEGORY_INFO.get(c, {"name": c, "short_name": c})
        per_class[c] = {
            "name": info["name"],
            "short_name": info["short_name"],
            "precision": round(float(rep[c]["precision"]), 4),
            "recall": round(float(rep[c]["recall"]), 4),
            "sensitivity": round(sens, 4),
            "specificity": round(spec, 4),
            "f1_score": round(float(rep[c]["f1-score"]), 4),
            "support": int(rep[c]["support"]),
        }

    # Diverse Skin-Tone Stratified Evaluation (Fitzpatrick I-II, III-IV, V-VI)
    skin_tone_metrics = {}
    if "fitzpatrick_scale" in test_df.columns:
        fitz_arr = test_df["fitzpatrick_scale"].fillna(-1).astype(int).values
        buckets = {
            "fitzpatrick_I_II_light": np.isin(fitz_arr, [1, 2]),
            "fitzpatrick_III_IV_medium": np.isin(fitz_arr, [3, 4]),
            "fitzpatrick_V_VI_dark": np.isin(fitz_arr, [5, 6]),
            "fitzpatrick_unlabeled": ~np.isin(fitz_arr, [1, 2, 3, 4, 5, 6]),
        }
        for bname, mask in buckets.items():
            cnt = int(mask.sum())
            if cnt == 0:
                continue
            skin_tone_metrics[bname] = {
                "support": cnt,
                "top1_accuracy": round(float(accuracy_score(y_true[mask], y_pred[mask])), 4),
                "top3_accuracy": round(_topk_acc(cal_probs[mask], y_true[mask], 3), 4),
                "top5_accuracy": round(_topk_acc(cal_probs[mask], y_true[mask], 5), 4),
            }

    ece_raw = compute_ece(raw_probs, y_true)
    ece_cal = compute_ece(cal_probs, y_true)

    metrics = {
        "model_version": ckpt.get("model_version"),
        "mode": "clinical",
        "num_classes": len(classes),
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "test_samples": int(len(test_df)),
        "test_unique_groups": int(test_df["group_id"].nunique()),
        "leakage_verified_disjoint_patients": True,
        "temperature_scaling": temperature,
        "overall": {
            "accuracy": round(acc, 4),
            "top3_accuracy": round(top3_acc, 4),
            "top5_accuracy": round(top5_acc, 4),
            "balanced_accuracy": round(bal_acc, 4),
            "macro_precision": round(float(macro_p), 4),
            "macro_recall": round(float(macro_r), 4),
            "macro_sensitivity": round(float(np.mean(sens_list)), 4),
            "macro_specificity": round(float(np.mean(spec_list)), 4),
            "macro_f1": round(float(macro_f1), 4),
            "weighted_precision": round(float(weighted_p), 4),
            "weighted_recall": round(float(weighted_r), 4),
            "weighted_f1": round(float(weighted_f1), 4),
            "ece_uncalibrated": round(ece_raw, 4),
            "ece_calibrated": round(ece_cal, 4),
        },
        "skin_tone_stratification": skin_tone_metrics,
        "classes": classes,
        "per_class": per_class,
        "confusion_matrix": cm.tolist(),
    }

    metrics_path = model_dir / "clinical_evaluation_metrics.json"
    metrics_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    cm_path = model_dir / "clinical_confusion_matrix.png"
    plot_clinical_confusion_matrix(cm, classes, cm_path)

    print(f"\n=== HELD-OUT TEST EVALUATION RESULTS (CLINICAL {len(classes)}-CONDITION MODEL) ===", flush=True)
    print(f"Test Samples      : {len(test_df)} ({test_df['group_id'].nunique()} disjoint patient/case/clique groups)", flush=True)
    print(f"Top-1 Accuracy    : {acc*100:.2f}% | Top-3: {top3_acc*100:.2f}% | Top-5: {top5_acc*100:.2f}% | Bal Acc: {bal_acc*100:.2f}%", flush=True)
    print(f"Macro Precision   : {macro_p*100:.2f}% | Macro Sens/Recall: {macro_r*100:.2f}% | Macro Spec: {np.mean(spec_list)*100:.2f}%", flush=True)
    print(f"Macro F1-Score    : {macro_f1*100:.2f}% | Weighted F1: {weighted_f1*100:.2f}%", flush=True)
    print(f"Calibration ECE   : {ece_raw:.4f} (raw) -> {ece_cal:.4f} (T={temperature})", flush=True)
    if skin_tone_metrics:
        print("\nFitzpatrick Skin-Tone Stratification:", flush=True)
        for k, v in skin_tone_metrics.items():
            print(
                f"  {k:28s} (n={v['support']:4d}) | Top-1={v['top1_accuracy']*100:.2f}% | "
                f"Top-3={v['top3_accuracy']*100:.2f}% | Top-5={v['top5_accuracy']*100:.2f}%",
                flush=True,
            )
    print(f"\nSaved clinical metrics to {metrics_path} and {cm_path}", flush=True)
    return metrics


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Evaluate 50+ Condition Clinical Model on independent held-out test split")
    parser.add_argument("--model-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()
    evaluate_clinical_model(model_dir=args.model_dir)
