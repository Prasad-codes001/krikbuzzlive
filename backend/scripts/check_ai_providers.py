r"""Safe CLI connectivity check for configured LLM providers.

Usage (from backend/):
    .\.venv\Scripts\python.exe scripts\check_ai_providers.py
    .\.venv\Scripts\python.exe scripts\check_ai_providers.py groq gemini

Never prints API keys. Reports HTTP-level failures returned by providers.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import settings  # noqa: E402
from app.services.ai.provider import (  # noqa: E402
    GeminiProvider,
    GroqProvider,
    LLMError,
    OpenRouterProvider,
)


def _build(name: str):
    if name == "groq":
        if not settings.groq_key():
            print("groq: SKIP (no GROQ_API_KEY/GROK_API_KEY configured)")
            return None
        return GroqProvider()
    if name == "gemini":
        if not settings.GEMINI_API_KEY:
            print("gemini: SKIP (no GEMINI_API_KEY configured)")
            return None
        return GeminiProvider()
    if name == "openrouter":
        if not settings.OPENROUTER_API_KEY:
            print("openrouter: SKIP (no OPENROUTER_API_KEY configured)")
            return None
        return OpenRouterProvider()
    print(f"{name}: SKIP (unknown provider)")
    return None


async def _check(name: str) -> bool:
    provider = _build(name)
    if provider is None:
        return True
    print(f"{name}: testing model={provider.model} base_url={provider.base_url}")
    try:
        result = await provider.generate(
            "You are a connectivity probe. Follow the instruction exactly.",
            "Reply with exactly: KRIKBUZZ_OK",
            max_tokens=16,
            temperature=0.0,
        )
    except LLMError as exc:
        print(f"{name}: FAIL -> {type(exc).__name__}: {exc}")
        return False
    except Exception as exc:  # noqa: BLE001
        print(f"{name}: FAIL -> {type(exc).__name__}")
        return False
    print(f"{name}: OK -> {result[:40]!r}")
    return True


async def main(names: list[str]) -> int:
    results = [await _check(name) for name in names]
    return 0 if all(results) else 1


if __name__ == "__main__":
    selected = [a.lower() for a in sys.argv[1:]] or ["groq", "gemini", "openrouter"]
    raise SystemExit(asyncio.run(main(selected)))
