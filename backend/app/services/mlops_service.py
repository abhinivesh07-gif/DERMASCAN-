"""
Continuous Model Improvement & Local MLOps Governance Service.

Implements:
  - Isolated research image storage (`backend/research_storage/pending|approved|datasets`)
  - Explicit opt-in consent & revocation (revocation permanently deletes stored copy)
  - Pixel-level image anonymization (strips EXIF, GPS, camera headers, filename, user IDs)
  - Two-stage Expert Annotation -> Independent Label Verification workflow
    (NEVER assumes AI prediction is the ground truth label)
  - Immutable Dataset Versioning built strictly from verified & consented images
  - Controlled background candidate retraining (zero downtime for active production model)
  - Model Version Registry, atomic Promotion, and one-click Rollback
"""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
import threading
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
from fastapi import HTTPException
from PIL import Image
from sqlalchemy.orm import Session

from app.config import settings
from app.models.tables import (
    AnalysisRecord,
    DatasetVersion,
    ModelVersion,
    ResearchContribution,
)
from ml.categories import HAM10000_CLASSES
from ml.clinical_categories import CLINICAL_CLASSES
from ml.predict import DermaScanPredictor, lookup_category_info
from ml.retrain_candidate import run_controlled_retrain
from ml.train import MODEL_FILENAME as DERM_MODEL_FILENAME
from ml.train_clinical import CLINICAL_MODEL_FILENAME

CONSENT_VERSION = "research_consent_v1.0"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _allowed_classes_for_mode(mode: str) -> List[str]:
    return list(CLINICAL_CLASSES) if mode == "clinical" else list(HAM10000_CLASSES)


def anonymize_and_store_research_image(pil_image: Image.Image) -> tuple[Path, str]:
    """
    Create a fully anonymized copy of an image in isolated research storage:
      - Re-encodes pure RGB pixel array into a brand-new PIL.Image (strips ALL
        EXIF, GPS coordinates, camera make/model, timestamps, IPTC, XMP, ICC).
      - Saves under a non-traceable random UUID filename in `research_storage/pending/`.
      - Returns (saved_path, sha256_hex).
    """
    settings.ensure_directories()
    rgb_arr = np.array(pil_image.convert("RGB"), dtype=np.uint8)
    clean_img = Image.fromarray(rgb_arr, mode="RGB")

    out_dir = settings.RESEARCH_STORAGE_DIR / "pending"
    out_dir.mkdir(parents=True, exist_ok=True)
    anon_name = f"anon_{uuid.uuid4().hex}.png"
    out_path = out_dir / anon_name
    clean_img.save(out_path, format="PNG")

    sha256 = hashlib.sha256(out_path.read_bytes()).hexdigest()
    return out_path, sha256


def create_research_contribution(
    db: Session,
    pil_image: Image.Image,
    analysis_mode: str,
    ai_suggested_category: Optional[str],
    analysis_id: Optional[int] = None,
    consent_version: str = CONSENT_VERSION,
) -> ResearchContribution:
    """
    Store an explicitly consented, anonymized copy for expert review.
    NEVER sets expert_label or verified_label from ai_suggested_category.
    """
    anon_path, sha = anonymize_and_store_research_image(pil_image)
    contrib = ResearchContribution(
        analysis_id=analysis_id,
        analysis_mode=analysis_mode,
        anon_image_path=str(anon_path),
        image_sha256=sha,
        ai_suggested_category=ai_suggested_category,
        consent_granted=1,
        consent_version=consent_version,
        consent_timestamp=_utc_now(),
        consent_revoked=0,
        status="pending_annotation",
        expert_label=None,
    )
    db.add(contrib)
    db.commit()
    db.refresh(contrib)
    return contrib


def contribute_existing_analysis(db: Session, analysis_id: int) -> ResearchContribution:
    record = db.query(AnalysisRecord).filter(AnalysisRecord.id == analysis_id).first()
    if record is None:
        raise HTTPException(status_code=404, detail=f"Analysis #{analysis_id} not found.")

    existing = (
        db.query(ResearchContribution)
        .filter(
            ResearchContribution.analysis_id == analysis_id,
            ResearchContribution.consent_revoked == 0,
        )
        .first()
    )
    if existing:
        return existing

    src_path = Path(record.image_path)
    if not src_path.exists():
        raise HTTPException(status_code=404, detail="Original analysis image no longer exists on disk.")

    mode = "clinical" if (record.model_version and "clinical" in record.model_version.lower()) else "dermoscopic"
    with Image.open(src_path) as im:
        pil_img = im.convert("RGB")

    return create_research_contribution(
        db=db,
        pil_image=pil_img,
        analysis_mode=mode,
        ai_suggested_category=record.predicted_category,
        analysis_id=record.id,
    )


