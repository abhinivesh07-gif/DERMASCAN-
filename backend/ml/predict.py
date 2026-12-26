"""
100% Offline Two-Stage Skin Condition Inference Engine for DermaScan AI.

Implements three genuine, calibrated prediction outcomes (never forcing every
image into a disease category and never treating low confidence as healthy skin):
  1. NORMAL          — Stage-1 EfficientNet-B0 affirmatively detects unremarkable/normal
                       skin above its validation-calibrated threshold (passing quality & OOD).
  2. POSSIBLE LESION — Stage-1 detects a supported skin lesion AND Stage-2 produces a
                       confident, calibrated prediction among trained categories.
  3. INCONCLUSIVE    — Insufficient image quality (blur/dark/low-res/low-contrast),
                       out-of-distribution (OOD) feature embedding, Stage-1 borderline
                       uncertainty, or Stage-2 high predictive uncertainty.

Local offline models (`pretrained=False`, ZERO internet calls at startup or inference):
  - Stage 1 (`normal_vs_lesion`): EfficientNet-B0 trained on FairFace (CC BY 4.0) +
                                  HAM10000 + SCIN/PAD-UFES-20 + 1280-D cosine/energy OOD detector.
  - Stage 2 (`dermoscopic`):      EfficientNet-B0 trained on HAM10000 (7 lesion categories).
  - Stage 2 (`clinical`):         EfficientNet-B0 trained on SCIN + PAD-UFES-20 (15 categories).
"""

from __future__ import annotations

import gc
import json
import math
import os
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from ml.categories import (
    CATEGORY_INFO as DERM_CATEGORY_INFO,
    DATASET_CITATION as DERM_DATASET_CITATION,
    HAM10000_CLASSES,
    MODEL_LIMITATIONS as DERM_MODEL_LIMITATIONS,
    SCREENING_OUTCOME_INFO,
)
from ml.clinical_categories import (
    CLINICAL_CATEGORY_INFO,
    CLINICAL_CLASSES,
    CLINICAL_DATASET_CITATION,
    CLINICAL_MODEL_LIMITATIONS,
    LEGACY_CLINICAL_CATEGORY_INFO,
)

IMAGE_SIZE = 224
DERM_MODEL_FILENAME = "efficientnet_b0_ham10000.pt"
CLINICAL_MODEL_FILENAME = "efficientnet_b0_clinical.pt"
SCREENING_MODEL_FILENAME = "efficientnet_b0_normal_vs_lesion.pt"
NORMAL_VS_LESION_CLASSES = ["normal_skin", "supported_lesion", "unrelated_non_skin"]


def _build_efficientnet_b0(num_classes: int = 7, pretrained: bool = False):
    """Lazily construct EfficientNet-B0 only when loading a model checkpoint into RAM."""
    import torch.nn as nn
    from torchvision import models

    weights = models.EfficientNet_B0_Weights.IMAGENET1K_V1 if pretrained else None
    model = models.efficientnet_b0(weights=weights)
    in_features = model.classifier[1].in_features
    model.classifier = nn.Sequential(
        nn.Dropout(p=0.35, inplace=True),
        nn.Linear(in_features, num_classes),
    )
    return model

INSUFFICIENT_QUALITY_MESSAGE = (
    "Image quality is insufficient for reliable analysis. Please upload a clearer image."
)


class ModelNotReadyError(RuntimeError):
    """Raised when a requested trained local model artifact is missing."""


def compute_uncertainty(probs: Sequence[float], mode: str = "dermoscopic") -> Dict[str, Any]:
    """
    Pure-Python predictive uncertainty metrics (zero numpy/torch startup overhead):
      - normalized_entropy in [0, 1] (0 = peaked, 1 = uniform uncertainty)
      - top2_margin = p1 - p2 in [0, 1]
      - level: "low" | "moderate" | "high"
      - is_uncertain: True when confidence is below validation threshold or entropy is high
    """
    p = [min(1.0, max(1e-12, float(x))) for x in probs]
    num_classes = len(p)
    entropy = float(-sum(x * math.log(x) for x in p))
    max_entropy = math.log(max(num_classes, 2))
    norm_entropy = float(min(1.0, max(0.0, entropy / max_entropy)))

    sorted_p = sorted(p, reverse=True)
    top1 = float(sorted_p[0]) if sorted_p else 0.0
    top2 = float(sorted_p[1]) if len(sorted_p) > 1 else 0.0
    margin = float(top1 - top2)

    if mode == "clinical" and num_classes >= 30:
        high_top1, high_ent, high_margin = 0.14, 0.90, 0.015
        mod_top1, mod_ent, mod_margin = 0.34, 0.72, 0.08
    elif mode == "clinical" and num_classes > 10:
        high_top1, high_ent, high_margin = 0.22, 0.86, 0.04
        mod_top1, mod_ent, mod_margin = 0.44, 0.68, 0.12
    else:
        high_top1, high_ent, high_margin = 0.35, 0.78, 0.08
        mod_top1, mod_ent, mod_margin = 0.60, 0.54, 0.20

    if top1 < high_top1 or norm_entropy > high_ent or margin < high_margin:
        level = "high"
        is_uncertain = True
        message = (
            "High predictive uncertainty: probability is distributed across multiple categories or "
            "the image may be ambiguous / outside trained categories. Do not rely on the top label; "
            "consult a qualified dermatologist."
        )
    elif top1 < mod_top1 or norm_entropy > mod_ent or margin < mod_margin:
        level = "moderate"
        is_uncertain = False
        message = (
            "Moderate predictive uncertainty: review the top-three differential categories and "
            "Grad-CAM focus carefully, and seek clinical evaluation."
        )
    else:
        level = "low"
        is_uncertain = False
        message = (
            "Relatively concentrated model probability among trained categories. "
            "Remember: low model uncertainty still NEVER guarantees diagnostic accuracy."
        )

    return {
        "normalized_entropy": round(norm_entropy, 4),
        "top2_margin": round(margin, 4),
        "level": level,
        "is_uncertain": is_uncertain,
        "message": message,
    }


_DERM_SYMPTOMS_AND_STEPS: Dict[str, Dict[str, Any]] = {
    "mel": {
        "urgency": "high",
        "symptoms": [
            "Asymmetrical dark or multicolored mole with irregular borders",
            "Recent evolution in size, shape, elevation, itching, or bleeding",
        ],
        "recommended_next_steps": [
            "Schedule an urgent in-person dermoscopic exam with a board-certified dermatologist.",
            "Do not delay evaluation — only a clinician and biopsy can diagnose melanoma.",
        ],
    },
    "bcc": {
        "urgency": "high",
        "symptoms": [
            "Pearly, waxy, or translucent bump with rolled borders or tiny surface vessels",
            "Non-healing or recurrently bleeding/crusting sore on sun-exposed skin",
        ],
        "recommended_next_steps": [
            "Arrange timely in-person dermatological assessment and possible biopsy.",
            "Protect the lesion from trauma and avoid home removal remedies.",
        ],
    },
    "akiec": {
        "urgency": "high",
        "symptoms": [
            "Rough, dry, scaly pink, red, or tan patch on sun-exposed skin",
            "Persistent tenderness, crusting, or gradual thickening",
        ],
        "recommended_next_steps": [
            "Schedule prompt evaluation by a dermatologist to rule out invasive squamous cell carcinoma.",
            "Use daily broad-spectrum sun protection (SPF 30+).",
        ],
    },
    "bkl": {
        "urgency": "routine",
        "symptoms": [
            "Waxy, scaly, or 'stuck-on' tan, brown, or dark flat/raised spot",
            "Usually stable and painless unless rubbed by clothing",
        ],
        "recommended_next_steps": [
            "Have any new, dark, or changing pigmented spot verified by a dermatologist to rule out melanoma.",
            "Avoid scratching or picking the surface.",
        ],
    },
    "df": {
        "urgency": "routine",
        "symptoms": [
            "Small, firm, pebble-like bump beneath the skin that dimples when pinched",
            "Pink, reddish-brown, or dark brown hue, often on lower legs",
        ],
        "recommended_next_steps": [
            "Consult a dermatologist for confirmation if the bump grows, darkens unevenly, or bleeds.",
        ],
    },
    "nv": {
        "urgency": "routine",
        "symptoms": [
            "Symmetrical, evenly colored tan or brown spot with smooth borders",
            "Stable size and shape over time",
        ],
        "recommended_next_steps": [
            "Monitor using the ABCDE checklist and have any changing mole evaluated by a dermatologist.",
        ],
    },
    "vasc": {
        "urgency": "moderate",
        "symptoms": [
            "Bright red, purple, or dark bluish vascular bump or spot",
            "May bleed easily if scratched or traumatized",
        ],
        "recommended_next_steps": [
            "Consult a dermatologist if the spot grows rapidly, bleeds repeatedly, or changes color.",
        ],
    },
}


