from __future__ import annotations

import asyncio
import json
import logging
from typing import Dict, Optional, Set

from app.config import settings

logger = logging.getLogger("krikbuzz.ws")


class ClientConnection:
    __slots__ = ("websocket", "match_id", "queue", "closed", "user_id", "id")

    _counter = 0

    def __init__(self, websocket, match_id: str, user_id: Optional[str] = None):
        ClientConnection._counter += 1
        self.id = ClientConnection._counter
        self.websocket = websocket
        self.match_id = match_id
        self.user_id = user_id
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=settings.WS_QUEUE_MAXSIZE)
        self.closed = False


class WebSocketManager:
    """Per-instance fan-out with per-connection bounded queues.

    Slow consumers are disconnected (they can reconnect with `since` and replay
    from the database), so one slow fan can never block other fans or the
    simulator.
    """

    def __init__(self) -> None:
        self._connections: Dict[str, Set[ClientConnection]] = {}
        self._bus = None
        self.instance_id: Optional[str] = None

    def set_bus(self, bus) -> None:
        self._bus = bus

    def connections_for(self, match_id: str) -> Set[ClientConnection]:
        return self._connections.get(match_id, set())

    def connection_count(self, match_id: Optional[str] = None) -> int:
        if match_id is None:
            return sum(len(s) for s in self._connections.values())
        return len(self._connections.get(match_id, set()))

    def register(self, conn: ClientConnection) -> None:
        self._connections.setdefault(conn.match_id, set()).add(conn)

    def unregister(self, conn: ClientConnection) -> None:
        conn.closed = True
        conns = self._connections.get(conn.match_id)
        if conns:
            conns.discard(conn)
            if not conns:
                self._connections.pop(conn.match_id, None)

    async def _drop_slow(self, conn: ClientConnection) -> None:
        self.unregister(conn)
        try:
            await asyncio.wait_for(conn.websocket.close(code=1013), timeout=2.0)
        except Exception:
            pass

    async def publish_local(self, match_id: str, event: dict) -> None:
        conns = list(self.connections_for(match_id))
        for conn in conns:
            if conn.closed:
                continue
            try:
                conn.queue.put_nowait(event)
            except asyncio.QueueFull:
                logger.warning(
                    "Dropping slow WS client %s on match %s (queue full)", conn.id, match_id
                )
                conn.closed = True
                asyncio.create_task(self._drop_slow(conn))
            except Exception:
                self.unregister(conn)

    async def publish(self, match_id: str, event: dict) -> None:
        await self.publish_local(match_id, event)
        if self._bus is not None and hasattr(self._bus, "publish_event"):
            try:
                await self._bus.publish_event(match_id, event)
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning("Bus publish failed: %s", type(exc).__name__)

    async def close_all(self) -> None:
        for conns in list(self._connections.values()):
            for conn in list(conns):
                self.unregister(conn)
                try:
                    await conn.websocket.close(code=1001)
                except Exception:
                    pass
        self._connections.clear()


manager = WebSocketManager()
