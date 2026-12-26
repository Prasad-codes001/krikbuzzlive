from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from app.config import settings
from app.database import SessionLocal
from app.models import PushSubscription
from app.services import push
from conftest import signup

VALID_SUBSCRIPTION = {
    "matchId": "demo",
    "endpoint": "https://fcm.googleapis.com/fcm/send/test-subscription",
    "keys": {
        "p256dh": "B" * 87,
        "auth": "C" * 22,
    },
}


def test_push_configuration_and_subscription_are_protected(client, monkeypatch):
    monkeypatch.setattr(settings, "VAPID_PUBLIC_KEY", "")
    monkeypatch.setattr(settings, "VAPID_PRIVATE_KEY", "")

    assert client.get("/api/push/public-key").json() == {
        "enabled": False,
        "publicKey": None,
    }
    assert client.post("/api/push/subscribe", json=VALID_SUBSCRIPTION).status_code == 401

    fan = signup(client, "Push Fan", "pushfan@example.com")
    headers = {"Authorization": f"Bearer {fan['token']}"}
    disabled = client.post("/api/push/subscribe", json=VALID_SUBSCRIPTION, headers=headers)
    assert disabled.status_code == 503

    monkeypatch.setattr(settings, "VAPID_PUBLIC_KEY", "public-vapid-key")
    monkeypatch.setattr(settings, "VAPID_PRIVATE_KEY", "private-vapid-key")
    invalid_endpoint = {
        **VALID_SUBSCRIPTION,
        "endpoint": "https://attacker.example/push",
    }
    assert client.post(
        "/api/push/subscribe", json=invalid_endpoint, headers=headers
    ).status_code == 422

    saved = client.post("/api/push/subscribe", json=VALID_SUBSCRIPTION, headers=headers)
    assert saved.status_code == 201
    assert saved.json() == {"subscribed": True}
    assert client.post(
        "/api/push/subscribe", json=VALID_SUBSCRIPTION, headers=headers
    ).status_code == 201
    assert client.get(
        "/api/push/subscribe", params={"matchId": "demo"}, headers=headers
    ).json() == {"subscribed": True}
    with SessionLocal() as db:
        assert db.query(PushSubscription).count() == 1

    removed = client.request(
        "DELETE",
        "/api/push/subscribe",
        json=VALID_SUBSCRIPTION,
        headers=headers,
    )
    assert removed.status_code == 200
    assert removed.json() == {"subscribed": False}
    with SessionLocal() as db:
        assert db.query(PushSubscription).count() == 0


def test_wicket_push_sends_real_payload_for_the_subscribed_match(client, monkeypatch):
    monkeypatch.setattr(settings, "VAPID_PUBLIC_KEY", "public-vapid-key")
    monkeypatch.setattr(settings, "VAPID_PRIVATE_KEY", "private-vapid-key")
    fan = signup(client, "Push Fan", "deliveryfan@example.com")
    headers = {"Authorization": f"Bearer {fan['token']}"}
    assert client.post(
        "/api/push/subscribe", json=VALID_SUBSCRIPTION, headers=headers
    ).status_code == 201
    sent = []
    monkeypatch.setattr(
        push,
        "_send_web_push",
        lambda subscription, payload: sent.append((subscription, json.loads(payload))),
    )

    asyncio.run(
        push.send_wicket_pushes(
            "demo",
            {"dismissedBatter": "Aarav Mehta", "wicketType": "caught"},
        )
    )
    assert len(sent) == 1
    assert sent[0][1] == {
        "title": "Wicket",
        "body": "Aarav Mehta caught — wicket in match demo.",
        "matchId": "demo",
    }

    asyncio.run(push.send_wicket_pushes("another-match", {"dismissedBatter": "Unknown"}))
    assert len(sent) == 1


def test_expired_push_subscription_is_removed(client, monkeypatch):
    monkeypatch.setattr(settings, "VAPID_PUBLIC_KEY", "public-vapid-key")
    monkeypatch.setattr(settings, "VAPID_PRIVATE_KEY", "private-vapid-key")
    fan = signup(client, "Push Fan", "expiredpush@example.com")
    headers = {"Authorization": f"Bearer {fan['token']}"}
    assert client.post(
        "/api/push/subscribe", json=VALID_SUBSCRIPTION, headers=headers
    ).status_code == 201

    class ExpiredSubscriptionError(Exception):
        response = SimpleNamespace(status_code=410)

    def expired(*_args):
        raise ExpiredSubscriptionError()

    monkeypatch.setattr(push, "_send_web_push", expired)
    asyncio.run(
        push.send_wicket_pushes("demo", {"dismissedBatter": "Aarav Mehta"})
    )
    with SessionLocal() as db:
        assert db.query(PushSubscription).count() == 0


def test_vapid_keys_must_be_configured_together():
    from app.config import Settings

    with pytest.raises(ValueError, match="must be configured together"):
        Settings(VAPID_PUBLIC_KEY="public-only").validate_runtime()