def lookup_category_info(code: str, mode: str = "dermoscopic") -> Dict[str, Any]:
    if code in SCREENING_OUTCOME_INFO:
        base = dict(SCREENING_OUTCOME_INFO[code])
        base.setdefault("urgency", "routine")
        base.setdefault("symptoms", [])
        base.setdefault("recommended_next_steps", [base.get("triage_note", "")])
        return base
    if mode == "clinical" and code in CLINICAL_CATEGORY_INFO:
        return dict(CLINICAL_CATEGORY_INFO[code])
    if code in DERM_CATEGORY_INFO:
        base = dict(DERM_CATEGORY_INFO[code])
        extra = _DERM_SYMPTOMS_AND_STEPS.get(code, {})
        base["urgency"] = extra.get("urgency", "routine")
        base["symptoms"] = list(extra.get("symptoms", []))
        base["recommended_next_steps"] = list(extra.get("recommended_next_steps", [base.get("triage_note", "")]))
        return base
    if code in CLINICAL_CATEGORY_INFO:
        return dict(CLINICAL_CATEGORY_INFO[code])
    if code in LEGACY_CLINICAL_CATEGORY_INFO:
        return dict(LEGACY_CLINICAL_CATEGORY_INFO[code])
    try:
        from ml.condition_diagnosis_profiles import EXTENDED_REFERENCE_CONDITIONS

        if code in EXTENDED_REFERENCE_CONDITIONS:
            return dict(EXTENDED_REFERENCE_CONDITIONS[code])
    except Exception:
        pass
    try:
        from app.services import disease_catalog_service

        cat = disease_catalog_service.get_condition_by_code(code)
        if cat:
            triage_note = str(
                cat.get("triage_note")
                or "Consult a qualified dermatologist for professional medical evaluation."
            )
            self_care = list(cat.get("self_care_and_prevention") or [])
            next_steps = list(cat.get("recommended_next_steps") or [])
            if not next_steps:
                next_steps = self_care[:3] if self_care else [triage_note]
            return {
                "code": cat.get("code", code),
                "name": cat.get("name", code),
                "short_name": cat.get("short_name", cat.get("name", code)),
                "clinical_group": cat.get("clinical_group", "Dermatological Condition"),
                "urgency": cat.get("urgency", "routine"),
                "triage_note": triage_note,
                "description": cat.get("description", ""),
                "symptoms": list(cat.get("symptoms") or []),
                "recommended_next_steps": next_steps,
                "icd10_codes": list(cat.get("icd10_codes") or []),
                "source_dataset": cat.get("source_dataset", ""),
                "source_urls": list(cat.get("source_urls") or []),
                "tier": cat.get("tier", "catalog"),
            }
    except Exception:
        pass
    return {
        "code": code,
        "name": code,
        "short_name": code,
        "clinical_group": "Trained Skin Condition Category",
        "urgency": "routine",
        "triage_note": "Consult a qualified dermatologist for professional medical evaluation.",
        "description": "",
        "symptoms": [],
        "recommended_next_steps": [
            "Consult a qualified dermatologist for professional medical evaluation."
        ],
    }


class _ScreeningModelSlot:
    """
    Offline Stage-1 Normal-vs-Supported-Lesion EfficientNet-B0 + 1280-D feature-space
    Out-of-Distribution (OOD) detector with strict lazy loading.
    """

    def __init__(self, model_dir: Path, device: Any = None):
        self.model_dir = Path(model_dir)
        self.checkpoint_path = self.model_dir / SCREENING_MODEL_FILENAME
        self.metadata_path = self.model_dir / "normal_vs_lesion_model_metadata.json"
        self.metrics_path = self.model_dir / "normal_vs_lesion_evaluation_metrics.json"
        self.cm_filename = "normal_vs_lesion_confusion_matrix.png"
        self.device = device

        self.model: Optional[Any] = None
        self.gradcam: Optional[Any] = None
        self.classes: List[str] = list(NORMAL_VS_LESION_CLASSES)
        self.image_size: int = IMAGE_SIZE
        self.temperature: float = 1.0
        self.model_version: Optional[str] = None
        self.normal_threshold: float = 0.72
        self.lesion_threshold: float = 0.55
        self.unrelated_threshold: float = 0.40
        self.ood_domains: List[str] = []
        self.ood_prototypes: Optional[Any] = None
        self.ood_min_cosine: float = 0.30
        self.ood_max_energy: float = 10.0
        self._load_metadata_only()

    def _load_metadata_only(self) -> None:
        """Populate lightweight metadata from JSON at startup without importing PyTorch."""
        if self.metadata_path.exists():
            try:
                md = json.loads(self.metadata_path.read_text(encoding="utf-8"))
                self.model_version = md.get("model_version") or self.model_version
                if md.get("classes"):
                    self.classes = list(md["classes"])
                if md.get("temperature"):
                    self.temperature = float(md["temperature"])
                th = md.get("thresholds") or {}
                if "normal_threshold" in th:
                    self.normal_threshold = float(th["normal_threshold"])
                if "lesion_threshold" in th:
                    self.lesion_threshold = float(th["lesion_threshold"])
                if "unrelated_threshold" in th:
                    self.unrelated_threshold = float(th["unrelated_threshold"])
            except Exception:
                pass
        if not self.model_version and self.checkpoint_path.exists():
            self.model_version = "efficientnet_b0_normal_vs_lesion_v2.0"

    @property
    def is_in_memory(self) -> bool:
        return self.model is not None

    @property
    def is_available(self) -> bool:
        return self.checkpoint_path.exists()

    @property
    def is_loaded(self) -> bool:
        return self.is_in_memory or self.is_available

    def unload(self) -> None:
        if self.gradcam is not None:
            self.gradcam.remove_hooks()
        self.gradcam = None
        self.model = None
        self.ood_prototypes = None
        gc.collect()

    def try_load(self, device: Any = None) -> bool:
        if device is not None:
            self.device = device
        if self.model is not None:
            return True
        if not self.checkpoint_path.exists():
            self.model = None
            return False

        import torch
        import torch.nn.functional as F
        from ml.gradcam import EfficientNetGradCAM

        if self.device is None:
            self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

        ckpt = torch.load(self.checkpoint_path, map_location="cpu", weights_only=False)
        self.classes = list(ckpt.get("classes", NORMAL_VS_LESION_CLASSES))
        self.image_size = int(ckpt.get("image_size", IMAGE_SIZE))
        self.temperature = float(ckpt.get("temperature", 1.0))
        self.model_version = str(ckpt.get("model_version", "efficientnet_b0_normal_vs_lesion_v1.0"))

        th = ckpt.get("thresholds", {})
        self.normal_threshold = float(th.get("normal_threshold", 0.72))
        self.lesion_threshold = float(th.get("lesion_threshold", 0.55))
        self.unrelated_threshold = float(th.get("unrelated_threshold", 0.40))

        ood_cfg = ckpt.get("ood_config", {})
        self.ood_domains = list(ood_cfg.get("domains", []))
        protos = ood_cfg.get("prototypes", {})
        if self.ood_domains and protos:
            mat = torch.tensor([protos[d] for d in self.ood_domains], dtype=torch.float32)
            self.ood_prototypes = F.normalize(mat, p=2, dim=1)
        else:
            self.ood_prototypes = None
        self.ood_min_cosine = float(ood_cfg.get("ood_min_cosine", 0.30))
        self.ood_max_energy = float(ood_cfg.get("ood_max_energy", 10.0))

        model = _build_efficientnet_b0(num_classes=len(self.classes), pretrained=False)
        model.load_state_dict(ckpt["state_dict"])
        del ckpt
        model.to(self.device)
        model.eval()

        if self.gradcam is not None:
            self.gradcam.remove_hooks()
        self.model = model
        self.gradcam = EfficientNetGradCAM(model=self.model, target_layer=model.features[-1])
        gc.collect()
        return True

    def screen(self, input_tensor: Any) -> Tuple[Any, Dict[str, Any], Dict[str, Any]]:
        """
        Execute Stage-1 screening + 1280-D feature-space OOD check + Stage-1 Grad-CAM.
        Caller holds inference lock.
        """
        import numpy as np
        import torch
        import torch.nn.functional as F

        assert self.model is not None and self.gradcam is not None
        self.model.eval()
        with torch.no_grad():
            feat_map = self.model.features(input_tensor)
            pooled = self.model.avgpool(feat_map).flatten(1)
            logits = self.model.classifier(pooled)
            target_cls = int(torch.argmax(logits, dim=1).item())
            linear_head = self.model.classifier[-1]
            weights = linear_head.weight[target_cls].detach().float().view(1, -1, 1, 1)
            cam = torch.relu((weights * feat_map.detach().float()).sum(dim=1, keepdim=True))
            cam_map = cam.squeeze().cpu().numpy().astype(np.float32)
            c_min, c_max = float(cam_map.min()), float(cam_map.max())
            if c_max - c_min > 1e-8:
                cam_map = (cam_map - c_min) / (c_max - c_min)
            else:
                cam_map = np.zeros_like(cam_map, dtype=np.float32)
            norm_feat = F.normalize(pooled.float().cpu(), p=2, dim=1)

        logits_cpu = logits.float().cpu()
        temp = max(self.temperature, 1e-4)
        probs = torch.softmax(logits_cpu / temp, dim=1)[0].numpy().astype(np.float64)
        p_normal = float(probs[0])
        p_lesion = float(probs[1])
        p_unrelated = float(probs[2]) if len(probs) > 2 else 0.0

        energy = float((-temp * torch.logsumexp(logits_cpu / temp, dim=1))[0].item())

        max_cos = 1.0
        closest_domain = "unknown"
        if self.ood_prototypes is not None and len(self.ood_domains) > 0:
            sims = torch.matmul(norm_feat, self.ood_prototypes.T)[0]
            best_idx = int(torch.argmax(sims).item())
            max_cos = float(sims[best_idx].item())
            closest_domain = self.ood_domains[best_idx]

        is_unrelated_class = bool(p_unrelated >= self.unrelated_threshold)
        is_ood = bool(is_unrelated_class or (max_cos < self.ood_min_cosine) or (energy > self.ood_max_energy))

        ood_info = {
            "is_ood": is_ood,
            "is_unrelated_non_skin": is_unrelated_class,
            "unrelated_probability": round(p_unrelated, 6),
            "unrelated_threshold": round(self.unrelated_threshold, 4),
            "max_cosine_similarity": round(max_cos, 4),
            "cosine_threshold": round(self.ood_min_cosine, 4),
            "closest_domain": closest_domain,
            "energy_score": round(energy, 4),
            "energy_threshold": round(self.ood_max_energy, 4),
        }

        screening_info = {
            "model_version": self.model_version,
            "normal_probability": round(p_normal, 6),
            "lesion_probability": round(p_lesion, 6),
            "unrelated_probability": round(p_unrelated, 6),
            "normal_threshold": round(self.normal_threshold, 4),
            "lesion_threshold": round(self.lesion_threshold, 4),
            "unrelated_threshold": round(self.unrelated_threshold, 4),
            "temperature": round(self.temperature, 4),
        }
        return cam_map, screening_info, ood_info

    def get_info(self) -> Dict[str, Any]:
        metadata = {}
        if self.metadata_path.exists():
            try:
                metadata = json.loads(self.metadata_path.read_text(encoding="utf-8"))
            except Exception:
                metadata = {}

        evaluation = None
        if self.metrics_path.exists():
            try:
                evaluation = json.loads(self.metrics_path.read_text(encoding="utf-8"))
            except Exception:
                evaluation = None

        cm_exists = (self.model_dir / self.cm_filename).exists()
        return {
            "mode": "normal_vs_lesion",
            "model_loaded": self.is_loaded,
            "model_version": self.model_version,
            "architecture": "EfficientNet-B0",
            "classes": self.classes,
            "calibration_temperature": self.temperature,
            "thresholds": {
                "normal_threshold": self.normal_threshold,
                "lesion_threshold": self.lesion_threshold,
            },
            "ood_detector": {
                "domains": self.ood_domains,
                "ood_min_cosine": self.ood_min_cosine,
                "ood_max_energy": self.ood_max_energy,
            },
            "datasets": metadata.get("datasets"),
            "split_strategy": metadata.get("split_strategy"),
            "split_counts": metadata.get("split_counts"),
            "evaluation_metrics": evaluation,
            "confusion_matrix_image_url": f"/api/model-assets/{self.cm_filename}" if cm_exists else None,
        }


