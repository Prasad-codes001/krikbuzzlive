from __future__ import annotations

import json
import time
from datetime import datetime, timedelta

from app.config import settings
from app.cricket import score_prediction
from app.database import SessionLocal
from app.models import ChatAttempt, ChatMessage, Prediction
from app.services.ai.provider import LLMProvider, set_provider_override
from conftest import admin_headers, fan_headers, signup


def _fan(client, idx: int) -> dict:
    return fan_headers(client, name=f"Fan {idx}", email=f"fan{idx}@example.com")


def test_prediction_validation_and_duplicate(client):
    fan = _fan(client, 1)
    bad_bucket = client.post(
        "/api/matches/demo/predictions",
        json={"over": 1, "bucket": "20+"},
        headers=fan,
    )
    assert bad_bucket.status_code == 422
    bad_over = client.post(
        "/api/matches/demo/predictions",
        json={"over": 0, "bucket": "0-5"},
        headers=fan,
    )
    assert bad_over.status_code == 422
    too_high = client.post(
        "/api/matches/demo/predictions",
        json={"over": 21, "bucket": "0-5"},
        headers=fan,
    )
    assert too_high.status_code == 400

    ok = client.post(
        "/api/matches/demo/predictions",
        json={"over": 1, "bucket": "0-5"},
        headers=fan,
    )
    assert ok.status_code == 201, ok.text
    payload = ok.json()
    assert payload["prediction"]["over"] == 1
    assert payload["prediction"]["bucket"] == "0-5"
    assert payload["prediction"]["status"] == "open"

    dup = client.post(
        "/api/matches/demo/predictions",
        json={"over": 1, "bucket": "6-10"},
        headers=fan,
    )
    assert dup.status_code == 409


def test_prediction_locks_when_over_starts_and_scores_when_it_ends(client):
    admin = admin_headers(client)
    fans = []
    buckets = ["0-5", "6-10", "11+"]
    for idx, bucket in enumerate(buckets, start=1):
        headers = _fan(client, idx)
        # Submit prediction for over 2 too, to check it remains open while over 1 runs.
        p2 = client.post(
            "/api/matches/demo/predictions",
            json={"over": 2, "bucket": "6-10"},
            headers=headers,
        )
        assert p2.status_code == 201, p2.text
        p1 = client.post(
            "/api/matches/demo/predictions",
            json={"over": 1, "bucket": bucket},
            headers=headers,
        )
        assert p1.status_code == 201, p1.text
        fans.append(headers)

    # First delivery starts over 1 and locks all over-1 predictions.
    first = client.post(
        "/api/matches/demo/simulate", json={"action": "step"}, headers=admin
    )
    assert first.status_code == 200

    late = client.post(
        "/api/matches/demo/predictions",
        json={"over": 1, "bucket": "6-10"},
        headers=_fan(client, 9),
    )
    assert late.status_code == 409

    db = SessionLocal()
    try:
        locked = (
            db.query(Prediction)
            .filter(Prediction.match_id == "demo", Prediction.over_number == 1)
            .all()
        )
        assert len(locked) == 3
        assert all(p.status == "locked" for p in locked)
        assert all(p.actual_runs is None for p in locked)
    finally:
        db.close()

    # Finish over 1 (6 legal deliveries; wides/no-balls may add extra steps).
    for _ in range(25):
        balls = client.get("/api/matches/demo/balls?since=0").json()["balls"]
        legal_in_over1 = sum(
            1
            for b in balls
            if b["innings"] == 1 and b["over"] == 0 and b["isLegal"]
        )
        if legal_in_over1 >= 6:
            break
        res = client.post(
            "/api/matches/demo/simulate", json={"action": "step"}, headers=admin
        )
        assert res.status_code == 200, res.text
    else:
        raise AssertionError("Over 1 never completed")

    balls = client.get("/api/matches/demo/balls?since=0").json()["balls"]
    over_runs = sum(b["runs"] + b["extras"] for b in balls if b["over"] == 0)
    assert all(b["over"] == 0 for b in balls[: len([b for b in balls if b["over"] == 0])])

    expected = {bucket: score_prediction(bucket, over_runs) for bucket in buckets}
    db = SessionLocal()
    try:
        scored = (
            db.query(Prediction)
            .filter(Prediction.match_id == "demo", Prediction.over_number == 1)
            .all()
        )
        assert len(scored) == 3
        for pred in scored:
            exp_points, exp_exact = expected[pred.bucket]
            assert pred.status == "scored"
            assert pred.actual_runs == over_runs
            assert pred.points_earned == exp_points
            assert pred.is_correct == exp_exact
            assert pred.scored_at is not None

        # Predictions for over 2 must stay open until over 2 starts.
        over2 = (
            db.query(Prediction)
            .filter(Prediction.match_id == "demo", Prediction.over_number == 2)
            .all()
        )
        assert len(over2) == 3
        assert all(p.status == "open" and p.points_earned is None for p in over2)
    finally:
        db.close()

    board = client.get("/api/matches/demo/leaderboard")
    assert board.status_code == 200
    entries = board.json()["leaderboard"]
    assert len(entries) == 3
    assert entries[0]["points"] == max(p for p, _ in expected.values())
    assert entries[0]["rank"] == 1
    for entry in entries:
        assert entry["totalPredictions"] == 2
        assert entry["points"] in {p for p, _ in expected.values()}
        assert entry["correctPredictions"] in (0, 1)


