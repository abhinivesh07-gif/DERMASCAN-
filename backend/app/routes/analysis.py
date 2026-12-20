"""
Skin image analysis, history retrieval, unsuitable flagging, deletion, and
offline PDF report download endpoints.
"""

from __future__ import annotations

from datetime import datetime
import json
from typing import Optional
from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session, joinedload

from app.database.db import get_db
from app.models.tables import AnalysisRecord
from app.schemas.schemas import (
    AnalysisResponse,
    DeleteResponse,
    HistoryListResponse,
    UnsuitableFlagRequest,
)
from app.services.analysis_service import (
    cleanup_record_files,
    process_image_analysis,
    serialize_analysis_record,
    serialize_history_summary,
)
from app.services.auth_service import verify_session_token
from app.services.report_service import generate_analysis_pdf

router = APIRouter(prefix="/api", tags=["Analysis & History"])


class GenerateReportRequest(BaseModel):
    analysis_id: int
    lang: str = "en"


def _resolve_owner_user_id(
    authorization: Optional[str],
    x_user_id: Optional[int],
) -> Optional[int]:
    """Extract the authenticated account owner's user_id for strict per-account privacy."""
    if authorization and authorization.lower().startswith("bearer "):
        payload = verify_session_token(authorization.split(" ", 1)[1].strip())
        if payload and "uid" in payload:
            return int(payload["uid"])
    if x_user_id is not None:
        return int(x_user_id)
    return None


def _assert_record_owner(
    record: Optional[AnalysisRecord],
    analysis_id: int,
    owner_uid: Optional[int],
) -> AnalysisRecord:
    if owner_uid is None:
        raise HTTPException(
            status_code=401,
            detail="Authentication required to access private analysis records.",
        )
    if record is None:
        raise HTTPException(status_code=404, detail=f"Analysis record #{analysis_id} not found.")
    if record.user_id != owner_uid:
        raise HTTPException(
            status_code=403,
            detail="Access denied: private analysis records are visible only to the account owner.",
        )
    return record


@router.post("/analyze/precheck")
async def precheck_skin_image(
    request: Request,
    file: UploadFile = File(...),
):
    """Fast neural skin-region & quality pre-check before running full analysis."""
    from pathlib import Path as _Path
    from fastapi.concurrency import run_in_threadpool
    from app.config import settings
    from ml.preprocess import InvalidImageError, load_and_validate_image

    filename = file.filename or "upload.jpg"
    ext = _Path(filename).suffix.lower()
    if ext not in settings.ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file extension '{ext or 'none'}'. Only JPG, JPEG, PNG, and WEBP images are allowed.",
        )
    if (
        file.content_type
        and file.content_type.lower() not in settings.ALLOWED_MIME_TYPES
        and file.content_type != "application/octet-stream"
    ):
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported MIME type '{file.content_type}'. Please upload a JPG, PNG, or WEBP image.",
        )
    raw_bytes = await file.read(settings.MAX_UPLOAD_BYTES + 1)
    if len(raw_bytes) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(raw_bytes) > settings.MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_MB} MB.",
        )
    try:
        pil_image = await run_in_threadpool(load_and_validate_image, raw_bytes)
    except InvalidImageError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    predictor = request.app.state.predictor
    return await run_in_threadpool(predictor.precheck, pil_image)


@router.post("/analyze", response_model=AnalysisResponse)
async def analyze_skin_image(
    request: Request,
    file: UploadFile = File(...),
    mode: str = Query(
        default="dermoscopic",
        description="Inference engine: 'dermoscopic' (HAM10000 7-class) or 'clinical' (65 skin conditions)",
    ),
    research_consent: bool = Query(
        default=False,
        description="Explicit user opt-in consent to contribute an anonymized copy to isolated research storage",
    ),
    lang: str = Query(default="en", description="Response localization language code (14 supported languages)"),
    clinical_intake: Optional[str] = Form(default=None),
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
):
    """
    Validate uploaded skin image (JPG/JPEG/PNG/WEBP), run local EfficientNet-B0
    inference + Grad-CAM in the chosen mode, store record in SQLite, and optionally
    store an anonymized research copy ONLY when explicit opt-in consent is granted.
    """
    parsed_intake = None
    if clinical_intake:
        try:
            raw_obj = json.loads(clinical_intake)
            if isinstance(raw_obj, dict):
                parsed_intake = raw_obj
        except Exception:
            parsed_intake = None
    predictor = request.app.state.predictor
    return await process_image_analysis(
        file=file,
        db=db,
        predictor=predictor,
        user_id=x_user_id,
        authorization=authorization,
        mode=mode,
        research_consent=research_consent,
        lang=lang,
        clinical_intake=parsed_intake,
    )


