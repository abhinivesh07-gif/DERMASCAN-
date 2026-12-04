"""
Continuous Model Improvement & Local MLOps Governance REST API Routes.

Endpoints:
  - GET  /api/mlops/overview
  - GET  /api/mlops/contributions
  - POST /api/mlops/contributions/from-analysis/{analysis_id}
  - POST /api/mlops/contributions/{id}/revoke-consent
  - POST /api/mlops/contributions/{id}/annotate
  - POST /api/mlops/contributions/{id}/verify
  - GET  /api/mlops/datasets
  - POST /api/mlops/datasets/create
  - GET  /api/mlops/models
  - POST /api/mlops/retrain
  - POST /api/mlops/models/{version_id}/promote
  - POST /api/mlops/models/rollback
"""

from __future__ import annotations

from typing import Optional
from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.db import get_db
from app.models.tables import DatasetVersion, ModelVersion, ResearchContribution
from app.services.mlops_service import (
    annotate_contribution,
    contribute_existing_analysis,
    create_dataset_version,
    promote_model_version,
    revoke_research_consent,
    rollback_model_version,
    seed_baseline_model_versions,
    serialize_contribution,
    serialize_dataset_version,
    serialize_model_version,
    trigger_controlled_retrain,
    verify_contribution,
)
from ml.categories import CATEGORY_INFO as DERM_INFO, HAM10000_CLASSES
from ml.clinical_categories import CLINICAL_CATEGORY_INFO, CLINICAL_CLASSES

router = APIRouter(prefix="/api/mlops", tags=["Continuous Model Improvement (MLOps)"])


class AnnotateRequest(BaseModel):
    expert_label: str = Field(..., min_length=2, max_length=64)
    annotator_name: str = Field(..., min_length=2, max_length=120)
    notes: str = Field(default="", max_length=1000)


class VerifyRequest(BaseModel):
    approved: bool
    verifier_name: str = Field(..., min_length=2, max_length=120)
    notes: str = Field(default="", max_length=1000)


class DatasetCreateRequest(BaseModel):
    mode: str = Field(default="dermoscopic")
    notes: str = Field(default="", max_length=1000)
    created_by: str = Field(default="mlops_reviewer", max_length=120)


class RetrainRequest(BaseModel):
    mode: str = Field(default="dermoscopic")
    dataset_version_id: Optional[int] = None
    epochs: int = Field(default=2, ge=1, le=10)
    notes: str = Field(default="", max_length=1000)
    synchronous: bool = Field(default=False, description="Run synchronously only for automated tests")


class RollbackRequest(BaseModel):
    mode: str = Field(default="dermoscopic")
    target_version_id: Optional[int] = None


@router.get("/overview")
def mlops_overview(db: Session = Depends(get_db)):
    seed_baseline_model_versions(db)
    contribs = db.query(ResearchContribution).all()
    status_counts = {
        "pending_annotation": 0,
        "annotated": 0,
        "verified": 0,
        "rejected": 0,
        "revoked": 0,
    }
    for c in contribs:
        status_counts[c.status] = status_counts.get(c.status, 0) + 1

    datasets_count = db.query(DatasetVersion).count()
    models = db.query(ModelVersion).order_by(ModelVersion.id.desc()).all()
    active_models = {m.mode: serialize_model_version(m) for m in models if m.is_active}

    return {
        "contribution_counts": status_counts,
        "total_contributions": len(contribs),
        "dataset_versions_count": datasets_count,
        "model_versions_count": len(models),
        "active_models": active_models,
        "taxonomies": {
            "dermoscopic": [
                {"code": c, "name": DERM_INFO[c]["name"], "short_name": DERM_INFO[c]["short_name"]}
                for c in HAM10000_CLASSES
            ],
            "clinical": [
                {
                    "code": c,
                    "name": CLINICAL_CATEGORY_INFO[c]["name"],
                    "short_name": CLINICAL_CATEGORY_INFO[c]["short_name"],
                }
                for c in CLINICAL_CLASSES
            ],
        },
        "governance_rules": [
            "Explicit opt-in consent is required before copying any image to isolated research storage.",
            "All EXIF, GPS, camera headers, usernames, and original filenames are stripped during anonymization.",
            "AI predictions are stored only as read-only suggestions and NEVER treated as ground-truth labels.",
            "Two-stage review (Expert Annotation -> Independent Verification) is mandatory before dataset inclusion.",
            "Controlled retraining runs offline on candidate checkpoints without interrupting active production inference.",
        ],
    }


