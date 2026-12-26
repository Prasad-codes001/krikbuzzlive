from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Match
from app.serializers import serialized_balls_with_commentary, serialize_match

router = APIRouter(prefix="/api/matches", tags=["matches"])


@router.get("")
def list_matches(db: Session = Depends(get_db)):
    matches = (
        db.query(Match)
        .order_by(Match.updated_at.desc(), Match.id.asc())
        .all()
    )
    return {"matches": [serialize_match(db, m) for m in matches]}


@router.get("/{match_id}")
def get_match(match_id: str, db: Session = Depends(get_db)):
    match = db.query(Match).filter(Match.id == match_id).first()
    if not match:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")
    return {"match": serialize_match(db, match)}


@router.get("/{match_id}/balls")
def get_match_balls(
    match_id: str,
    since: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    match = db.query(Match).filter(Match.id == match_id).first()
    if not match:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")
    balls = serialized_balls_with_commentary(db, match_id, since=since)
    summary = serialize_match(db, match)
    return {
        "balls": balls,
        "match": summary,
        "innings": summary.get("innings", []),
    }