def revoke_research_consent(db: Session, contribution_id: int) -> ResearchContribution:
    contrib = db.query(ResearchContribution).filter(ResearchContribution.id == contribution_id).first()
    if contrib is None:
        raise HTTPException(status_code=404, detail=f"Research contribution #{contribution_id} not found.")

    # Permanently remove anonymized image copy from research storage
    if contrib.anon_image_path:
        Path(contrib.anon_image_path).unlink(missing_ok=True)

    contrib.consent_granted = 0
    contrib.consent_revoked = 1
    contrib.revoked_at = _utc_now()
    contrib.status = "revoked"
    db.commit()
    db.refresh(contrib)
    return contrib


def annotate_contribution(
    db: Session,
    contribution_id: int,
    expert_label: str,
    annotator_name: str,
    notes: str = "",
) -> ResearchContribution:
    contrib = db.query(ResearchContribution).filter(ResearchContribution.id == contribution_id).first()
    if contrib is None:
        raise HTTPException(status_code=404, detail=f"Research contribution #{contribution_id} not found.")
    if contrib.consent_revoked or not contrib.consent_granted:
        raise HTTPException(status_code=400, detail="Cannot annotate a contribution whose consent was revoked.")

    label_clean = expert_label.strip().lower()
    allowed = _allowed_classes_for_mode(contrib.analysis_mode)
    if label_clean not in allowed:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid label '{expert_label}' for '{contrib.analysis_mode}' mode. Allowed: {allowed}",
        )

    contrib.expert_label = label_clean
    contrib.annotator_name = annotator_name.strip()
    contrib.annotation_notes = notes.strip()
    contrib.annotated_at = _utc_now()
    contrib.status = "annotated"
    db.commit()
    db.refresh(contrib)
    return contrib


def verify_contribution(
    db: Session,
    contribution_id: int,
    approved: bool,
    verifier_name: str,
    notes: str = "",
) -> ResearchContribution:
    contrib = db.query(ResearchContribution).filter(ResearchContribution.id == contribution_id).first()
    if contrib is None:
        raise HTTPException(status_code=404, detail=f"Research contribution #{contribution_id} not found.")
    if contrib.consent_revoked or not contrib.consent_granted:
        raise HTTPException(status_code=400, detail="Cannot verify a contribution whose consent was revoked.")
    if not contrib.expert_label:
        raise HTTPException(
            status_code=400,
            detail="Expert annotation is required before label verification. AI predictions are never accepted as ground truth.",
        )

    contrib.verified_by = verifier_name.strip()
    contrib.verification_notes = notes.strip()
    contrib.verified_at = _utc_now()

    if approved:
        src = Path(contrib.anon_image_path)
        if not src.exists():
            raise HTTPException(status_code=404, detail="Anonymized research image missing from storage.")
        approved_dir = settings.RESEARCH_STORAGE_DIR / "approved"
        approved_dir.mkdir(parents=True, exist_ok=True)
        dst = approved_dir / src.name
        if src.resolve() != dst.resolve():
            shutil.move(str(src), str(dst))
            contrib.anon_image_path = str(dst)
        contrib.status = "verified"
    else:
        contrib.status = "rejected"

    db.commit()
    db.refresh(contrib)
    return contrib