def test_chat_accepts_text_and_message_broadcasts_and_rate_limits(client):
    fan = _fan(client, 20)
    with client.websocket_connect("/ws?matchId=demo&since=0") as ws:
        snapshot = ws.receive_json()
        assert snapshot["type"] == "match"

        first = client.post(
            "/api/matches/demo/chat",
            json={"message": "What a start!"},
            headers=fan,
        )
        assert first.status_code == 201, first.text
        body = first.json()
        assert body["message"]["text"] == "What a start!"
        assert body["message"]["message"] == "What a start!"
        assert body["message"]["username"] == "Fan 20"

        event = ws.receive_json()
        assert event["type"] == "chat"
        assert event["chat"]["text"] == "What a start!"
        assert event["matchId"] == "demo"

    for i in range(2, 6):
        res = client.post(
            "/api/matches/demo/chat",
            json={"text": f"Message {i}"},
            headers=fan,
        )
        assert res.status_code == 201, res.text

    limited = client.post(
        "/api/matches/demo/chat",
        json={"text": "One too many"},
        headers=fan,
    )
    assert limited.status_code == 429
    retry_after = int(limited.headers["Retry-After"])
    assert 1 <= retry_after <= 10

    # Nothing was persisted for the rate-limited attempt.
    db = SessionLocal()
    try:
        rows = db.query(ChatMessage).filter(ChatMessage.match_id == "demo").all()
        assert len(rows) == 5
        assert all(r.is_accepted for r in rows)
    finally:
        db.close()


def test_chat_history_persists_accepted_messages_for_all_devices(client):
    first = signup(client, "Chat Device One", "chat-device-one@example.com")
    second = signup(client, "Chat Device Two", "chat-device-two@example.com")
    first_headers = {"Authorization": f"Bearer {first['token']}"}
    second_headers = {"Authorization": f"Bearer {second['token']}"}

    one = client.post(
        "/api/matches/demo/chat",
        json={"text": "Hello from device one"},
        headers=first_headers,
    )
    assert one.status_code == 201, one.text
    two = client.post(
        "/api/matches/demo/chat",
        json={"text": "Hello from device two"},
        headers=second_headers,
    )
    assert two.status_code == 201, two.text

    db = SessionLocal()
    try:
        first_message = (
            db.query(ChatMessage)
            .filter(ChatMessage.match_id == "demo", ChatMessage.text == "Hello from device one")
            .one()
        )
        second_message = (
            db.query(ChatMessage)
            .filter(ChatMessage.match_id == "demo", ChatMessage.text == "Hello from device two")
            .one()
        )
        first_message.created_at = datetime(2025, 1, 1, 12, 0, 0)
        second_message.created_at = first_message.created_at + timedelta(seconds=1)
        db.add(
            ChatMessage(
                match_id="demo",
                user_id=second["user"]["id"],
                text="This rejected message must not appear",
                created_at=second_message.created_at + timedelta(seconds=1),
                moderation_result="rejected",
                moderation_reason="test rejection",
                is_accepted=False,
            )
        )
        db.commit()
    finally:
        db.close()

    # Any device/browser can load persisted accepted chat without auth.
    history = client.get("/api/matches/demo/chat")
    assert history.status_code == 200, history.text
    messages = history.json()["messages"]
    assert [m["text"] for m in messages] == [
        "Hello from device one",
        "Hello from device two",
    ]
    assert messages[0]["username"] == "Chat Device One"
    assert messages[1]["username"] == "Chat Device Two"
    assert all(m["message"] == m["text"] for m in messages)

    limited = client.get("/api/matches/demo/chat?limit=1")
    assert limited.status_code == 200
    assert [m["text"] for m in limited.json()["messages"]] == ["Hello from device two"]
    assert client.get("/api/matches/demo/chat?limit=0").status_code == 422
    assert client.get("/api/matches/missing/chat").status_code == 404


