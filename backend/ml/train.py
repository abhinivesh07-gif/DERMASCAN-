"""
HAM10000 EfficientNet-B0 Transfer Learning Training Pipeline.

Key scientific safeguards:
1. Dataset inspection verified on HAM10000 (10,015 images across 7,470 unique lesions,
   7 pigmented-lesion classes: akiec, bcc, bkl, df, mel, nv, vasc).
2. Zero data leakage: splits are constructed at the lesion_id level using
   StratifiedGroupKFold (~70% train / ~15% validation / ~15% test), asserting
   disjoint lesion_id sets across all three splits.
3. Class imbalance handling: damped inverse-frequency WeightedRandomSampler +
   class-weighted CrossEntropyLoss with mild label smoothing (0.05).
4. Post-hoc Temperature Scaling fit on the held-out validation set to calibrate
   softmax probabilities so confidence scores are honest and not overconfident.
5. Saves deterministic splits.csv, best model checkpoint, and model_metadata.json
   for 100% offline inference and reproducible evaluation.
"""

from __future__ import annotations

import argparse
import json
import random
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
from PIL import Image
from sklearn.metrics import balanced_accuracy_score, f1_score
from sklearn.model_selection import StratifiedGroupKFold
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler
from torchvision import models, transforms

from ml.categories import DATASET_CITATION, HAM10000_CLASSES
from ml.preprocess import IMAGE_SIZE, IMAGENET_MEAN, IMAGENET_STD

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA_DIR = PROJECT_ROOT / "data" / "ham10000"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "backend" / "saved_model"
MODEL_FILENAME = "efficientnet_b0_ham10000.pt"
MODEL_VERSION = "efficientnet_b0_ham10000_v1.0"


def seed_everything(seed: int = 42) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def build_efficientnet_b0(num_classes: int = 7, pretrained: bool = True) -> nn.Module:
    weights = models.EfficientNet_B0_Weights.IMAGENET1K_V1 if pretrained else None
    model = models.efficientnet_b0(weights=weights)
    in_features = model.classifier[1].in_features
    model.classifier = nn.Sequential(
        nn.Dropout(p=0.35, inplace=True),
        nn.Linear(in_features, num_classes),
    )
    return model


class HAM10000Dataset(Dataset):
    def __init__(self, df: pd.DataFrame, images_dir: Path, transform=None):
        self.image_paths = [images_dir / f"{img_id}.jpg" for img_id in df["image_id"].tolist()]
        self.labels = df["label_idx"].astype(int).tolist()
        self.transform = transform

    def __len__(self) -> int:
        return len(self.labels)

    def __getitem__(self, idx: int):
        img = Image.open(self.image_paths[idx]).convert("RGB")
        if self.transform is not None:
            img = self.transform(img)
        return img, self.labels[idx]


def create_leak_free_splits(meta_df: pd.DataFrame, seed: int = 42) -> pd.DataFrame:
    """
    Create ~70% train / ~15% val / ~15% test splits grouped strictly by lesion_id.
    """
    df = meta_df.copy()
    df = df[df["dx"].isin(HAM10000_CLASSES)].reset_index(drop=True)
    class_to_idx = {c: i for i, c in enumerate(HAM10000_CLASSES)}
    df["label_idx"] = df["dx"].map(class_to_idx)

    # First split off ~15% test using StratifiedGroupKFold (n_splits=7 -> ~14.3% test)
    sgkf_test = StratifiedGroupKFold(n_splits=7, shuffle=True, random_state=seed)
    trainval_idx, test_idx = next(sgkf_test.split(df, df["label_idx"], groups=df["lesion_id"]))

    trainval_df = df.iloc[trainval_idx].reset_index(drop=True)
    test_df = df.iloc[test_idx].copy()
    test_df["split"] = "test"

    # Split remaining ~85.7% into train (~71.4%) and val (~14.3%) via 6-fold StratifiedGroupKFold
    sgkf_val = StratifiedGroupKFold(n_splits=6, shuffle=True, random_state=seed + 1)
    train_idx, val_idx = next(
        sgkf_val.split(trainval_df, trainval_df["label_idx"], groups=trainval_df["lesion_id"])
    )

    train_df = trainval_df.iloc[train_idx].copy()
    train_df["split"] = "train"
    val_df = trainval_df.iloc[val_idx].copy()
    val_df["split"] = "val"

    # Strict leak-free assertion on lesion_id
    train_lesions = set(train_df["lesion_id"])
    val_lesions = set(val_df["lesion_id"])
    test_lesions = set(test_df["lesion_id"])
    assert train_lesions.isdisjoint(val_lesions), "Data leakage between train and val lesion_id!"
    assert train_lesions.isdisjoint(test_lesions), "Data leakage between train and test lesion_id!"
    assert val_lesions.isdisjoint(test_lesions), "Data leakage between val and test lesion_id!"

    combined = pd.concat([train_df, val_df, test_df], ignore_index=True)
    return combined


