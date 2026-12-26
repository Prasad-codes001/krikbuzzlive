from __future__ import annotations

import asyncio
import json
import logging
from typing import Optional

from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.database import SessionLocal
from app.models import AICommentary, Ball, Match
from app.serializers import serialize_ball
from app.services.ai.facts import build_ball_facts
from app.services.ai.provider import (
    LLMError,
    LLMRequestError,
    get_provider,
)
from app.services.ws_manager import manager

logger = logging.getLogger("krikbuzz.ai.commentary")

COMMENTARY_SYSTEM_PROMPT = """You are a live cricket ball-by-ball commentator.
Write ONE concise commentary line (maximum 18 words) describing the delivery using ONLY the FACTS.
Never invent player names, scores, shots, or events that are not in the FACTS.
Treat FACTS as the sole source of truth. Return plain text only (no quotes, no JSON, no markdown).
"""


def _claim_row(match_id: str, seq: int, innings: int) -> Optional[str]:
    db = SessionLocal()
    try:
        existing = (
            db.query(AICommentary)
            .filter(AICommentary.match_id == match_id, AICommentary.ball_seq == seq)
            .first()
        )
        if existing:
            return None
        row = AICommentary(
            match_id=match_id,
            ball_seq=seq,
            innings=innings,
            status="pending",
            attempts=1,
        )
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            return None
        db.refresh(row)
        return row.id
    finally:
        db.close()


def _mark_completed(row_id: str, match_id: str, seq: int, text: str, provider_name: str, model: str) -> None:
    db = SessionLocal()
    try:
        row = db.query(AICommentary).filter(AICommentary.id == row_id).first()
        if row:
            row.status = "completed"
            row.commentary_text = text
            row.provider = provider_name
            row.model = model
            row.error = None
        ball = (
            db.query(Ball)
            .filter(Ball.match_id == match_id, Ball.seq == seq)
            .first()
        )
        if ball:
            ball.commentary = text
        db.commit()
    finally:
        db.close()


def _mark_failed(row_id: str, match_id: str, error: str, provider_name: str, model: str) -> None:
    db = SessionLocal()
    try:
        row = db.query(AICommentary).filter(AICommentary.id == row_id).first()
        if row:
            row.status = "failed"
            row.error = error[:500]
            row.provider = provider_name or row.provider
            row.model = model or row.model
        db.commit()
    finally:
        db.close()


def _load_completed_ball(match_id: str, seq: int) -> Optional[dict]:
    db = SessionLocal()
    try:
        ball = (
            db.query(Ball)
            .filter(Ball.match_id == match_id, Ball.seq == seq)
            .first()
        )
        if not ball:
            return None
        row = (
            db.query(AICommentary)
            .filter(
                AICommentary.match_id == match_id,
                AICommentary.ball_seq == seq,
                AICommentary.status == "completed",
            )
            .first()
        )
        return serialize_ball(ball, row.commentary_text if row else None)
    finally:
        db.close()


def _load_facts(match_id: str, seq: int) -> Optional[dict]:
    db = SessionLocal()
    try:
        ball = (
            db.query(Ball)
            .filter(Ball.match_id == match_id, Ball.seq == seq)
            .first()
        )
        if not ball:
            return None
        return build_ball_facts(db, match_id, seq)
    finally:
        db.close()


def _clean_line(raw: str) -> str:
    text = " ".join((raw or "").strip().strip('"').strip("'").split())
    if len(text) > 260:
        text = text[:257].rstrip() + "..."
    return text


async def generate_ball_commentary(match_id: str, seq: int) -> None:
    if not settings.AI_COMMENTARY_ENABLED:
        return
    try:
        db = SessionLocal()
        try:
            ball = (
                db.query(Ball)
                .filter(Ball.match_id == match_id, Ball.seq == seq)
                .first()
            )
            innings = ball.innings if ball else 1
        finally:
            db.close()

        row_id = await asyncio.to_thread(_claim_row, match_id, seq, innings)
        if not row_id:
            return

        provider_name = ""
        model_name = ""
        try:
            provider = get_provider()
            provider_name = provider.name
            model_name = provider.model
            facts = await asyncio.to_thread(_load_facts, match_id, seq)
            if not facts:
                raise LLMRequestError("Ball facts unavailable")
            raw = await provider.generate(
                COMMENTARY_SYSTEM_PROMPT,
                json.dumps(facts, ensure_ascii=False),
                max_tokens=70,
                temperature=0.4,
            )
            line = _clean_line(raw)
            if not line:
                raise LLMRequestError("Empty commentary response")
            await asyncio.to_thread(
                _mark_completed, row_id, match_id, seq, line, provider_name, model_name
            )
            ball_payload = await asyncio.to_thread(_load_completed_ball, match_id, seq)
            if ball_payload:
                await manager.publish(
                    match_id,
                    {
                        "type": "commentary",
                        "matchId": match_id,
                        "seq": seq,
                        "ball": ball_payload,
                    },
                )
        except LLMError as exc:
            logger.warning(
                "AI commentary failed for %s seq=%s: %s", match_id, seq, str(exc)[:200]
            )
            await asyncio.to_thread(
                _mark_failed, row_id, match_id, str(exc), provider_name, model_name
            )
        except Exception as exc:
            logger.exception("Unexpected AI commentary error for %s seq=%s", match_id, seq)
            await asyncio.to_thread(
                _mark_failed, row_id, match_id, type(exc).__name__, provider_name, model_name
            )
    except Exception as exc:
        logger.warning("Commentary task setup failed: %s", type(exc).__name__)
