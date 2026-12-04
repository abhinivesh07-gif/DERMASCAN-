"""
Stage-1 Three-Class Screening EfficientNet-B0 Training Pipeline +
Feature-Space Out-of-Distribution (OOD) Detector & Validation Calibration.

Classes:
  0: normal_skin        — FairFace (CC BY 4.0) normal faces (1.25 portrait & 0.25 facial skin)
                          + 11k-Hands (MIT) normal dorsal & palmar human hands/wrists
  1: supported_lesion   — HAM10000 dermoscopic lesions + SCIN & PAD-UFES-20 clinical lesions
  2: unrelated_non_skin — Imagenette natural non-skin photographs (animals, vehicles, buildings, objects)

Strict patient/lesion/subject zero-leakage guarantees:
  - Reuses exact disjoint splits from HAM10000 (`splits.csv`), Clinical (`clinical_splits.csv`),
    FairFace (`data/normal_skin/manifest.csv`), 11k-Hands (`data/normal_hands/manifest.csv`),
    and Imagenette (`data/unrelated_photos/manifest.csv`).
  - `data/normal_arms/` (Wikimedia CC0/CC-BY arm photos) is NEVER used in training or validation —
    reserved 100% as an unseen external normal-arm test benchmark.
  - Fits 1280-D cosine-prototype OOD detector ONLY on the 5 in-distribution skin/face/hand/lesion
    domains so unrelated non-skin imagery is caught by BOTH the explicit `unrelated_non_skin` class
    AND the feature-space OOD detector.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
from PIL import Image
from sklearn.metrics import balanced_accuracy_score, f1_score
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler
from torchvision import transforms

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from ml.download_normal_skin_dataset import DATASET_CITATION as NORMAL_DATASET_CITATION
from ml.preprocess import IMAGE_SIZE, IMAGENET_MEAN, IMAGENET_STD
from ml.train import build_efficientnet_b0, fit_temperature_scaling, seed_everything

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = PROJECT_ROOT / "data"
SAVED_MODEL_DIR = PROJECT_ROOT / "backend" / "saved_model"

NORMAL_VS_LESION_CLASSES = ["normal_skin", "supported_lesion", "unrelated_non_skin"]
SCREENING_MODEL_FILENAME = "efficientnet_b0_normal_vs_lesion.pt"
SCREENING_MODEL_VERSION = "efficientnet_b0_normal_vs_lesion_v2.0"

IN_DIST_SKIN_DOMAINS = {"fairface_125", "fairface_025", "hands_11k", "ham10000", "clinical"}


class ScreeningDataset(Dataset):
    def __init__(self, df: pd.DataFrame, transform=None):
        self.paths = df["image_path"].tolist()
        self.labels = df["label_idx"].astype(int).tolist()
        self.domains = df["domain"].tolist()
        self.transform = transform

    def __len__(self) -> int:
        return len(self.labels)

    def __getitem__(self, idx: int):
        img = Image.open(self.paths[idx]).convert("RGB")
        if self.transform is not None:
            img = self.transform(img)
        return img, self.labels[idx], self.domains[idx]


def build_unified_screening_splits(
    data_root: Path = DATA_ROOT,
    model_dir: Path = SAVED_MODEL_DIR,
) -> pd.DataFrame:
    rows: List[Dict] = []

    # 1. Normal faces / facial skin (FairFace CC BY 4.0) -> Class 0
    ff_manifest = data_root / "normal_skin" / "manifest.csv"
    if not ff_manifest.exists():
        raise FileNotFoundError(f"FairFace manifest missing at {ff_manifest}")
    for _, r in pd.read_csv(ff_manifest).iterrows():
        p = Path(str(r["image_path"]))
        if not p.exists():
            continue
        framing = str(r.get("framing", "1.25"))
        rows.append({
            "image_path": str(p),
            "label": "normal_skin",
            "label_idx": 0,
            "split": str(r["split"]),
            "group_id": str(r["group_id"]),
            "domain": "fairface_125" if "1.25" in framing else "fairface_025",
            "source": "FairFace",
            "sub_label": str(r.get("race", "normal_face")),
        })

    # 2. Normal hands / wrists (11k-Hands MIT) -> Class 0
    hands_manifest = data_root / "normal_hands" / "manifest.csv"
    if hands_manifest.exists():
        for _, r in pd.read_csv(hands_manifest).iterrows():
            p = Path(str(r["image_path"]))
            if not p.exists():
                continue
            rows.append({
                "image_path": str(p),
                "label": "normal_skin",
                "label_idx": 0,
                "split": str(r["split"]),
                "group_id": str(r["group_id"]),
                "domain": "hands_11k",
                "source": "11k-Hands",
                "sub_label": "normal_hand",
            })

    # 3. HAM10000 dermoscopic lesions -> Class 1
    ham_splits_path = model_dir / "splits.csv"
    ham_img_dir = data_root / "ham10000" / "images"
    for _, r in pd.read_csv(ham_splits_path).iterrows():
        p = ham_img_dir / f"{r['image_id']}.jpg"
        if not p.exists():
            continue
        rows.append({
            "image_path": str(p),
            "label": "supported_lesion",
            "label_idx": 1,
            "split": str(r["split"]),
            "group_id": f"ham_{r['lesion_id']}",
            "domain": "ham10000",
            "source": "HAM10000",
            "sub_label": str(r["dx"]),
        })

    # 4. Clinical smartphone lesions (SCIN + PAD-UFES-20) -> Class 1
    clin_splits_path = model_dir / "clinical_splits.csv"
    if clin_splits_path.exists():
        for _, r in pd.read_csv(clin_splits_path).iterrows():
            p = Path(str(r["image_path"]))
            if not p.exists():
                continue
            rows.append({
                "image_path": str(p),
                "label": "supported_lesion",
                "label_idx": 1,
                "split": str(r["split"]),
                "group_id": f"clin_{r['group_id']}",
                "domain": "clinical",
                "source": str(r.get("source", "clinical")),
                "sub_label": str(r["label"]),
            })

    # 5. Unrelated natural non-skin photographs (Imagenette) -> Class 2
    unrel_manifest = data_root / "unrelated_photos" / "manifest.csv"
    if unrel_manifest.exists():
        for _, r in pd.read_csv(unrel_manifest).iterrows():
            p = Path(str(r["image_path"]))
            if not p.exists():
                continue
            rows.append({
                "image_path": str(p),
                "label": "unrelated_non_skin",
                "label_idx": 2,
                "split": str(r["split"]),
                "group_id": str(r["group_id"]),
                "domain": "unrelated",
                "source": "Imagenette",
                "sub_label": str(r.get("sub_label", "unrelated")),
            })

    combined = pd.DataFrame(rows)

    train_g = set(combined[combined["split"] == "train"]["group_id"])
    val_g = set(combined[combined["split"] == "val"]["group_id"])
    test_g = set(combined[combined["split"] == "test"]["group_id"])
    assert train_g.isdisjoint(val_g), "Data leakage between train and val!"
    assert train_g.isdisjoint(test_g), "Data leakage between train and test!"
    assert val_g.isdisjoint(test_g), "Data leakage between val and test!"

    return combined


@torch.no_grad()
def extract_features_and_logits(
    model: nn.Module,
    loader: DataLoader,
    device: torch.device,
) -> Tuple[torch.Tensor, torch.Tensor, torch.Tensor, List[str]]:
    model.eval()
    all_feats, all_logits, all_labels, all_domains = [], [], [], []
    for images, labels, domains in loader:
        images = images.to(device, non_blocking=True)
        with torch.amp.autocast(device_type=device.type, enabled=(device.type == "cuda")):
            feat_map = model.features(images)
            pooled = model.avgpool(feat_map).flatten(1)
            logits = model.classifier(pooled)
        all_feats.append(pooled.float().cpu())
        all_logits.append(logits.float().cpu())
        all_labels.append(labels.cpu())
        all_domains.extend(list(domains))
    return (
        torch.cat(all_feats, dim=0),
        torch.cat(all_logits, dim=0),
        torch.cat(all_labels, dim=0),
        all_domains,
    )


def fit_ood_detector(
    train_feats: torch.Tensor,
    train_domains: List[str],
    val_feats: torch.Tensor,
    val_logits: torch.Tensor,
    val_domains: List[str],
    temperature: float,
) -> Dict:
    """
    Fit 1280-D L2-normalized domain cosine prototypes strictly on IN-DISTRIBUTION skin domains
    (fairface_125, fairface_025, hands_11k, ham10000, clinical), calibrated on held-out
    in-distribution validation percentiles vs. unrelated validation photos.
    """
    train_norm = F.normalize(train_feats, p=2, dim=1)
    val_norm = F.normalize(val_feats, p=2, dim=1)

    skin_domains = sorted(d for d in set(train_domains) if d in IN_DIST_SKIN_DOMAINS)
    prototypes: Dict[str, List[float]] = {}
    proto_tensors = []

    for dom in skin_domains:
        mask = [d == dom for d in train_domains]
        dom_feats = train_norm[mask]
        centroid = F.normalize(dom_feats.mean(dim=0, keepdim=True), p=2, dim=1)[0]
        prototypes[dom] = centroid.numpy().tolist()
        proto_tensors.append(centroid)

    proto_mat = torch.stack(proto_tensors, dim=0)
    in_dist_val_mask = np.array([d in IN_DIST_SKIN_DOMAINS for d in val_domains], dtype=bool)
    val_sims = torch.matmul(val_norm[in_dist_val_mask], proto_mat.T)
    val_max_cos = val_sims.max(dim=1).values.numpy()

    val_energy = (-temperature * torch.logsumexp(val_logits[in_dist_val_mask] / max(temperature, 1e-4), dim=1)).numpy()

    p005_cos = float(np.percentile(val_max_cos, 0.5))
    p01_cos = float(np.percentile(val_max_cos, 1.0))
    min_cos_threshold = round(max(0.28, min(p005_cos * 0.92, p01_cos * 0.95)), 4)

    p995_energy = float(np.percentile(val_energy, 99.5))
    max_energy_threshold = round(p995_energy + 0.50, 4)

    return {
        "domains": skin_domains,
        "prototypes": prototypes,
        "ood_min_cosine": min_cos_threshold,
        "ood_max_energy": max_energy_threshold,
        "val_cosine_p005": round(p005_cos, 4),
        "val_cosine_p01": round(p01_cos, 4),
        "val_cosine_median": round(float(np.median(val_max_cos)), 4),
        "val_energy_p995": round(p995_energy, 4),
    }


def calibrate_validation_thresholds(
    val_logits: torch.Tensor,
    val_labels: torch.Tensor,
    temperature: float,
) -> Dict[str, float]:
    probs = torch.softmax(val_logits / max(temperature, 1e-4), dim=1).numpy()
    y_true = val_labels.numpy()
    p_normal = probs[:, 0]
    p_lesion = probs[:, 1]
    p_unrel = probs[:, 2]

    # Select normal_threshold so false-negative rate on real lesions <= 1.0% on validation
    chosen_normal_th = 0.72
    lesion_mask = y_true == 1
    for th in np.linspace(0.65, 0.92, 28):
        missed = float(np.mean(p_normal[lesion_mask] >= th)) if lesion_mask.any() else 0.0
        if missed <= 0.01:
            chosen_normal_th = float(th)
            break

    chosen_lesion_th = 0.55
    chosen_unrelated_th = 0.40  # Unrelated/non-skin >= 40% -> INCONCLUSIVE safely

    unrel_mask = p_unrel >= chosen_unrelated_th
    pred_normal = (~unrel_mask) & (p_normal >= chosen_normal_th)
    pred_lesion = (~unrel_mask) & (~pred_normal) & (p_lesion >= chosen_lesion_th)

    return {
        "normal_threshold": round(chosen_normal_th, 4),
        "lesion_threshold": round(chosen_lesion_th, 4),
        "unrelated_threshold": round(chosen_unrelated_th, 4),
        "val_normal_specificity_at_th": round(float(np.mean(pred_normal[y_true == 0])), 4),
        "val_lesion_sensitivity_at_th": round(float(np.mean(pred_lesion[y_true == 1])), 4),
        "val_unrelated_rejection_at_th": round(float(np.mean(unrel_mask[y_true == 2])), 4) if (y_true == 2).any() else 0.0,
        "val_lesion_missed_as_normal_rate": round(float(np.mean(pred_normal[y_true == 1])), 4),
    }


def train_screening_model(
    data_root: Path = DATA_ROOT,
    output_dir: Path = SAVED_MODEL_DIR,
    epochs: int = 6,
    batch_size: int = 32,
    samples_per_epoch: int = 8400,
    lr: float = 3e-4,
    num_workers: int = 2,
    seed: int = 42,
) -> Dict:
    seed_everything(seed)
    output_dir.mkdir(parents=True, exist_ok=True)

    splits_df = build_unified_screening_splits(data_root=data_root, model_dir=output_dir)
    splits_df.to_csv(output_dir / "normal_vs_lesion_splits.csv", index=False)

    train_df = splits_df[splits_df["split"] == "train"].reset_index(drop=True)
    val_df = splits_df[splits_df["split"] == "val"].reset_index(drop=True)
    test_df = splits_df[splits_df["split"] == "test"].reset_index(drop=True)

    print(f"[DATA] 3-Class Stage-1 Splits -> Train: {len(train_df)} | Val: {len(val_df)} | Test: {len(test_df)}", flush=True)
    print(f"[DATA] Train domains: {train_df['domain'].value_counts().to_dict()}", flush=True)
    print(f"[DATA] Val domains  : {val_df['domain'].value_counts().to_dict()}", flush=True)
    print(f"[DATA] Test domains : {test_df['domain'].value_counts().to_dict()}", flush=True)

    train_transform = transforms.Compose([
        transforms.RandomResizedCrop(IMAGE_SIZE, scale=(0.68, 1.0)),
        transforms.RandomHorizontalFlip(p=0.5),
        transforms.RandomRotation(degrees=22),
        transforms.ColorJitter(brightness=0.20, contrast=0.20, saturation=0.15, hue=0.02),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN.tolist(), std=IMAGENET_STD.tolist()),
    ])
    eval_transform = transforms.Compose([
        transforms.Resize((IMAGE_SIZE, IMAGE_SIZE)),
        transforms.ToTensor(),
        transforms.Normalize(mean=IMAGENET_MEAN.tolist(), std=IMAGENET_STD.tolist()),
    ])

    train_ds = ScreeningDataset(train_df, transform=train_transform)
    train_eval_ds = ScreeningDataset(train_df, transform=eval_transform)
    val_ds = ScreeningDataset(val_df, transform=eval_transform)

    # Balanced multi-domain weights:
    # normal_skin (fairface_125 + fairface_025 + hands_11k) ~ 42%
    # supported_lesion (ham10000 + clinical)                ~ 42%
    # unrelated_non_skin (unrelated)                        ~ 16%
    target_domain_share = {
        "fairface_125": 0.14,
        "fairface_025": 0.14,
        "hands_11k": 0.14,
        "ham10000": 0.21,
        "clinical": 0.21,
        "unrelated": 0.16,
    }
    dom_counts = train_df["domain"].value_counts().to_dict()
    sample_weights = np.array(
        [target_domain_share.get(d, 0.1) / max(1, dom_counts[d]) for d in train_df["domain"]],
        dtype=np.float64,
    )
    sampler = WeightedRandomSampler(
        weights=torch.from_numpy(sample_weights).double(),
        num_samples=min(samples_per_epoch, len(train_ds)),
        replacement=True,
    )

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"[TRAIN] 3-Class Stage-1 EfficientNet-B0 on {device}", flush=True)

    pin_mem = device.type == "cuda"
    train_loader = DataLoader(train_ds, batch_size=batch_size, sampler=sampler, num_workers=num_workers, pin_memory=pin_mem, drop_last=True)
    val_loader = DataLoader(val_ds, batch_size=batch_size * 2, shuffle=False, num_workers=num_workers, pin_memory=pin_mem)

    model = build_efficientnet_b0(num_classes=3, pretrained=True).to(device)
    criterion = nn.CrossEntropyLoss(
        weight=torch.tensor([1.0, 1.15, 1.05], dtype=torch.float32, device=device),
        label_smoothing=0.03,
    )
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-2)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1e-6)
    scaler = torch.amp.GradScaler("cuda", enabled=(device.type == "cuda"))

    best_f1 = -1.0
    best_state = None
    best_val_feats = None
    best_val_logits = None
    best_val_labels = None
    best_val_domains = None
    history = []
    t_start = time.time()

    for epoch in range(1, epochs + 1):
        ep_t0 = time.time()
        model.train()
        running_loss = 0.0
        n_batches = 0
        for images, labels, _doms in train_loader:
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

        v_feats, v_logits, v_labels, v_domains = extract_features_and_logits(model, val_loader, device)
        v_pred = torch.argmax(v_logits, dim=1).numpy()
        y_true = v_labels.numpy()
        v_acc = float(np.mean(v_pred == y_true))
        v_bal = float(balanced_accuracy_score(y_true, v_pred))
        v_f1 = float(f1_score(y_true, v_pred, average="macro", zero_division=0))
        ep_sec = time.time() - ep_t0

        history.append({
            "epoch": epoch,
            "train_loss": round(train_loss, 4),
            "val_accuracy": round(v_acc, 4),
            "val_balanced_accuracy": round(v_bal, 4),
            "val_macro_f1": round(v_f1, 4),
            "seconds": round(ep_sec, 1),
        })

        marker = ""
        if v_f1 > best_f1:
            best_f1 = v_f1
            best_state = {k: v.cpu().clone() for k, v in model.state_dict().items()}
            best_val_feats = v_feats
            best_val_logits = v_logits
            best_val_labels = v_labels
            best_val_domains = v_domains
            marker = " *BEST*"

        print(
            f"Epoch {epoch:02d}/{epochs:02d} ({ep_sec:.1f}s) | loss={train_loss:.4f} | "
            f"val_acc={v_acc:.4f} | val_macro_f1={v_f1:.4f} | val_bal={v_bal:.4f}{marker}",
            flush=True,
        )

    total_time = time.time() - t_start
    assert best_state is not None and best_val_logits is not None and best_val_labels is not None

    model.load_state_dict(best_state)
    model.to(device)
    model.eval()

    temperature = fit_temperature_scaling(best_val_logits, best_val_labels)
    thresholds = calibrate_validation_thresholds(best_val_logits, best_val_labels, temperature)
    print(f"[CALIBRATION] T={temperature:.4f} | thresholds={thresholds}", flush=True)

    train_eval_loader = DataLoader(train_eval_ds, batch_size=batch_size * 2, shuffle=False, num_workers=num_workers, pin_memory=pin_mem)
    tr_feats, _tr_logits, _tr_labels, tr_domains = extract_features_and_logits(model, train_eval_loader, device)
    ood_config = fit_ood_detector(
        train_feats=tr_feats,
        train_domains=tr_domains,
        val_feats=best_val_feats,
        val_logits=best_val_logits,
        val_domains=best_val_domains,
        temperature=temperature,
    )
    print(f"[OOD] min_cos={ood_config['ood_min_cosine']} | max_energy={ood_config['ood_max_energy']}", flush=True)

    ckpt_path = output_dir / SCREENING_MODEL_FILENAME
    torch.save({
        "model_version": SCREENING_MODEL_VERSION,
        "architecture": "EfficientNet-B0",
        "num_classes": 3,
        "classes": NORMAL_VS_LESION_CLASSES,
        "image_size": IMAGE_SIZE,
        "imagenet_mean": IMAGENET_MEAN.tolist(),
        "imagenet_std": IMAGENET_STD.tolist(),
        "temperature": temperature,
        "thresholds": thresholds,
        "ood_config": ood_config,
        "best_val_macro_f1": round(best_f1, 4),
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "state_dict": best_state,
    }, ckpt_path)
    print(f"[SAVED] {ckpt_path}", flush=True)

    metadata = {
        "model_version": SCREENING_MODEL_VERSION,
        "mode": "normal_vs_lesion",
        "architecture": "EfficientNet-B0 (PyTorch / torchvision transfer learning)",
        "classes": NORMAL_VS_LESION_CLASSES,
        "temperature": temperature,
        "thresholds": thresholds,
        "ood_summary": {k: v for k, v in ood_config.items() if k != "prototypes"},
        "datasets": {
            "normal_faces": NORMAL_DATASET_CITATION,
            "normal_hands": {
                "name": "11k Hands (Dorsal & Palmar Human Hands / Wrists)",
                "source_url": "https://huggingface.co/datasets/ryushinn/11k-Hands",
                "license": "MIT",
            },
            "unrelated_non_skin": {
                "name": "Imagenette (Natural Non-Skin Objects)",
                "source_url": "https://huggingface.co/datasets/Multimodal-Fatima/Imagenette_validation",
                "license": "Apache-2.0 / ImageNet",
            },
            "supported_lesion_sources": [
                "HAM10000 (10,015 dermoscopic images, lesion_id disjoint splits)",
                "SCIN + PAD-UFES-20 (5,214 smartphone clinical images, patient/case disjoint splits)",
            ],
        },
        "split_strategy": "Strict patient/lesion/subject disjoint splits; Wikimedia CC0/CC-BY normal arms held out 100% unseen",
        "split_counts": {
            "train_images": int(len(train_df)),
            "val_images": int(len(val_df)),
            "test_images": int(len(test_df)),
            "train_by_domain": train_df["domain"].value_counts().to_dict(),
            "val_by_domain": val_df["domain"].value_counts().to_dict(),
            "test_by_domain": test_df["domain"].value_counts().to_dict(),
        },
        "training_config": {
            "epochs": epochs,
            "batch_size": batch_size,
            "samples_per_epoch": samples_per_epoch,
            "learning_rate": lr,
            "device": str(device),
            "training_time_seconds": round(total_time, 1),
        },
        "best_val_macro_f1": round(best_f1, 4),
        "training_history": history,
        "trained_at": datetime.now(timezone.utc).isoformat(),
    }
    (output_dir / "normal_vs_lesion_model_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return metadata


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train Stage-1 3-Class Screening EfficientNet-B0")
    parser.add_argument("--epochs", type=int, default=6)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--samples-per-epoch", type=int, default=8400)
    args = parser.parse_args()
    train_screening_model(epochs=args.epochs, batch_size=args.batch_size, samples_per_epoch=args.samples_per_epoch)
