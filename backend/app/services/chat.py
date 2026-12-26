from __future__ import annotations

import asyncio
import logging
import math
from datetime import datetime, timedelta, timezone
from typing import Dict, Tuple

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models import ChatAttempt, ChatMessage, Match, User
from app.serializers import serialize_chat
from app.services.ai.moderation import moderate_text
from app.services.ai.provider import LLMError

logger = logging.getLogger("krikbuzz.chat")

_locks: Dict[Tuple[int, str], asyncio.Lock] = {}


class ChatRateLimitError(Exception):
    def __init__(self, retry_after: int, detail: str):
        super().__init__(detail)
        self.retry_after = retry_after
        self.detail = detail


class ChatModerationRejected(Exception):
    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


class ChatModerationUnavailable(Exception):
    pass


def _get_lock(user_id: str) -> asyncio.Lock:
    key = (id(asyncio.get_running_loop()), user_id)
    lock = _locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _locks[key] = lock
    return lock


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _check_rate(db: Session, user_id: str, match_id: str, now: datetime):
    window = timedelta(seconds=settings.CHAT_RATE_WINDOW_SECONDS)
    threshold = now - window
    recent = (
        db.query(ChatAttempt.created_at)
        .filter(
            ChatAttempt.user_id == user_id,
            ChatAttempt.match_id == match_id,
            ChatAttempt.created_at >= threshold,
        )
        .order_by(ChatAttempt.created_at.asc())
        .all()
    )
    limit = settings.CHAT_RATE_LIMIT_MESSAGES
    if len(recent) >= limit:
        oldest = recent[0][0]
        retry = max(1, math.ceil((oldest + window - now).total_seconds()))
        return retry
    return None


def _record_chat_attempt(match_id: str, user_id: str):
    db = SessionLocal()
    try:
        if not db.query(Match.id).filter(Match.id == match_id).first():
            return "not_found", None
        user = db.query(User).filter(User.id == user_id).with_for_update().first()
        if not user:
            return "not_found", None
        now = _now()
        db.query(ChatAttempt).filter(
            ChatAttempt.user_id == user_id,
            ChatAttempt.match_id == match_id,
            ChatAttempt.created_at < now - timedelta(seconds=settings.CHAT_RATE_WINDOW_SECONDS),
        ).delete(synchronize_session=False)
        retry = _check_rate(db, user_id, match_id, now)
        if retry:
            db.rollback()
            return "rate_limited", retry
        db.add(ChatAttempt(match_id=match_id, user_id=user_id, created_at=now))
        db.commit()
        return None, None
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _persist_accepted(match_id: str, user_id: str, text: str):
    db = SessionLocal()
    try:
        match = db.query(Match).filter(Match.id == match_id).first()
        if not match:
            return None, ("not_found", None)
        # Serialize per-user writes across instances (PostgreSQL row lock).
        user = (
            db.query(User)
            .filter(User.id == user_id)
            .with_for_update()
            .first()
        )
        if not user:
            return None, ("not_found", None)
        msg = ChatMessage(
            match_id=match_id,
            user_id=user_id,
            text=text,
            moderation_result="approved",
            moderation_reason=None,
            is_accepted=True,
            created_at=_now(),
        )
        db.add(msg)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            return None, ("error", None)
        db.refresh(msg)
        return serialize_chat(msg, user), None
    finally:
        db.close()


async def post_chat_message(match_id: str, user: User, text: str) -> dict:
    lock = _get_lock(user.id)
    async with lock:
        attempt_error, retry = await asyncio.to_thread(
            _record_chat_attempt, match_id, user.id
        )
        if attempt_error == "not_found":
            raise LookupError("not_found")
        if attempt_error == "rate_limited":
            raise ChatRateLimitError(
                retry,
                f"Rate limit reached: max {settings.CHAT_RATE_LIMIT_MESSAGES} messages "
                f"per {settings.CHAT_RATE_WINDOW_SECONDS}s. Retry in {retry}s.",
            )

        try:
            allowed, reason = await moderate_text(text)
        except LLMError as exc:
            logger.warning("Moderation unavailable: %s", type(exc).__name__)
            raise ChatModerationUnavailable(
                "Chat moderation is temporarily unavailable; message was not sent."
            ) from exc

        if not allowed:
            raise ChatModerationRejected(reason)

        payload, err = await asyncio.to_thread(
            _persist_accepted, match_id, user.id, text
        )
        if err:
            kind, val = err
            if kind == "not_found":
                raise LookupError("not_found")
            raise RuntimeError("Failed to persist chat message")
        return payload
