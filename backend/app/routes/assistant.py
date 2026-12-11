"""
Personal AI Assistant & Custom Bot Memory REST endpoints.
"""

from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.db import get_db
from app.models.tables import AssistantConversation, AssistantMessage, BotKnowledgeItem
from app.services.assistant_service import (
    SUGGESTED_PROMPTS,
    generate_assistant_response,
    get_bot_status,
)
from app.services.auth_service import resolve_user
from ml.condition_translations import get_localized_suggested_prompts, get_localized_ui

router = APIRouter(prefix="/api/assistant", tags=["AI Personal Assistant"])


def _make_chat_title(text: str, max_len: int = 56) -> str:
    clean = re.sub(r"\s+", " ", (text or "").strip())
    if not clean:
        return "New Chat"
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1].rstrip() + "…"


class ChatMessage(BaseModel):
    role: str
    content: str


class AssistantChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    analysis_id: Optional[int] = None
    conversation_id: Optional[int] = None
    language: str = Field(default="en", max_length=16)
    history: List[ChatMessage] = Field(default_factory=list)


class AssistantChatResponse(BaseModel):
    reply: str
    mode: str
    language: str = "en"
    referenced_analysis_id: Optional[int] = None
    suggested_prompts: List[str]
    medical_disclaimer: str
    conversation_id: Optional[int] = None
    conversation_title: Optional[str] = None
    user_message_id: Optional[int] = None
    assistant_message_id: Optional[int] = None


class ConversationCreateRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=160)
    analysis_id: Optional[int] = None
    language: str = Field(default="en", max_length=16)


class ConversationRenameRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=160)


class BotMemoryCreateRequest(BaseModel):
    topic: str = Field(..., min_length=1, max_length=120)
    instruction: str = Field(..., min_length=2, max_length=1000)


def _serialize_conversation_summary(conv: AssistantConversation) -> Dict[str, Any]:
    msgs = conv.messages or []
    last_msg = msgs[-1] if msgs else None
    preview_raw = last_msg.content if last_msg else ""
    preview = re.sub(r"\s+", " ", preview_raw.strip())
    if len(preview) > 85:
        preview = preview[:84].rstrip() + "…"
    return {
        "id": conv.id,
        "user_id": conv.user_id,
        "title": conv.title,
        "analysis_id": conv.analysis_id,
        "language": conv.language,
        "message_count": len(msgs),
        "preview": preview,
        "created_at": conv.created_at.isoformat() if conv.created_at else None,
        "updated_at": conv.updated_at.isoformat() if conv.updated_at else None,
    }


def _serialize_message(msg: AssistantMessage) -> Dict[str, Any]:
    return {
        "id": msg.id,
        "conversation_id": msg.conversation_id,
        "role": msg.role,
        "content": msg.content,
        "mode": msg.mode,
        "language": msg.language,
        "analysis_id": msg.analysis_id,
        "created_at": msg.created_at.isoformat() if msg.created_at else None,
    }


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


