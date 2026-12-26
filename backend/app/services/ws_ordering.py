from __future__ import annotations

import asyncio
from typing import Awaitable, Callable, Dict, Optional, Set


class BallOrderBuffer:
    """Per-connection ordering for persisted ball events.

    Replay is already ascending. Live fan-out (especially across multiple
    instances via Redis Pub/Sub) can deliver a newer ball before an older one.
    Future balls are buffered until the missing sequence arrives, duplicates
    are ignored, and a persisted gap is recovered from the database after the
    configured timeout so a lost Pub/Sub message cannot stall a client.
    """

    def __init__(
        self,
        send_event: Callable[[dict], Awaitable[bool]],
        load_replay: Callable[[int], Awaitable[Optional[dict]]],
        *,
        start_seq: int,
        capacity: int,
        gap_refill_seconds: float,
    ) -> None:
        self._send_event = send_event
        self._load_replay = load_replay
        self.last_sent_seq = start_seq
        self._pending: Dict[int, dict] = {}
        self._gap_since: Optional[float] = None
        self.capacity = max(1, capacity)
        self.gap_refill_seconds = max(0.01, gap_refill_seconds)

    @property
    def has_pending(self) -> bool:
        return bool(self._pending)

    def _touch_gap(self) -> None:
        if self._pending and self._gap_since is None:
            self._gap_since = asyncio.get_running_loop().time()
        elif not self._pending:
            self._gap_since = None

    def timeout_until_refill(self, now: float) -> Optional[float]:
        if not self._pending or self._gap_since is None:
            return None
        return max(0.01, self.gap_refill_seconds - (now - self._gap_since))

    def gap_refill_due(self, now: float) -> bool:
        return (
            bool(self._pending)
            and self._gap_since is not None
            and now - self._gap_since >= self.gap_refill_seconds
        )

    async def _drain(self) -> bool:
        while True:
            next_seq = self.last_sent_seq + 1
            event = self._pending.pop(next_seq, None)
            if event is None:
                break
            if not await self._send_event(event):
                return False
            self.last_sent_seq = next_seq
        self._touch_gap()
        return True

    async def accept_live(self, event: dict) -> bool:
        seq = event.get("seq", (event.get("ball") or {}).get("seq"))
        if not isinstance(seq, int):
            return await self._send_event(event)
        if seq <= self.last_sent_seq:
            return True
        if seq > self.last_sent_seq + 1 and len(self._pending) >= self.capacity:
            if not await self.fill_gap():
                return False
            if seq <= self.last_sent_seq:
                return True
        self._pending[seq] = event
        self._touch_gap()
        return await self._drain()

    async def fill_gap(self) -> bool:
        replay = await self._load_replay(self.last_sent_seq)
        if replay is None:
            return False
        for ball in replay.get("balls", []):
            seq = ball.get("seq")
            if not isinstance(seq, int) or seq <= self.last_sent_seq:
                continue
            self._pending.pop(seq, None)
            if not await self._send_event({"type": "ball", "seq": seq, "ball": ball}):
                return False
            self.last_sent_seq = seq
        for seq in list(self._pending):
            if seq <= self.last_sent_seq:
                self._pending.pop(seq, None)
        snapshot = replay.get("match")
        if snapshot is not None:
            if not await self._send_event({"type": "match", "match": snapshot}):
                return False
        self._gap_since = (
            asyncio.get_running_loop().time() if self._pending else None
        )
        return await self._drain()
