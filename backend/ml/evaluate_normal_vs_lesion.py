"""
Independent Held-Out Test Evaluation for Stage-1 Three-Class Screening Model
(normal_skin | supported_lesion | unrelated_non_skin) + External Unseen Normal-Arm Benchmark.
"""

from __future__ import annotations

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
    confusion_matrix,
    precision_recall_fscore_support,
)
import torch
import torch.nn.functional as F
from torch.utils.data import DataLoader
from torchvision import transforms

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from ml.evaluate import compute_ece
from ml.preprocess import IMAGE_SIZE, IMAGENET_MEAN, IMAGENET_STD
from ml.train import build_efficientnet_b0
from ml.train_normal_vs_lesion import (
    DATA_ROOT,
    IN_DIST_SKIN_DOMAINS,
    NORMAL_VS_LESION_CLASSES,
    SAVED_MODEL_DIR,
    SCREENING_MODEL_FILENAME,
    ScreeningDataset,
    extract_features_and_logits,
)


def plot_screening_confusion_matrix(cm: np.ndarray, out_path: Path) -> None:
    labels = ["Normal Skin", "Supported Lesion", "Unrelated / Non-Skin"]
    fig, ax = plt.subplots(figsize=(7.0, 5.8))
    im = ax.imshow(cm, interpolation="nearest", cmap="Blues")
    ax.figure.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    ax.set(
        xticks=[0, 1, 2],
        yticks=[0, 1, 2],
        xticklabels=labels,
        yticklabels=labels,
        ylabel="True Class",
        xlabel="Predicted Class",
        title="DermaScan AI — Stage-1 Screening Confusion Matrix (Held-Out Test)",
    )
    thresh = cm.max() / 2.0 if cm.max() > 0 else 1.0
    for i in range(3):
        for j in range(3):
            ax.text(
                j, i, format(int(cm[i, j]), "d"),
                ha="center", va="center",
                color="white" if cm[i, j] > thresh else "#0f172a",
                fontsize=11, fontweight="bold",
            )
    fig.tight_layout()
    fig.savefig(out_path, dpi=180)
    plt.close(fig)