def test_chat_history_orders_equal_timestamps_by_id_and_excludes_rejected(client):
    first = signup(client, "Tie Break One", "chat-tie-one@example.com")
    second = signup(client, "Tie Break Two", "chat-tie-two@example.com")
    timestamp = datetime(2025, 1, 1, 12, 0, 0)

    db = SessionLocal()
    try:
        db.add_all(
            [
                ChatMessage(
                    id="b-message",
                    match_id="demo",
                    user_id=first["user"]["id"],
                    text="Message B",
                    created_at=timestamp,
                    is_accepted=True,
                ),
                ChatMessage(
                    id="a-message",
                    match_id="demo",
                    user_id=second["user"]["id"],
                    text="Message A",
                    created_at=timestamp,
                    is_accepted=True,
                ),
                ChatMessage(
                    id="0-rejected",
                    match_id="demo",
                    user_id=first["user"]["id"],
                    text="Rejected message",
                    created_at=timestamp,
                    moderation_result="rejected",
                    is_accepted=False,
                ),
            ]
        )
        db.commit()
    finally:
        db.close()

    history = client.get("/api/matches/demo/chat")
    assert history.status_code == 200, history.text
    messages = history.json()["messages"]
    assert [(message["id"], message["text"]) for message in messages] == [
        ("a-message", "Message A"),
        ("b-message", "Message B"),
    ]


def test_chat_broadcasts_to_other_connected_device(client):
    sender = _fan(client, 27)
    receiver = _fan(client, 28)
    assert receiver
    with client.websocket_connect("/ws?matchId=demo&since=0") as ws:
        snapshot = ws.receive_json()
        assert snapshot["type"] == "match"
        posted = client.post(
            "/api/matches/demo/chat",
            json={"text": "Cross-device hello"},
            headers=sender,
        )
        assert posted.status_code == 201, posted.text
        event = ws.receive_json()
        assert event["type"] == "chat"
        assert event["chat"]["text"] == "Cross-device hello"
        assert event["chat"]["username"] == "Fan 27"


def test_chat_validation_empty_and_too_long(client):
    fan = _fan(client, 21)
    assert client.post("/api/matches/demo/chat", json={"text": "   "}, headers=fan).status_code == 422
    assert client.post("/api/matches/demo/chat", json={}, headers=fan).status_code == 422
    too_long = client.post(
        "/api/matches/demo/chat", json={"text": "x" * 401}, headers=fan
    )
    assert too_long.status_code == 422


class _ModerationFake(LLMProvider):
    name = "fake-moderation"
    model = "fake-model"

    def __init__(self, allowed: bool):
        self.allowed = allowed
        self.prompts = []

    async def generate(self, system_prompt, user_prompt, **kwargs):
        self.prompts.append(user_prompt)
        return json.dumps(
            {
                "allowed": self.allowed,
                "reason": "abusive language" if not self.allowed else "ok",
            }
        )


def test_chat_moderation_rejection_returns_422_without_persisting_message(client, monkeypatch):
    monkeypatch.setattr(settings, "AI_MODERATION_ENABLED", True)
    fan = _fan(client, 22)
    fake = _ModerationFake(allowed=False)
    set_provider_override(fake)
    try:
        rejected = client.post(
            "/api/matches/demo/chat",
            json={"text": "you are an idiot"},
            headers=fan,
        )
        assert rejected.status_code == 422
        assert "moderation" in rejected.json()["detail"].lower()
        assert fake.prompts and "you are an idiot" in fake.prompts[0]

        db = SessionLocal()
        try:
            rows = db.query(ChatMessage).filter(ChatMessage.match_id == "demo").all()
            assert rows == []
            assert db.query(ChatAttempt).filter(ChatAttempt.match_id == "demo").count() == 1
        finally:
            db.close()

        # Rejected text is discarded, but its request still counts toward rate limiting.
        set_provider_override(_ModerationFake(allowed=True))
        for i in range(4):
            ok = client.post(
                "/api/matches/demo/chat",
                json={"text": f"Clean cricket message {i}"},
                headers=fan,
            )
            assert ok.status_code == 201, ok.text
        limited = client.post(
            "/api/matches/demo/chat",
            json={"text": "One message too many"},
            headers=fan,
        )
        assert limited.status_code == 429
    finally:
        set_provider_override(None)


def test_chat_moderation_provider_failure_returns_503_and_does_not_persist(client, monkeypatch):
    monkeypatch.setattr(settings, "AI_MODERATION_ENABLED", True)
    fan = _fan(client, 23)

    class FailingProvider(LLMProvider):
        name = "fake-fail"
        model = "fake-model"

        async def generate(self, *args, **kwargs):
            from app.services.ai.provider import LLMRequestError

            raise LLMRequestError("provider down")

    set_provider_override(FailingProvider())
    try:
        res = client.post(
            "/api/matches/demo/chat",
            json={"text": "hello"},
            headers=fan,
        )
        assert res.status_code == 503
        db = SessionLocal()
        try:
            assert db.query(ChatMessage).filter(ChatMessage.match_id == "demo").count() == 0
            assert db.query(ChatAttempt).filter(ChatAttempt.match_id == "demo").count() == 1
        finally:
            db.close()
    finally:
        set_provider_override(None)


