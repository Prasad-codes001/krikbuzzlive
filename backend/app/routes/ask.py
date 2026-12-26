from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Match
from app.schemas import AskRequest
from app.services.ai.ask import answer_match_question
from app.services.ai.provider import LLMRequestError, LLMUnavailableError

logger = logging.getLogger("krikbuzz.routes.ask")

router = APIRouter(prefix="/api/matches", tags=["ask"])


@router.post("/{match_id}/ask")
async def ask_match(
    match_id: str,
    payload: AskRequest,
    db: Session = Depends(get_db),
):
    match = db.query(Match).filter(Match.id == match_id).first()
    if not match:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")
    try:
        return await answer_match_question(db, match, payload.question)
    except LLMUnavailableError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Ask Match AI is temporarily unavailable (LLM provider not configured).",
        )
    except LLMRequestError as exc:
        logger.warning("Ask Match provider failure: %s", str(exc)[:200])
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Ask Match AI could not produce a grounded answer right now. Please try again.",
        )
    except Exception as exc:
        logger.exception("Ask Match internal error")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Ask Match AI failed to respond. Please try again.",
        )
