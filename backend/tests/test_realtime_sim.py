from __future__ import annotations

import asyncio
import time

import pytest
from fastapi import WebSocketDisconnect

from app.config import settings
from app.database import SessionLocal
from app.models import Ball, Match
from app.seed import SQUAD_A, SQUAD_B
from app.services.simulator import simulator
from app.services.ws_manager import manager
from conftest import admin_headers


def _create_match(match_id: str, *, max_overs: int = 1, max_wickets: int = 3) -> None:
    db = SessionLocal()
    try:
        db.add(
            Match(
                id=match_id,
                title="Mini Test Match",
                series="Test Series",
                format="T20",
                venue="Test Ground",
                toss="Team A chose to bat",
                status="live",
                team_a_name="Team A",
                team_a_short="TA",
                team_b_name="Team B",
                team_b_short="TB",
                squad_a=list(SQUAD_A),
                squad_b=list(SQUAD_B),
                max_overs=max_overs,
                max_wickets=max_wickets,
                current_innings=1,
                striker=SQUAD_A[0],
                non_striker=SQUAD_A[1],
                next_batter_index=2,
                last_seq=0,
                simulator_state="running",
            )
        )
        db.commit()
    finally:
        db.close()


def test_admin_step_persists_balls_with_monotonic_seq_and_replay(client):
    admin = admin_headers(client)
    for expected_seq in (1, 2, 3):
        res = client.post(
            "/api/matches/demo/simulate", json={"action": "step"}, headers=admin
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["seq"] == expected_seq
        assert body["ball"]["seq"] == expected_seq
        assert body["match"]["lastSeq"] == expected_seq

    all_balls = client.get("/api/matches/demo/balls?since=0").json()
    seqs = [b["seq"] for b in all_balls["balls"]]
    assert seqs == [1, 2, 3]
    assert all_balls["match"]["lastSeq"] == 3

    replay = client.get("/api/matches/demo/balls?since=2").json()
    assert [b["seq"] for b in replay["balls"]] == [3]

    # Scoreboard must be derived exactly from persisted balls.
    total_runs = sum(b["runs"] + b["extras"] for b in all_balls["balls"])
    total_wickets = sum(1 for b in all_balls["balls"] if b["isWicket"])
    assert all_balls["match"]["runs"] == total_runs
    assert all_balls["match"]["wickets"] == total_wickets
    assert all_balls["match"]["scoreText"] == f"{total_runs}/{total_wickets}"
    for b in all_balls["balls"]:
        assert b["commentary"]
        assert isinstance(b["badge"], str) and b["badge"]


def test_websocket_replay_then_live_handoff(client):
    admin = admin_headers(client)
    for _ in range(2):
        assert (
            client.post(
                "/api/matches/demo/simulate", json={"action": "step"}, headers=admin
            ).status_code
            == 200
        )

    with client.websocket_connect("/ws?matchId=demo&since=0") as ws:
        first = ws.receive_json()
        second = ws.receive_json()
        snapshot = ws.receive_json()
        assert first["type"] == "ball" and first["seq"] == 1
        assert second["type"] == "ball" and second["seq"] == 2
        assert snapshot["type"] == "match"
        assert snapshot["match"]["lastSeq"] == 2

        # While connected, a new persisted ball must be delivered live.
        step = client.post(
            "/api/matches/demo/simulate", json={"action": "step"}, headers=admin
        )
        assert step.status_code == 200 and step.json()["seq"] == 3

        live_ball = None
        for _ in range(5):
            event = ws.receive_json()
            if event.get("type") == "ball":
                live_ball = event
                break
        assert live_ball is not None
        assert live_ball["seq"] == 3
        assert live_ball["ball"]["seq"] == 3


def test_websocket_since_skips_already_seen_balls(client):
    admin = admin_headers(client)
    for _ in range(2):
        client.post("/api/matches/demo/simulate", json={"action": "step"}, headers=admin)

    with client.websocket_connect("/ws?matchId=demo&since=2") as ws:
        snapshot = ws.receive_json()
        # No replay ball events should precede the snapshot.
        assert snapshot["type"] == "match"
        assert snapshot["match"]["lastSeq"] == 2

        client.post("/api/matches/demo/simulate", json={"action": "step"}, headers=admin)
        for _ in range(5):
            event = ws.receive_json()
            if event.get("type") == "ball":
                assert event["seq"] == 3
                break
        else:
            pytest.fail("Did not receive live ball event after replay")


def test_websocket_validation_and_unknown_match(client):
    with client.websocket_connect("/ws?matchId=demo&since=bad") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "error"
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
        assert exc.value.code == 4400

    with client.websocket_connect("/ws?since=0") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "error"
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
        assert exc.value.code == 4400

    with client.websocket_connect("/ws?matchId=missing&since=0") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "error"
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
        assert exc.value.code == 4404


def test_simulator_controls_and_single_loop(client, monkeypatch):
    monkeypatch.setattr(settings, "SIMULATOR_INTERVAL_SECONDS", 0.05)
    admin = admin_headers(client)

    paused = client.post(
        "/api/matches/demo/simulate", json={"action": "pause"}, headers=admin
    )
    assert paused.status_code == 200
    assert paused.json()["simulatorState"] == "paused"
    assert paused.json()["match"]["status"] == "paused"

    # Stepping while paused persists exactly one delivery and stays paused.
    stepped = client.post(
        "/api/matches/demo/simulate", json={"action": "step"}, headers=admin
    )
    assert stepped.status_code == 200
    assert stepped.json()["seq"] == 1
    assert stepped.json()["status"] == "paused"
    assert stepped.json()["match"]["simulatorState"] == "paused"

    # Starting twice must never create duplicate loops.
    start1 = client.post(
        "/api/matches/demo/simulate", json={"action": "start"}, headers=admin
    )
    start2 = client.post(
        "/api/matches/demo/simulate", json={"action": "start"}, headers=admin
    )
    assert start1.status_code == 200 and start2.status_code == 200
    assert "already running" in start2.json()["message"].lower()

    deadline = time.time() + 3.0
    while time.time() < deadline:
        balls = client.get("/api/matches/demo/balls?since=0").json()["balls"]
        if len(balls) >= 4:
            break
        time.sleep(0.05)
    balls = client.get("/api/matches/demo/balls?since=0").json()["balls"]
    assert len(balls) >= 4
    seqs = [b["seq"] for b in balls]
    assert seqs == list(range(1, len(balls) + 1))

    paused2 = client.post(
        "/api/matches/demo/simulate", json={"action": "pause"}, headers=admin
    )
    assert paused2.status_code == 200
    time.sleep(0.35)
    count_after_pause = len(
        client.get("/api/matches/demo/balls?since=0").json()["balls"]
    )
    time.sleep(0.25)
    count_later = len(client.get("/api/matches/demo/balls?since=0").json()["balls"])
    assert count_later == count_after_pause

    resumed = client.post(
        "/api/matches/demo/simulate", json={"action": "resume"}, headers=admin
    )
    assert resumed.status_code == 200
    assert resumed.json()["simulatorState"] == "running"
    assert resumed.json()["match"]["status"] == "live"

    paused3 = client.post(
        "/api/matches/demo/simulate", json={"action": "pause"}, headers=admin
    )
    assert paused3.status_code == 200


def test_mini_match_innings_transition_completion_and_restart(client):
    _create_match("mini", max_overs=1, max_wickets=2)
    admin = admin_headers(client)

    def step():
        res = client.post(
            "/api/matches/mini/simulate", json={"action": "step"}, headers=admin
        )
        return res

    # Play through the first innings (max 1 over or 2 wickets).
    for _ in range(25):
        res = step()
        assert res.status_code == 200, res.text
        match = res.json()["match"]
        if match["currentInnings"] == 2 and match["target"] is not None:
            break
    else:
        pytest.fail("First innings never ended")

    assert len(match["innings"]) == 2
    assert match["innings"][0]["number"] == 1
    assert match["innings"][1]["number"] == 2
    assert match["innings"][1]["target"] == match["target"]
    assert match["innings"][0]["runs"] + 1 == match["target"]

    # Play through the chase.
    for _ in range(30):
        res = step()
        if res.status_code == 409:
            break
        assert res.status_code == 200, res.text
        match = res.json()["match"]
        if match["status"] == "completed":
            break
    else:
        pytest.fail("Match never completed")

    assert match["status"] == "completed"
    assert match["result"]
    last_seq_before_restart = match["lastSeq"]
    assert last_seq_before_restart > 0
    # Stepping a completed match is rejected with 409.
    assert step().status_code == 409

    # `start` resets a completed match and starts a new simulation while
    # keeping ball sequence monotonic for reconnecting WebSocket clients.
    restarted = client.post(
        "/api/matches/mini/simulate", json={"action": "start"}, headers=admin
    )
    assert restarted.status_code == 200
    assert restarted.json()["action_taken"] == "restarted"
    assert restarted.json()["match"]["status"] == "live"
    assert restarted.json()["match"]["scoreText"] == "0/0"
    assert restarted.json()["match"]["lastSeq"] == last_seq_before_restart

    # Cleanup any running loop for this match before test teardown.
    client.post("/api/matches/mini/simulate", json={"action": "pause"}, headers=admin)


def test_ball_persistence_survives_db_reopen(client):
    admin = admin_headers(client)
    client.post("/api/matches/demo/simulate", json={"action": "step"}, headers=admin)

    db = SessionLocal()
    try:
        rows = db.query(Ball).filter(Ball.match_id == "demo").all()
        assert len(rows) == 1
        assert rows[0].seq == 1
        assert rows[0].commentary
    finally:
        db.close()


def test_concurrent_ball_production_is_published_in_sequence_order(client, monkeypatch):
    published: list[dict] = []

    async def capture_publish(match_id: str, event: dict) -> None:
        published.append(event)

    monkeypatch.setattr(manager, "publish", capture_publish)

    async def scenario():
        return await asyncio.gather(*(simulator.produce_ball("demo") for _ in range(5)))

    try:
        results = asyncio.run(scenario())
    finally:
        simulator._match_locks.clear()

    assert [r["seq"] for r in results] == [1, 2, 3, 4, 5]
    ball_seqs = [e["seq"] for e in published if e.get("type") == "ball"]
    assert ball_seqs == [1, 2, 3, 4, 5]

    rows = client.get("/api/matches/demo/balls?since=0").json()["balls"]
    assert [b["seq"] for b in rows] == [1, 2, 3, 4, 5]
