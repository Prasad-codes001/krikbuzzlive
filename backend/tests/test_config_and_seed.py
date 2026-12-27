from __future__ import annotations

import pytest

from app.config import Settings, settings
from app.database import SessionLocal
from app.models import User
from app.seed import ensure_seed_data


def test_runtime_validation_for_production_and_demo():
    Settings(
        APP_ENV="production",
        SECRET_KEY="x" * 40,
        DEMO_ADMIN_ENABLED=False,
        ADMIN_EMAILS="ops@example.com",
        ADMIN_PASSWORD="strong-password",
        AI_MODERATION_ENABLED=True,
    ).validate_runtime()

    with pytest.raises(ValueError, match="DEMO_ADMIN_ENABLED"):
        Settings(
            APP_ENV="production",
            SECRET_KEY="x" * 40,
            DEMO_ADMIN_ENABLED=True,
            DEMO_ADMIN_EMAIL="demo-admin@krikbuzz.local",
            DEMO_ADMIN_PASSWORD="KrikbuzzDemo@2026",
            ADMIN_EMAILS="",
            ADMIN_PASSWORD="",
            AI_MODERATION_ENABLED=True,
        ).validate_runtime()

    with pytest.raises(ValueError, match="SECRET_KEY"):
        Settings(
            APP_ENV="production",
            SECRET_KEY="short",
            DEMO_ADMIN_ENABLED=False,
            ADMIN_EMAILS="",
            ADMIN_PASSWORD="",
            AI_MODERATION_ENABLED=True,
        ).validate_runtime()

    with pytest.raises(ValueError, match="AI_MODERATION_LOCAL_FALLBACK"):
        Settings(
            APP_ENV="production",
            SECRET_KEY="x" * 40,
            DEMO_ADMIN_ENABLED=False,
            AI_MODERATION_LOCAL_FALLBACK=True,
            ADMIN_EMAILS="",
            ADMIN_PASSWORD="",
            AI_MODERATION_ENABLED=True,
        ).validate_runtime()

    with pytest.raises(ValueError, match="AI_MODERATION_ENABLED"):
        Settings(
            APP_ENV="production",
            SECRET_KEY="x" * 40,
            DEMO_ADMIN_ENABLED=False,
            AI_MODERATION_ENABLED=False,
            AI_MODERATION_LOCAL_FALLBACK=False,
            ADMIN_EMAILS="",
            ADMIN_PASSWORD="",
        ).validate_runtime()

    with pytest.raises(ValueError, match="SECRET_KEY"):
        Settings(
            APP_ENV="production",
            SECRET_KEY="dev-secret-change-me-in-production",
            DEMO_ADMIN_ENABLED=False,
            ADMIN_EMAILS="",
            ADMIN_PASSWORD="",
            AI_MODERATION_ENABLED=True,
        ).validate_runtime()

    with pytest.raises(ValueError, match="DEMO_ADMIN_PASSWORD"):
        Settings(
            APP_ENV="development",
            DEMO_ADMIN_ENABLED=True,
            DEMO_ADMIN_EMAIL="demo-admin@krikbuzz.local",
            DEMO_ADMIN_PASSWORD="short",
            ADMIN_EMAILS="",
            ADMIN_PASSWORD="",
        ).validate_runtime()

    with pytest.raises(ValueError, match="ADMIN_PASSWORD"):
        Settings(
            APP_ENV="test",
            DEMO_ADMIN_ENABLED=False,
            ADMIN_EMAILS="ops@example.com",
            ADMIN_PASSWORD="",
        ).validate_runtime()

    with pytest.raises(ValueError, match="APP_ENV"):
        Settings(APP_ENV="staging").validate_runtime()


def test_normalized_database_url_handles_render_postgres_schemes():
    assert (
        Settings(DATABASE_URL="postgres://u:p@host:5432/db").normalized_database_url
        == "postgresql+psycopg2://u:p@host:5432/db"
    )
    assert (
        Settings(DATABASE_URL="postgresql://u:p@host:5432/db").normalized_database_url
        == "postgresql+psycopg2://u:p@host:5432/db"
    )
    assert (
        Settings(DATABASE_URL="sqlite:///./krikbuzz.db").normalized_database_url
        == "sqlite:///./krikbuzz.db"
    )


def test_demo_admin_provisioning_is_explicit_idempotent_and_non_destructive(client, monkeypatch):
    monkeypatch.setattr(settings, "APP_ENV", "development")
    monkeypatch.setattr(settings, "ADMIN_EMAILS", "")
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", "")
    monkeypatch.setattr(settings, "DEMO_ADMIN_ENABLED", True)
    monkeypatch.setattr(settings, "DEMO_ADMIN_EMAIL", "judge-demo@krikbuzz.local")
    monkeypatch.setattr(settings, "DEMO_ADMIN_PASSWORD", "KrikbuzzDemo@2026")

    ensure_seed_data()
    first_login = client.post(
        "/api/auth/login",
        json={"email": "judge-demo@krikbuzz.local", "password": "KrikbuzzDemo@2026"},
    )
    assert first_login.status_code == 200, first_login.text
    assert first_login.json()["user"]["role"] == "admin"

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == "judge-demo@krikbuzz.local").first()
        user.role = "fan"
        db.commit()
    finally:
        db.close()

    ensure_seed_data()
    second_login = client.post(
        "/api/auth/login",
        json={"email": "judge-demo@krikbuzz.local", "password": "KrikbuzzDemo@2026"},
    )
    assert second_login.status_code == 200
    assert second_login.json()["user"]["role"] == "fan"


def test_production_seed_refuses_demo_admin(client, monkeypatch):
    monkeypatch.setattr(settings, "APP_ENV", "production")
    monkeypatch.setattr(settings, "SECRET_KEY", "x" * 40)
    monkeypatch.setattr(settings, "DEMO_ADMIN_ENABLED", True)
    monkeypatch.setattr(settings, "AI_MODERATION_ENABLED", True)
    monkeypatch.setattr(settings, "DEMO_ADMIN_EMAIL", "judge-demo@krikbuzz.local")
    monkeypatch.setattr(settings, "DEMO_ADMIN_PASSWORD", "KrikbuzzDemo@2026")

    with pytest.raises(ValueError, match="DEMO_ADMIN_ENABLED"):
        ensure_seed_data()

    db = SessionLocal()
    try:
        assert db.query(User).filter(User.email == "judge-demo@krikbuzz.local").first() is None
    finally:
        db.close()