def test_chat_moderation_disabled_fails_closed_outside_tests(client, monkeypatch):
    monkeypatch.setattr(settings, "APP_ENV", "development")
    monkeypatch.setattr(settings, "AI_MODERATION_ENABLED", False)
    fan = _fan(client, 230)
    response = client.post(
        "/api/matches/demo/chat",
        json={"text": "This must be moderated"},
        headers=fan,
    )
    assert response.status_code == 503
    with SessionLocal() as db:
        assert db.query(ChatMessage).filter(ChatMessage.match_id == "demo").count() == 0


class _FailingModerationProvider(LLMProvider):
    name = "fake-fail"
    model = "fake-model"

    async def generate(self, *args, **kwargs):
        from app.services.ai.provider import LLMRequestError

        raise LLMRequestError("provider down")


def test_chat_local_moderation_fallback_allows_clean_and_blocks_unsafe(client, monkeypatch):
    monkeypatch.setattr(settings, "AI_MODERATION_ENABLED", True)
    monkeypatch.setattr(settings, "AI_MODERATION_LOCAL_FALLBACK", True)
    monkeypatch.setattr(settings, "APP_ENV", "test")
    fan = _fan(client, 24)
    set_provider_override(_FailingModerationProvider())
    try:
        clean = client.post(
            "/api/matches/demo/chat", json={"text": "hello guys"}, headers=fan
        )
        assert clean.status_code == 201, clean.text
        assert clean.json()["message"]["text"] == "hello guys"

        blocked = client.post(
            "/api/matches/demo/chat", json={"text": "you are an idiot"}, headers=fan
        )
        assert blocked.status_code == 422
        assert "moderation" in blocked.json()["detail"].lower()

        obfuscated = client.post(
            "/api/matches/demo/chat", json={"text": "y0u 4r3 4n 1d10t"}, headers=fan
        )
        assert obfuscated.status_code == 422

        spam = client.post(
            "/api/matches/demo/chat",
            json={"text": "visit example.com now"},
            headers=fan,
        )
        assert spam.status_code == 422
    finally:
        set_provider_override(None)

    db = SessionLocal()
    try:
        rows = db.query(ChatMessage).filter(ChatMessage.match_id == "demo").all()
        accepted = [row for row in rows if row.is_accepted]
        assert len(accepted) == 1
        assert accepted[0].text == "hello guys"
        assert all(
            row.text not in {"you are an idiot", "y0u 4r3 4n 1d10t", "visit example.com now"}
            for row in rows
        )
        assert db.query(ChatAttempt).filter(ChatAttempt.match_id == "demo").count() == 4
    finally:
        db.close()


def test_chat_local_fallback_does_not_override_working_provider(client, monkeypatch):
    monkeypatch.setattr(settings, "AI_MODERATION_ENABLED", True)
    monkeypatch.setattr(settings, "AI_MODERATION_LOCAL_FALLBACK", True)
    monkeypatch.setattr(settings, "APP_ENV", "test")
    fan = _fan(client, 25)
    fake = _ModerationFake(allowed=False)
    set_provider_override(fake)
    try:
        res = client.post(
            "/api/matches/demo/chat", json={"text": "hello guys"}, headers=fan
        )
        assert res.status_code == 422
        assert fake.prompts
    finally:
        set_provider_override(None)


def test_chat_local_fallback_is_disabled_in_production(client, monkeypatch):
    monkeypatch.setattr(settings, "AI_MODERATION_ENABLED", True)
    monkeypatch.setattr(settings, "AI_MODERATION_LOCAL_FALLBACK", True)
    monkeypatch.setattr(settings, "APP_ENV", "production")
    fan = _fan(client, 26)
    set_provider_override(_FailingModerationProvider())
    try:
        res = client.post(
            "/api/matches/demo/chat", json={"text": "hello guys"}, headers=fan
        )
        assert res.status_code == 503
    finally:
        set_provider_override(None)

    db = SessionLocal()
    try:
        assert db.query(ChatMessage).filter(ChatMessage.match_id == "demo").count() == 0
    finally:
        db.close()


def test_score_prediction_rules():
    assert score_prediction("0-5", 0) == (10, True)
    assert score_prediction("0-5", 5) == (10, True)
    assert score_prediction("6-10", 6) == (10, True)
    assert score_prediction("6-10", 10) == (10, True)
    assert score_prediction("11+", 11) == (10, True)
    assert score_prediction("0-5", 6) == (3, False)
    assert score_prediction("6-10", 5) == (3, False)
    assert score_prediction("6-10", 11) == (3, False)
    assert score_prediction("11+", 10) == (3, False)
    assert score_prediction("0-5", 11) == (0, False)
    assert score_prediction("11+", 5) == (0, False)