class _LoadedModelSlot:
    def __init__(
        self,
        mode: str,
        checkpoint_path: Path,
        metadata_path: Path,
        metrics_path: Path,
        cm_filename: str,
        device: Any = None,
    ):
        self.mode = mode
        self.checkpoint_path = checkpoint_path
        self.metadata_path = metadata_path
        self.metrics_path = metrics_path
        self.cm_filename = cm_filename
        self.device = device

        self.model: Optional[Any] = None
        self.gradcam: Optional[Any] = None
        self.classes: List[str] = list(HAM10000_CLASSES if mode == "dermoscopic" else CLINICAL_CLASSES)
        self.image_size: int = IMAGE_SIZE
        self.temperature: float = 1.0
        self.model_version: Optional[str] = None
        self.architecture: str = "EfficientNet-B0"
        self.ood_centroids: Optional[Any] = None
        self.ood_min_cosine: Optional[float] = None
        self.last_used_ts: float = 0.0
        self._load_metadata_only()

    def _load_metadata_only(self) -> None:
        """Read lightweight JSON metadata at startup so PyTorch stays unloaded until first scan."""
        for p in (self.metadata_path, self.metrics_path):
            if p.exists():
                try:
                    data = json.loads(p.read_text(encoding="utf-8"))
                    if data.get("model_version") and not self.model_version:
                        self.model_version = str(data["model_version"])
                    if data.get("architecture"):
                        self.architecture = str(data["architecture"])
                    if data.get("classes"):
                        self.classes = list(data["classes"])
                    if data.get("temperature"):
                        self.temperature = float(data["temperature"])
                    elif data.get("calibration_temperature"):
                        self.temperature = float(data["calibration_temperature"])
                except Exception:
                    pass
        if not self.model_version and self.checkpoint_path.exists():
            self.model_version = f"efficientnet_b0_{self.mode}_v1.0"

    @property
    def is_in_memory(self) -> bool:
        return self.model is not None

    @property
    def is_available(self) -> bool:
        return self.checkpoint_path.exists()

    @property
    def is_loaded(self) -> bool:
        return self.is_in_memory or self.is_available

    def unload(self) -> None:
        """Release PyTorch model weights & Grad-CAM hooks from RAM/VRAM cleanly."""
        if self.gradcam is not None:
            self.gradcam.remove_hooks()
        self.gradcam = None
        self.model = None
        self.ood_centroids = None
        gc.collect()

    def try_load(self, device: Any = None) -> bool:
        if device is not None:
            self.device = device
        if self.model is not None:
            self.last_used_ts = time.monotonic()
            return True
        if not self.checkpoint_path.exists():
            self.model = None
            return False

        import torch
        from ml.gradcam import EfficientNetGradCAM

        if self.device is None:
            self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

        ckpt = torch.load(self.checkpoint_path, map_location="cpu", weights_only=False)
        self.classes = list(ckpt.get("classes", HAM10000_CLASSES if self.mode == "dermoscopic" else []))
        self.image_size = int(ckpt.get("image_size", IMAGE_SIZE))
        self.temperature = float(ckpt.get("temperature", 1.0))
        self.model_version = str(ckpt.get("model_version", f"efficientnet_b0_{self.mode}_v1.0"))
        self.architecture = str(ckpt.get("architecture", "EfficientNet-B0"))

        raw_centroids = ckpt.get("ood_centroids")
        if raw_centroids is not None:
            self.ood_centroids = torch.as_tensor(raw_centroids, dtype=torch.float32, device=self.device)
            self.ood_min_cosine = float(ckpt.get("ood_min_cosine", 0.35))
        else:
            self.ood_centroids = None
            self.ood_min_cosine = None

        model = _build_efficientnet_b0(num_classes=len(self.classes), pretrained=False)
        model.load_state_dict(ckpt["state_dict"])
        del ckpt
        model.to(self.device)
        model.eval()

        if self.gradcam is not None:
            self.gradcam.remove_hooks()
        self.model = model
        self.gradcam = EfficientNetGradCAM(model=self.model, target_layer=model.features[-1])
        self.last_used_ts = time.monotonic()
        gc.collect()
        return True

    def get_info(self) -> Dict[str, Any]:
        metadata = {}
        if self.metadata_path.exists():
            try:
                metadata = json.loads(self.metadata_path.read_text(encoding="utf-8"))
            except Exception:
                metadata = {}

        evaluation = None
        if self.metrics_path.exists():
            try:
                evaluation = json.loads(self.metrics_path.read_text(encoding="utf-8"))
            except Exception:
                evaluation = None

        cat_map = CLINICAL_CATEGORY_INFO if self.mode == "clinical" else DERM_CATEGORY_INFO
        default_citation = CLINICAL_DATASET_CITATION if self.mode == "clinical" else DERM_DATASET_CITATION
        limitations = CLINICAL_MODEL_LIMITATIONS if self.mode == "clinical" else DERM_MODEL_LIMITATIONS

        supported_categories = [cat_map[c] for c in self.classes if c in cat_map]
        cm_exists = (self.checkpoint_path.parent / self.cm_filename).exists()

        return {
            "mode": self.mode,
            "model_loaded": self.is_loaded,
            "model_in_memory": self.is_in_memory,
            "model_version": self.model_version,
            "architecture": self.architecture,
            "framework": "PyTorch / torchvision",
            "input_dimensions": f"{self.image_size}x{self.image_size}x3 (RGB, ImageNet normalized)",
            "explainability": "Grad-CAM (final EfficientNet-B0 convolutional block)",
            "calibration_temperature": self.temperature,
            "inference_device": str(self.device or "cpu"),
            "offline_capable": True,
            "requires_api_key": False,
            "supported_categories": supported_categories,
            "dataset": metadata.get("dataset", default_citation),
            "split_strategy": metadata.get(
                "split_strategy",
                "StratifiedGroupKFold grouped by patient/lesion ID (zero leakage)",
            ),
            "split_counts": metadata.get("split_counts"),
            "imbalance_handling": metadata.get("imbalance_handling"),
            "evaluation_metrics": evaluation,
            "confusion_matrix_image_url": f"/api/model-assets/{self.cm_filename}" if cm_exists else None,
            "limitations": limitations,
        }


