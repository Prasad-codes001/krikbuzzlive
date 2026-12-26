from __future__ import annotations

import asyncio

from app.services.ws_ordering import BallOrderBuffer


def test_ball_order_buffer_reorders_and_drops_duplicates():
    async def scenario():
        sent: list[dict] = []

        async def send(event: dict) -> bool:
            sent.append(event)
            return True

        async def load_replay(since: int):
            return {"balls": [], "match": {"id": "demo", "lastSeq": since}}

        buf = BallOrderBuffer(
            send, load_replay, start_seq=2, capacity=10, gap_refill_seconds=1.0
        )

        assert await buf.accept_live({"type": "ball", "seq": 4, "ball": {"seq": 4}})
        assert sent == []
        # Duplicate while buffered must not create a second entry.
        assert await buf.accept_live({"type": "ball", "seq": 4, "ball": {"seq": 4}})
        assert sent == []

        assert await buf.accept_live({"type": "ball", "seq": 3, "ball": {"seq": 3}})
        assert [e["seq"] for e in sent] == [3, 4]
        assert buf.last_sent_seq == 4

        # Stale or duplicate live events are ignored.
        assert await buf.accept_live({"type": "ball", "seq": 2, "ball": {"seq": 2}})
        assert await buf.accept_live({"type": "ball", "seq": 3, "ball": {"seq": 3}})
        assert [e["seq"] for e in sent] == [3, 4]

    asyncio.run(scenario())


def test_ball_order_buffer_refills_missing_sequence_from_database():
    async def scenario():
        sent: list[dict] = []

        async def send(event: dict) -> bool:
            sent.append(event)
            return True

        async def load_replay(since: int):
            assert since == 2
            return {
                "balls": [
                    {"seq": 3, "runs": 0, "extras": 0},
                    {"seq": 4, "runs": 1, "extras": 0},
                    {"seq": 5, "runs": 2, "extras": 0},
                ],
                "match": {"id": "demo", "lastSeq": 5},
            }

        buf = BallOrderBuffer(
            send, load_replay, start_seq=2, capacity=10, gap_refill_seconds=1.0
        )
        # Simulate a lost seq=3 while seq=5 arrives first.
        assert await buf.accept_live({"type": "ball", "seq": 5, "ball": {"seq": 5}})
        assert sent == []
        assert buf.has_pending
        assert buf.timeout_until_refill(asyncio.get_running_loop().time()) is not None
        assert not buf.gap_refill_due(asyncio.get_running_loop().time())

        assert await buf.fill_gap()
        assert [(e["type"], e.get("seq")) for e in sent] == [
            ("ball", 3),
            ("ball", 4),
            ("ball", 5),
            ("match", None),
        ]
        assert buf.last_sent_seq == 5
        assert not buf.has_pending

        # A delayed copy of a refilled event is dropped.
        assert await buf.accept_live({"type": "ball", "seq": 5, "ball": {"seq": 5}})
        assert len(sent) == 4

    asyncio.run(scenario())


def test_ball_order_buffer_refills_when_pending_capacity_exhausted():
    async def scenario():
        sent: list[dict] = []

        async def send(event: dict) -> bool:
            sent.append(event)
            return True

        async def load_replay(since: int):
            return {
                "balls": [{"seq": 3}, {"seq": 4}],
                "match": {"id": "demo", "lastSeq": 4},
            }

        buf = BallOrderBuffer(
            send, load_replay, start_seq=2, capacity=1, gap_refill_seconds=1.0
        )
        assert await buf.accept_live({"type": "ball", "seq": 4, "ball": {"seq": 4}})
        assert sent == []
        # Capacity is full with seq=4 while gap seq=3 exists; refill immediately.
        assert await buf.accept_live({"type": "ball", "seq": 4, "ball": {"seq": 4}})
        assert [(e["type"], e.get("seq")) for e in sent] == [
            ("ball", 3),
            ("ball", 4),
            ("match", None),
        ]
        assert buf.last_sent_seq == 4
        assert not buf.has_pending

    asyncio.run(scenario())
