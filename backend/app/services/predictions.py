from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional, Tuple

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app.cricket import score_prediction
from app.database import SessionLocal
from app.models import Ball, Match, Prediction
from app.serializers import serialize_prediction


class PredictionError(Exception):
    status_code = 400

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class PredictionLockedError(PredictionError):
    status_code = 409


class PredictionDuplicateError(PredictionError):
    status_code = 409


class PredictionNotFoundError(PredictionError):
    status_code = 404


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def submit_prediction_sync(
    *,
    match_id: str,
    user_id: str,
    over: int,
    bucket: str,
    innings: Optional[int] = None,
) -> Tuple[dict, str]:
    """Atomically validate and persist a prediction.

    Locks the match row (`SELECT ... FOR UPDATE` on PostgreSQL) so the
    submission is serialized against simulator ball writes; this prevents a
    prediction from sneaking in after the target over has started.
    """
    db = SessionLocal()
    try:
        match = (
            db.query(Match)
            .filter(Match.id == match_id)
            .with_for_update()
            .first()
        )
        if not match:
            raise PredictionNotFoundError(f"Match '{match_id}' not found")
        if match.status == "completed":
            raise PredictionLockedError("Match has completed; predictions are closed")
        if over > int(match.max_overs or 20):
            raise PredictionError(f"Over must be between 1 and {match.max_overs}")
        target_innings = int(innings) if innings is not None else int(match.current_innings)
        if target_innings != int(match.current_innings):
            raise PredictionLockedError(
                "Predictions are only open for the current innings"
            )

        already_started = (
            db.query(Ball.id)
            .filter(
                Ball.match_id == match_id,
                Ball.innings == target_innings,
                Ball.over_number == over - 1,
            )
            .first()
        )
        if already_started:
            raise PredictionLockedError(
                f"Over {over} has already begun; predictions are locked"
            )

        existing = (
            db.query(Prediction.id)
            .filter(
                Prediction.user_id == user_id,
                Prediction.match_id == match_id,
                Prediction.innings == target_innings,
                Prediction.over_number == over,
            )
            .first()
        )
        if existing:
            raise PredictionDuplicateError(
                f"You already submitted a prediction for Over {over}"
            )

        pred = Prediction(
            user_id=user_id,
            match_id=match_id,
            innings=target_innings,
            over_number=over,
            bucket=bucket,
            status="open",
            created_at=_now(),
        )
        db.add(pred)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise PredictionDuplicateError(
                f"You already submitted a prediction for Over {over}"
            )
        db.refresh(pred)
        payload = serialize_prediction(pred)
        return payload, f"Prediction saved for Over {over} ({bucket} runs)."
    finally:
        db.close()


def finalize_predictions_for_ball(
    db,
    match: Match,
    ball: Ball,
    *,
    over_completed: bool,
    innings_ended: bool,
) -> dict:
    """Lock predictions for the started over and score the completed over.

    Runs inside the simulator's transaction (match row is already locked).
    Idempotent: only rows with `points_earned IS NULL` are scored.
    """
    now = _now()
    lock_over = int(ball.over_number) + 1
    locked_records: List[dict] = []
    scored_records: List[dict] = []
    actual_runs: Optional[int] = None
    scored_over: Optional[int] = None

    newly_locked = (
        db.query(Prediction)
        .filter(
            Prediction.match_id == match.id,
            Prediction.innings == ball.innings,
            Prediction.over_number == lock_over,
            Prediction.status == "open",
        )
        .all()
    )
    for pred in newly_locked:
        pred.status = "locked"
        pred.locked_at = now
        db.flush()
        locked_records.append(serialize_prediction(pred))

    should_score = over_completed or innings_ended
    if should_score:
        scored_over = lock_over
        actual_runs = int(
            db.query(func.coalesce(func.sum(Ball.runs + Ball.extras), 0))
            .filter(
                Ball.match_id == match.id,
                Ball.innings == ball.innings,
                Ball.over_number == ball.over_number,
            )
            .scalar()
            or 0
        )
        to_score = (
            db.query(Prediction)
            .filter(
                Prediction.match_id == match.id,
                Prediction.innings == ball.innings,
                Prediction.over_number == scored_over,
                Prediction.points_earned.is_(None),
            )
            .with_for_update()
            .all()
        )
        for pred in to_score:
            points, exact = score_prediction(pred.bucket, actual_runs)
            if pred.status == "open":
                pred.status = "locked"
                pred.locked_at = pred.locked_at or now
            pred.actual_runs = actual_runs
            pred.points_earned = points
            pred.is_correct = exact
            pred.status = "scored"
            pred.scored_at = now
            db.flush()
            scored_records.append(serialize_prediction(pred))

    return {
        "locked": locked_records,
        "scored": scored_records,
        "scored_over": scored_over,
        "actual_runs": actual_runs,
        "lock_over": lock_over,
    }
