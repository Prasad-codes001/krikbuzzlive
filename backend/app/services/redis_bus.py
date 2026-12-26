from __future__ import annotations

import asyncio
import json
import logging
import uuid
from typing import Optional

from app.config import settings

logger = logging.getLogger("krikbuzz.redis")


class RedisBus:
    """Optional Redis Pub/Sub bridge so multiple backend instances can fan out
    the same live events. The database remains the source of truth; this only
    forwards already-persisted events."""

    def __init__(self, manager):
        self.manager = manager
        self.instance_id = uuid.uuid4().hex
        self._redis = None
        self._pubsub = None
        self._task: Optional[asyncio.Task] = None
        self._stopping = False

    @property
    def enabled(self) -> bool:
        return bool(settings.REDIS_URL)

    async def start(self) -> None:
        if not self.enabled:
            return
        self.manager.instance_id = self.instance_id
        self._task = asyncio.create_task(self._run())

    async def _connect(self):
        import redis.asyncio as aioredis  # lazy import; optional dependency

        self._redis = aioredis.from_url(
            settings.REDIS_URL, encoding="utf-8", decode_responses=True
        )
        self._pubsub = self._redis.pubsub()
        await self._pubsub.subscribe(settings.REDIS_CHANNEL)
        logger.info("Connected to Redis Pub/Sub channel %s", settings.REDIS_CHANNEL)

    async def _run(self) -> None:
        while not self._stopping:
            try:
                if self._pubsub is None:
                    await self._connect()
                message = await self._pubsub.get_message(
                    ignore_subscribe_messages=True, timeout=1.0
                )
                if message and message.get("type") == "message":
                    await self._handle(message.get("data"))
                else:
                    await asyncio.sleep(0.05)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Redis subscriber error: %s", type(exc).__name__)
                await self._cleanup_connection()
                await asyncio.sleep(2.0)

    async def _handle(self, data: str) -> None:
        try:
            envelope = json.loads(data)
        except Exception:
            return
        if not isinstance(envelope, dict):
            return
        if envelope.get("origin") == self.instance_id:
            return
        match_id = envelope.get("matchId")
        event = envelope.get("event")
        if isinstance(match_id, str) and isinstance(event, dict):
            await self.manager.publish_local(match_id, event)

    async def publish_event(self, match_id: str, event: dict) -> None:
        if not self.enabled or self._redis is None:
            return
        envelope = json.dumps(
            {"origin": self.instance_id, "matchId": match_id, "event": event},
            separators=(",", ":"),
            default=str,
        )
        await self._redis.publish(settings.REDIS_CHANNEL, envelope)

    async def _cleanup_connection(self) -> None:
        try:
            if self._pubsub is not None:
                await self._pubsub.close()
        except Exception:
            pass
        try:
            if self._redis is not None:
                await self._redis.close()
        except Exception:
            pass
        self._pubsub = None
        self._redis = None

    async def stop(self) -> None:
        self._stopping = True
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
        await self._cleanup_connection()
