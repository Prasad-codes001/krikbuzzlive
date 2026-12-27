from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Test environment MUST be configured before importing app/main/settings.
# ---------------------------------------------------------------------------
_TMP_DIR = Path(tempfile.mkdtemp(prefix="krikbuzz_tests_"))
_DB_PATH = _TMP_DIR / "test.db"

os.environ.update(
    {
        "DATABASE_URL": f"sqlite:///{_DB_PATH.as_posix()}",
        "APP_ENV": "test",
        "AUTO_CREATE_TABLES": "true",
        "SIMULATOR_ENABLED": "false",
        "SIMULATOR_AUTO_RESTART": "false",
        "LLM_PROVIDER": "none",
        "LLM_MAX_RETRIES": "1",
        "LLM_TIMEOUT_SECONDS": "2",
        "GROQ_API_KEY": "",
        "GROK_API_KEY": "",
        "GEMINI_API_KEY": "",
        "OPENROUTER_API_KEY": "",
        "AI_COMMENTARY_ENABLED": "false",
        "AI_COMMENTARY_REQUIRE_VIEWERS": "false",
        "AI_COMMENTARY_MIN_INTERVAL_SECONDS": "0",
        "AI_COMMENTARY_KEY_EVENTS_ONLY": "false",
        "AI_MODERATION_ENABLED": "false",
        "AI_MODERATION_LOCAL_FALLBACK": "false",
        "AI_SUMMARY_ENABLED": "false",
        "AI_ASK_ENABLED": "true",
        "REDIS_URL": "",
        "ADMIN_EMAILS": "admin@krikbuzz.com",
        "ADMIN_PASSWORD": "Admin@12345",
        "DEMO_ADMIN_ENABLED": "false",
        "DEMO_ADMIN_EMAIL": "demo-admin@krikbuzz.local",
        "DEMO_ADMIN_PASSWORD": "",
        "SECRET_KEY": "test-secret-key-not-for-production",
        "CHAT_RATE_LIMIT_MESSAGES": "5",
        "CHAT_RATE_WINDOW_SECONDS": "10",
        "ALLOWED_ORIGINS": "http://localhost:3000,http://127.0.0.1:3000",
    }
)

from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app.seed import ensure_seed_data  # noqa: E402
from app.services.ai.provider import set_provider_override  # noqa: E402
from main import app  # noqa: E402


@pytest.fixture()
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    ensure_seed_data()
    set_provider_override(None)
    with TestClient(app) as test_client:
        yield test_client
    set_provider_override(None)


@pytest.fixture(scope="session", autouse=True)
def _cleanup_tmp():
    yield
    shutil.rmtree(_TMP_DIR, ignore_errors=True)


def signup(client: TestClient, name: str, email: str, password: str = "secret123") -> dict:
    response = client.post(
        "/api/auth/signup",
        json={"name": name, "email": email, "password": password},
    )
    assert response.status_code == 201, response.text
    return response.json()


def admin_headers(client: TestClient) -> dict:
    response = client.post(
        "/api/auth/login",
        json={"email": "admin@krikbuzz.com", "password": "Admin@12345"},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def fan_headers(client: TestClient, name: str = "Fan", email: str = "fan@example.com") -> dict:
    data = signup(client, name, email)
    return {"Authorization": f"Bearer {data['token']}"}
