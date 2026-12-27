from __future__ import annotations

import asyncio
import json
import time

import httpx
import pytest

from app.config import settings
from app.database import SessionLocal
from app.models import AICommentary, InningsSummary, Match
from app.services.ai import provider as provider_module
from app.services.ai.ask import answer_match_question
from app.services.ai.commentary import generate_ball_commentary
from app.services.ai.provider import (
    LLMProvider,
    LLMRequestError,
    LLMUnavailableError,
    create_provider,
    extract_json_object,
    set_provider_override,
)
from app.services.ai.summary import generate_innings_summary
from conftest import admin_headers, fan_headers


class RecordingProvider(LLMProvider):
    name = "fake"
    model = "fake-grounding-model"

    def __init__(self, response: str | Exception):
        self.response = response
        self.calls = []

    async def generate(self, system_prompt, user_prompt, **kwargs):
        self.calls.append(
            {
                "system": system_prompt,
                "user": user_prompt,
                "kwargs": kwargs,
            }
        )
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def test_extract_json_object_handles_fences_and_prose():
    assert extract_json_object('{"allowed": true}') == {"allowed": True}
    assert extract_json_object('```json\n{"answer": "ok", "refused": false}\n```') == {
        "answer": "ok",
        "refused": False,
    }
    assert extract_json_object('Here you go: {"x": 1} thanks') == {"x": 1}
    with pytest.raises(ValueError):
        extract_json_object("not json at all")


def test_provider_factory_and_no_silent_fake_fallback(monkeypatch):
    monkeypatch.setattr(settings, "LLM_PROVIDER", "auto")
    monkeypatch.setattr(settings, "GROQ_API_KEY", "")
    monkeypatch.setattr(settings, "GROK_API_KEY", "")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    monkeypatch.setattr(settings, "OPENROUTER_API_KEY", "")
    with pytest.raises(LLMUnavailableError):
        create_provider()

    monkeypatch.setattr(settings, "LLM_PROVIDER", "groq")
    monkeypatch.setattr(settings, "GROQ_API_KEY", "test-key")
    provider = create_provider()
    assert provider.name == "groq"
    assert provider.model == settings.GROQ_DEFAULT_MODEL

    monkeypatch.setattr(settings, "LLM_PROVIDER", "bogus")
    with pytest.raises(LLMUnavailableError):
        create_provider()


def test_post_json_caps_retries_and_respects_timeouts(monkeypatch):
    monkeypatch.setattr(settings, "LLM_MAX_RETRIES", 1)
    monkeypatch.setattr(settings, "LLM_TIMEOUT_SECONDS", 0.5)
    calls = []

    class FakeResponse:
        def __init__(self, status_code: int, payload=None):
            self.status_code = status_code
            self.headers = {"retry-after": "0"}
            self._payload = payload or {}

        def json(self):
            return self._payload

    class FakeClient:
        def __init__(self, responses):
            self.responses = list(responses)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers=None, json=None):
            calls.append(url)
            item = self.responses.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

    # 500 twice => one retry then failure (LLM_MAX_RETRIES=1 -> 2 attempts).
    responses = [FakeResponse(500), FakeResponse(500), FakeResponse(200, {"ok": 1})]
    monkeypatch.setattr(
        provider_module.httpx, "AsyncClient", lambda timeout: FakeClient(responses)
    )
    with pytest.raises(LLMRequestError):
        asyncio.run(provider_module._post_json("groq", "http://x", {}, {}, 0.5))
    assert len(calls) == 2

    # 4xx is not retried.
    calls.clear()
    responses = [FakeResponse(401), FakeResponse(200, {"ok": 1})]
    monkeypatch.setattr(
        provider_module.httpx, "AsyncClient", lambda timeout: FakeClient(responses)
    )
    with pytest.raises(LLMRequestError):
        asyncio.run(provider_module._post_json("groq", "http://x", {}, {}, 0.5))
    assert len(calls) == 1

    # Timeout retried and capped, converted to LLMRequestError.
    calls.clear()
    responses = [
        httpx.TimeoutException("timeout"),
        httpx.TimeoutException("timeout"),
        FakeResponse(200, {"ok": 1}),
    ]
    monkeypatch.setattr(
        provider_module.httpx, "AsyncClient", lambda timeout: FakeClient(responses)
    )
    with pytest.raises(LLMRequestError):
        asyncio.run(provider_module._post_json("groq", "http://x", {}, {}, 0.5))
    assert len(calls) == 2