def evaluate_screening_model(model_dir: Path = SAVED_MODEL_DIR, batch_size: int = 64) -> Dict:
    ckpt_path = model_dir / SCREENING_MODEL_FILENAME
    splits_path = model_dir / "normal_vs_lesion_splits.csv"
    splits_df = pd.read_csv(splits_path)

    train_g = set(splits_df[splits_df["split"] == "train"]["group_id"])
    test_df = splits_df[splits_df["split"] == "test"].reset_index(drop=True)
    test_g = set(test_df["group_id"])
    assert train_g.isdisjoint(test_g), "Leakage detected between Stage-1 train and test!"

    ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
    classes = list(ckpt.get("classes", NORMAL_VS_LESION_CLASSES))
    temperature = float(ckpt.get("temperature", 1.0))
    thresholds = ckpt.get("thresholds", {"normal_threshold": 0.72, "lesion_threshold": 0.55, "unrelated_threshold": 0.40})
    ood_config = ckpt.get("ood_config", {})

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = build_efficientnet_b0(num_classes=len(classes), pretrained=False)
    model.load_state_dict(ckpt["state_dict"])
    model.to(device)
    model.eval()

    eval_transform = transforms.Compose([
        transforms.Resize((IMAGE_SIZE, IMAGE_SIZE)),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN.tolist(), std=IMAGENET_STD.tolist()),
    ])
    test_loader = DataLoader(ScreeningDataset(test_df, transform=eval_transform), batch_size=batch_size, shuffle=False, num_workers=2)

    feats, logits, labels, domains = extract_features_and_logits(model, test_loader, device)
    y_true = labels.numpy()
    raw_probs = torch.softmax(logits, dim=1).numpy()
    cal_probs = torch.softmax(logits / max(temperature, 1e-4), dim=1).numpy()
    y_pred = np.argmax(cal_probs, axis=1)

    acc = float(accuracy_score(y_true, y_pred))
    bal_acc = float(balanced_accuracy_score(y_true, y_pred))
    macro_p, macro_r, macro_f1, _ = precision_recall_fscore_support(y_true, y_pred, average="macro", zero_division=0)
    cm = confusion_matrix(y_true, y_pred, labels=[0, 1, 2])

    # OOD scores
    proto_dict = ood_config.get("prototypes", {})
    ood_min_cos = float(ood_config.get("ood_min_cosine", 0.30))
    if proto_dict:
        proto_mat = torch.tensor([proto_dict[d] for d in ood_config["domains"]], dtype=torch.float32)
        test_norm = F.normalize(feats, p=2, dim=1)
        max_cos = torch.matmul(test_norm, proto_mat.T).max(dim=1).values.numpy()
        ood_flagged = max_cos < ood_min_cos
    else:
        ood_flagged = np.zeros(len(y_true), dtype=bool)

    normal_th = float(thresholds.get("normal_threshold", 0.72))
    lesion_th = float(thresholds.get("lesion_threshold", 0.55))
    unrel_th = float(thresholds.get("unrelated_threshold", 0.40))

    p_norm, p_les, p_unrel = cal_probs[:, 0], cal_probs[:, 1], cal_probs[:, 2]
    is_rejected = ood_flagged | (p_unrel >= unrel_th)

    status_arr = np.full(len(y_true), "INCONCLUSIVE", dtype=object)
    status_arr[(~is_rejected) & (p_norm >= normal_th)] = "NORMAL"
    status_arr[(~is_rejected) & (p_norm < normal_th) & (p_les >= lesion_th)] = "POSSIBLE LESION"

    # Key clinical rates
    normal_mask = y_true == 0
    lesion_mask = y_true == 1
    unrel_mask = y_true == 2

    normal_fpr_disease = float(np.mean(status_arr[normal_mask] == "POSSIBLE LESION")) if normal_mask.any() else 0.0
    normal_specificity = float(np.mean(status_arr[normal_mask] == "NORMAL")) if normal_mask.any() else 0.0
    lesion_sensitivity = float(np.mean(status_arr[lesion_mask] == "POSSIBLE LESION")) if lesion_mask.any() else 0.0
    lesion_missed_as_normal = float(np.mean(status_arr[lesion_mask] == "NORMAL")) if lesion_mask.any() else 0.0
    unrel_rejected_inconclusive = float(np.mean(status_arr[unrel_mask] == "INCONCLUSIVE")) if unrel_mask.any() else 0.0

    domains_arr = np.array(domains)
    per_domain = {}
    for dom in sorted(set(domains)):
        m = domains_arr == dom
        ds = status_arr[m]
        per_domain[dom] = {
            "support": int(m.sum()),
            "class_accuracy": round(float(np.mean(y_pred[m] == y_true[m])), 4),
            "routed_normal": int(np.sum(ds == "NORMAL")),
            "routed_possible_lesion": int(np.sum(ds == "POSSIBLE LESION")),
            "routed_inconclusive": int(np.sum(ds == "INCONCLUSIVE")),
            "false_positive_disease_rate": round(float(np.mean(ds == "POSSIBLE LESION")), 4) if dom in {"fairface_125", "fairface_025", "hands_11k", "unrelated"} else None,
        }

    # External strictly UNSEEN normal arm benchmark (Wikimedia CC0/CC-BY)
    arms_summary = None
    arms_manifest = DATA_ROOT / "normal_arms" / "manifest.csv"
    if arms_manifest.exists():
        arms_df = pd.read_csv(arms_manifest)
        arms_df = arms_df[arms_df["image_path"].apply(lambda x: Path(str(x)).exists())].reset_index(drop=True)
        if len(arms_df) > 0:
            arms_df["label_idx"] = 0
            arms_df["domain"] = "arms_external"
            arm_loader = DataLoader(ScreeningDataset(arms_df, transform=eval_transform), batch_size=32, shuffle=False)
            a_feats, a_logits, _, _ = extract_features_and_logits(model, arm_loader, device)
            a_probs = torch.softmax(a_logits / max(temperature, 1e-4), dim=1).numpy()
            if proto_dict:
                a_cos = torch.matmul(F.normalize(a_feats, p=2, dim=1), proto_mat.T).max(dim=1).values.numpy()
                a_ood = a_cos < ood_min_cos
            else:
                a_ood = np.zeros(len(arms_df), dtype=bool)
            a_rej = a_ood | (a_probs[:, 2] >= unrel_th)
            a_status = np.full(len(arms_df), "INCONCLUSIVE", dtype=object)
            a_status[(~a_rej) & (a_probs[:, 0] >= normal_th)] = "NORMAL"
            a_status[(~a_rej) & (a_probs[:, 0] < normal_th) & (a_probs[:, 1] >= lesion_th)] = "POSSIBLE LESION"
            arms_summary = {
                "support": int(len(arms_df)),
                "routed_normal": int(np.sum(a_status == "NORMAL")),
                "routed_possible_lesion": int(np.sum(a_status == "POSSIBLE LESION")),
                "routed_inconclusive": int(np.sum(a_status == "INCONCLUSIVE")),
                "false_positive_disease_rate": round(float(np.mean(a_status == "POSSIBLE LESION")), 4),
            }

    ece_raw = compute_ece(raw_probs, y_true)
    ece_cal = compute_ece(cal_probs, y_true)

    metrics = {
        "model_version": ckpt.get("model_version", "efficientnet_b0_normal_vs_lesion_v2.0"),
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "test_samples": int(len(test_df)),
        "test_unique_groups": int(test_df["group_id"].nunique()),
        "leakage_verified_disjoint_groups": True,
        "temperature_scaling": temperature,
        "thresholds": thresholds,
        "overall": {
            "accuracy": round(acc, 4),
            "balanced_accuracy": round(bal_acc, 4),
            "macro_precision": round(float(macro_p), 4),
            "macro_recall": round(float(macro_r), 4),
            "macro_f1": round(float(macro_f1), 4),
            "lesion_sensitivity": round(lesion_sensitivity, 4),
            "normal_skin_specificity": round(normal_specificity, 4),
            "normal_false_positive_disease_rate": round(normal_fpr_disease, 4),
            "lesion_missed_as_normal_rate": round(lesion_missed_as_normal, 4),
            "unrelated_rejection_rate": round(unrel_rejected_inconclusive, 4),
            "ece_uncalibrated": round(ece_raw, 4),
            "ece_calibrated": round(ece_cal, 4),
        },
        "classes": classes,
        "per_domain": per_domain,
        "external_unseen_normal_arms": arms_summary,
        "confusion_matrix": cm.tolist(),
    }

    (model_dir / "normal_vs_lesion_evaluation_metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    plot_screening_confusion_matrix(cm, model_dir / "normal_vs_lesion_confusion_matrix.png")

    print("\n=== STAGE-1 v2.0 INDEPENDENT HELD-OUT TEST RESULTS ===", flush=True)
    print(f"Test Samples               : {len(test_df)} ({test_df['group_id'].nunique()} disjoint groups)", flush=True)
    print(f"3-Class Accuracy           : {acc*100:.2f}% | Balanced: {bal_acc*100:.2f}% | Macro F1: {macro_f1*100:.2f}%", flush=True)
    print(f"Lesion Sensitivity         : {lesion_sensitivity*100:.2f}% (missed as NORMAL: {lesion_missed_as_normal*100:.2f}%)", flush=True)
    print(f"Normal-Skin Specificity    : {normal_specificity*100:.2f}% | Normal FPR (disease): {normal_fpr_disease*100:.2f}%", flush=True)
    print(f"Unrelated Photo Rejection  : {unrel_rejected_inconclusive*100:.2f}% routed INCONCLUSIVE", flush=True)
    print(f"Calibration ECE            : {ece_raw:.4f} -> {ece_cal:.4f} (T={temperature})", flush=True)
    for dom, s in per_domain.items():
        print(f"  {dom:14s} | n={s['support']:4d} | N={s['routed_normal']:4d} | L={s['routed_possible_lesion']:4d} | I={s['routed_inconclusive']:4d}", flush=True)
    if arms_summary:
        print(f"  external_arms  | n={arms_summary['support']:4d} | N={arms_summary['routed_normal']:4d} | L={arms_summary['routed_possible_lesion']:4d} | I={arms_summary['routed_inconclusive']:4d} (FPR={arms_summary['false_positive_disease_rate']*100:.2f}%)", flush=True)
    return metrics


if __name__ == "__main__":
    evaluate_screening_model()
