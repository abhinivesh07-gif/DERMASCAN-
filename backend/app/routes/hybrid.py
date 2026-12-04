"""
Hybrid Online + Offline API routes for DermaScan AI.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database.db import get_db
from app.services.hybrid_service import (
    cancel_sync_record,
    check_updates_and_resources,
    get_hybrid_status,
    list_sync_queue,
    queue_record_for_sync,
    run_pending_sync,
)

router = APIRouter(prefix="/api/hybrid", tags=["Hybrid Online/Offline"])


class QueueSyncRequest(BaseModel):
    analysis_id: int
    explicit_consent: bool = False
    include_image: bool = False


class RunSyncRequest(BaseModel):
    is_online: bool = True


@router.get("/status")
def hybrid_status(request: Request, db: Session = Depends(get_db)):
    predictor = getattr(request.app.state, "predictor", None)
    return get_hybrid_status(db=db, predictor=predictor)


@router.get("/updates")
def hybrid_updates(
    request: Request,
    online: bool = Query(default=True, description="Attempt non-blocking online update check"),
):
    predictor = getattr(request.app.state, "predictor", None)
    return check_updates_and_resources(predictor=predictor, online_requested=online)


@router.get("/sync/queue")
def get_sync_queue(db: Session = Depends(get_db)):
    items = list_sync_queue(db)
    pending = sum(1 for x in items if x["sync_status"] == "pending")
    return {"total": len(items), "pending_count": pending, "items": items}


@router.post("/sync/queue")
def enqueue_sync_record(payload: QueueSyncRequest, db: Session = Depends(get_db)):
    return queue_record_for_sync(
        db=db,
        analysis_id=payload.analysis_id,
        explicit_consent=payload.explicit_consent,
        include_image=payload.include_image,
    )


@router.post("/sync/run")
def execute_sync_queue(payload: RunSyncRequest, db: Session = Depends(get_db)):
    return run_pending_sync(db=db, is_online=payload.is_online)


@router.delete("/sync/queue/{sync_id}")
def delete_sync_queue_item(sync_id: int, db: Session = Depends(get_db)):
    return cancel_sync_record(db=db, sync_id=sync_id)