def test_groq_provider_generate_with_mocked_transport(monkeypatch):
    fake = RecordingProvider("from groq")

    async def fake_post_json(*args, **kwargs):
        return {"choices": [{"message": {"content": " From Groq "}}]}

    monkeypatch.setattr(provider_module, "_post_json", fake_post_json)
    monkeypatch.setattr(settings, "GROQ_API_KEY", "key")
    provider = provider_module.GroqProvider()
    text = asyncio.run(provider.generate("sys", "user"))
    assert text == "From Groq"

    async def bad_post_json(*args, **kwargs):
        return {"unexpected": True}

    monkeypatch.setattr(provider_module, "_post_json", bad_post_json)
    with pytest.raises(LLMRequestError):
        asyncio.run(provider.generate("sys", "user"))


def test_ask_grounds_prompt_in_db_and_returns_sources(client):
    admin = admin_headers(client)
    for _ in range(2):
        client.post("/api/matches/demo/simulate", json={"action": "step"}, headers=admin)
    match = client.get("/api/matches/demo").json()["match"]
    score_text = match["scoreText"]

    fake = RecordingProvider(
        json.dumps(
            {
                "answer": f"The current score is {score_text}.",
                "refused": False,
            }
        )
    )
    set_provider_override(fake)
    try:
        res = client.post(
            "/api/matches/demo/ask",
            json={"question": "What is the current score?"},
        )
    finally:
        set_provider_override(None)

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["answer"] == f"The current score is {score_text}."
    assert body["refused"] is False
    assert body["sources"]

    assert len(fake.calls) == 1
    prompt = fake.calls[0]["user"]
    assert "FACTS:" in prompt
    assert score_text in prompt
    assert "What is the current score?" in prompt
    # Grounding facts include scorecard player names from DB, not invented ones.
    assert "Rohan Verma" in prompt or "Karthik Menon" in prompt
    assert fake.calls[0]["kwargs"].get("json_mode") is True


def test_ask_refusal_and_provider_failures(client):
    refusal = RecordingProvider(
        json.dumps(
            {
                "answer": "The stored match data does not include weather conditions.",
                "refused": True,
            }
        )
    )
    set_provider_override(refusal)
    try:
        res = client.post(
            "/api/matches/demo/ask", json={"question": "What is the weather?"}
        )
    finally:
        set_provider_override(None)
    assert res.status_code == 200
    assert res.json()["refused"] is True
    assert res.json()["sources"] == []
    assert res.json()["mode"] == "llm_analysis"

    # Provider request failure -> deterministic factual fallback, no fake LLM.
    set_provider_override(RecordingProvider(LLMRequestError("upstream failed")))
    try:
        failed = client.post("/api/matches/demo/ask", json={"question": "Score?"})
    finally:
        set_provider_override(None)
    assert failed.status_code == 200, failed.text
    failed_body = failed.json()
    assert failed_body["refused"] is False
    assert failed_body["mode"] == "deterministic_fact"
    assert failed_body["answerSource"] == "deterministic"
    assert failed_body["isLLM"] is False
    assert "0/0" in failed_body["answer"]
    assert failed_body["fallbackReason"] == "provider_failed"
    assert failed_body["sources"]

    # Malformed provider JSON -> deterministic factual fallback.
    set_provider_override(RecordingProvider("this is not json"))
    try:
        malformed = client.post("/api/matches/demo/ask", json={"question": "Score?"})
    finally:
        set_provider_override(None)
    assert malformed.status_code == 200, malformed.text
    assert malformed.json()["mode"] == "deterministic_fact"
    assert malformed.json()["fallbackReason"] == "provider_failed"

    # No provider configured -> deterministic factual answer for supported facts.
    unavailable = client.post("/api/matches/demo/ask", json={"question": "Score?"})
    assert unavailable.status_code == 200, unavailable.text
    assert unavailable.json()["mode"] == "deterministic_fact"
    assert unavailable.json()["fallbackReason"] == "provider_unavailable"

    # Unsupported question without an LLM -> explicit deterministic refusal.
    out_of_scope = client.post(
        "/api/matches/demo/ask", json={"question": "Will it rain tomorrow?"}
    )
    assert out_of_scope.status_code == 200, out_of_scope.text
    out_body = out_of_scope.json()
    assert out_body["refused"] is True
    assert out_body["mode"] == "deterministic_refusal"
    assert out_body["answerSource"] == "deterministic"
    assert out_body["isLLM"] is False
    assert out_body["sources"] == []

    assert (
        client.post("/api/matches/demo/ask", json={"question": "   "}).status_code == 422
    )


