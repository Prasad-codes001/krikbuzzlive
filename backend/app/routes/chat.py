from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import ChatMessage, Match, User
from app.schemas import ChatRequest
from app.security import get_current_user
from app.serializers import serialize_chat
from app.services.chat import (
    ChatModerationRejected,
    ChatModerationUnavailable,
    ChatRateLimitError,
    post_chat_message,
)
from app.services.ws_manager import manager

router = APIRouter(prefix="/api/matches", tags=["chat"])


@router.get("/{match_id}/chat")
def get_chat_history(
    match_id: str,
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
):
    match = db.query(Match.id).filter(Match.id == match_id).first()
    if not match:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")
    latest_message_ids = (
        select(ChatMessage.id)
        .where(
            ChatMessage.match_id == match_id,
            ChatMessage.is_accepted.is_(True),
        )
        .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
        .limit(limit)
    )
    rows = (
        db.query(ChatMessage, User)
        .join(User, User.id == ChatMessage.user_id)
        .filter(ChatMessage.id.in_(latest_message_ids))
        .order_by(ChatMessage.created_at.asc(), ChatMessage.id.asc())
        .all()
    )
    return {"messages": [serialize_chat(msg, user) for msg, user in rows]}


@router.post("/{match_id}/chat", status_code=status.HTTP_201_CREATED)
async def post_chat(
    match_id: str,
    payload: ChatRequest,
    user: User = Depends(get_current_user),
):
    text = (payload.text or "").strip()
    if not text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Message cannot be empty",
        )
    if len(text) > settings.CHAT_MAX_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Message exceeds {settings.CHAT_MAX_LENGTH} characters",
        )
    try:
        chat_payload = await post_chat_message(match_id, user, text)
    except LookupError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")
    except ChatRateLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=exc.detail,
            headers={"Retry-After": str(exc.retry_after)},
        )
    except ChatModerationRejected as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Message blocked by moderation: {exc.reason}",
        )
    except ChatModerationUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )

    await manager.publish(
        match_id,
        {"type": "chat", "chat": chat_payload, "matchId": match_id},
    )
    return {"message": chat_payload, "chat": chat_payload}
