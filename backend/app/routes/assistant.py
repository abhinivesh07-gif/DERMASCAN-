"""
Personal AI Assistant & Custom Bot Memory REST endpoints.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import re
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, selectinload

from app.database.db import get_db
from app.models.tables import AssistantConversation, AssistantMessage, BotKnowledgeItem
from app.services.assistant_service import (
    SUGGESTED_PROMPTS,
    generate_assistant_response,
    get_bot_status,
    transcribe_audio_with_gemini,
)
from app.services.attachment_service import (
    MAX_ATTACHMENT_BYTES,
    MAX_AUDIO_BYTES,
    AttachmentError,
    ChatAttachment,
    normalize_audio_mime,
    parse_attachment,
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


class WebSource(BaseModel):
    title: str
    url: str
    source: str = ""
    published: str = ""
    snippet: str = ""


class AssistantChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    analysis_id: Optional[int] = None
    conversation_id: Optional[int] = None
    language: str = Field(default="en", max_length=16)
    history: List[ChatMessage] = Field(default_factory=list)
    web_search: bool = True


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
    web_search_used: bool = False
    web_search_query: Optional[str] = None
    sources: List[WebSource] = Field(default_factory=list)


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
    sources: List[Dict[str, Any]] = []
    if getattr(msg, "sources_json", None):
        try:
            parsed = json.loads(msg.sources_json)
            if isinstance(parsed, list):
                sources = parsed
        except Exception:
            sources = []
    return {
        "id": msg.id,
        "conversation_id": msg.conversation_id,
        "role": msg.role,
        "content": msg.content,
        "mode": msg.mode,
        "language": msg.language,
        "analysis_id": msg.analysis_id,
        "sources": sources,
        "web_search_used": bool(sources),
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
        .options(selectinload(AssistantConversation.messages))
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


def _run_chat_turn(
    db: Session,
    user: Any,
    message: str,
    analysis_id: Optional[int],
    conversation_id: Optional[int],
    language: str,
    history: List[Dict[str, str]],
    attachment: Optional[ChatAttachment] = None,
    web_search: bool = True,
) -> Dict[str, Any]:
    """Shared chat turn for plain-text and file-attachment requests (attachment bytes are never stored)."""
    now = datetime.now(timezone.utc)

    # Locate or create the user's persistent ChatGPT-style conversation thread
    conv: Optional[AssistantConversation] = None
    if conversation_id is not None:
        conv = (
            db.query(AssistantConversation)
            .filter(
                AssistantConversation.id == conversation_id,
                AssistantConversation.user_id == user.id,
            )
            .first()
        )
    saved_text = message.strip()
    if attachment is not None:
        saved_text = f"📎 {attachment.name}\n{saved_text}".strip()
    if conv is None:
        conv = AssistantConversation(
            user_id=user.id,
            title=_make_chat_title(message if message.strip() else (attachment.name if attachment else message)),
            analysis_id=analysis_id,
            language=(language or "en")[:16],
            created_at=now,
            updated_at=now,
        )
        db.add(conv)
        db.flush()
    else:
        if (conv.title or "").strip().lower() in {"", "new chat"}:
            conv.title = _make_chat_title(message if message.strip() else (attachment.name if attachment else message))
        if analysis_id is not None:
            conv.analysis_id = analysis_id
        conv.language = (language or conv.language or "en")[:16]

    # Use explicit history if provided, otherwise hydrate recent turns from saved conversation
    effective_history = list(history)
    if not effective_history and conv.messages:
        effective_history = [{"role": m.role, "content": m.content} for m in conv.messages[-6:]]

    response = generate_assistant_response(
        message=message,
        db=db,
        analysis_id=analysis_id or conv.analysis_id,
        history=effective_history,
        language=language,
        user_id=user.id,
        attachment=attachment,
        web_search=web_search,
    )

    # Persist BOTH the user's prompt (file name only) and the assistant's reply into the user's account
    user_msg = AssistantMessage(
        conversation_id=conv.id,
        user_id=user.id,
        role="user",
        content=saved_text,
        mode=None,
        language=(language or "en")[:16],
        analysis_id=analysis_id or conv.analysis_id,
        created_at=now,
    )
    resp_sources = response.get("sources") or []
    bot_msg = AssistantMessage(
        conversation_id=conv.id,
        user_id=user.id,
        role="assistant",
        content=response["reply"],
        mode=response.get("mode"),
        sources_json=json.dumps(resp_sources) if resp_sources else None,
        language=response.get("language") or (language or "en")[:16],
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


@router.post("/chat", response_model=AssistantChatResponse)
def chat_with_assistant(
    payload: AssistantChatRequest,
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
):
    user = resolve_user(db, user_id=x_user_id, authorization=authorization)
    return _run_chat_turn(
        db=db,
        user=user,
        message=payload.message,
        analysis_id=payload.analysis_id,
        conversation_id=payload.conversation_id,
        language=payload.language,
        history=[m.model_dump() for m in payload.history],
        web_search=payload.web_search,
    )


@router.post("/chat-with-file", response_model=AssistantChatResponse)
async def chat_with_assistant_file(
    file: UploadFile = File(...),
    message: str = Form(default=""),
    analysis_id: Optional[int] = Form(default=None),
    conversation_id: Optional[int] = Form(default=None),
    language: str = Form(default="en"),
    history: str = Form(default="[]"),
    web_search: bool = Form(default=True),
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
):
    """Ask DermaScan Chitti a question about an attached photo, PDF, Word or text file (processed in memory only)."""
    user = resolve_user(db, user_id=x_user_id, authorization=authorization)
    raw = await file.read(MAX_ATTACHMENT_BYTES + 1)
    try:
        attachment = parse_attachment(file.filename or "attachment", file.content_type or "", raw)
    except AttachmentError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    question = (message or "").strip()[:2000]
    if not question:
        question = {
            "image": "Please look at this image and tell me what you can see, and what I should know.",
            "pdf": "Please read this document and give me a clear summary of the key points.",
            "text": "Please read this document and give me a clear summary of the key points.",
        }[attachment.kind]

    try:
        parsed_history = json.loads(history or "[]")
        hist = [
            {"role": str(h.get("role")), "content": str(h.get("content"))}
            for h in parsed_history
            if isinstance(h, dict) and h.get("role") in {"user", "assistant"} and h.get("content")
        ][-10:]
    except Exception:
        hist = []

    return _run_chat_turn(
        db=db,
        user=user,
        message=question,
        analysis_id=analysis_id,
        conversation_id=conversation_id,
        language=language,
        history=hist,
        attachment=attachment,
        web_search=web_search,
    )


@router.post("/transcribe")
async def transcribe_assistant_audio(
    file: UploadFile = File(...),
    language: str = Form(default="en"),
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[int] = Header(default=None, alias="X-User-Id"),
    db: Session = Depends(get_db),
):
    """Universal server-side speech-to-text fallback for browsers without native Web Speech API."""
    resolve_user(db, user_id=x_user_id, authorization=authorization)
    raw = await file.read(MAX_AUDIO_BYTES + 1)
    if not raw:
        raise HTTPException(status_code=400, detail="The recorded audio was empty. Please speak and try again.")
    if len(raw) > MAX_AUDIO_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"Audio recording exceeds {MAX_AUDIO_BYTES // (1024 * 1024)} MB. Please keep recordings under 30 seconds.",
        )
    try:
        mime_type = normalize_audio_mime(file.filename or "voice.webm", file.content_type or "")
    except AttachmentError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    try:
        transcript = transcribe_audio_with_gemini(raw, mime_type=mime_type, language=language or "en")
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return {
        "transcript": transcript,
        "language": (language or "en")[:16],
    }