def test_commentary_ai_updates_ball_and_is_idempotent(client):
    admin = admin_headers(client)
    client.post("/api/matches/demo/simulate", json={"action": "step"}, headers=admin)

    fake = RecordingProvider("Provider line for the first ball.")
    set_provider_override(fake)
    old_flag = settings.AI_COMMENTARY_ENABLED
    settings.AI_COMMENTARY_ENABLED = True
    try:
        asyncio.run(generate_ball_commentary("demo", 1))
        asyncio.run(generate_ball_commentary("demo", 1))
    finally:
        settings.AI_COMMENTARY_ENABLED = old_flag
        set_provider_override(None)

    assert len(fake.calls) == 1
    balls = client.get("/api/matches/demo/balls?since=0").json()["balls"]
    assert balls[0]["commentary"] == "Provider line for the first ball."

    db = SessionLocal()
    try:
        rows = db.query(AICommentary).filter(AICommentary.match_id == "demo").all()
        assert len(rows) == 1
        assert rows[0].status == "completed"
        assert rows[0].provider == "fake"
        assert rows[0].model == "fake-grounding-model"
        assert rows[0].error is None
    finally:
        db.close()


def test_commentary_failure_marks_failed_without_fake_text(client):
    admin = admin_headers(client)
    client.post("/api/matches/demo/simulate", json={"action": "step"}, headers=admin)
    original = client.get("/api/matches/demo/balls?since=0").json()["balls"][0][
        "commentary"
    ]

    fake = RecordingProvider(LLMRequestError("commentary provider down"))
    set_provider_override(fake)
    old_flag = settings.AI_COMMENTARY_ENABLED
    settings.AI_COMMENTARY_ENABLED = True
    try:
        asyncio.run(generate_ball_commentary("demo", 1))
    finally:
        settings.AI_COMMENTARY_ENABLED = old_flag
        set_provider_override(None)

    db = SessionLocal()
    try:
        row = db.query(AICommentary).filter(AICommentary.match_id == "demo").first()
        assert row is not None
        assert row.status == "failed"
        assert "provider down" in row.error
        assert row.commentary_text is None
    finally:
        db.close()

    ball = client.get("/api/matches/demo/balls?since=0").json()["balls"][0]
    assert ball["commentary"] == original
    assert "provider" not in ball["commentary"].lower()


def test_commentary_runs_in_background_when_enabled(client, monkeypatch):
    admin = admin_headers(client)
    monkeypatch.setattr(settings, "AI_COMMENTARY_ENABLED", True)
    fake = RecordingProvider("Background AI commentary line.")
    set_provider_override(fake)
    try:
        res = client.post(
            "/api/matches/demo/simulate", json={"action": "step"}, headers=admin
        )
        assert res.status_code == 200
        deadline = time.time() + 3.0
        while time.time() < deadline:
            balls = client.get("/api/matches/demo/balls?since=0").json()["balls"]
            if balls and balls[0]["commentary"] == "Background AI commentary line.":
                break
            time.sleep(0.05)
        else:
            pytest.fail("Background AI commentary did not complete")
    finally:
        set_provider_override(None)


def test_summary_generation_persists_three_highlights_and_is_idempotent(client):
    admin = admin_headers(client)
    client.post("/api/matches/demo/simulate", json={"action": "step"}, headers=admin)
    fake = RecordingProvider(
        json.dumps(
            {
                "highlights": [
                    "Rohan Verma opened the innings for Mumbai Mavericks.",
                    "The first over began with a delivery from Karthik Menon.",
                    "Mumbai Mavericks started at 0.1 overs.",
                ]
            }
        )
    )
    set_provider_override(fake)
    old_flag = settings.AI_SUMMARY_ENABLED
    settings.AI_SUMMARY_ENABLED = True
    try:
        asyncio.run(generate_innings_summary("demo", 1))
        asyncio.run(generate_innings_summary("demo", 1))
    finally:
        settings.AI_SUMMARY_ENABLED = old_flag
        set_provider_override(None)

    assert len(fake.calls) == 1
    prompt = fake.calls[0]["user"]
    assert "Mumbai Mavericks" in prompt

    db = SessionLocal()
    try:
        rows = db.query(InningsSummary).filter(InningsSummary.match_id == "demo").all()
        assert len(rows) == 1
        assert rows[0].status == "completed"
        assert len(rows[0].highlights) == 3
        row_id = rows[0].id
    finally:
        db.close()

    match = client.get("/api/matches/demo").json()["match"]
    assert match["innings"][0]["highlights"] == [
        "Rohan Verma opened the innings for Mumbai Mavericks.",
        "The first over began with a delivery from Karthik Menon.",
        "Mumbai Mavericks started at 0.1 overs.",
    ]
    assert row_id


