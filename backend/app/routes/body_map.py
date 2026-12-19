"""
Zero-Retention Body Map & Lesion Evolution Tracker endpoints.

Allows authenticated users to pin skin locations on an interactive Front/Back
body diagram, record ABCDE self-check flags, estimated diameter (mm),
Fitzpatrick skin tone, and recheck reminders, and track linked scan trends
over time WITHOUT ever storing raw user photographs.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.db import get_db
from app.models.tables import AnalysisRecord, LesionSpot
from app.services.auth_service import verify_session_token

router = APIRouter(prefix="/api/spots", tags=["Body Map & Evolution"])

_ALLOWED_SIDES = {"front", "back"}
_ABCDE_KEYS = ("A", "B", "C", "D", "E")


def _resolve_owner_user_id(
    authorization: Optional[str],
    x_user_id: Optional[int],
) -> Optional[int]:
    if authorization and authorization.lower().startswith("bearer "):
        payload = verify_session_token(authorization.split(" ", 1)[1].strip())
        if payload and "uid" in payload:
            return int(payload["uid"])
    if x_user_id is not None:
        return int(x_user_id)
    return None


def _require_owner(authorization: Optional[str], x_user_id: Optional[int]) -> int:
    uid = _resolve_owner_user_id(authorization, x_user_id)
    if uid is None:
        raise HTTPException(
            status_code=401,
            detail="Authentication required to access your private Body Map.",
        )
    return uid


def _clamp_pct(val: float) -> float:
    return round(max(0.0, min(100.0, float(val))), 2)


def _clean_abcde(raw: Optional[Dict[str, Any]]) -> Dict[str, bool]:
    out = {k: False for k in _ABCDE_KEYS}
    if isinstance(raw, dict):
        for k in _ABCDE_KEYS:
            out[k] = bool(raw.get(k))
    return out


class LesionSpotCreateRequest(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    body_region: str = Field(default="other", max_length=64)
    side: str = Field(default="front")
    x_pct: float = Field(default=50.0)
    y_pct: float = Field(default=35.0)
    diameter_mm: Optional[float] = Field(default=None, ge=0.5, le=200.0)
    fitzpatrick_type: Optional[str] = Field(default=None, max_length=16)
    abcde_flags: Optional[Dict[str, bool]] = None
    notes: Optional[str] = Field(default=None, max_length=1000)
    next_check_date: Optional[str] = Field(default=None, max_length=32)


class LesionSpotUpdateRequest(BaseModel):
    label: Optional[str] = Field(default=None, min_length=1, max_length=120)
    body_region: Optional[str] = Field(default=None, max_length=64)
    side: Optional[str] = None
    x_pct: Optional[float] = None
    y_pct: Optional[float] = None
    diameter_mm: Optional[float] = Field(default=None, ge=0.5, le=200.0)
    fitzpatrick_type: Optional[str] = Field(default=None, max_length=16)
    abcde_flags: Optional[Dict[str, bool]] = None
    notes: Optional[str] = Field(default=None, max_length=1000)
    next_check_date: Optional[str] = Field(default=None, max_length=32)


def _serialize_spot(spot: LesionSpot, user_records: List[AnalysisRecord]) -> Dict[str, Any]:
    abcde_raw: Dict[str, Any] = {}
    if spot.abcde_flags_json:
        try:
            parsed = json.loads(spot.abcde_flags_json)
            if isinstance(parsed, dict):
                abcde_raw = parsed
        except Exception:
            abcde_raw = {}
    abcde_flags = _clean_abcde(abcde_raw)

    timeline: List[Dict[str, Any]] = []
    for rec in user_records:
        meta: Dict[str, Any] = {}
        if rec.quality_details_json:
            try:
                raw_q = json.loads(rec.quality_details_json)
                if isinstance(raw_q, dict):
                    meta = raw_q.get("_outcome_meta") or {}
            except Exception:
                meta = {}
        spot_link = meta.get("lesion_spot_id")
        intake = meta.get("clinical_intake") or {}
        if spot_link is None and isinstance(intake, dict):
            spot_link = intake.get("lesion_spot_id")
        try:
            matches = spot_link is not None and int(spot_link) == spot.id
        except (TypeError, ValueError):
            matches = False
        if not matches:
            continue

        cat_code = (rec.predicted_category or "").lower()
        pred_status = str(
            meta.get("prediction_status")
            or (
                "NORMAL"
                if cat_code == "normal_skin"
                else "INCONCLUSIVE"
                if (cat_code == "inconclusive" or bool(rec.unsuitable_flag) or rec.image_quality_status == "unsuitable")
                else "POSSIBLE LESION"
            )
        )
        timeline.append(
            {
                "analysis_id": rec.id,
                "analysis_date": rec.analysis_date.isoformat() if rec.analysis_date else None,
                "prediction_status": pred_status,
                "predicted_category": rec.predicted_category,
                "confidence_percentage": round(float(rec.confidence_score) * 100.0, 2),
                "diameter_mm": intake.get("diameter_mm") if isinstance(intake, dict) else None,
                "symptoms": list(intake.get("symptoms") or []) if isinstance(intake, dict) else [],
            }
        )

    timeline.sort(key=lambda item: (item["analysis_date"] or "", item["analysis_id"]))
    today_iso = datetime.now(timezone.utc).date().isoformat()
    is_due = bool(spot.next_check_date and spot.next_check_date <= today_iso)
    latest_scan = timeline[-1] if timeline else None

    return {
        "id": spot.id,
        "label": spot.label,
        "body_region": spot.body_region,
        "side": spot.side,
        "x_pct": round(float(spot.x_pct), 2),
        "y_pct": round(float(spot.y_pct), 2),
        "diameter_mm": float(spot.diameter_mm) if spot.diameter_mm is not None else None,
        "fitzpatrick_type": spot.fitzpatrick_type,
        "abcde_flags": abcde_flags,
        "notes": spot.notes,
        "next_check_date": spot.next_check_date,
        "is_due_for_recheck": is_due,
        "scan_count": len(timeline),
        "latest_scan": latest_scan,
        "timeline": timeline,
        "created_at": spot.created_at.isoformat() if spot.created_at else None,
        "updated_at": spot.updated_at.isoformat() if spot.updated_at else None,
    }


@router.get("")
def list_spots(
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    owner_uid = _require_owner(authorization, x_user_id)
    spots = (
        db.query(LesionSpot)
        .filter(LesionSpot.user_id == owner_uid)
        .order_by(LesionSpot.updated_at.desc(), LesionSpot.id.desc())
        .all()
    )
    user_records = (
        db.query(AnalysisRecord)
        .filter(AnalysisRecord.user_id == owner_uid)
        .order_by(AnalysisRecord.analysis_date.asc(), AnalysisRecord.id.asc())
        .all()
    )
    items = [_serialize_spot(s, user_records) for s in spots]
    return {"total": len(items), "items": items}


@router.post("", status_code=201)
def create_spot(
    payload: LesionSpotCreateRequest,
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    owner_uid = _require_owner(authorization, x_user_id)
    side = payload.side.strip().lower() if payload.side else "front"
    if side not in _ALLOWED_SIDES:
        side = "front"
    now = datetime.now(timezone.utc)
    default_recheck = (now.date() + timedelta(days=14)).isoformat()
    next_check = (payload.next_check_date or "").strip() or default_recheck
    abcde = _clean_abcde(payload.abcde_flags)
    if payload.diameter_mm is not None and payload.diameter_mm > 6.0:
        abcde["D"] = True

    spot = LesionSpot(
        user_id=owner_uid,
        label=payload.label.strip(),
        body_region=(payload.body_region or "other").strip().lower()[:64],
        side=side,
        x_pct=_clamp_pct(payload.x_pct),
        y_pct=_clamp_pct(payload.y_pct),
        diameter_mm=float(payload.diameter_mm) if payload.diameter_mm is not None else None,
        fitzpatrick_type=payload.fitzpatrick_type.strip()[:16] if payload.fitzpatrick_type else None,
        abcde_flags_json=json.dumps(abcde),
        notes=payload.notes.strip()[:1000] if payload.notes else None,
        next_check_date=next_check[:32],
        created_at=now,
        updated_at=now,
    )
    db.add(spot)
    db.commit()
    db.refresh(spot)
    return _serialize_spot(spot, [])


@router.patch("/{spot_id}")
def update_spot(
    spot_id: int,
    payload: LesionSpotUpdateRequest,
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    owner_uid = _require_owner(authorization, x_user_id)
    spot = db.query(LesionSpot).filter(LesionSpot.id == spot_id).first()
    if spot is None:
        raise HTTPException(status_code=404, detail=f"Body Map spot #{spot_id} not found.")
    if spot.user_id != owner_uid:
        raise HTTPException(status_code=403, detail="Access denied: this spot belongs to another account.")

    if payload.label is not None:
        spot.label = payload.label.strip()
    if payload.body_region is not None:
        spot.body_region = payload.body_region.strip().lower()[:64]
    if payload.side is not None and payload.side.strip().lower() in _ALLOWED_SIDES:
        spot.side = payload.side.strip().lower()
    if payload.x_pct is not None:
        spot.x_pct = _clamp_pct(payload.x_pct)
    if payload.y_pct is not None:
        spot.y_pct = _clamp_pct(payload.y_pct)
    if payload.diameter_mm is not None:
        spot.diameter_mm = float(payload.diameter_mm)
    if payload.fitzpatrick_type is not None:
        spot.fitzpatrick_type = payload.fitzpatrick_type.strip()[:16] or None
    if payload.abcde_flags is not None:
        spot.abcde_flags_json = json.dumps(_clean_abcde(payload.abcde_flags))
    if payload.notes is not None:
        spot.notes = payload.notes.strip()[:1000] or None
    if payload.next_check_date is not None:
        spot.next_check_date = payload.next_check_date.strip()[:32] or None

    spot.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(spot)
    user_records = (
        db.query(AnalysisRecord)
        .filter(AnalysisRecord.user_id == owner_uid)
        .order_by(AnalysisRecord.analysis_date.asc(), AnalysisRecord.id.asc())
        .all()
    )
    return _serialize_spot(spot, user_records)


@router.delete("/{spot_id}")
def delete_spot(
    spot_id: int,
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    owner_uid = _require_owner(authorization, x_user_id)
    spot = db.query(LesionSpot).filter(LesionSpot.id == spot_id).first()
    if spot is None:
        raise HTTPException(status_code=404, detail=f"Body Map spot #{spot_id} not found.")
    if spot.user_id != owner_uid:
        raise HTTPException(status_code=403, detail="Access denied: this spot belongs to another account.")
    db.delete(spot)
    db.commit()
    return {"status": "deleted", "deleted_id": spot_id}