def create_dataset_version(
    db: Session,
    mode: str,
    notes: str = "",
    created_by: str = "mlops_reviewer",
) -> DatasetVersion:
    mode_key = mode.strip().lower()
    if mode_key not in {"dermoscopic", "clinical"}:
        raise HTTPException(status_code=400, detail="Mode must be 'dermoscopic' or 'clinical'.")

    verified = (
        db.query(ResearchContribution)
        .filter(
            ResearchContribution.analysis_mode == mode_key,
            ResearchContribution.status == "verified",
            ResearchContribution.consent_granted == 1,
            ResearchContribution.consent_revoked == 0,
            ResearchContribution.expert_label.isnot(None),
        )
        .order_by(ResearchContribution.id.asc())
        .all()
    )

    # Load base verified dataset splits
    base_rows: List[Dict[str, str]] = []
    if mode_key == "dermoscopic":
        base_splits = settings.MODEL_DIR / "splits.csv"
        ham_img_dir = settings.MODEL_DIR.parents[1] / "data" / "ham10000" / "images"
        base_name = "HAM10000"
        if base_splits.exists():
            with open(base_splits, "r", encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    img_p = ham_img_dir / f"{r['image_id']}.jpg"
                    if img_p.exists():
                        base_rows.append({
                            "image_path": str(img_p),
                            "label": r["dx"],
                            "group_id": r["lesion_id"],
                            "split": r["split"],
                            "source": "ham10000",
                        })
    else:
        base_splits = settings.MODEL_DIR / "clinical_splits.csv"
        base_name = "SCIN + PAD-UFES-20"
        if base_splits.exists():
            with open(base_splits, "r", encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    if Path(r["image_path"]).exists():
                        base_rows.append({
                            "image_path": r["image_path"],
                            "label": r["label"],
                            "group_id": r["group_id"],
                            "split": r["split"],
                            "source": r.get("source", "clinical"),
                        })

    verified_rows: List[Dict[str, str]] = []
    for c in verified:
        p = Path(c.anon_image_path)
        if p.exists():
            verified_rows.append({
                "image_path": str(p),
                "label": c.expert_label,
                "group_id": f"research_contrib_{c.id}",
                "split": "train_verified_new",
                "source": "verified_user_research",
            })

    all_rows = base_rows + verified_rows
    if not all_rows:
        raise HTTPException(status_code=400, detail="No verified dataset samples available to snapshot.")

    existing_count = db.query(DatasetVersion).filter(DatasetVersion.mode == mode_key).count()
    version_tag = f"ds_{mode_key}_v{existing_count + 1}"
    ds_dir = settings.RESEARCH_STORAGE_DIR / "datasets" / version_tag
    ds_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = ds_dir / "manifest.csv"

    with open(manifest_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["image_path", "label", "group_id", "split", "source"])
        writer.writeheader()
        writer.writerows(all_rows)

    sha256 = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    class_counts = dict(Counter(r["label"] for r in all_rows))

    dv = DatasetVersion(
        version_tag=version_tag,
        mode=mode_key,
        manifest_path=str(manifest_path),
        base_dataset_name=base_name,
        added_verified_count=len(verified_rows),
        total_samples=len(all_rows),
        class_counts_json=json.dumps(class_counts),
        dataset_sha256=sha256,
        notes=notes.strip() or f"Snapshot of {base_name} + {len(verified_rows)} expert-verified anonymized images.",
        created_by=created_by.strip() or "mlops_reviewer",
    )
    db.add(dv)
    db.commit()
    db.refresh(dv)
    return dv


def seed_baseline_model_versions(db: Session) -> None:
    """Register the locally stored baseline production checkpoints in SQLite if absent."""
    baselines = [
        (
            "dermoscopic",
            settings.MODEL_DIR / DERM_MODEL_FILENAME,
            settings.MODEL_DIR / "evaluation_metrics.json",
            "efficientnet_b0_ham10000_v1.0",
            "Baseline HAM10000 7-class dermoscopic EfficientNet-B0",
        ),
        (
            "clinical",
            settings.MODEL_DIR / CLINICAL_MODEL_FILENAME,
            settings.MODEL_DIR / "clinical_evaluation_metrics.json",
            "efficientnet_b0_clinical_scin_pad_v1.0",
            "Baseline SCIN + PAD-UFES-20 15-class clinical smartphone EfficientNet-B0",
        ),
    ]

    for mode, ckpt_path, metrics_path, default_tag, note in baselines:
        if not ckpt_path.exists():
            continue
        existing = db.query(ModelVersion).filter(ModelVersion.version_tag == default_tag).first()
        if existing is not None:
            continue

        acc = macro_f1 = macro_sens = macro_spec = ece = None
        if metrics_path.exists():
            try:
                m = json.loads(metrics_path.read_text(encoding="utf-8")).get("overall", {})
                acc = m.get("accuracy")
                macro_f1 = m.get("macro_f1")
                macro_sens = m.get("macro_sensitivity", m.get("macro_recall"))
                macro_spec = m.get("macro_specificity")
                ece = m.get("ece_calibrated")
            except Exception:
                pass

        # Only set active if no other active model exists for this mode
        has_active = (
            db.query(ModelVersion)
            .filter(ModelVersion.mode == mode, ModelVersion.is_active == 1)
            .first()
            is not None
        )
        mv = ModelVersion(
            version_tag=default_tag,
            mode=mode,
            architecture="EfficientNet-B0",
            checkpoint_path=str(ckpt_path),
            metrics_path=str(metrics_path) if metrics_path.exists() else None,
            status="archived" if has_active else "active",
            is_active=0 if has_active else 1,
            accuracy=acc,
            macro_f1=macro_f1,
            macro_sensitivity=macro_sens,
            macro_specificity=macro_spec,
            calibration_ece=ece,
            training_epochs=12 if mode == "dermoscopic" else 14,
            notes=note,
            promoted_at=_utc_now() if not has_active else None,
        )
        db.add(mv)
    db.commit()


def trigger_controlled_retrain(
    db: Session,
    mode: str,
    dataset_version_id: Optional[int] = None,
    epochs: int = 2,
    notes: str = "",
    run_async: bool = True,
) -> ModelVersion:
    """
    Launch controlled candidate retraining in an isolated background thread.
    Existing active production model remains untouched and serving traffic.
    """
    mode_key = mode.strip().lower()
    if mode_key not in {"dermoscopic", "clinical"}:
        raise HTTPException(status_code=400, detail="Mode must be 'dermoscopic' or 'clinical'.")

    active_mv = (
        db.query(ModelVersion)
        .filter(ModelVersion.mode == mode_key, ModelVersion.is_active == 1)
        .first()
    )
    if active_mv is None or not Path(active_mv.checkpoint_path).exists():
        raise HTTPException(status_code=400, detail=f"No active baseline model found for '{mode_key}' mode.")

    if dataset_version_id is not None:
        dv = db.query(DatasetVersion).filter(DatasetVersion.id == dataset_version_id).first()
    else:
        dv = (
            db.query(DatasetVersion)
            .filter(DatasetVersion.mode == mode_key)
            .order_by(DatasetVersion.id.desc())
            .first()
        )
    if dv is None:
        raise HTTPException(
            status_code=400,
            detail=f"Create a verified dataset version for '{mode_key}' mode before retraining.",
        )

    existing_n = db.query(ModelVersion).filter(ModelVersion.mode == mode_key).count()
    version_tag = f"efficientnet_b0_{mode_key}_v1.{existing_n}_{uuid.uuid4().hex[:6]}"
    reg_dir = settings.MODEL_REGISTRY_DIR / version_tag
    reg_dir.mkdir(parents=True, exist_ok=True)

    candidate = ModelVersion(
        version_tag=version_tag,
        mode=mode_key,
        architecture="EfficientNet-B0",
        checkpoint_path=str(reg_dir / f"{version_tag}.pt"),
        metrics_path=str(reg_dir / "evaluation_metrics.json"),
        dataset_version_id=dv.id,
        parent_version_tag=active_mv.version_tag,
        status="training",
        is_active=0,
        training_epochs=epochs,
        notes=notes.strip() or f"Controlled retrain from {active_mv.version_tag} on {dv.version_tag} (+{dv.added_verified_count} verified images).",
    )
    db.add(candidate)
    db.commit()
    db.refresh(candidate)

    kwargs = {
        "model_version_id": candidate.id,
        "mode": mode_key,
        "base_checkpoint": Path(active_mv.checkpoint_path),
        "dataset_manifest": Path(dv.manifest_path),
        "output_dir": reg_dir,
        "version_tag": version_tag,
        "epochs": max(1, min(epochs, 10)),
    }

    if run_async:
        t = threading.Thread(target=run_controlled_retrain, kwargs=kwargs, daemon=True)
        t.start()
    else:
        run_controlled_retrain(**kwargs)
        db.refresh(candidate)

    return candidate


def promote_model_version(
    db: Session,
    predictor: DermaScanPredictor,
    version_id: int,
) -> ModelVersion:
    target = db.query(ModelVersion).filter(ModelVersion.id == version_id).first()
    if target is None:
        raise HTTPException(status_code=404, detail=f"Model version #{version_id} not found.")
    if target.status in {"training", "failed"}:
        raise HTTPException(status_code=400, detail=f"Cannot promote model with status '{target.status}'.")
    if not Path(target.checkpoint_path).exists():
        raise HTTPException(status_code=404, detail=f"Checkpoint missing on disk: {target.checkpoint_path}")

    # Hot-swap into live predictor FIRST; only update SQLite if model loads cleanly
    predictor.reload_mode_checkpoint(
        mode=target.mode,
        checkpoint_path=Path(target.checkpoint_path),
        metrics_path=Path(target.metrics_path) if target.metrics_path else None,
    )

    prev_active = (
        db.query(ModelVersion)
        .filter(ModelVersion.mode == target.mode, ModelVersion.is_active == 1, ModelVersion.id != target.id)
        .all()
    )
    for p in prev_active:
        p.is_active = 0
        p.status = "archived"

    target.is_active = 1
    target.status = "active"
    target.promoted_at = _utc_now()
    db.commit()
    db.refresh(target)
    return target


def rollback_model_version(
    db: Session,
    predictor: DermaScanPredictor,
    mode: str,
    target_version_id: Optional[int] = None,
) -> ModelVersion:
    mode_key = mode.strip().lower()
    if target_version_id is not None:
        target = db.query(ModelVersion).filter(ModelVersion.id == target_version_id).first()
    else:
        target = (
            db.query(ModelVersion)
            .filter(
                ModelVersion.mode == mode_key,
                ModelVersion.is_active == 0,
                ModelVersion.status.in_(["archived", "candidate"]),
            )
            .order_by(ModelVersion.promoted_at.desc(), ModelVersion.id.desc())
            .first()
        )
    if target is None:
        raise HTTPException(
            status_code=404,
            detail=f"No previous archived model version available for rollback in '{mode_key}' mode.",
        )
    return promote_model_version(db=db, predictor=predictor, version_id=target.id)


def serialize_contribution(c: ResearchContribution) -> Dict[str, Any]:
    p = Path(c.anon_image_path) if c.anon_image_path else None
    rel_url = None
    if p and p.exists():
        folder = p.parent.name
        rel_url = f"/research-media/{folder}/{p.name}"
    expert_info = lookup_category_info(c.expert_label, mode=c.analysis_mode) if c.expert_label else None
    ai_info = lookup_category_info(c.ai_suggested_category, mode=c.analysis_mode) if c.ai_suggested_category else None
    return {
        "id": c.id,
        "analysis_id": c.analysis_id,
        "analysis_mode": c.analysis_mode,
        "anon_image_url": rel_url,
        "image_sha256": c.image_sha256,
        "ai_suggested_category": c.ai_suggested_category,
        "ai_suggested_name": ai_info["short_name"] if ai_info else None,
        "consent_granted": bool(c.consent_granted),
        "consent_version": c.consent_version,
        "consent_timestamp": c.consent_timestamp,
        "consent_revoked": bool(c.consent_revoked),
        "revoked_at": c.revoked_at,
        "status": c.status,
        "expert_label": c.expert_label,
        "expert_label_name": expert_info["short_name"] if expert_info else None,
        "annotator_name": c.annotator_name,
        "annotation_notes": c.annotation_notes,
        "annotated_at": c.annotated_at,
        "verified_by": c.verified_by,
        "verification_notes": c.verification_notes,
        "verified_at": c.verified_at,
        "created_at": c.created_at,
    }


def serialize_dataset_version(d: DatasetVersion) -> Dict[str, Any]:
    try:
        counts = json.loads(d.class_counts_json or "{}")
    except Exception:
        counts = {}
    return {
        "id": d.id,
        "version_tag": d.version_tag,
        "mode": d.mode,
        "manifest_path": d.manifest_path,
        "base_dataset_name": d.base_dataset_name,
        "added_verified_count": d.added_verified_count,
        "total_samples": d.total_samples,
        "class_counts": counts,
        "dataset_sha256": d.dataset_sha256,
        "notes": d.notes,
        "created_by": d.created_by,
        "created_at": d.created_at,
    }


def serialize_model_version(m: ModelVersion) -> Dict[str, Any]:
    return {
        "id": m.id,
        "version_tag": m.version_tag,
        "mode": m.mode,
        "architecture": m.architecture,
        "checkpoint_exists": bool(m.checkpoint_path and Path(m.checkpoint_path).exists()),
        "dataset_version_id": m.dataset_version_id,
        "parent_version_tag": m.parent_version_tag,
        "status": m.status,
        "is_active": bool(m.is_active),
        "accuracy": m.accuracy,
        "macro_f1": m.macro_f1,
        "macro_sensitivity": m.macro_sensitivity,
        "macro_specificity": m.macro_specificity,
        "calibration_ece": m.calibration_ece,
        "training_epochs": m.training_epochs,
        "notes": m.notes,
        "created_at": m.created_at,
        "promoted_at": m.promoted_at,
    }