def test_summary_failure_is_recorded(client):
    admin = admin_headers(client)
    client.post("/api/matches/demo/simulate", json={"action": "step"}, headers=admin)
    db = SessionLocal()
    try:
        match = db.query(Match).filter(Match.id == "demo").first()
        match.current_innings = 2
        match.target = 150
        db.commit()
    finally:
        db.close()

    set_provider_override(RecordingProvider(LLMRequestError("summary provider failed")))
    old_flag = settings.AI_SUMMARY_ENABLED
    settings.AI_SUMMARY_ENABLED = True
    try:
        asyncio.run(generate_innings_summary("demo", 2))
    finally:
        settings.AI_SUMMARY_ENABLED = old_flag
        set_provider_override(None)

    db = SessionLocal()
    try:
        row = (
            db.query(InningsSummary)
            .filter(InningsSummary.match_id == "demo", InningsSummary.innings == 2)
            .first()
        )
        assert row is not None
        assert row.status == "failed"
        assert "summary provider failed" in row.error
    finally:
        db.close()


def test_ask_requires_grounded_facts_only_via_prompt(client):
    # No balls yet: facts must still be built from persisted match data.
    match = client.get("/api/matches/demo").json()["match"]
    fake = RecordingProvider(
        json.dumps({"answer": "No balls have been bowled yet.", "refused": False})
    )
    set_provider_override(fake)
    try:
        res = client.post(
            "/api/matches/demo/ask",
            json={"question": "How many balls have been bowled?"},
        )
    finally:
        set_provider_override(None)
    assert res.status_code == 200
    prompt = fake.calls[0]["user"]
    assert match["title"] in prompt
    assert match["teamA"]["name"] in prompt


def test_auto_provider_falls_back_to_next_configured_provider(monkeypatch):
    monkeypatch.setattr(settings, "LLM_PROVIDER", "auto")
    monkeypatch.setattr(settings, "GROQ_API_KEY", "bad-groq-key")
    monkeypatch.setattr(settings, "GROK_API_KEY", "")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "good-gemini-key")
    monkeypatch.setattr(settings, "OPENROUTER_API_KEY", "")

    async def fake_post_json(provider_name, url, headers, body, timeout):
        if provider_name == "groq":
            raise LLMRequestError("groq rejected request (HTTP 401)")
        return {"candidates": [{"content": {"parts": [{"text": "Clean shot through cover."}]}}]}

    monkeypatch.setattr(provider_module, "_post_json", fake_post_json)
    provider = create_provider()
    text = asyncio.run(provider.generate("sys", "user"))
    assert text == "Clean shot through cover."
    assert provider.name == "gemini"


def test_rate_limit_cooldown_skips_cooled_provider_and_prevents_hammering(monkeypatch):
    monkeypatch.setattr(settings, "LLM_PROVIDER", "auto")
    monkeypatch.setattr(settings, "GROQ_API_KEY", "groq-key")
    monkeypatch.setattr(settings, "GROK_API_KEY", "")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "gemini-key")
    monkeypatch.setattr(settings, "OPENROUTER_API_KEY", "")
    monkeypatch.setattr(settings, "LLM_RATE_LIMIT_COOLDOWN_SECONDS", 20.0)
    provider_module.clear_rate_limits()

    calls = []

    class RateLimitedResponse:
        status_code = 429
        headers = {"retry-after": "15"}

    class OkGeminiResponse:
        status_code = 200
        headers = {}

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "Gemini line."}]}}]}

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers=None, json=None):
            calls.append(url)
            if "groq.com" in url:
                return RateLimitedResponse()
            return OkGeminiResponse()

    monkeypatch.setattr(provider_module.httpx, "AsyncClient", lambda timeout: FakeClient())
    provider = create_provider()

    first = asyncio.run(provider.generate("sys", "user", max_retries=0))
    second = asyncio.run(provider.generate("sys", "user", max_retries=0))
    assert first == "Gemini line."
    assert second == "Gemini line."
    # Groq was called only ONCE (429 put it in cooldown); the second request
    # bypassed Groq completely and went straight to Gemini.
    groq_calls = [u for u in calls if "groq.com" in u]
    gemini_calls = [u for u in calls if "generativelanguage" in u]
    assert len(groq_calls) == 1
    assert len(gemini_calls) == 2
    provider_module.clear_rate_limits()


