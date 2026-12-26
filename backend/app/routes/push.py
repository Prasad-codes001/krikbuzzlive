from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Match, PushSubscription, User
from app.schemas import PushSubscriptionRequest
from app.security import get_current_user

router = APIRouter(prefix="/api/push", tags=["push"])


@router.get("/public-key")
def get_push_public_key():
    enabled = bool(settings.VAPID_PUBLIC_KEY and settings.VAPID_PRIVATE_KEY)
    return {"enabled": enabled, "publicKey": settings.VAPID_PUBLIC_KEY if enabled else None}


@router.get("/subscribe")
def get_push_subscription(
    match_id: str = Query(alias="matchId", min_length=1, max_length=64),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    subscription = (
        db.query(PushSubscription.id)
        .filter(
            PushSubscription.match_id == match_id,
            PushSubscription.user_id == user.id,
        )
        .first()
    )
    return {"subscribed": subscription is not None}


@router.post("/subscribe", status_code=status.HTTP_201_CREATED)
def save_push_subscription(
    payload: PushSubscriptionRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not settings.VAPID_PUBLIC_KEY or not settings.VAPID_PRIVATE_KEY:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Browser push notifications are not configured on this server.",
        )
    if not db.query(Match.id).filter(Match.id == payload.match_id).first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")

    subscription = (
        db.query(PushSubscription)
        .filter(
            PushSubscription.match_id == payload.match_id,
            PushSubscription.endpoint == payload.endpoint,
        )
        .first()
    )
    if subscription is None:
        subscription = PushSubscription(
            user_id=user.id,
            match_id=payload.match_id,
            endpoint=payload.endpoint,
            p256dh=payload.keys.p256dh,
            auth=payload.keys.auth,
        )
        db.add(subscription)
    else:
        subscription.user_id = user.id
        subscription.p256dh = payload.keys.p256dh
        subscription.auth = payload.keys.auth
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Unable to save this browser push subscription.",
        )
    return {"subscribed": True}


@router.delete("/subscribe")
def remove_push_subscription(
    payload: PushSubscriptionRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    db.query(PushSubscription).filter(
        PushSubscription.match_id == payload.match_id,
        PushSubscription.endpoint == payload.endpoint,
        PushSubscription.user_id == user.id,
    ).delete(synchronize_session=False)
    db.commit()
    return {"subscribed": False}