@router.get("/contributions")
def list_contributions(
    status: Optional[str] = Query(default=None),
    mode: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    q = db.query(ResearchContribution)
    if status:
        q = q.filter(ResearchContribution.status == status)
    if mode:
        q = q.filter(ResearchContribution.analysis_mode == mode)
    rows = q.order_by(ResearchContribution.id.desc()).limit(200).all()
    return {"total": len(rows), "items": [serialize_contribution(r) for r in rows]}


@router.post("/contributions/from-analysis/{analysis_id}", status_code=201)
def contribute_analysis_record(analysis_id: int, db: Session = Depends(get_db)):
    c = contribute_existing_analysis(db, analysis_id)
    return serialize_contribution(c)


@router.post("/contributions/{contribution_id}/revoke-consent")
def revoke_consent(contribution_id: int, db: Session = Depends(get_db)):
    c = revoke_research_consent(db, contribution_id)
    return serialize_contribution(c)


@router.post("/contributions/{contribution_id}/annotate")
def annotate_research_item(contribution_id: int, payload: AnnotateRequest, db: Session = Depends(get_db)):
    c = annotate_contribution(
        db=db,
        contribution_id=contribution_id,
        expert_label=payload.expert_label,
        annotator_name=payload.annotator_name,
        notes=payload.notes,
    )
    return serialize_contribution(c)


@router.post("/contributions/{contribution_id}/verify")
def verify_research_item(contribution_id: int, payload: VerifyRequest, db: Session = Depends(get_db)):
    c = verify_contribution(
        db=db,
        contribution_id=contribution_id,
        approved=payload.approved,
        verifier_name=payload.verifier_name,
        notes=payload.notes,
    )
    return serialize_contribution(c)


@router.get("/datasets")
def list_datasets(mode: Optional[str] = Query(default=None), db: Session = Depends(get_db)):
    q = db.query(DatasetVersion)
    if mode:
        q = q.filter(DatasetVersion.mode == mode)
    rows = q.order_by(DatasetVersion.id.desc()).all()
    return {"total": len(rows), "items": [serialize_dataset_version(r) for r in rows]}


@router.post("/datasets/create", status_code=201)
def create_dataset(payload: DatasetCreateRequest, db: Session = Depends(get_db)):
    dv = create_dataset_version(
        db=db,
        mode=payload.mode,
        notes=payload.notes,
        created_by=payload.created_by,
    )
    return serialize_dataset_version(dv)


@router.get("/models")
def list_models(mode: Optional[str] = Query(default=None), db: Session = Depends(get_db)):
    seed_baseline_model_versions(db)
    q = db.query(ModelVersion)
    if mode:
        q = q.filter(ModelVersion.mode == mode)
    rows = q.order_by(ModelVersion.id.desc()).all()
    return {"total": len(rows), "items": [serialize_model_version(r) for r in rows]}


@router.post("/retrain", status_code=202)
def start_retrain(payload: RetrainRequest, db: Session = Depends(get_db)):
    mv = trigger_controlled_retrain(
        db=db,
        mode=payload.mode,
        dataset_version_id=payload.dataset_version_id,
        epochs=payload.epochs,
        notes=payload.notes,
        run_async=not payload.synchronous,
    )
    return serialize_model_version(mv)


@router.post("/models/{version_id}/promote")
def promote_model(version_id: int, request: Request, db: Session = Depends(get_db)):
    mv = promote_model_version(db=db, predictor=request.app.state.predictor, version_id=version_id)
    return serialize_model_version(mv)


@router.post("/models/rollback")
def rollback_model(payload: RollbackRequest, request: Request, db: Session = Depends(get_db)):
    mv = rollback_model_version(
        db=db,
        predictor=request.app.state.predictor,
        mode=payload.mode,
        target_version_id=payload.target_version_id,
    )
    return serialize_model_version(mv)