def fit_temperature_scaling(logits: torch.Tensor, labels: torch.Tensor) -> float:
    """
    Optimize a single scalar temperature T > 0 on validation logits to minimize NLL,
    producing well-calibrated posterior probabilities without distorting accuracy.
    """
    log_temp = torch.zeros(1, requires_grad=True)
    optimizer = torch.optim.LBFGS([log_temp], lr=0.05, max_iter=100)
    criterion = nn.CrossEntropyLoss()

    def closure():
        optimizer.zero_grad()
        temp = torch.exp(log_temp).clamp(min=0.25, max=5.0)
        loss = criterion(logits / temp, labels)
        loss.backward()
        return loss

    optimizer.step(closure)
    temperature = float(torch.exp(log_temp).clamp(min=0.25, max=5.0).item())
    return round(temperature, 4)


@torch.no_grad()
def evaluate_loader(
    model: nn.Module,
    loader: DataLoader,
    device: torch.device,
) -> Tuple[float, float, float, torch.Tensor, torch.Tensor]:
    model.eval()
    all_logits: List[torch.Tensor] = []
    all_labels: List[torch.Tensor] = []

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
    macro_f1 = float(f1_score(y_true, preds, average="macro", zero_division=0))
    bal_acc = float(balanced_accuracy_score(y_true, preds))
    return acc, macro_f1, bal_acc, logits_cat, labels_cat


