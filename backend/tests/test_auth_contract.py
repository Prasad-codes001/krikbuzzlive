from __future__ import annotations

import base64
import json

from conftest import admin_headers, fan_headers, signup


def _decode_jwt_payload(token: str) -> dict:
    payload = token.split(".")[1]
    payload += "=" * (-len(payload) % 4)
    return json.loads(base64.urlsafe_b64decode(payload))


def test_health_and_seeded_demo_match(client):
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    matches = client.get("/api/matches")
    assert matches.status_code == 200
    data = matches.json()["matches"]
    assert len(data) == 1
    demo = data[0]
    assert demo["id"] == "demo"
    assert demo["status"] == "live"
    assert demo["teamA"]["name"] and demo["teamB"]["name"]
    assert demo["innings"][0]["number"] == 1
    assert demo["scoreText"] == "0/0"


def test_signup_login_role_claims_and_duplicate(client):
    created = signup(client, "Asha Fan", "Asha@Example.com", "secret123")
    assert created["token"]
    assert created["access_token"] == created["token"]
    assert created["user"]["role"] == "fan"
    assert created["user"]["email"] == "asha@example.com"
    assert "password" not in created["user"]
    assert "password_hash" not in created["user"]

    claims = _decode_jwt_payload(created["token"])
    assert claims["role"] == "fan"
    assert claims["userId"] == created["user"]["id"]

    duplicate = client.post(
        "/api/auth/signup",
        json={"name": "Asha Again", "email": "asha@example.com", "password": "secret123"},
    )
    assert duplicate.status_code == 409

    login = client.post(
        "/api/auth/login",
        json={"email": "ASHA@example.com", "password": "secret123"},
    )
    assert login.status_code == 200
    assert login.json()["user"]["role"] == "fan"
    assert _decode_jwt_payload(login.json()["token"])["role"] == "fan"

    wrong = client.post(
        "/api/auth/login",
        json={"email": "asha@example.com", "password": "wrong-password"},
    )
    assert wrong.status_code == 401

    admin_login = client.post(
        "/api/auth/login",
        json={"email": "admin@krikbuzz.com", "password": "Admin@12345"},
    )
    assert admin_login.status_code == 200
    assert admin_login.json()["user"]["role"] == "admin"
    assert _decode_jwt_payload(admin_login.json()["token"])["role"] == "admin"


def test_auth_required_for_chat_predictions_and_admin_simulator(client):
    assert client.post("/api/matches/demo/chat", json={"text": "hello"}).status_code == 401
    assert (
        client.post(
            "/api/matches/demo/predictions", json={"over": 1, "bucket": "0-5"}
        ).status_code
        == 401
    )
    assert client.post("/api/matches/demo/simulate", json={"action": "step"}).status_code == 401

    fan = fan_headers(client)
    forbidden = client.post(
        "/api/matches/demo/simulate", json={"action": "step"}, headers=fan
    )
    assert forbidden.status_code == 403

    admin = admin_headers(client)
    ok = client.post("/api/matches/demo/simulate", json={"action": "step"}, headers=admin)
    assert ok.status_code == 200
    assert ok.json()["seq"] == 1


def test_missing_match_404s(client):
    assert client.get("/api/matches/nope").status_code == 404
    assert client.get("/api/matches/nope/balls").status_code == 404
    assert client.get("/api/matches/nope/leaderboard").status_code == 404
    assert client.post("/api/matches/nope/ask", json={"question": "score?"}).status_code == 404
    fan = fan_headers(client)
    assert (
        client.post(
            "/api/matches/nope/predictions",
            json={"over": 1, "bucket": "0-5"},
            headers=fan,
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/matches/nope/chat", json={"text": "hello"}, headers=fan
        ).status_code
        == 404
    )
