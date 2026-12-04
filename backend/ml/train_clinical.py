"""
50+ Skin Condition Clinical Multi-Class Transfer Learning Pipeline (v2.0).

Trains an offline-ready EfficientNet-B0 classifier across 50+ verified clinical
dermatology conditions from Fitzpatrick17k (CleanPatrick) + SCIN + PAD-UFES-20 +
DermNet targeted subset.

Scientific safeguards:
1. Reads verified, SHA-256 & perceptual-aHash deduplicated manifest
   (`data/clinical_50plus/manifest.csv`).
2. Enforces minimum independent patient/case/clique support per class (`min_groups_per_class`).
3. Zero patient/case/near-duplicate leakage: StratifiedGroupKFold grouped strictly by
   `group_id` (`fitz_clq_*` / `scin_*` / `pad_*` / `dn_*`) with hard disjoint assertions.
4. Class balancing & diverse skin-tone preservation: damped inverse-frequency
   WeightedRandomSampler + class-weighted label-smoothed CrossEntropyLoss + gentle
   color augmentation that preserves melanin/erythema cues across Fitzpatrick I–VI.
5. Post-hoc Temperature Scaling on validation logits + 1280-D per-class cosine OOD
   prototypes for detecting unknown or unsupported conditions.
6. Saves local offline checkpoint `backend/saved_model/efficientnet_b0_clinical.pt`.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd
from PIL import Image
from sklearn.metrics import balanced_accuracy_score, f1_score
from sklearn.model_selection import StratifiedGroupKFold
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler
from torchvision import transforms

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from ml.clinical_categories import (
    CLINICAL_DATASET_CITATION,
)
from ml.preprocess import IMAGE_SIZE, IMAGENET_MEAN, IMAGENET_STD
from ml.train import build_efficientnet_b0, fit_temperature_scaling, seed_everything

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = PROJECT_ROOT / "data" / "clinical_50plus" / "manifest.csv"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "backend" / "saved_model"
CLINICAL_MODEL_FILENAME = "efficientnet_b0_clinical.pt"
CLINICAL_MODEL_VERSION = "efficientnet_b0_clinical_50plus_v2.0"


class ClinicalSkinDataset(Dataset):
    def __init__(self, df: pd.DataFrame, transform=None):
        self.paths = df["image_path"].tolist()
        self.labels = df["label_idx"].astype(int).tolist()
        self.transform = transform

    def __len__(self) -> int:
        return len(self.labels)

    def __getitem__(self, idx: int):
        img = Image.open(self.paths[idx]).convert("RGB")
        if self.transform is not None:
            img = self.transform(img)
        return img, self.labels[idx]


def create_patient_grouped_splits(
    df: pd.DataFrame,
    classes: List[str],
    seed: int = 42,
) -> pd.DataFrame:
    class_to_idx = {c: i for i, c in enumerate(classes)}
    work = df[df["label"].isin(classes)].copy().reset_index(drop=True)
    work["label_idx"] = work["label"].map(class_to_idx)

    # ~15% independent held-out test set grouped strictly by patient/case/clique group_id
    sgkf_test = StratifiedGroupKFold(n_splits=7, shuffle=True, random_state=seed)
    trainval_idx, test_idx = next(sgkf_test.split(work, work["label_idx"], groups=work["group_id"]))

    trainval = work.iloc[trainval_idx].reset_index(drop=True)
    test_df = work.iloc[test_idx].copy()
    test_df["split"] = "test"

    # Split remaining into ~71% train / ~14% val grouped strictly by group_id
    sgkf_val = StratifiedGroupKFold(n_splits=6, shuffle=True, random_state=seed + 1)
    train_idx, val_idx = next(sgkf_val.split(trainval, trainval["label_idx"], groups=trainval["group_id"]))

    train_df = trainval.iloc[train_idx].copy()
    train_df["split"] = "train"
    val_df = trainval.iloc[val_idx].copy()
    val_df["split"] = "val"

    # Hard zero-leakage assertions
    tr_g = set(train_df["group_id"])
    va_g = set(val_df["group_id"])
    te_g = set(test_df["group_id"])
    assert tr_g.isdisjoint(va_g), "Patient/case/clique leakage between train and val!"
    assert tr_g.isdisjoint(te_g), "Patient/case/clique leakage between train and test!"
    assert va_g.isdisjoint(te_g), "Patient/case/clique leakage between val and test!"

    return pd.concat([train_df, val_df, test_df], ignore_index=True)


def _topk_accuracy(logits: torch.Tensor, labels: torch.Tensor, k: int) -> float:
    k = min(k, logits.shape[1])
    topk = torch.topk(logits, k=k, dim=1).indices
    correct = (topk == labels.unsqueeze(1)).any(dim=1).float().mean().item()
    return float(correct)


@torch.no_grad()
def _eval_loader(model: nn.Module, loader: DataLoader, device: torch.device):
    model.eval()
    all_logits, all_labels = [], []
    for images, labels in loader:
        images = images.to(device, non_blocking=True)
        with torch.amp.autocast(device_type=device.type, enabled=(device.type == "cuda")):
            logits = model(images)
        all_logits.append(logits.float().cpu())
        all_labels.append(labels.cpu())

    logits_cat = torch.cat(all_logits, dim=0)
    labels_cat = torch.cat(all_labels, dim=0)
    preds = torch.argmax(logits_cat, dim=1).numpy()
    y_true = labels_cat.numpy()
    acc = float(np.mean(preds == y_true))
    top3 = _topk_accuracy(logits_cat, labels_cat, 3)
    top5 = _topk_accuracy(logits_cat, labels_cat, 5)
    macro_f1 = float(f1_score(y_true, preds, average="macro", zero_division=0))
    bal_acc = float(balanced_accuracy_score(y_true, preds))
    return acc, top3, top5, macro_f1, bal_acc, logits_cat, labels_cat


@torch.no_grad()
def _extract_embeddings(model: nn.Module, loader: DataLoader, device: torch.device):
    """Extract L2-normalized 1280-D EfficientNet-B0 penultimate features for OOD prototypes."""
    model.eval()
    feats, lbls = [], []
    for images, labels in loader:
        images = images.to(device, non_blocking=True)
        with torch.amp.autocast(device_type=device.type, enabled=(device.type == "cuda")):
            x = model.features(images)
            x = model.avgpool(x)
            x = torch.flatten(x, 1)
        x = F.normalize(x.float(), p=2, dim=1)
        feats.append(x.cpu())
        lbls.append(labels.cpu())
    return torch.cat(feats, dim=0), torch.cat(lbls, dim=0)


def fit_clinical_ood_detector(
    model: nn.Module,
    train_loader: DataLoader,
    val_loader: DataLoader,
    num_classes: int,
    device: torch.device,
) -> Dict:
    """Compute per-class normalized 1280-D centroids and validation OOD cosine cutoff."""
    tr_feats, tr_labels = _extract_embeddings(model, train_loader, device)
    centroids = torch.zeros((num_classes, tr_feats.shape[1]), dtype=torch.float32)
    for c in range(num_classes):
        mask = tr_labels == c
        if mask.any():
            mean_vec = tr_feats[mask].mean(dim=0)
            centroids[c] = F.normalize(mean_vec, p=2, dim=0)

    val_feats, _ = _extract_embeddings(model, val_loader, device)
    sims = torch.matmul(val_feats, centroids.T).max(dim=1).values.numpy()
    min_cosine = float(np.percentile(sims, 2.0))
    return {
        "centroids": centroids.numpy().astype(np.float32),
        "ood_min_cosine": round(min_cosine, 4),
        "val_cosine_p05": round(float(np.percentile(sims, 5.0)), 4),
        "val_cosine_median": round(float(np.median(sims)), 4),
    }


def train_clinical_model(
    manifest_path: Path = DEFAULT_MANIFEST,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    epochs: int = 18,
    batch_size: int = 32,
    lr: float = 3.5e-4,
    min_groups_per_class: int = 18,
    num_workers: int = 2,
    seed: int = 42,
) -> Dict:
    seed_everything(seed)
    output_dir.mkdir(parents=True, exist_ok=True)

    if not manifest_path.exists():
        raise FileNotFoundError(
            f"Clinical 50+ manifest not found at {manifest_path}. Run `python backend/ml/download_50plus_datasets.py` first."
        )

    df = pd.read_csv(manifest_path)
    df = df[df["image_path"].apply(lambda p: Path(p).exists())].reset_index(drop=True)

    # Enforce minimum independent patient/case/clique groups per condition
    group_counts = df.groupby("label")["group_id"].nunique()
    supported_classes = sorted(group_counts[group_counts >= min_groups_per_class].index.tolist())
    dropped = sorted(group_counts[group_counts < min_groups_per_class].index.tolist())
    if dropped:
        print(f"[FILTER] Excluded sparse classes (< {min_groups_per_class} groups): {dropped}", flush=True)
    print(f"[CLASSES] Training on {len(supported_classes)} verified clinical conditions.", flush=True)

    splits_df = create_patient_grouped_splits(df, supported_classes, seed=seed)
    splits_path = output_dir / "clinical_splits.csv"
    splits_df.to_csv(splits_path, index=False)

    train_df = splits_df[splits_df["split"] == "train"].reset_index(drop=True)
    val_df = splits_df[splits_df["split"] == "val"].reset_index(drop=True)
    test_df = splits_df[splits_df["split"] == "test"].reset_index(drop=True)

    print(
        f"[SPLITS] Leak-free patient/clique-grouped splits -> "
        f"Train: {len(train_df)} ({train_df['group_id'].nunique()} groups) | "
        f"Val: {len(val_df)} ({val_df['group_id'].nunique()} groups) | "
        f"Test: {len(test_df)} ({test_df['group_id'].nunique()} groups)",
        flush=True,
    )

    # Gentle skin-tone-preserving augmentation (subtle brightness/contrast, tiny hue jitter)
    train_tf = transforms.Compose([
        transforms.RandomResizedCrop(IMAGE_SIZE, scale=(0.70, 1.0)),
        transforms.RandomHorizontalFlip(p=0.5),
        transforms.RandomVerticalFlip(p=0.25),
        transforms.RandomRotation(degrees=22),
        transforms.ColorJitter(brightness=0.14, contrast=0.14, saturation=0.12, hue=0.015),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN.tolist(), std=IMAGENET_STD.tolist()),
    ])
    eval_tf = transforms.Compose([
        transforms.Resize((IMAGE_SIZE, IMAGE_SIZE)),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN.tolist(), std=IMAGENET_STD.tolist()),
    ])

    train_ds = ClinicalSkinDataset(train_df, transform=train_tf)
    train_eval_ds = ClinicalSkinDataset(train_df, transform=eval_tf)
    val_ds = ClinicalSkinDataset(val_df, transform=eval_tf)

    num_classes = len(supported_classes)
    class_counts = np.bincount(train_df["label_idx"].values, minlength=num_classes).astype(np.float64)
    sample_weights = (1.0 / np.power(np.maximum(class_counts, 1.0), 0.55))[train_df["label_idx"].values]
    sampler = WeightedRandomSampler(
        weights=torch.from_numpy(sample_weights).double(),
        num_samples=len(train_ds),
        replacement=True,
    )

    loss_weights = (class_counts.sum() / (num_classes * np.maximum(class_counts, 1.0))) ** 0.25
    loss_weights = loss_weights / loss_weights.mean()

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(
        f"[TRAIN] 50+ Condition EfficientNet-B0 on {device}"
        + (f" ({torch.cuda.get_device_name(0)})" if device.type == "cuda" else ""),
        flush=True,
    )

    pin_mem = device.type == "cuda"
    train_loader = DataLoader(
        train_ds, batch_size=batch_size, sampler=sampler,
        num_workers=num_workers, pin_memory=pin_mem, drop_last=True,
    )
    train_eval_loader = DataLoader(
        train_eval_ds, batch_size=batch_size * 2, shuffle=False,
        num_workers=num_workers, pin_memory=pin_mem,
    )
    val_loader = DataLoader(
        val_ds, batch_size=batch_size * 2, shuffle=False,
        num_workers=num_workers, pin_memory=pin_mem,
    )

    model = build_efficientnet_b0(num_classes=num_classes, pretrained=True).to(device)
    criterion = nn.CrossEntropyLoss(
        weight=torch.tensor(loss_weights, dtype=torch.float32, device=device),
        label_smoothing=0.08,
    )
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1.5e-2)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1e-6)
    scaler = torch.amp.GradScaler("cuda", enabled=(device.type == "cuda"))

    best_score = -1.0
    best_val_macro_f1 = -1.0
    best_val_top3 = -1.0
    best_state = None
    best_val_logits = None
    best_val_labels = None
    history = []
    t0_all = time.time()

    for epoch in range(1, epochs + 1):
        ep_t0 = time.time()
        model.train()
        running_loss = 0.0
        n_batches = 0

        for images, labels in train_loader:
            images = images.to(device, non_blocking=True)
            labels = labels.to(device, non_blocking=True)
            optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast(device_type=device.type, enabled=(device.type == "cuda")):
                logits = model(images)
                loss = criterion(logits, labels)
            scaler.scale(loss).backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=2.0)
            scaler.step(optimizer)
            scaler.update()
            running_loss += float(loss.item())
            n_batches += 1

        scheduler.step()
        train_loss = running_loss / max(1, n_batches)
        val_acc, val_top3, val_top5, val_macro_f1, val_bal_acc, val_logits, val_labels = _eval_loader(
            model, val_loader, device
        )
        ep_sec = time.time() - ep_t0

        history.append({
            "epoch": epoch,
            "train_loss": round(train_loss, 4),
            "val_accuracy": round(val_acc, 4),
            "val_top3_accuracy": round(val_top3, 4),
            "val_top5_accuracy": round(val_top5, 4),
            "val_macro_f1": round(val_macro_f1, 4),
            "val_balanced_accuracy": round(val_bal_acc, 4),
            "seconds": round(ep_sec, 1),
        })

        # Select checkpoint optimizing macro F1 + top-3 clinical differential quality
        composite = 0.7 * val_macro_f1 + 0.3 * val_top3
        marker = ""
        if composite > best_score:
            best_score = composite
            best_val_macro_f1 = val_macro_f1
            best_val_top3 = val_top3
            best_state = {k: v.cpu().clone() for k, v in model.state_dict().items()}
            best_val_logits = val_logits
            best_val_labels = val_labels
            marker = " *BEST*"

        print(
            f"Epoch {epoch:02d}/{epochs:02d} ({ep_sec:.1f}s) | loss={train_loss:.4f} | "
            f"top1={val_acc:.4f} | top3={val_top3:.4f} | top5={val_top5:.4f} | "
            f"macro_f1={val_macro_f1:.4f} | bal_acc={val_bal_acc:.4f}{marker}",
            flush=True,
        )

    assert best_state is not None and best_val_logits is not None and best_val_labels is not None
    temperature = fit_temperature_scaling(best_val_logits, best_val_labels)
    print(f"[CALIBRATION] Optimal 50+ clinical temperature scaling T = {temperature:.4f}", flush=True)

    # Fit per-class 1280-D OOD prototypes on the best weights for unknown/unsupported detection
    model.load_state_dict(best_state)
    ood_info = fit_clinical_ood_detector(model, train_eval_loader, val_loader, num_classes, device)
    print(
        f"[OOD] Fitted {num_classes} class prototypes (1280-D) | "
        f"ood_min_cosine={ood_info['ood_min_cosine']} | val_median={ood_info['val_cosine_median']}",
        flush=True,
    )

    ckpt_path = output_dir / CLINICAL_MODEL_FILENAME
    torch.save({
        "model_version": CLINICAL_MODEL_VERSION,
        "mode": "clinical",
        "architecture": "EfficientNet-B0",
        "num_classes": num_classes,
        "classes": supported_classes,
        "image_size": IMAGE_SIZE,
        "imagenet_mean": IMAGENET_MEAN.tolist(),
        "imagenet_std": IMAGENET_STD.tolist(),
        "temperature": temperature,
        "ood_centroids": ood_info["centroids"],
        "ood_min_cosine": ood_info["ood_min_cosine"],
        "best_val_macro_f1": round(best_val_macro_f1, 4),
        "best_val_top3_accuracy": round(best_val_top3, 4),
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "state_dict": best_state,
    }, ckpt_path)
    print(f"[SAVED] 50+ clinical model saved to {ckpt_path}", flush=True)

    fitz_counts = (
        {str(k): int(v) for k, v in splits_df["fitzpatrick_scale"].value_counts().sort_index().items()}
        if "fitzpatrick_scale" in splits_df.columns
        else {}
    )

    metadata = {
        "model_version": CLINICAL_MODEL_VERSION,
        "mode": "clinical",
        "architecture": "EfficientNet-B0 (PyTorch / torchvision transfer learning + 1280-D OOD prototypes)",
        "num_classes": num_classes,
        "classes": supported_classes,
        "excluded_sparse_classes": dropped,
        "temperature": temperature,
        "ood_min_cosine": ood_info["ood_min_cosine"],
        "dataset": CLINICAL_DATASET_CITATION,
        "fitzpatrick_distribution": fitz_counts,
        "split_strategy": "StratifiedGroupKFold grouped by patient_id / case_id / CleanPatrick nd_clique (zero leakage)",
        "imbalance_handling": "Damped inverse-frequency WeightedRandomSampler (pow 0.55) + class-weighted CrossEntropyLoss (pow 0.25, label_smoothing=0.08)",
        "split_counts": {
            "train_images": int(len(train_df)),
            "train_groups": int(train_df["group_id"].nunique()),
            "val_images": int(len(val_df)),
            "val_groups": int(val_df["group_id"].nunique()),
            "test_images": int(len(test_df)),
            "test_groups": int(test_df["group_id"].nunique()),
        },
        "training_config": {
            "epochs": epochs,
            "batch_size": batch_size,
            "learning_rate": lr,
            "device": str(device),
            "training_time_seconds": round(time.time() - t0_all, 1),
        },
        "best_val_macro_f1": round(best_val_macro_f1, 4),
        "best_val_top3_accuracy": round(best_val_top3, 4),
        "training_history": history,
        "trained_at": datetime.now(timezone.utc).isoformat(),
    }
    (output_dir / "clinical_model_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return metadata


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train DermaScan AI 50+ Skin Condition Clinical Model")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--epochs", type=int, default=18)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--lr", type=float, default=3.5e-4)
    parser.add_argument("--min-groups", type=int, default=18)
    parser.add_argument("--num-workers", type=int, default=2)
    args = parser.parse_args()
    train_clinical_model(
        manifest_path=args.manifest,
        output_dir=args.output_dir,
        epochs=args.epochs,
        batch_size=args.batch_size,
        lr=args.lr,
        min_groups_per_class=args.min_groups,
        num_workers=args.num_workers,
    )
