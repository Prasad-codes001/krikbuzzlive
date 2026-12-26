r"""Opt-in live connectivity checks for real LLM providers.

Normal test runs skip these. Once valid credentials are configured in
backend/.env (or the environment), run:

    $env:RUN_LIVE_AI_TESTS="1"
    .\.venv\Scripts\python.exe -m pytest tests/test_live_providers.py -q

Only providers that have a key configured are exercised; missing keys skip.
No API key is printed or asserted in failure output.
"""
from __future__ import annotations

import asyncio
import os

import pytest

from app.config import settings
from app.services.ai.provider import (
    GeminiProvider,
    GroqProvider,
    OpenRouterProvider,
)

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_LIVE_AI_TESTS") != "1",
    reason="Set RUN_LIVE_AI_TESTS=1 to run live LLM provider connectivity checks",
)


def _provider_for(name: str):
    if name == "groq":
        if not settings.groq_key():
            pytest.skip("GROQ_API_KEY / GROK_API_KEY is not configured")
        return GroqProvider()
    if name == "gemini":
        if not settings.GEMINI_API_KEY:
            pytest.skip("GEMINI_API_KEY is not configured")
        return GeminiProvider()
    if name == "openrouter":
        if not settings.OPENROUTER_API_KEY:
            pytest.skip("OPENROUTER_API_KEY is not configured")
        return OpenRouterProvider()
    raise AssertionError(name)


@pytest.mark.parametrize("provider_name", ["groq", "gemini", "openrouter"])
def test_live_provider_connectivity(provider_name: str):
    provider = _provider_for(provider_name)
    result = asyncio.run(
        provider.generate(
            "You are a connectivity probe. Follow the instruction exactly.",
            "Reply with exactly: KRIKBUZZ_OK",
            max_tokens=16,
            temperature=0.0,
        )
    )
    assert isinstance(result, str) and result.strip()