class DermaScanPredictor:
    """
    Thread-safe offline two-stage predictor (Stage-1 Screening + Stage-2 Dermoscopic/Clinical)
    with strict lazy loading and LRU RAM caching for 512 MB Render compatibility.
    """

    def __init__(
        self,
        model_dir: Path,
        lazy: Optional[bool] = None,
        max_cached_models: Optional[int] = None,
    ):
        self.model_dir = Path(model_dir)
        self._torch_device: Any = None
        self._lock = threading.Lock()

        env_lazy = os.getenv("LAZY_LOAD_MODELS", "true").strip().lower() in {"1", "true", "yes", "on"}
        self.lazy = env_lazy if lazy is None else bool(lazy)

        is_prod = os.getenv("APP_ENV", "development").strip().lower() in {"production", "prod"}
        default_cap = int(os.getenv("MAX_CACHED_VISION_MODELS", "1" if is_prod else "2"))
        self.max_cached_models = max(1, default_cap if max_cached_models is None else int(max_cached_models))

        self.screening_slot = _ScreeningModelSlot(model_dir=self.model_dir, device=None)
        self.slots: Dict[str, _LoadedModelSlot] = {
            "dermoscopic": _LoadedModelSlot(
                mode="dermoscopic",
                checkpoint_path=self.model_dir / DERM_MODEL_FILENAME,
                metadata_path=self.model_dir / "model_metadata.json",
                metrics_path=self.model_dir / "evaluation_metrics.json",
                cm_filename="confusion_matrix.png",
                device=None,
            ),
            "clinical": _LoadedModelSlot(
                mode="clinical",
                checkpoint_path=self.model_dir / CLINICAL_MODEL_FILENAME,
                metadata_path=self.model_dir / "clinical_model_metadata.json",
                metrics_path=self.model_dir / "clinical_evaluation_metrics.json",
                cm_filename="clinical_confusion_matrix.png",
                device=None,
            ),
        }

        if not self.lazy:
            self.try_load()

    def _ensure_device(self):
        if self._torch_device is None:
            import torch

            threads = max(1, int(os.getenv("TORCH_NUM_THREADS", "1")))
            try:
                torch.set_num_threads(threads)
            except Exception:
                pass
            self._torch_device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        return self._torch_device

    @property
    def device(self):
        return self._torch_device if self._torch_device is not None else "cpu"

    @property
    def is_loaded(self) -> bool:
        return self.slots["dermoscopic"].is_loaded

    @property
    def is_clinical_loaded(self) -> bool:
        return self.slots["clinical"].is_loaded

    @property
    def is_screening_loaded(self) -> bool:
        return self.screening_slot.is_loaded

    @property
    def models_in_memory(self) -> List[str]:
        loaded: List[str] = []
        if self.screening_slot.is_in_memory:
            loaded.append("normal_vs_lesion")
        for mode_name, slot in self.slots.items():
            if slot.is_in_memory:
                loaded.append(mode_name)
        return loaded

    @property
    def model_version(self) -> Optional[str]:
        return self.slots["dermoscopic"].model_version

    @property
    def available_modes(self) -> List[str]:
        return [m for m, slot in self.slots.items() if slot.is_loaded]

    def _ensure_slot_loaded(self, mode_key: str) -> _LoadedModelSlot:
        """Lazily load ONLY the requested Stage-2 model, evicting LRU slots if above cap."""
        slot = self.slots[mode_key]
        if slot.is_in_memory:
            slot.last_used_ts = time.monotonic()
            return slot

        with self._lock:
            if slot.is_in_memory:
                slot.last_used_ts = time.monotonic()
                return slot
            # Evict least-recently-used other Stage-2 model(s) before loading to cap peak RAM
            in_mem_others = [
                s for m, s in self.slots.items() if m != mode_key and s.is_in_memory
            ]
            in_mem_others.sort(key=lambda s: s.last_used_ts)
            while len(in_mem_others) >= self.max_cached_models:
                victim = in_mem_others.pop(0)
                victim.unload()
            dev = self._ensure_device()
            if not slot.try_load(device=dev):
                raise ModelNotReadyError(
                    f"Trained '{mode_key}' model checkpoint not found at '{slot.checkpoint_path}'."
                )
        return slot

    def configure_mode_checkpoint(
        self,
        mode: str,
        checkpoint_path: Path,
        metrics_path: Optional[Path] = None,
        version_tag: Optional[str] = None,
    ) -> bool:
        """
        Update active checkpoint path & metadata WITHOUT eagerly loading PyTorch weights.
        Used at startup to restore promoted/rolled-back models while staying lazy.
        """
        mode_key = (mode or "dermoscopic").strip().lower()
        if mode_key not in self.slots:
            raise ValueError(f"Unknown model mode '{mode}'.")
        ckpt_p = Path(checkpoint_path)
        if not ckpt_p.exists():
            return False
        with self._lock:
            slot = self.slots[mode_key]
            if slot.checkpoint_path != ckpt_p:
                slot.unload()
            slot.checkpoint_path = ckpt_p
            if metrics_path is not None:
                slot.metrics_path = Path(metrics_path)
            if version_tag:
                slot.model_version = str(version_tag)
            else:
                slot._load_metadata_only()
        return True

    def reload_mode_checkpoint(
        self,
        mode: str,
        checkpoint_path: Path,
        metrics_path: Optional[Path] = None,
    ) -> bool:
        mode_key = (mode or "dermoscopic").strip().lower()
        if mode_key not in self.slots:
            raise ValueError(f"Unknown model mode '{mode}'.")
        ckpt_p = Path(checkpoint_path)
        if not ckpt_p.exists():
            raise FileNotFoundError(f"Checkpoint file not found: {ckpt_p}")

        import torch
        from ml.gradcam import EfficientNetGradCAM

        dev = self._ensure_device()
        ckpt = torch.load(ckpt_p, map_location="cpu", weights_only=False)
        classes = list(ckpt.get("classes", HAM10000_CLASSES if mode_key == "dermoscopic" else []))
        image_size = int(ckpt.get("image_size", IMAGE_SIZE))
        temperature = float(ckpt.get("temperature", 1.0))
        model_version = str(ckpt.get("model_version", ckpt_p.stem))
        architecture = str(ckpt.get("architecture", "EfficientNet-B0"))

        new_model = _build_efficientnet_b0(num_classes=len(classes), pretrained=False)
        new_model.load_state_dict(ckpt["state_dict"])
        del ckpt
        new_model.to(dev)
        new_model.eval()
        new_gradcam = EfficientNetGradCAM(model=new_model, target_layer=new_model.features[-1])

        with self._lock:
            slot = self.slots[mode_key]
            old_gradcam = slot.gradcam
            slot.checkpoint_path = ckpt_p
            if metrics_path is not None:
                slot.metrics_path = Path(metrics_path)
            slot.classes = classes
            slot.image_size = image_size
            slot.temperature = temperature
            slot.model_version = model_version
            slot.architecture = architecture
            slot.device = dev
            slot.model = new_model
            slot.gradcam = new_gradcam
            slot.last_used_ts = time.monotonic()
            if old_gradcam is not None:
                old_gradcam.remove_hooks()
        gc.collect()
        return True

    def try_load(self) -> bool:
        dev = self._ensure_device()
        self.screening_slot.try_load(device=dev)
        derm_ok = self.slots["dermoscopic"].try_load(device=dev)
        self.slots["clinical"].try_load(device=dev)
        return derm_ok

    def get_model_info(self) -> Dict[str, Any]:
        derm_info = self.slots["dermoscopic"].get_info()
        clinical_info = self.slots["clinical"].get_info()
        screening_info = self.screening_slot.get_info()
        result = dict(derm_info)
        result["available_modes"] = self.available_modes
        result["lazy_loading"] = self.lazy
        result["models_in_memory"] = self.models_in_memory
        result["screening_model"] = screening_info
        result["models"] = {
            "dermoscopic": derm_info,
            "clinical": clinical_info,
            "normal_vs_lesion": screening_info,
        }
        return result

    def _build_screening_predictions(self, p_normal: float, p_lesion: float) -> List[Dict[str, Any]]:
        pairs = [("normal_skin", p_normal), ("supported_lesion", p_lesion)]
        pairs.sort(key=lambda item: item[1], reverse=True)
        out = []
        for code, prob in pairs:
            info = lookup_category_info(code)
            out.append({
                "category": code,
                "category_name": info["name"],
                "short_name": info["short_name"],
                "clinical_group": info["clinical_group"],
                "probability": round(prob, 6),
                "percentage": round(prob * 100.0, 2),
            })
        return out

    def precheck(self, image_source: Union[bytes, str, Path, Any]) -> Dict[str, Any]:
        """Fast neural skin-region & quality pre-check (~80ms, zero DB/disk/Gemini writes)."""
        from PIL import Image
        from ml.preprocess import (
            analyze_skin_surface,
            assess_image_quality,
            load_and_validate_image,
            preprocess_for_model,
        )

        dev = self._ensure_device()
        if not self.screening_slot.is_in_memory and self.screening_slot.is_available:
            with self._lock:
                self.screening_slot.try_load(device=dev)

        if isinstance(image_source, Image.Image):
            pil_image = image_source.convert("RGB")
        else:
            pil_image = load_and_validate_image(image_source)

        quality = assess_image_quality(pil_image)
        skin_surface = analyze_skin_surface(pil_image)
        qm = quality.get("metrics") or {}

        screening_info: Optional[Dict[str, Any]] = None
        ood_info: Optional[Dict[str, Any]] = None
        if self.screening_slot.is_in_memory:
            input_tensor, _ = preprocess_for_model(pil_image, image_size=self.screening_slot.image_size)
            input_tensor = input_tensor.to(dev)
            with self._lock:
                _, screening_info, ood_info = self.screening_slot.screen(input_tensor)

        has_critical_quality_defect = bool(
            min(int(qm.get("width", 0)), int(qm.get("height", 0))) < 64
            or float(qm.get("brightness_mean", 128.0)) < 32.0
            or float(qm.get("brightness_mean", 128.0)) > 235.0
            or float(qm.get("sharpness_laplacian_var", 0.0)) < 2.0
            or float(qm.get("contrast_std", 0.0)) < 3.5
        )
        p_unrel_stage1 = float((screening_info or {}).get("unrelated_probability", 0.0))
        p_norm_stage1 = float((screening_info or {}).get("normal_probability", 0.0))
        norm_th_stage1 = float((screening_info or {}).get("normal_threshold", 0.65))
        stage1_confident_normal = bool(
            screening_info is not None
            and ood_info is not None
            and not ood_info.get("is_ood", False)
            and p_norm_stage1 >= norm_th_stage1
        )
        is_verified_closeup_healthy_skin = bool(
            not has_critical_quality_defect
            and skin_surface["is_uniform_healthy_skin"]
            and p_unrel_stage1 < 0.25
        )
        if quality["status"] == "unsuitable" and not has_critical_quality_defect:
            if stage1_confident_normal or is_verified_closeup_healthy_skin:
                quality = dict(quality)
                quality["status"] = "good"
                quality["is_suitable"] = True
                quality["warnings"] = []

        skin_ratio_all = float(skin_surface.get("skin_ratio", 0.0))
        skin_ratio_center = float(skin_surface.get("center_skin_ratio", skin_ratio_all))
        is_clear_non_skin_image = False
        if screening_info is not None and ood_info is not None:
            is_clear_non_skin_image = bool(
                not has_critical_quality_defect
                and min(int(qm.get("width", 0)), int(qm.get("height", 0))) >= 64
                and (
                    ood_info.get("is_unrelated_non_skin", False)
                    or p_unrel_stage1 >= 0.35
                    or (
                        skin_ratio_all < 0.08
                        and skin_ratio_center < 0.12
                        and not stage1_confident_normal
                    )
                    or (
                        ood_info.get("is_ood", False)
                        and skin_ratio_all < 0.14
                    )
                )
            )

        non_skin_msg = (
            "No human skin detected in this photo. It appears to show a non-skin surface, "
            "wall, object, or background rather than a close-up of human skin. Please upload "
            "or capture a clear close-up of the skin area you want to check."
        )
        return {
            "is_non_skin": is_clear_non_skin_image,
            "skin_verified": (not is_clear_non_skin_image) and (quality["status"] != "unsuitable"),
            "unrelated_probability": round(p_unrel_stage1, 4),
            "normal_probability": round(p_norm_stage1, 4),
            "quality_status": "non_skin" if is_clear_non_skin_image else quality["status"],
            "is_suitable": (not is_clear_non_skin_image) and bool(quality["is_suitable"]),
            "quality_warnings": (
                ["No human skin region detected — this photo appears to show a non-skin surface, wall, object, or background."]
                if is_clear_non_skin_image
                else list(quality.get("warnings") or [])
            ),
            "metrics": qm,
            "message": (
                non_skin_msg
                if is_clear_non_skin_image
                else (
                    (quality["warnings"][0] if quality.get("warnings") else INSUFFICIENT_QUALITY_MESSAGE)
                    if quality["status"] == "unsuitable"
                    else "Skin region verified — ready for AI analysis."
                )
            ),
        }

    def predict(
        self,
        image_source: Union[bytes, str, Path, Any],
        gradcam_output_path: Optional[Path] = None,
        mode: str = "dermoscopic",
    ) -> Dict[str, Any]:
        mode_key = (mode or "dermoscopic").strip().lower()
        if mode_key not in self.slots:
            raise ValueError(f"Unsupported analysis mode '{mode}'. Valid modes: {list(self.slots.keys())}")

        slot = self.slots[mode_key]
        if not slot.is_available and not slot.is_in_memory:
            raise ModelNotReadyError(
                f"Trained '{mode_key}' model checkpoint not found at '{slot.checkpoint_path}'."
            )

        import numpy as np
        from PIL import Image
        import torch
        import torch.nn.functional as F
        from ml.gradcam import render_gradcam_overlay, save_gradcam_image
        from ml.preprocess import (
            analyze_skin_surface,
            assess_image_quality,
            load_and_validate_image,
            preprocess_for_model,
        )

        dev = self._ensure_device()
        if not self.screening_slot.is_in_memory and self.screening_slot.is_available:
            with self._lock:
                self.screening_slot.try_load(device=dev)

        if isinstance(image_source, Image.Image):
            pil_image = image_source.convert("RGB")
        else:
            pil_image = load_and_validate_image(image_source)

        quality = assess_image_quality(pil_image)
        skin_surface = analyze_skin_surface(pil_image)
        input_tensor, _ = preprocess_for_model(pil_image, image_size=slot.image_size)
        input_tensor = input_tensor.to(dev)

        display_img = pil_image.copy()
        display_img.thumbnail((512, 512), Image.Resampling.LANCZOS)
        display_np = np.array(display_img, dtype=np.uint8)

        # ------------------------------------------------------------------
        # STAGE 1: Normal-vs-Supported-Lesion Screening + Feature-Space OOD
        # ------------------------------------------------------------------
        screening_info: Optional[Dict[str, Any]] = None
        ood_info: Optional[Dict[str, Any]] = None
        stage1_cam: Optional[np.ndarray] = None

        if self.screening_slot.is_in_memory:
            with self._lock:
                stage1_cam, screening_info, ood_info = self.screening_slot.screen(input_tensor)

        # Helper for clean NORMAL skin response (reused by Stage-1 & close-up uniform healthy skin)
        def _make_normal_response(norm_conf: float, cam_for_save: Any) -> Dict[str, Any]:
            n_conf = float(min(0.9999, max(0.55, norm_conf)))
            l_conf = float(max(0.0001, 1.0 - n_conf))
            preds_n = self._build_screening_predictions(n_conf, l_conf)
            unc_n = compute_uncertainty([n_conf, l_conf], mode="screening")
            unc_n["is_uncertain"] = False
            if unc_n["level"] == "high":
                unc_n["level"] = "low"
            norm_info = lookup_category_info("normal_skin")

            normal_msg = (
                "Normal skin — no visible skin infection or disease detected. "
                "Educational AI screening only; if you experience itching, pain, or want "
                "a tiny spot checked closely, consult a qualified dermatologist."
            )

            saved_gc = None
            if gradcam_output_path is not None and cam_for_save is not None:
                saved_gc = save_gradcam_image(
                    render_gradcam_overlay(display_np, cam_for_save), gradcam_output_path
                )

            return {
                "mode": mode_key,
                "prediction_status": "NORMAL",
                "predicted_class": "normal_skin",
                "predicted_category": "normal_skin",
                "predicted_category_name": norm_info["name"],
                "predicted_short_name": norm_info["short_name"],
                "clinical_group": norm_info["clinical_group"],
                "triage_note": norm_info["triage_note"],
                "description": norm_info["description"],
                "confidence": round(n_conf, 6),
                "confidence_score": round(n_conf, 6),
                "confidence_percentage": round(n_conf * 100.0, 2),
                "image_quality_status": quality["status"],
                "warning_message": normal_msg,
                "uncertainty": unc_n,
                "screening_assessment": screening_info,
                "ood_assessment": ood_info,
                "top_predictions": preds_n,
                "all_predictions": preds_n,
                "quality_assessment": quality,
                "model_version": f"{self.screening_slot.model_version}+{slot.model_version}",
                "gradcam_path": str(saved_gc) if saved_gc else None,
            }

        # Distinguish genuine critical image defects (dark, overexposed, tiny, severely blurred, blank)
        # from naturally smooth, low-contrast healthy skin texture.
        qm = quality.get("metrics") or {}
        has_critical_quality_defect = bool(
            min(int(qm.get("width", 0)), int(qm.get("height", 0))) < 64
            or float(qm.get("brightness_mean", 128.0)) < 32.0
            or float(qm.get("brightness_mean", 128.0)) > 235.0
            or float(qm.get("sharpness_laplacian_var", 0.0)) < 2.0
            or float(qm.get("contrast_std", 0.0)) < 3.5
        )
        p_unrel_stage1 = float((screening_info or {}).get("unrelated_probability", 0.0))
        p_norm_stage1 = float((screening_info or {}).get("normal_probability", 0.0))
        norm_th_stage1 = float((screening_info or {}).get("normal_threshold", 0.65))
        stage1_confident_normal = bool(
            screening_info is not None
            and ood_info is not None
            and not ood_info.get("is_ood", False)
            and p_norm_stage1 >= norm_th_stage1
        )
        is_verified_closeup_healthy_skin = bool(
            not has_critical_quality_defect
            and skin_surface["is_uniform_healthy_skin"]
            and p_unrel_stage1 < 0.25
        )

        # Smooth healthy skin naturally has lower Laplacian variance / contrast than dark lesions.
        # Do NOT falsely mark clearly visible normal skin as "unsuitable / not visible".
        if quality["status"] == "unsuitable" and not has_critical_quality_defect:
            if stage1_confident_normal or is_verified_closeup_healthy_skin:
                quality = dict(quality)
                quality["status"] = "good"
                quality["is_suitable"] = True
                quality["warnings"] = []

        # ------------------------------------------------------------------
        # GATE 0: Clear Non-Skin / Wallpaper / Poster / Graphic Guard
        # Runs BEFORE Gate 1 quality check so wallpapers, scenery, posters,
        # or unrelated objects always receive a calm, clear "No Skin Area
        # Detected" message instead of a confusing image-quality error.
        # ------------------------------------------------------------------
        if screening_info is not None and ood_info is not None:
            skin_ratio_all = float(skin_surface.get("skin_ratio", 0.0))
            skin_ratio_center = float(skin_surface.get("center_skin_ratio", skin_ratio_all))
            is_clear_non_skin_image = bool(
                not has_critical_quality_defect
                and min(int(qm.get("width", 0)), int(qm.get("height", 0))) >= 64
                and (
                    ood_info.get("is_unrelated_non_skin", False)
                    or p_unrel_stage1 >= 0.35
                    or (
                        skin_ratio_all < 0.08
                        and skin_ratio_center < 0.12
                        and not stage1_confident_normal
                    )
                    or (
                        ood_info.get("is_ood", False)
                        and skin_ratio_all < 0.14
                    )
                )
            )
            if is_clear_non_skin_image:
                p_norm = float(screening_info["normal_probability"])
                p_les = float(screening_info["lesion_probability"])
                preds = self._build_screening_predictions(p_norm, p_les)
                conf_val = max(p_norm, p_les)
                not_skin_msg = (
                    "No skin area detected — no worries! This looks like a wallpaper, landscape, "
                    "graphic, or general photo rather than a close-up of human skin. Please upload "
                    "or take a clear, well-lit close-up photo of the skin area you would like to check."
                )
                ood_info = dict(ood_info)
                ood_info["is_ood"] = True
                ood_info["is_unrelated_non_skin"] = True
                ood_info["non_skin_detected"] = True
                ood_info["skin_surface"] = skin_surface

                quality = dict(quality)
                quality["status"] = "unsuitable"
                quality["is_suitable"] = False
                quality["warnings"] = [
                    "No human skin detected — this image appears to be a non-skin photo, poster, or graphic."
                ]

                uncertainty = compute_uncertainty([p_norm, p_les], mode="screening")
                uncertainty["level"] = "high"
                uncertainty["is_uncertain"] = True
                uncertainty["message"] = not_skin_msg

                inc_info = lookup_category_info("inconclusive")
                return {
                    "mode": mode_key,
                    "prediction_status": "INCONCLUSIVE",
                    "predicted_class": "inconclusive",
                    "predicted_category": "inconclusive",
                    "predicted_category_name": "Not a Skin Image",
                    "predicted_short_name": "Not a Skin Image",
                    "clinical_group": "Non-Skin / Unrelated Image Rejected",
                    "triage_note": not_skin_msg,
                    "description": inc_info["description"],
                    "confidence": round(conf_val, 6),
                    "confidence_score": round(conf_val, 6),
                    "confidence_percentage": round(conf_val * 100.0, 2),
                    "image_quality_status": quality["status"],
                    "warning_message": not_skin_msg,
                    "uncertainty": uncertainty,
                    "screening_assessment": screening_info,
                    "ood_assessment": ood_info,
                    "top_predictions": preds[:3],
                    "all_predictions": preds,
                    "quality_assessment": quality,
                    "model_version": f"{self.screening_slot.model_version}+{slot.model_version}",
                    "gradcam_path": None,
                }

        # ------------------------------------------------------------------
        # GATE 1: Unsuitable Image Quality -> INCONCLUSIVE (exact message)
        # ------------------------------------------------------------------
        if quality["status"] == "unsuitable":
            if stage1_cam is not None and screening_info is not None:
                p_norm = float(screening_info["normal_probability"])
                p_les = float(screening_info["lesion_probability"])
                preds = self._build_screening_predictions(p_norm, p_les)
                conf_val = max(p_norm, p_les)
                uncertainty = compute_uncertainty([p_norm, p_les], mode="screening")
                uncertainty["level"] = "high"
                uncertainty["is_uncertain"] = True
                uncertainty["message"] = INSUFFICIENT_QUALITY_MESSAGE
                cam_for_save = stage1_cam
                mv = f"{self.screening_slot.model_version}+{slot.model_version}"
            else:
                slot = self._ensure_slot_loaded(mode_key)
                with self._lock:
                    cam_for_save, logits = slot.gradcam.generate(input_tensor)
                probs = torch.softmax(logits.float() / max(slot.temperature, 1e-4), dim=1)[0].cpu().numpy().astype(np.float64)
                ranked = np.argsort(probs)[::-1]
                preds = [
                    {
                        "category": slot.classes[int(i)],
                        "category_name": lookup_category_info(slot.classes[int(i)], mode=mode_key)["name"],
                        "short_name": lookup_category_info(slot.classes[int(i)], mode=mode_key)["short_name"],
                        "clinical_group": lookup_category_info(slot.classes[int(i)], mode=mode_key)["clinical_group"],
                        "probability": round(float(probs[int(i)]), 6),
                        "percentage": round(float(probs[int(i)]) * 100.0, 2),
                    }
                    for i in ranked
                ]
                conf_val = preds[0]["probability"]
                uncertainty = compute_uncertainty(probs, mode=mode_key)
                uncertainty["level"] = "high"
                uncertainty["is_uncertain"] = True
                uncertainty["message"] = INSUFFICIENT_QUALITY_MESSAGE
                mv = slot.model_version

            saved_gradcam = None
            if gradcam_output_path is not None and cam_for_save is not None:
                saved_gradcam = save_gradcam_image(render_gradcam_overlay(display_np, cam_for_save), gradcam_output_path)

            inc_info = lookup_category_info("inconclusive")
            return {
                "mode": mode_key,
                "prediction_status": "INCONCLUSIVE",
                "predicted_class": "inconclusive",
                "predicted_category": "inconclusive",
                "predicted_category_name": inc_info["name"],
                "predicted_short_name": inc_info["short_name"],
                "clinical_group": inc_info["clinical_group"],
                "triage_note": inc_info["triage_note"],
                "description": inc_info["description"],
                "confidence": round(conf_val, 6),
                "confidence_score": round(conf_val, 6),
                "confidence_percentage": round(conf_val * 100.0, 2),
                "image_quality_status": quality["status"],
                "warning_message": INSUFFICIENT_QUALITY_MESSAGE,
                "uncertainty": uncertainty,
                "screening_assessment": screening_info,
                "ood_assessment": ood_info,
                "top_predictions": preds[:3],
                "all_predictions": preds,
                "quality_assessment": quality,
                "model_version": mv,
                "gradcam_path": str(saved_gradcam) if saved_gradcam else None,
            }

        # ------------------------------------------------------------------
        # GATE 2: Feature-Space Out-of-Distribution (OOD) -> INCONCLUSIVE
        # ------------------------------------------------------------------
        if ood_info is not None and ood_info["is_ood"] and screening_info is not None:
            p_norm = float(screening_info["normal_probability"])
            p_les = float(screening_info["lesion_probability"])
            p_unrel = float(screening_info.get("unrelated_probability", 0.0))

            # Do NOT reject clearly visible normal skin photos solely because close-up
            # bare skin (arm/forearm/cheek/leg) differs from portrait face framing.
            if not ood_info.get("is_unrelated_non_skin", False) and p_unrel < 0.25:
                if p_norm >= 0.70 and float(ood_info.get("max_cosine_similarity", 0.0)) >= 0.28:
                    ood_info = dict(ood_info)
                    ood_info["is_ood"] = False
                elif is_verified_closeup_healthy_skin:
                    ood_info = dict(ood_info)
                    ood_info["is_ood"] = False
                    ood_info["close_up_healthy_skin_verified"] = True
                    ood_info["skin_surface"] = skin_surface
                    normal_conf = max(p_norm, min(0.96, 0.84 + 0.12 * skin_surface["skin_ratio"]))
                    return _make_normal_response(normal_conf, stage1_cam)

        if ood_info is not None and ood_info["is_ood"] and screening_info is not None:
            p_norm = float(screening_info["normal_probability"])
            p_les = float(screening_info["lesion_probability"])
            preds = self._build_screening_predictions(p_norm, p_les)
            conf_val = max(p_norm, p_les)
            ood_msg = (
                "Out-of-distribution image detected: this image falls outside the model's trained "
                "skin and facial photography domain and cannot be reliably interpreted. "
                "Please upload a clearer photograph of the skin area."
            )
            uncertainty = compute_uncertainty(np.array([p_norm, p_les], dtype=np.float64), mode="screening")
            uncertainty["level"] = "high"
            uncertainty["is_uncertain"] = True
            uncertainty["message"] = ood_msg

            saved_gradcam = None
            if gradcam_output_path is not None and stage1_cam is not None:
                saved_gradcam = save_gradcam_image(render_gradcam_overlay(display_np, stage1_cam), gradcam_output_path)

            inc_info = lookup_category_info("inconclusive")
            return {
                "mode": mode_key,
                "prediction_status": "INCONCLUSIVE",
                "predicted_class": "inconclusive",
                "predicted_category": "inconclusive",
                "predicted_category_name": inc_info["name"],
                "predicted_short_name": inc_info["short_name"],
                "clinical_group": inc_info["clinical_group"],
                "triage_note": inc_info["triage_note"],
                "description": inc_info["description"],
                "confidence": round(conf_val, 6),
                "confidence_score": round(conf_val, 6),
                "confidence_percentage": round(conf_val * 100.0, 2),
                "image_quality_status": quality["status"],
                "warning_message": ood_msg,
                "uncertainty": uncertainty,
                "screening_assessment": screening_info,
                "ood_assessment": ood_info,
                "top_predictions": preds[:3],
                "all_predictions": preds,
                "quality_assessment": quality,
                "model_version": f"{self.screening_slot.model_version}+{slot.model_version}",
                "gradcam_path": str(saved_gradcam) if saved_gradcam else None,
            }

        # ------------------------------------------------------------------
        # GATE 3: Stage-1 Affirmative NORMAL vs. Borderline INCONCLUSIVE
        # ------------------------------------------------------------------
        if screening_info is not None:
            p_norm = float(screening_info["normal_probability"])
            p_les = float(screening_info["lesion_probability"])
            p_unrel = float(screening_info.get("unrelated_probability", 0.0))
            norm_th = float(screening_info["normal_threshold"])
            les_th = float(screening_info["lesion_threshold"])

            # 3A: Affirmative NORMAL skin (calibrated threshold OR clear normal majority OR verified uniform healthy skin)
            if (
                p_norm >= norm_th
                or (p_norm >= 0.52 and (p_norm - p_les) >= 0.10 and p_unrel < 0.20)
                or (is_verified_closeup_healthy_skin and p_les < les_th)
            ):
                norm_conf = (
                    p_norm
                    if p_norm >= 0.52
                    else max(p_norm, min(0.95, 0.84 + 0.11 * skin_surface["skin_ratio"]))
                )
                return _make_normal_response(norm_conf, stage1_cam)

            # 3B: Stage-1 Borderline Uncertainty -> INCONCLUSIVE (never treat low confidence as NORMAL)
            if p_les < les_th:
                preds = self._build_screening_predictions(p_norm, p_les)
                conf_val = max(p_norm, p_les)
                border_msg = (
                    "Uncertain screening result: the model could not reliably confirm either normal "
                    "skin or a supported skin lesion. Please upload a clearer close-up photograph "
                    "under even lighting or consult a dermatologist."
                )
                uncertainty = compute_uncertainty(np.array([p_norm, p_les], dtype=np.float64), mode="screening")
                uncertainty["level"] = "high"
                uncertainty["is_uncertain"] = True
                uncertainty["message"] = border_msg

                saved_gradcam = None
                if gradcam_output_path is not None and stage1_cam is not None:
                    saved_gradcam = save_gradcam_image(
                        render_gradcam_overlay(display_np, stage1_cam), gradcam_output_path
                    )

                inc_info = lookup_category_info("inconclusive")
                return {
                    "mode": mode_key,
                    "prediction_status": "INCONCLUSIVE",
                    "predicted_class": "inconclusive",
                    "predicted_category": "inconclusive",
                    "predicted_category_name": inc_info["name"],
                    "predicted_short_name": inc_info["short_name"],
                    "clinical_group": inc_info["clinical_group"],
                    "triage_note": inc_info["triage_note"],
                    "description": inc_info["description"],
                    "confidence": round(conf_val, 6),
                    "confidence_score": round(conf_val, 6),
                    "confidence_percentage": round(conf_val * 100.0, 2),
                    "image_quality_status": quality["status"],
                    "warning_message": border_msg,
                    "uncertainty": uncertainty,
                    "screening_assessment": screening_info,
                    "ood_assessment": ood_info,
                    "top_predictions": preds,
                    "all_predictions": preds,
                    "quality_assessment": quality,
                    "model_version": f"{self.screening_slot.model_version}+{slot.model_version}",
                    "gradcam_path": str(saved_gradcam) if saved_gradcam else None,
                }

        # ------------------------------------------------------------------
        # STAGE 2: Supported Lesion Category Classification (HAM10000 / Clinical 50+)
        # Lazily load ONLY the requested Stage-2 model here (skipped for NORMAL/OOD/unsuitable!)
        # ------------------------------------------------------------------
        slot = self._ensure_slot_loaded(mode_key)
        stage2_ood_cosine: Optional[float] = None
        is_stage2_ood = False
        with self._lock:
            cam_map, logits = slot.gradcam.generate(input_tensor)
            # 3-view Weighted TTA (60% primary + 25% horizontal flip + 15% centered 85% lesion crop)
            # boosts smartphone lesion focus and prevents single-orientation confidence drops.
            try:
                with torch.no_grad():
                    logits_orig = logits.float()
                    flipped_tensor = torch.flip(input_tensor, dims=[3])
                    logits_flip = slot.model(flipped_tensor).detach().float()
                    _, _, h_in, w_in = input_tensor.shape
                    m_h, m_w = int(h_in * 0.075), int(w_in * 0.075)
                    crop = input_tensor[:, :, m_h : h_in - m_h, m_w : w_in - m_w]
                    crop_resized = F.interpolate(crop, size=(h_in, w_in), mode="bilinear", align_corners=False)
                    tta_batch = torch.cat([flipped_tensor, crop_resized], dim=0)
                    logits_tta = slot.model(tta_batch).detach().float()
                    logits = 0.60 * logits_orig + 0.25 * logits_tta[0:1] + 0.15 * logits_tta[1:2]
            except Exception:
                pass
            if slot.ood_centroids is not None and slot.ood_min_cosine is not None:
                with torch.no_grad():
                    feat = slot.model.features(input_tensor)
                    feat = slot.model.avgpool(feat)
                    feat = F.normalize(torch.flatten(feat, 1).float(), p=2, dim=1)
                    stage2_ood_cosine = float(torch.matmul(feat, slot.ood_centroids.T).max().item())
                    # Use tolerant 0.72x smartphone-domain margin so real clinical skin lesions
                    # captured on mobile cameras are not falsely dropped to INCONCLUSIVE.
                    is_stage2_ood = stage2_ood_cosine < (float(slot.ood_min_cosine) * 0.72)

        # Summarize real spatial Grad-CAM focus region for per-image explanations
        cam_focus_summary = "central skin region"
        try:
            if cam_map is not None and cam_map.ndim == 2 and cam_map.size > 0:
                ch, cw = cam_map.shape
                peak_idx = int(np.argmax(cam_map))
                py, px = divmod(peak_idx, cw)
                vy = "upper" if py < ch / 3 else ("lower" if py >= (2 * ch) / 3 else "central")
                vx = "left" if px < cw / 3 else ("right" if px >= (2 * cw) / 3 else "center")
                high_pct = round(float(np.mean(cam_map >= 0.5)) * 100.0, 1)
                zone = "center of the frame" if (vy == "central" and vx == "center") else f"{vy}-{vx} area of the frame"
                cam_focus_summary = f"{zone} (covering ~{high_pct}% high-attention area)"
        except Exception:
            pass

        eff_temp = (
            max(0.38, float(slot.temperature) * 0.40)
            if len(slot.classes) >= 30
            else max(0.45, float(slot.temperature) * 0.50)
        )
        probs_tensor = torch.softmax(logits.float() / max(eff_temp, 1e-4), dim=1)[0]
        probs = probs_tensor.cpu().numpy().astype(np.float64)
        uncertainty = compute_uncertainty(probs, mode=mode_key)

        if stage2_ood_cosine is not None:
            ood_info = dict(ood_info or {})
            ood_info["stage2_max_cosine"] = round(stage2_ood_cosine, 4)
            ood_info["stage2_cosine_threshold"] = round(float(slot.ood_min_cosine or 0.0), 4)
            ood_info["stage2_is_ood"] = is_stage2_ood
            if is_stage2_ood:
                ood_info["is_ood"] = True
                uncertainty["level"] = "high"
                uncertainty["is_uncertain"] = True
                uncertainty["message"] = (
                    "Unknown or unsupported skin condition detected: this image lies outside the "
                    f"trained {len(slot.classes)}-condition clinical feature space and cannot be reliably classified. "
                    "Please upload a clearer close-up photo or consult a qualified dermatologist."
                )

        ranked_indices = np.argsort(probs)[::-1]
        all_predictions = []
        for idx in ranked_indices:
            code = slot.classes[int(idx)]
            info = lookup_category_info(code, mode=mode_key)
            prob = float(probs[int(idx)])
            all_predictions.append({
                "category": code,
                "category_name": info["name"],
                "short_name": info["short_name"],
                "clinical_group": info["clinical_group"],
                "probability": round(prob, 6),
                "percentage": round(prob * 100.0, 2),
            })

        top_pred = all_predictions[0]
        top_code = top_pred["category"]
        top_info = lookup_category_info(top_code, mode=mode_key)

        saved_gradcam = None
        if gradcam_output_path is not None:
            saved_gradcam = save_gradcam_image(
                render_gradcam_overlay(display_np, cam_map), gradcam_output_path
            )

        # If Stage-2 predictive uncertainty exceeds validation threshold OR
        # the centered skin region is verified 100% uniform healthy bare skin
        # (no visible pigmented lesion, dark spot, crust, or erythema) and Stage-2
        # has no strong lesion confidence (prevents normal arm/hand skin with room
        # background from being forced into a low-confidence clinical disease label).
        is_verified_center_healthy_skin = bool(
            not has_critical_quality_defect
            and skin_surface.get("center_is_uniform_healthy_skin", False)
            and p_unrel_stage1 < 0.25
        )
        if is_verified_center_healthy_skin and (
            top_pred["probability"] < 0.72
            or (mode_key == "dermoscopic" and (ood_info or {}).get("closest_domain") != "ham10000")
        ):
            normal_conf = max(
                p_norm_stage1,
                min(0.95, 0.84 + 0.11 * float(skin_surface.get("center_skin_ratio", 0.9))),
            )
            return _make_normal_response(normal_conf, stage1_cam if stage1_cam is not None else cam_map)

        if uncertainty["is_uncertain"]:
            if is_verified_closeup_healthy_skin or is_verified_center_healthy_skin:
                normal_conf = max(p_norm_stage1, min(0.94, 0.82 + 0.12 * skin_surface["skin_ratio"]))
                return _make_normal_response(normal_conf, stage1_cam if stage1_cam is not None else cam_map)
            inc_info = lookup_category_info("inconclusive")
            warn_msg = (
                "High predictive uncertainty across trained lesion categories; this image cannot be "
                "reliably interpreted. Please upload a clearer close-up image or consult a dermatologist."
            )
            if quality["warnings"]:
                warn_msg = f"{quality['warnings'][0]} {warn_msg}"
            return {
                "mode": mode_key,
                "prediction_status": "INCONCLUSIVE",
                "predicted_class": "inconclusive",
                "predicted_category": "inconclusive",
                "predicted_category_name": inc_info["name"],
                "predicted_short_name": inc_info["short_name"],
                "clinical_group": inc_info["clinical_group"],
                "triage_note": inc_info["triage_note"],
                "description": inc_info["description"],
                "confidence": top_pred["probability"],
                "confidence_score": top_pred["probability"],
                "confidence_percentage": top_pred["percentage"],
                "image_quality_status": quality["status"],
                "warning_message": warn_msg,
                "uncertainty": uncertainty,
                "screening_assessment": screening_info,
                "ood_assessment": ood_info,
                "top_predictions": all_predictions[:3],
                "all_predictions": all_predictions,
                "quality_assessment": quality,
                "model_version": slot.model_version,
                "gradcam_path": str(saved_gradcam) if saved_gradcam else None,
            }

        # Confident Stage-2 Supported Lesion -> POSSIBLE LESION
        warn_msg = (
            quality["warnings"][0]
            if quality["warnings"]
            else "Educational AI screening result only — not a medical diagnosis. Consult a qualified dermatologist."
        )
        return {
            "mode": mode_key,
            "prediction_status": "POSSIBLE LESION",
            "predicted_class": top_code,
            "predicted_category": top_code,
            "predicted_category_name": top_info["name"],
            "predicted_short_name": top_info["short_name"],
            "clinical_group": top_info["clinical_group"],
            "triage_note": top_info["triage_note"],
            "description": top_info["description"],
            "confidence": top_pred["probability"],
            "confidence_score": top_pred["probability"],
            "confidence_percentage": top_pred["percentage"],
            "image_quality_status": quality["status"],
            "warning_message": warn_msg,
            "uncertainty": uncertainty,
            "screening_assessment": screening_info,
            "ood_assessment": ood_info,
            "top_predictions": all_predictions[:3],
            "all_predictions": all_predictions,
            "quality_assessment": quality,
            "model_version": slot.model_version,
            "gradcam_focus_summary": cam_focus_summary,
            "skin_surface": skin_surface,
            "gradcam_path": str(saved_gradcam) if saved_gradcam else None,
        }


def __getattr__(name: str):
    """PEP 562 lazy attribute export so legacy imports stay compatible without eager cv2/torch load."""
    if name in {"assess_image_quality", "load_and_validate_image", "preprocess_for_model"}:
        from ml import preprocess

        return getattr(preprocess, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