def test_commentary_pacing_skips_routine_bursts_and_prioritizes_key_events(client, monkeypatch):
    from app.services.ai.commentary import reset_commentary_state

    reset_commentary_state()
    admin = admin_headers(client)
    for _ in range(3):
        client.post("/api/matches/demo/simulate", json={"action": "step"}, headers=admin)

    from app.models import Ball
    # Force ball 2 to be routine (1 run) and ball 3 to be a wicket key event.
    db = SessionLocal()
    try:
        balls = (
            db.query(Ball)
            .filter_by(match_id="demo")
            .order_by(Ball.seq.asc())
            .all()
        )
        balls[0].runs = 1
        balls[0].is_wicket = False
        balls[0].ball_number = 1
        balls[1].runs = 0
        balls[1].is_wicket = False
        balls[1].ball_number = 2
        balls[2].runs = 0
        balls[2].is_wicket = True
        balls[2].ball_number = 3
        db.commit()
    finally:
        db.close()

    fake = RecordingProvider("Key commentary.")
    set_provider_override(fake)
    monkeypatch.setattr(settings, "AI_COMMENTARY_ENABLED", True)
    monkeypatch.setattr(settings, "AI_COMMENTARY_MIN_INTERVAL_SECONDS", 30.0)
    try:
        asyncio.run(generate_ball_commentary("demo", 1))
        # Ball 2 is routine within 30s -> skipped without calling LLM
        asyncio.run(generate_ball_commentary("demo", 2))
        assert len(fake.calls) == 1

        # Wait >1s burst floor and test key event (ball 3 is a wicket) -> runs!
        time.sleep(1.05)
        asyncio.run(generate_ball_commentary("demo", 3))
        assert len(fake.calls) == 2
    finally:
        reset_commentary_state()
        set_provider_override(None)


def test_commentary_never_blocks_simulator_or_ws_delivery(client, monkeypatch):
    from app.services.ai.commentary import reset_commentary_state

    reset_commentary_state()
    admin = admin_headers(client)

    class SlowProvider(LLMProvider):
        name = "slow"
        model = "slow-model"

        async def generate(self, system_prompt, user_prompt, **kwargs):
            await asyncio.sleep(0.6)
            return "Delayed AI line."

    set_provider_override(SlowProvider())
    monkeypatch.setattr(settings, "AI_COMMENTARY_ENABLED", True)
    monkeypatch.setattr(settings, "AI_COMMENTARY_MIN_INTERVAL_SECONDS", 0.0)
    try:
        with client.websocket_connect("/ws?matchId=demo&since=0") as ws:
            snap = ws.receive_json()
            assert snap["type"] == "match"

            t0 = time.monotonic()
            res = client.post(
                "/api/matches/demo/simulate", json={"action": "step"}, headers=admin
            )
            elapsed = time.monotonic() - t0
            assert res.status_code == 200
            # Ball simulation returned well before the 0.6s LLM call completed.
            assert elapsed < 0.45

            ev = ws.receive_json()
            assert ev["type"] == "ball"
            assert ev["seq"] == 1

            # Wait for the async commentary event to arrive afterwards.
            got_commentary = False
            for _ in range(10):
                msg = ws.receive_json()
                if msg.get("type") == "commentary" and msg.get("seq") == 1:
                    got_commentary = True
                    assert msg["ball"]["commentary"] == "Delayed AI line."
                    break
            assert got_commentary
    finally:
        reset_commentary_state()
        set_provider_override(None)


def test_idle_loop_skips_commentary_when_no_ws_viewers(client, monkeypatch):
    from app.services.ai.commentary import reset_commentary_state
    from app.services.simulator import simulator

    reset_commentary_state()
    fake = RecordingProvider("Viewer-gated commentary.")
    set_provider_override(fake)
    monkeypatch.setattr(settings, "AI_COMMENTARY_ENABLED", True)
    monkeypatch.setattr(settings, "AI_COMMENTARY_REQUIRE_VIEWERS", True)
    monkeypatch.setattr(settings, "AI_COMMENTARY_MIN_INTERVAL_SECONDS", 0.0)
    try:
        res = asyncio.run(simulator.produce_ball("demo", from_loop=True))
        assert res["skipped"] is False
        asyncio.run(simulator.wait_background())
        assert len(fake.calls) == 0
    finally:
        reset_commentary_state()
        set_provider_override(None)
