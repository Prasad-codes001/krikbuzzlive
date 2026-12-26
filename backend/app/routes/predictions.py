from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Match, User
from app.schemas import PredictionRequest
from app.security import get_current_user
from app.serializers import leaderboard_entries
from app.services.predictions import (
    PredictionError,
    submit_prediction_sync,
)
from app.services.ws_manager import manager

router = APIRouter(prefix="/api/matches", tags=["predictions"])


@router.post("/{match_id}/predictions", status_code=status.HTTP_201_CREATED)
async def submit_prediction(
    match_id: str,
    payload: PredictionRequest,
    user: User = Depends(get_current_user),
):
    try:
        record, message = await asyncio.to_thread(
            submit_prediction_sync,
            match_id=match_id,
            user_id=user.id,
            over=payload.over,
            bucket=payload.bucket,
            innings=payload.innings,
        )
    except PredictionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    await manager.publish(
        match_id,
        {"type": "prediction", "data": record, "meta": "submitted", "message": message},
    )
    return {"prediction": record, "message": message}


@router.get("/{match_id}/leaderboard")
def get_leaderboard(match_id: str, db: Session = Depends(get_db)):
    match = db.query(Match.id).filter(Match.id == match_id).first()
    if not match:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")
    entries = leaderboard_entries(db, match_id)
    return {"leaderboard": entries}
