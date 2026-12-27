from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Dict, Optional, Tuple

from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.database import SessionLocal
from app.models import AICommentary, Ball
from app.serializers import serialize_ball
from app.services.ai.facts import build_ball_facts
from app.services.ai.provider import (
    LLMError,
    LLMRateLimitError,
    LLMRequestError,
    LLMUnavailableError,
    all_providers_rate_limited,
    get_provider,
)
from app.services.ws_manager import manager

logger = logging.getLogger("krikbuzz.ai.commentary")

COMMENTARY_SYSTEM_PROMPT = (
    "Cricket ball-by-ball commentator. Write ONE concise line (<=16 words) using ONLY FACTS. "
    "No invented names/scores/events. Plain text only."
)

_semaphores: Dict[int, asyncio.Semaphore] = {}
_pending_by_loop: Dict[int, int] = {}
_last_commentary_at: float = 0.0


def reset_commentary_state() -> None:
    global _last_commentary_at
    _last_commentary_at = 0.0
    _pending_by_loop.clear()
    _semaphores.clear()


def _loop_id() -> int:
    return id(asyncio.get_running_loop())


def _get_semaphore() -> asyncio.Semaphore:
    key = _loop_id()
    sem = _semaphores.get(key)
    if sem is None:
        sem = asyncio.Semaphore(1)
        _semaphores[key] = sem
    return sem


def _is_key_event(ball: Ball) -> bool:
    return bool(ball.is_wicket or ball.runs in (4, 6) or ball.ball_number == 6)


def _should_pace_skip(is_key: bool, now: float) -> bool:
    if settings.AI_COMMENTARY_KEY_EVENTS_ONLY and not is_key:
        return True
    min_gap = max(0.0, float(settings.AI_COMMENTARY_MIN_INTERVAL_SECONDS or 0.0))
    if min_gap <= 0.0:
        return False
    elapsed = now - _last_commentary_at
    if is_key:
        # Even key events obey a brief 1s burst floor when spacing is enabled.
        return elapsed < min(1.0, min_gap)
    return elapsed < min_gap


def _claim_and_load_facts(
    match_id: str,
    seq: int,
    *,
    respect_pacing: bool,
) -> Tuple[str, Optional[str], Optional[dict]]:
    """Atomically verify eligibility, claim AICommentary row, and build compact facts."""
    db = SessionLocal()
    try:
        ball = (
            db.query(Ball)
            .filter(Ball.match_id == match_id, Ball.seq == seq)
            .first()
        )
        if not ball:
            return "missing", None, None

        existing = (
            db.query(AICommentary.id)
            .filter(AICommentary.match_id == match_id, AICommentary.ball_seq == seq)
            .first()
        )
        if existing:
            return "exists", None, None

        if respect_pacing and _should_pace_skip(_is_key_event(ball), time.monotonic()):
            return "paced", None, None

        facts = build_ball_facts(db, match_id, seq)
        if not facts:
            return "missing", None, None

        row = AICommentary(
            match_id=match_id,
            ball_seq=seq,
            innings=ball.innings,
            status="pending",
            attempts=1,
        )
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            return "exists", None, None
        db.refresh(row)
        return "claimed", row.id, facts
    finally:
        db.close()


def _complete_and_serialize(
    row_id: str,
    match_id: str,
    seq: int,
    text: str,
    provider_name: str,
    model: str,
) -> Optional[dict]:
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
        return serialize_ball(ball, text) if ball else None
    finally:
        db.close()


def _mark_failed(
    row_id: str,
    error: str,
    provider_name: str,
    model: str,
) -> None:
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


def _clean_line(raw: str) -> str:
    text = " ".join((raw or "").strip().strip('"').strip("'").split())
    if len(text) > 260:
        text = text[:257].rstrip() + "..."
    return text


async def generate_ball_commentary(
    match_id: str,
    seq: int,
    *,
    respect_pacing: bool = True,
) -> None:
    global _last_commentary_at
    if not settings.AI_COMMENTARY_ENABLED:
        return

    lid = _loop_id()
    max_pending = max(1, int(settings.AI_COMMENTARY_MAX_PENDING or 2))
    pending = _pending_by_loop.get(lid, 0)
    if pending >= max_pending:
        logger.debug(
            "Skipping AI commentary for %s seq=%s (backlog %d >= %d)",
            match_id,
            seq,
            pending,
            max_pending,
        )
        return

    _pending_by_loop[lid] = pending + 1
    try:
        sem = _get_semaphore()
        async with sem:
            try:
                provider = get_provider()
            except LLMUnavailableError as exc:
                logger.debug("AI commentary skipped (no provider): %s", exc)
                return

            if all_providers_rate_limited(provider):
                logger.debug(
                    "Skipping AI commentary for %s seq=%s (all providers in rate-limit cooldown)",
                    match_id,
                    seq,
                )
                return

            status, row_id, facts = await asyncio.to_thread(
                _claim_and_load_facts,
                match_id,
                seq,
                respect_pacing=respect_pacing,
            )
            if status != "claimed" or not row_id or not facts:
                return

            provider_name = provider.name
            model_name = provider.model
            _last_commentary_at = time.monotonic()
            try:
                raw = await asyncio.wait_for(
                    provider.generate(
                        COMMENTARY_SYSTEM_PROMPT,
                        json.dumps(facts, ensure_ascii=False, separators=(",", ":")),
                        max_tokens=55,
                        temperature=0.35,
                        max_retries=0,
                    ),
                    timeout=float(settings.LLM_TIMEOUT_SECONDS) + 1.0,
                )
                provider_name = provider.name
                model_name = provider.model
                line = _clean_line(raw)
                if not line:
                    raise LLMRequestError("Empty commentary response")
                ball_payload = await asyncio.to_thread(
                    _complete_and_serialize,
                    row_id,
                    match_id,
                    seq,
                    line,
                    provider_name,
                    model_name,
                )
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
            except LLMRateLimitError as exc:
                logger.warning(
                    "AI commentary rate-limited for %s seq=%s: %s",
                    match_id,
                    seq,
                    str(exc)[:200],
                )
                await asyncio.to_thread(
                    _mark_failed, row_id, str(exc), provider_name, model_name
                )
            except asyncio.TimeoutError:
                logger.warning("AI commentary timed out for %s seq=%s", match_id, seq)
                await asyncio.to_thread(
                    _mark_failed, row_id, "commentary request timed out", provider_name, model_name
                )
            except LLMError as exc:
                logger.warning(
                    "AI commentary failed for %s seq=%s: %s", match_id, seq, str(exc)[:200]
                )
                await asyncio.to_thread(
                    _mark_failed, row_id, str(exc), provider_name, model_name
                )
            except Exception as exc:
                logger.exception("Unexpected AI commentary error for %s seq=%s", match_id, seq)
                await asyncio.to_thread(
                    _mark_failed, row_id, type(exc).__name__, provider_name, model_name
                )
    except Exception as exc:
        logger.warning("Commentary task setup failed: %s", type(exc).__name__)
    finally:
        cur = _pending_by_loop.get(lid, 1) - 1
        if cur <= 0:
            _pending_by_loop.pop(lid, None)
        else:
            _pending_by_loop[lid] = cur
