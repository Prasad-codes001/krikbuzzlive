from __future__ import annotations

import asyncio
import json
import logging
from typing import Optional

from sqlalchemy.exc import SQLAlchemyError

from app.config import settings
from app.database import SessionLocal
from app.models import PushSubscription

logger = logging.getLogger("krikbuzz.push")


def _load_subscriptions(match_id: str) -> list[dict]:
    db = SessionLocal()
    try:
        return [
            {"id": row.id, "endpoint": row.endpoint, "p256dh": row.p256dh, "auth": row.auth}
            for row in db.query(PushSubscription).filter(PushSubscription.match_id == match_id).all()
        ]
    finally:
        db.close()


def _send_web_push(subscription: dict, payload: str) -> None:
    from pywebpush import webpush

    webpush(
        subscription_info={
            "endpoint": subscription["endpoint"],
            "keys": {"p256dh": subscription["p256dh"], "auth": subscription["auth"]},
        },
        data=payload,
        vapid_private_key=settings.VAPID_PRIVATE_KEY,
        vapid_claims={"sub": settings.VAPID_SUBJECT},
        ttl=60,
    )


def _remove_subscription(subscription_id: str) -> None:
    db = SessionLocal()
    try:
        db.query(PushSubscription).filter(PushSubscription.id == subscription_id).delete()
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        logger.exception("Unable to remove expired push subscription")
    finally:
        db.close()


def _expired_status(exc: Exception) -> Optional[int]:
    response = getattr(exc, "response", None)
    status_code = getattr(response, "status_code", None)
    return status_code if isinstance(status_code, int) else None


async def send_wicket_pushes(match_id: str, ball: dict) -> None:
    if not settings.VAPID_PUBLIC_KEY or not settings.VAPID_PRIVATE_KEY:
        return
    try:
        subscriptions = await asyncio.to_thread(_load_subscriptions, match_id)
    except Exception:
        logger.exception("Unable to load browser push subscriptions")
        return
    if not subscriptions:
        return

    dismissed = ball.get("dismissedBatter")
    wicket_type = ball.get("wicketType")
    details = " ".join(
        str(part).strip() for part in (dismissed, wicket_type) if part and str(part).strip()
    )
    body = (
        f"{details} — wicket in match {match_id}."
        if details
        else f"A wicket has fallen in match {match_id}."
    )
    payload = json.dumps(
        {"title": "Wicket", "body": body, "matchId": match_id},
        separators=(",", ":"),
    )

    async def deliver(subscription: dict) -> None:
        try:
            await asyncio.to_thread(_send_web_push, subscription, payload)
        except Exception as exc:
            if _expired_status(exc) in (404, 410):
                await asyncio.to_thread(_remove_subscription, subscription["id"])
                return
            logger.warning(
                "Browser push delivery failed for subscription %s: %s",
                subscription["id"],
                type(exc).__name__,
            )

    await asyncio.gather(*(deliver(subscription) for subscription in subscriptions))
