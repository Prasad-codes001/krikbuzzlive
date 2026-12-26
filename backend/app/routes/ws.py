from __future__ import annotations

import asyncio
import logging
from typing import Optional

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.config import settings
from app.database import SessionLocal
from app.models import Match
from app.security import decode_access_token
from app.serializers import serialize_match, serialized_balls_with_commentary
from app.services.ws_manager import ClientConnection, manager
from app.services.ws_ordering import BallOrderBuffer

logger = logging.getLogger("krikbuzz.routes.ws")

router = APIRouter(tags=["ws"])


def _load_replay(match_id: str, since: int) -> Optional[dict]:
    db = SessionLocal()
    try:
        match = db.query(Match).filter(Match.id == match_id).first()
        if not match:
            return None
        balls = serialized_balls_with_commentary(db, match_id, since=since)
        snapshot = serialize_match(db, match)
        return {"balls": balls, "match": snapshot}
    finally:
        db.close()


async def _safe_send(websocket: WebSocket, payload: dict) -> bool:
    try:
        await asyncio.wait_for(
            websocket.send_json(payload),
            timeout=settings.WS_SEND_TIMEOUT_SECONDS,
        )
        return True
    except Exception:
        return False


async def _receiver(websocket: WebSocket, disconnect_event: asyncio.Event) -> None:
    try:
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                break
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        disconnect_event.set()


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    match_id = websocket.query_params.get("matchId") or websocket.query_params.get("match_id")
    since_raw = websocket.query_params.get("since", "0")
    token = websocket.query_params.get("token")

    try:
        since = int(since_raw)
        if since < 0:
            raise ValueError
    except (TypeError, ValueError):
        await websocket.accept()
        await _safe_send(
            websocket, {"type": "error", "message": "Invalid 'since' sequence parameter"}
        )
        await websocket.close(code=4400)
        return

    if not match_id:
        await websocket.accept()
        await _safe_send(websocket, {"type": "error", "message": "matchId is required"})
        await websocket.close(code=4400)
        return

    user_id: Optional[str] = None
    if token:
        payload = decode_access_token(token)
        if not payload:
            await websocket.accept()
            await _safe_send(websocket, {"type": "error", "message": "Invalid token"})
            await websocket.close(code=4401)
            return
        user_id = payload.get("userId") or payload.get("user_id") or payload.get("sub")

    await websocket.accept()

    conn = ClientConnection(websocket, match_id, user_id=user_id)
    # CRITICAL: register BEFORE querying replay history. Any ball persisted while
    # the replay query runs is enqueued for this connection; after replay we
    # flush the queue and deduplicate by seq so nothing is missed or duplicated.
    manager.register(conn)

    disconnect_event = asyncio.Event()
    receiver_task = asyncio.create_task(_receiver(websocket, disconnect_event))
    disconnect_wait: Optional[asyncio.Task] = None

    try:
        replay = await asyncio.to_thread(_load_replay, match_id, since)
        if replay is None:
            manager.unregister(conn)
            await _safe_send(
                websocket, {"type": "error", "message": f"Match '{match_id}' not found"}
            )
            await websocket.close(code=4404)
            return

        last_sent_seq = since
        for ball in replay["balls"]:
            event = {
                "type": "ball",
                "seq": ball["seq"],
                "ball": ball,
            }
            if not await _safe_send(websocket, event):
                return
            if ball["seq"] > last_sent_seq:
                last_sent_seq = ball["seq"]

        if not await _safe_send(
            websocket, {"type": "match", "match": replay["match"]}
        ):
            return

        ordering = BallOrderBuffer(
            lambda event: _safe_send(websocket, event),
            lambda since_seq: asyncio.to_thread(_load_replay, match_id, since_seq),
            start_seq=last_sent_seq,
            capacity=settings.WS_QUEUE_MAXSIZE,
            gap_refill_seconds=settings.WS_GAP_REFILL_SECONDS,
        )
        loop = asyncio.get_running_loop()
        last_heartbeat = loop.time()

        disconnect_wait = asyncio.create_task(disconnect_event.wait())

        while not disconnect_event.is_set() and not conn.closed:
            get_task = asyncio.create_task(conn.queue.get())
            wait_timeout = settings.WS_HEARTBEAT_SECONDS
            refill_in = ordering.timeout_until_refill(loop.time())
            if refill_in is not None:
                wait_timeout = min(wait_timeout, refill_in)
            try:
                done, _pending = await asyncio.wait(
                    {get_task, disconnect_wait},
                    timeout=wait_timeout,
                    return_when=asyncio.FIRST_COMPLETED,
                )
            except Exception:
                get_task.cancel()
                break

            if get_task not in done:
                get_task.cancel()
                try:
                    await get_task
                except (asyncio.CancelledError, Exception):
                    pass
                if disconnect_event.is_set():
                    break
                now = loop.time()
                if ordering.gap_refill_due(now):
                    if not await ordering.fill_gap():
                        break
                if now - last_heartbeat >= settings.WS_HEARTBEAT_SECONDS - 0.01:
                    # heartbeat / timeout
                    if not await _safe_send(websocket, {"type": "ping"}):
                        break
                    last_heartbeat = now
                continue

            event = get_task.result()
            event_type = event.get("type")
            if event_type == "ball":
                if not await ordering.accept_live(event):
                    break
            else:
                if not await _safe_send(websocket, event):
                    break
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.warning("WebSocket error for match %s: %s", match_id, type(exc).__name__)
        try:
            await websocket.close(code=1011)
        except Exception:
            pass
    finally:
        manager.unregister(conn)
        if disconnect_wait is not None:
            disconnect_wait.cancel()
            try:
                await disconnect_wait
            except (asyncio.CancelledError, Exception):
                pass
        receiver_task.cancel()
        try:
            await receiver_task
        except (asyncio.CancelledError, Exception):
            pass
        try:
            await websocket.close(code=1000)
        except Exception:
            pass