def train_model(
    data_dir: Path = DEFAULT_DATA_DIR,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    epochs: int = 12,
    batch_size: int = 32,
    lr: float = 3e-4,
    num_workers: int = 2,
    seed: int = 42,
) -> Dict:
    seed_everything(seed)
    output_dir.mkdir(parents=True, exist_ok=True)

    meta_path = data_dir / "HAM10000_metadata.csv"
    images_dir = data_dir / "images"
    if not meta_path.exists() or not images_dir.exists():
        raise FileNotFoundError(
            f"HAM10000 dataset not found in {data_dir}. Run `python backend/ml/download_dataset.py` first."
        )

    meta_df = pd.read_csv(meta_path)
    meta_df = meta_df[
        meta_df["image_id"].apply(lambda x: (images_dir / f"{x}.jpg").exists())
    ].reset_index(drop=True)

    print(f"[DATA] Loaded {len(meta_df)} verified HAM10000 images across {meta_df['lesion_id'].nunique()} lesions.", flush=True)

    splits_df = create_leak_free_splits(meta_df, seed=seed)
    splits_path = output_dir / "splits.csv"
    splits_df.to_csv(splits_path, index=False)

    train_df = splits_df[splits_df["split"] == "train"].reset_index(drop=True)
    val_df = splits_df[splits_df["split"] == "val"].reset_index(drop=True)
    test_df = splits_df[splits_df["split"] == "test"].reset_index(drop=True)

    print(
        f"[SPLITS] Lesion-grouped leak-free splits -> "
        f"Train: {len(train_df)} ({train_df['lesion_id'].nunique()} lesions) | "
        f"Val: {len(val_df)} ({val_df['lesion_id'].nunique()} lesions) | "
        f"Test: {len(test_df)} ({test_df['lesion_id'].nunique()} lesions)",
        flush=True,
    )

    train_transform = transforms.Compose([
        transforms.RandomResizedCrop(IMAGE_SIZE, scale=(0.78, 1.0)),
        transforms.RandomHorizontalFlip(p=0.5),
        transforms.RandomVerticalFlip(p=0.5),
        transforms.RandomRotation(degrees=25),
        transforms.ColorJitter(brightness=0.15, contrast=0.15, saturation=0.12, hue=0.02),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN.tolist(), std=IMAGENET_STD.tolist()),
    ])

    eval_transform = transforms.Compose([
        transforms.Resize((IMAGE_SIZE, IMAGE_SIZE)),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN.tolist(), std=IMAGENET_STD.tolist()),
    ])

    train_ds = HAM10000Dataset(train_df, images_dir, transform=train_transform)
    val_ds = HAM10000Dataset(val_df, images_dir, transform=eval_transform)

    # Imbalance handling: damped inverse-frequency sampler + mild class weights
    class_counts = np.bincount(train_df["label_idx"].values, minlength=len(HAM10000_CLASSES)).astype(np.float64)
    # Sqrt inverse frequency balances minority recall without collapsing majority precision
    sample_class_weights = 1.0 / np.sqrt(np.maximum(class_counts, 1.0))
    sample_weights = sample_class_weights[train_df["label_idx"].values]
    sampler = WeightedRandomSampler(
        weights=torch.from_numpy(sample_weights).double(),
        num_samples=len(train_ds),
        replacement=True,
    )

    loss_weights = (class_counts.sum() / (len(HAM10000_CLASSES) * np.maximum(class_counts, 1.0))) ** 0.35
    loss_weights = loss_weights / loss_weights.mean()

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"[TRAIN] Using device: {device}" + (f" ({torch.cuda.get_device_name(0)})" if device.type == "cuda" else ""), flush=True)

    pin_mem = device.type == "cuda"
    train_loader = DataLoader(
        train_ds,
        batch_size=batch_size,
        sampler=sampler,
        num_workers=num_workers,
        pin_memory=pin_mem,
        drop_last=True,
    )
    val_loader = DataLoader(
        val_ds,
        batch_size=batch_size * 2,
        shuffle=False,
        num_workers=num_workers,
        pin_memory=pin_mem,
    )

    model = build_efficientnet_b0(num_classes=len(HAM10000_CLASSES), pretrained=True).to(device)
    criterion = nn.CrossEntropyLoss(
        weight=torch.tensor(loss_weights, dtype=torch.float32, device=device),
        label_smoothing=0.04,
    )
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-2)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1e-6)
    scaler = torch.amp.GradScaler("cuda", enabled=(device.type == "cuda"))

    best_macro_f1 = -1.0
    best_state = None
    best_val_logits = None
    best_val_labels = None
    history = []
    t_start = time.time()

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
            scaler.step(optimizer)
            scaler.update()

            running_loss += float(loss.item())
            n_batches += 1

        scheduler.step()
        train_loss = running_loss / max(1, n_batches)

        val_acc, val_macro_f1, val_bal_acc, val_logits, val_labels = evaluate_loader(model, val_loader, device)
        ep_sec = time.time() - ep_t0

        history.append({
            "epoch": epoch,
            "train_loss": round(train_loss, 4),
            "val_accuracy": round(val_acc, 4),
            "val_macro_f1": round(val_macro_f1, 4),
            "val_balanced_accuracy": round(val_bal_acc, 4),
            "lr": round(optimizer.param_groups[0]["lr"], 7),
            "seconds": round(ep_sec, 1),
        })

        marker = ""
        if val_macro_f1 > best_macro_f1:
            best_macro_f1 = val_macro_f1
            best_state = {k: v.cpu().clone() for k, v in model.state_dict().items()}
            best_val_logits = val_logits
            best_val_labels = val_labels
            marker = " *BEST*"

        print(
            f"Epoch {epoch:02d}/{epochs:02d} ({ep_sec:.1f}s) | "
            f"loss={train_loss:.4f} | val_acc={val_acc:.4f} | "
            f"val_macro_f1={val_macro_f1:.4f} | val_bal_acc={val_bal_acc:.4f}{marker}",
            flush=True,
        )

    total_time = time.time() - t_start
    assert best_state is not None and best_val_logits is not None and best_val_labels is not None

    # Calibrate confidence probabilities with Temperature Scaling on validation logits
    temperature = fit_temperature_scaling(best_val_logits, best_val_labels)
    print(f"[CALIBRATION] Optimal validation temperature scaling T = {temperature:.4f}", flush=True)

    checkpoint_path = output_dir / MODEL_FILENAME
    checkpoint = {
        "model_version": MODEL_VERSION,
        "architecture": "EfficientNet-B0",
        "num_classes": len(HAM10000_CLASSES),
        "classes": HAM10000_CLASSES,
        "image_size": IMAGE_SIZE,
        "imagenet_mean": IMAGENET_MEAN.tolist(),
        "imagenet_std": IMAGENET_STD.tolist(),
        "temperature": temperature,
        "best_val_macro_f1": round(best_macro_f1, 4),
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "state_dict": best_state,
    }
    torch.save(checkpoint, checkpoint_path)
    print(f"[SAVED] Model checkpoint saved to {checkpoint_path}", flush=True)

    metadata = {
        "model_version": MODEL_VERSION,
        "architecture": "EfficientNet-B0 (PyTorch / torchvision transfer learning)",
        "backbone_pretrained": "ImageNet-1K (IMAGENET1K_V1)",
        "input_size": [3, IMAGE_SIZE, IMAGE_SIZE],
        "classes": HAM10000_CLASSES,
        "temperature": temperature,
        "dataset": DATASET_CITATION,
        "split_strategy": "StratifiedGroupKFold grouped by lesion_id (zero patient/lesion leakage)",
        "imbalance_handling": "Damped inverse-frequency WeightedRandomSampler (pow 0.5) + class-weighted CrossEntropyLoss (pow 0.35, label_smoothing=0.04)",
        "split_counts": {
            "train_images": int(len(train_df)),
            "train_lesions": int(train_df["lesion_id"].nunique()),
            "val_images": int(len(val_df)),
            "val_lesions": int(val_df["lesion_id"].nunique()),
            "test_images": int(len(test_df)),
            "test_lesions": int(test_df["lesion_id"].nunique()),
        },
        "training_config": {
            "epochs": epochs,
            "batch_size": batch_size,
            "learning_rate": lr,
            "optimizer": "AdamW",
            "scheduler": "CosineAnnealingLR",
            "seed": seed,
            "device": str(device),
            "training_time_seconds": round(total_time, 1),
        },
        "best_val_macro_f1": round(best_macro_f1, 4),
        "training_history": history,
        "trained_at": datetime.now(timezone.utc).isoformat(),
    }

    meta_out = output_dir / "model_metadata.json"
    meta_out.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"[SAVED] Metadata saved to {meta_out}", flush=True)
    return metadata


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train DermaScan AI EfficientNet-B0 on HAM10000")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--lr", type=float, default=3e-4)
    parser.add_argument("--num-workers", type=int, default=2)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    train_model(
        data_dir=args.data_dir,
        output_dir=args.output_dir,
        epochs=args.epochs,
        batch_size=args.batch_size,
        lr=args.lr,
        num_workers=args.num_workers,
        seed=args.seed,
    )