@router.get("/conversations")
def list_conversations(
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    user = resolve_user(db, user_id=x_user_id, authorization=authorization)
    convs = (
        db.query(AssistantConversation)
        .filter(AssistantConversation.user_id == user.id)
        .order_by(AssistantConversation.updated_at.desc(), AssistantConversation.id.desc())
        .limit(limit)
        .all()
    )
    return {
        "user": {"id": user.id, "username": user.username, "email": user.email},
        "items": [_serialize_conversation_summary(c) for c in convs],
    }


@router.post("/conversations", status_code=201)
def create_conversation(
    payload: ConversationCreateRequest,
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    user = resolve_user(db, user_id=x_user_id, authorization=authorization)
    now = datetime.now(timezone.utc)
    conv = AssistantConversation(
        user_id=user.id,
        title=(payload.title or "").strip() or "New Chat",
        analysis_id=payload.analysis_id,
        language=(payload.language or "en")[:16],
        created_at=now,
        updated_at=now,
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return {
        **_serialize_conversation_summary(conv),
        "messages": [],
    }


@router.get("/conversations/{conversation_id}")
def get_conversation(
    conversation_id: int,
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    user = resolve_user(db, user_id=x_user_id, authorization=authorization)
    conv = (
        db.query(AssistantConversation)
        .filter(
            AssistantConversation.id == conversation_id,
            AssistantConversation.user_id == user.id,
        )
        .first()
    )
    if not conv:
        raise HTTPException(status_code=404, detail="Saved conversation not found.")
    return {
        **_serialize_conversation_summary(conv),
        "messages": [_serialize_message(m) for m in (conv.messages or [])],
    }


@router.patch("/conversations/{conversation_id}")
def rename_conversation(
    conversation_id: int,
    payload: ConversationRenameRequest,
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    user = resolve_user(db, user_id=x_user_id, authorization=authorization)
    conv = (
        db.query(AssistantConversation)
        .filter(
            AssistantConversation.id == conversation_id,
            AssistantConversation.user_id == user.id,
        )
        .first()
    )
    if not conv:
        raise HTTPException(status_code=404, detail="Saved conversation not found.")
    conv.title = payload.title.strip()[:160]
    conv.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(conv)
    return _serialize_conversation_summary(conv)


@router.delete("/conversations/{conversation_id}")
def delete_conversation(
    conversation_id: int,
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    user = resolve_user(db, user_id=x_user_id, authorization=authorization)
    conv = (
        db.query(AssistantConversation)
        .filter(
            AssistantConversation.id == conversation_id,
            AssistantConversation.user_id == user.id,
        )
        .first()
    )
    if not conv:
        raise HTTPException(status_code=404, detail="Saved conversation not found.")
    db.delete(conv)
    db.commit()
    return {"status": "deleted", "deleted_id": conversation_id}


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
def chat_with_assistant(
    payload: AssistantChatRequest,
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
):
    user = resolve_user(db, user_id=x_user_id, authorization=authorization)
    now = datetime.now(timezone.utc)

    # Locate or create the user's persistent ChatGPT-style conversation thread
    conv: Optional[AssistantConversation] = None
    if payload.conversation_id is not None:
        conv = (
            db.query(AssistantConversation)
            .filter(
                AssistantConversation.id == payload.conversation_id,
                AssistantConversation.user_id == user.id,
            )
            .first()
        )
    if conv is None:
        conv = AssistantConversation(
            user_id=user.id,
            title=_make_chat_title(payload.message),
            analysis_id=payload.analysis_id,
            language=(payload.language or "en")[:16],
            created_at=now,
            updated_at=now,
        )
        db.add(conv)
        db.flush()
    else:
        if (conv.title or "").strip().lower() in {"", "new chat"}:
            conv.title = _make_chat_title(payload.message)
        if payload.analysis_id is not None:
            conv.analysis_id = payload.analysis_id
        conv.language = (payload.language or conv.language or "en")[:16]

    # Use explicit history if provided, otherwise hydrate recent turns from saved conversation
    effective_history = [m.model_dump() for m in payload.history]
    if not effective_history and conv.messages:
        effective_history = [
            {"role": m.role, "content": m.content}
            for m in conv.messages[-6:]
        ]

    response = generate_assistant_response(
        message=payload.message,
        db=db,
        analysis_id=payload.analysis_id or conv.analysis_id,
        history=effective_history,
        language=payload.language,
        user_id=user.id,
    )

    # Persist BOTH the user's prompt and the assistant's reply into the user's account
    user_msg = AssistantMessage(
        conversation_id=conv.id,
        user_id=user.id,
        role="user",
        content=payload.message.strip(),
        mode=None,
        language=(payload.language or "en")[:16],
        analysis_id=payload.analysis_id or conv.analysis_id,
        created_at=now,
    )
    bot_msg = AssistantMessage(
        conversation_id=conv.id,
        user_id=user.id,
        role="assistant",
        content=response["reply"],
        mode=response.get("mode"),
        language=response.get("language") or (payload.language or "en")[:16],
        analysis_id=response.get("referenced_analysis_id"),
        created_at=datetime.now(timezone.utc),
    )
    conv.updated_at = bot_msg.created_at
    db.add(user_msg)
    db.add(bot_msg)
    db.commit()
    db.refresh(user_msg)
    db.refresh(bot_msg)
    db.refresh(conv)

    return {
        **response,
        "conversation_id": conv.id,
        "conversation_title": conv.title,
        "user_message_id": user_msg.id,
        "assistant_message_id": bot_msg.id,
    }
