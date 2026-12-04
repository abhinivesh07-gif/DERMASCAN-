"""
Personal AI Assistant & Custom Bot Memory REST endpoints.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.db import get_db
from app.models.tables import BotKnowledgeItem
from app.services.assistant_service import (
    SUGGESTED_PROMPTS,
    generate_assistant_response,
    get_bot_status,
)
from ml.condition_translations import get_localized_suggested_prompts, get_localized_ui

router = APIRouter(prefix="/api/assistant", tags=["AI Personal Assistant"])


class ChatMessage(BaseModel):
    role: str
    content: str


class AssistantChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    analysis_id: Optional[int] = None
    language: str = Field(default="en", max_length=16)
    history: List[ChatMessage] = Field(default_factory=list)


class AssistantChatResponse(BaseModel):
    reply: str
    mode: str
    language: str = "en"
    referenced_analysis_id: Optional[int] = None
    suggested_prompts: List[str]
    medical_disclaimer: str


class BotMemoryCreateRequest(BaseModel):
    topic: str = Field(..., min_length=1, max_length=120)
    instruction: str = Field(..., min_length=2, max_length=1000)


@router.get("/prompts")
def get_suggested_prompts(lang: str = Query(default="en")) -> Dict[str, Any]:
    return {
        "prompts": get_localized_suggested_prompts(lang),
        "ui": get_localized_ui(lang),
        "language": lang,
    }


@router.get("/status")
def assistant_bot_status(db: Session = Depends(get_db)) -> Dict[str, Any]:
    return get_bot_status(db)


@router.get("/memories")
def list_bot_memories(db: Session = Depends(get_db)) -> Dict[str, Any]:
    items = (
        db.query(BotKnowledgeItem)
        .order_by(BotKnowledgeItem.created_at.desc(), BotKnowledgeItem.id.desc())
        .all()
    )
    return {
        "status": get_bot_status(db),
        "items": [
            {
                "id": it.id,
                "topic": it.topic,
                "instruction": it.instruction,
                "created_at": it.created_at.isoformat() if it.created_at else None,
            }
            for it in items
        ],
    }


@router.post("/memories")
def add_bot_memory(payload: BotMemoryCreateRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    item = BotKnowledgeItem(
        topic=payload.topic.strip(),
        instruction=payload.instruction.strip(),
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return {
        "id": item.id,
        "topic": item.topic,
        "instruction": item.instruction,
        "created_at": item.created_at.isoformat() if item.created_at else None,
    }


@router.delete("/memories/{memory_id}")
def delete_bot_memory(memory_id: int, db: Session = Depends(get_db)) -> Dict[str, Any]:
    item = db.query(BotKnowledgeItem).filter(BotKnowledgeItem.id == memory_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Personal bot memory not found.")
    db.delete(item)
    db.commit()
    return {"status": "deleted", "deleted_id": memory_id}


@router.post("/chat", response_model=AssistantChatResponse)
def chat_with_assistant(payload: AssistantChatRequest, db: Session = Depends(get_db)):
    return generate_assistant_response(
        message=payload.message,
        db=db,
        analysis_id=payload.analysis_id,
        history=[m.model_dump() for m in payload.history],
        language=payload.language,
    )
