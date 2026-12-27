from __future__ import annotations

import asyncio
import json
import logging
from typing import Optional

from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.database import SessionLocal
from app.models import InningsSummary, Match
from app.services.ai.facts import build_innings_facts
from app.services.ai.provider import (
    LLMError,
    LLMRequestError,
    extract_json_object,
    get_provider,
)
from app.services.ws_manager import manager

logger = logging.getLogger("krikbuzz.ai.summary")

SUMMARY_SYSTEM_PROMPT = """You are a cricket innings summarizer.
Using ONLY the FACTS JSON, write exactly 3 concise highlights about this innings.
Never invent scores, players, wickets, or events not present in FACTS.
Each highlight must be one short sentence grounded in the supplied numbers/players.
Return ONLY valid JSON: {"highlights": ["...", "...", "..."]}
"""


def _claim_row(match_id: str, innings: int, team: str) -> Optional[str]:
    db = SessionLocal()
    try:
        existing = (
            db.query(InningsSummary)
            .filter(InningsSummary.match_id == match_id, InningsSummary.innings == innings)
            .first()
        )
        if existing:
            return None
        row = InningsSummary(
            match_id=match_id,
            innings=innings,
            team=team,
            highlights=[],
            status="pending",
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


def _load_facts(match_id: str, innings: int) -> Optional[dict]:
    db = SessionLocal()
    try:
        return build_innings_facts(db, match_id, innings)
    finally:
        db.close()


def _mark_completed(row_id: str, highlights: list, provider_name: str, model: str) -> None:
    db = SessionLocal()
    try:
        row = db.query(InningsSummary).filter(InningsSummary.id == row_id).first()
        if row:
            row.highlights = highlights
            row.status = "completed"
            row.provider = provider_name
            row.model = model
            row.error = None
            db.commit()
    finally:
        db.close()


def _mark_failed(row_id: str, error: str) -> None:
    db = SessionLocal()
    try:
        row = db.query(InningsSummary).filter(InningsSummary.id == row_id).first()
        if row:
            row.status = "failed"
            row.error = error[:500]
            db.commit()
    finally:
        db.close()


async def generate_innings_summary(match_id: str, innings: int) -> None:
    if not settings.AI_SUMMARY_ENABLED:
        return
    db = SessionLocal()
    try:
        match = db.query(Match).filter(Match.id == match_id).first()
        if not match:
            return
        if innings % 2 == 1:
            team = match.team_a_name
        else:
            team = match.team_b_name
    finally:
        db.close()

    row_id = await asyncio.to_thread(_claim_row, match_id, innings, team)
    if not row_id:
        return

    provider_name = ""
    model_name = ""
    try:
        provider = get_provider()
        provider_name = provider.name
        model_name = provider.model
        facts = await asyncio.to_thread(_load_facts, match_id, innings)
        if not facts:
            raise LLMRequestError("Innings facts unavailable")
        raw = await provider.generate(
            SUMMARY_SYSTEM_PROMPT,
            json.dumps(facts, ensure_ascii=False),
            max_tokens=220,
            temperature=0.2,
            json_mode=True,
        )
        provider_name = provider.name
        model_name = provider.model
        try:
            parsed = extract_json_object(raw)
        except Exception as exc:
            raise LLMRequestError("Summary provider returned malformed JSON") from exc
        highlights_raw = parsed.get("highlights")
        if not isinstance(highlights_raw, list):
            raise LLMRequestError("Summary response missing highlights list")
        highlights = [
            " ".join(str(h).strip().split())
            for h in highlights_raw
            if isinstance(h, (str, int, float)) and str(h).strip()
        ]
        if len(highlights) < 3:
            raise LLMRequestError("Summary response did not contain 3 highlights")
        highlights = [h[:280] for h in highlights[:3]]
        await asyncio.to_thread(_mark_completed, row_id, highlights, provider_name, model_name)
        await manager.publish(
            match_id,
            {
                "type": "innings_summary",
                "matchId": match_id,
                "innings": innings,
                "team": team,
                "highlights": highlights,
            },
        )
    except LLMError as exc:
        logger.warning("Innings summary failed for %s inn=%s: %s", match_id, innings, exc)
        await asyncio.to_thread(_mark_failed, row_id, str(exc))
    except Exception as exc:
        logger.exception("Unexpected innings summary error for %s inn=%s", match_id, innings)
        await asyncio.to_thread(_mark_failed, row_id, type(exc).__name__)