@router.get("/history", response_model=HistoryListResponse)
@router.get("/analyses", response_model=HistoryListResponse)
def list_history(
    category: Optional[str] = Query(default=None, description="Filter by predicted condition code"),
    quality: Optional[str] = Query(default=None, description="Filter by image quality status"),
    date_from: Optional[str] = Query(default=None, description="ISO start date YYYY-MM-DD"),
    date_to: Optional[str] = Query(default=None, description="ISO end date YYYY-MM-DD"),
    lang: str = Query(default="en", description="Response localization language code"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
):
    """Retrieve stored skin analysis records strictly scoped to the authenticated account owner."""
    effective_user_id = _resolve_owner_user_id(authorization, x_user_id)
    if effective_user_id is None:
        return {"total": 0, "items": []}
    query = db.query(AnalysisRecord).filter(AnalysisRecord.user_id == effective_user_id)
    if category:
        query = query.filter(AnalysisRecord.predicted_category == category.lower())
    if quality:
        query = query.filter(AnalysisRecord.image_quality_status == quality.lower())
    if date_from:
        try:
            dt_from = datetime.fromisoformat(date_from)
            query = query.filter(AnalysisRecord.analysis_date >= dt_from)
        except ValueError:
            pass
    if date_to:
        try:
            dt_to = datetime.fromisoformat(f"{date_to}T23:59:59") if len(date_to) == 10 else datetime.fromisoformat(date_to)
            query = query.filter(AnalysisRecord.analysis_date <= dt_to)
        except ValueError:
            pass

    total = query.count()
    records = (
        query.order_by(AnalysisRecord.analysis_date.desc(), AnalysisRecord.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return {
        "total": total,
        "items": [serialize_history_summary(r, lang=lang) for r in records],
    }


@router.get("/history/{analysis_id}", response_model=AnalysisResponse)
@router.get("/analyses/{analysis_id}", response_model=AnalysisResponse)
def get_analysis_by_id(
    analysis_id: int,
    lang: str = Query(default="en"),
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
):
    """Retrieve a single analysis record strictly for the owning account holder."""
    owner_uid = _resolve_owner_user_id(authorization, x_user_id)
    record = (
        db.query(AnalysisRecord)
        .options(joinedload(AnalysisRecord.prediction_details))
        .filter(AnalysisRecord.id == analysis_id)
        .first()
    )
    record = _assert_record_owner(record, analysis_id, owner_uid)
    return serialize_analysis_record(record, lang=lang)


@router.patch("/history/{analysis_id}/unsuitable", response_model=AnalysisResponse)
@router.patch("/analyses/{analysis_id}/unsuitable", response_model=AnalysisResponse)
def set_unsuitable_flag(
    analysis_id: int,
    payload: UnsuitableFlagRequest,
    lang: str = Query(default="en"),
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
):
    """Allow the owning account holder to flag or unflag an analysis record."""
    owner_uid = _resolve_owner_user_id(authorization, x_user_id)
    record = (
        db.query(AnalysisRecord)
        .options(joinedload(AnalysisRecord.prediction_details))
        .filter(AnalysisRecord.id == analysis_id)
        .first()
    )
    record = _assert_record_owner(record, analysis_id, owner_uid)

    record.unsuitable_flag = 1 if payload.unsuitable else 0
    if payload.unsuitable and record.image_quality_status == "good":
        record.image_quality_status = "unsuitable"
    elif not payload.unsuitable and record.quality_details_json:
        try:
            orig_status = json.loads(record.quality_details_json).get("status")
            if orig_status in {"good", "warning", "unsuitable"}:
                record.image_quality_status = orig_status
        except Exception:
            pass
    db.commit()
    db.refresh(record)
    return serialize_analysis_record(record, lang=lang)


@router.delete("/history/{analysis_id}", response_model=DeleteResponse)
@router.delete("/analyses/{analysis_id}", response_model=DeleteResponse)
def delete_analysis(
    analysis_id: int,
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
):
    """Delete an analysis record strictly for the owning account holder."""
    owner_uid = _resolve_owner_user_id(authorization, x_user_id)
    record = db.query(AnalysisRecord).filter(AnalysisRecord.id == analysis_id).first()
    record = _assert_record_owner(record, analysis_id, owner_uid)

    cleanup_record_files(record)
    db.delete(record)
    db.commit()
    return {
        "status": "deleted",
        "deleted_id": analysis_id,
        "message": f"Analysis record #{analysis_id} and associated local files deleted.",
    }


@router.get("/history/{analysis_id}/report")
@router.get("/analyses/{analysis_id}/report")
def download_analysis_report(
    analysis_id: int,
    lang: str = Query(
        default="en",
        description="Report language code: en, ta, hi, te, ml, kn, bn, mr, gu, pa, or, as, ur, ks",
    ),
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
):
    """Generate and serve a downloadable PDF report strictly for the owning account holder."""
    owner_uid = _resolve_owner_user_id(authorization, x_user_id)
    record = (
        db.query(AnalysisRecord)
        .options(joinedload(AnalysisRecord.prediction_details))
        .filter(AnalysisRecord.id == analysis_id)
        .first()
    )
    record = _assert_record_owner(record, analysis_id, owner_uid)

    pdf_path = generate_analysis_pdf(record, lang=lang)
    lang_tag = lang.strip().lower().split("-")[0] if lang else "en"
    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        filename=f"DermaScan_Report_DS-{record.id:05d}_{lang_tag}.pdf",
    )


@router.post("/reports/generate")
def generate_report_endpoint(
    payload: GenerateReportRequest,
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
):
    """Generate a multilingual PDF report strictly for the owning account holder."""
    owner_uid = _resolve_owner_user_id(authorization, x_user_id)
    record = (
        db.query(AnalysisRecord)
        .options(joinedload(AnalysisRecord.prediction_details))
        .filter(AnalysisRecord.id == payload.analysis_id)
        .first()
    )
    record = _assert_record_owner(record, payload.analysis_id, owner_uid)

    pdf_path = generate_analysis_pdf(record, lang=payload.lang)
    lang_tag = payload.lang.strip().lower().split("-")[0] if payload.lang else "en"
    return {
        "status": "generated",
        "analysis_id": record.id,
        "language": lang_tag,
        "filename": f"DermaScan_Report_DS-{record.id:05d}_{lang_tag}.pdf",
        "report_url": f"/api/analyses/{record.id}/report?lang={lang_tag}",
        "size_bytes": pdf_path.stat().st_size,
    }
