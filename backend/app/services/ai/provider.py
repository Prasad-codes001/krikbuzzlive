from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Optional

import httpx

from app.config import settings

logger = logging.getLogger("krikbuzz.ai.provider")


class LLMError(Exception):
    pass


class LLMUnavailableError(LLMError):
    """No real provider is configured or provider is disabled."""


class LLMRequestError(LLMError):
    """Provider call failed after retries or returned an unusable response."""


def extract_json_object(text: str) -> dict:
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.lower().startswith("json"):
            raw = raw[4:]
        raw = raw.strip()
    start = raw.find("{")
    end = raw.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("No JSON object found in model response")
    candidate = raw[start : end + 1]
    parsed = json.loads(candidate)
    if not isinstance(parsed, dict):
        raise ValueError("Model response JSON was not an object")
    return parsed


class LLMProvider:
    name: str = "base"
    model: str = ""

    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        json_mode: bool = False,
    ) -> str:  # pragma: no cover - interface
        raise NotImplementedError


def _sleep_for_retry(attempt: int, retry_after: Optional[str] = None) -> float:
    if retry_after:
        try:
            return min(5.0, max(0.1, float(retry_after)))
        except ValueError:
            pass
    return min(4.0, 0.5 * (2 ** attempt))


async def _post_json(
    provider_name: str,
    url: str,
    headers: dict,
    body: dict,
    timeout: float,
) -> dict:
    attempts = max(0, settings.LLM_MAX_RETRIES) + 1
    last_error = "unknown error"
    async with httpx.AsyncClient(timeout=timeout) as client:
        for attempt in range(attempts):
            try:
                response = await client.post(url, headers=headers, json=body)
                if response.status_code in (429, 500, 502, 503, 504):
                    last_error = f"HTTP {response.status_code}"
                    if attempt < attempts - 1:
                        delay = _sleep_for_retry(
                            attempt, response.headers.get("retry-after")
                        )
                        await asyncio.sleep(delay)
                        continue
                    raise LLMRequestError(f"{provider_name} request failed: {last_error}")
                if response.status_code >= 400:
                    raise LLMRequestError(
                        f"{provider_name} rejected request (HTTP {response.status_code})"
                    )
                data = response.json()
                if not isinstance(data, dict):
                    raise LLMRequestError(f"{provider_name} returned invalid JSON")
                return data
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = type(exc).__name__
                if attempt < attempts - 1:
                    await asyncio.sleep(_sleep_for_retry(attempt))
                    continue
                raise LLMRequestError(
                    f"{provider_name} request failed: {last_error}"
                ) from exc
            except ValueError as exc:
                raise LLMRequestError(f"{provider_name} returned malformed JSON") from exc
    raise LLMRequestError(f"{provider_name} request failed: {last_error}")


class GroqProvider(LLMProvider):
    name = "groq"

    def __init__(self) -> None:
        self.api_key = settings.groq_key()
        self.model = settings.LLM_MODEL or settings.GROQ_DEFAULT_MODEL
        self.base_url = settings.GROQ_BASE_URL.rstrip("/")

    async def generate(self, system_prompt, user_prompt, *, max_tokens=None, temperature=None, json_mode=False) -> str:
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": settings.LLM_TEMPERATURE if temperature is None else temperature,
            "max_tokens": max_tokens or settings.LLM_MAX_OUTPUT_TOKENS,
        }
        data = await _post_json(
            self.name,
            f"{self.base_url}/chat/completions",
            {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            body,
            settings.LLM_TIMEOUT_SECONDS,
        )
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMRequestError("Groq response missing message content") from exc
        if not isinstance(content, str) or not content.strip():
            raise LLMRequestError("Groq returned empty content")
        return content.strip()


class OpenRouterProvider(LLMProvider):
    name = "openrouter"

    def __init__(self) -> None:
        self.api_key = settings.OPENROUTER_API_KEY
        self.model = settings.LLM_MODEL or settings.OPENROUTER_DEFAULT_MODEL
        self.base_url = settings.OPENROUTER_BASE_URL.rstrip("/")

    async def generate(self, system_prompt, user_prompt, *, max_tokens=None, temperature=None, json_mode=False) -> str:
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": settings.LLM_TEMPERATURE if temperature is None else temperature,
            "max_tokens": max_tokens or settings.LLM_MAX_OUTPUT_TOKENS,
        }
        data = await _post_json(
            self.name,
            f"{self.base_url}/chat/completions",
            {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            body,
            settings.LLM_TIMEOUT_SECONDS,
        )
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMRequestError("OpenRouter response missing message content") from exc
        if not isinstance(content, str) or not content.strip():
            raise LLMRequestError("OpenRouter returned empty content")
        return content.strip()


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self) -> None:
        self.api_key = settings.GEMINI_API_KEY
        self.model = settings.LLM_MODEL or settings.GEMINI_DEFAULT_MODEL
        self.base_url = settings.GEMINI_BASE_URL.rstrip("/")

    async def generate(self, system_prompt, user_prompt, *, max_tokens=None, temperature=None, json_mode=False) -> str:
        body = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": settings.LLM_TEMPERATURE if temperature is None else temperature,
                "maxOutputTokens": max_tokens or settings.LLM_MAX_OUTPUT_TOKENS,
            },
        }
        data = await _post_json(
            self.name,
            f"{self.base_url}/models/{self.model}:generateContent?key={self.api_key}",
            {"Content-Type": "application/json"},
            body,
            settings.LLM_TIMEOUT_SECONDS,
        )
        try:
            if data.get("promptFeedback", {}).get("blockReason"):
                raise LLMRequestError("Gemini blocked the prompt")
            parts = data["candidates"][0]["content"]["parts"]
            content = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMRequestError("Gemini response missing content") from exc
        if not content.strip():
            raise LLMRequestError("Gemini returned empty content")
        return content.strip()


_override_provider: Optional[LLMProvider] = None
_cached_provider: Optional[LLMProvider] = None


def set_provider_override(provider: Optional[LLMProvider]) -> None:
    global _override_provider, _cached_provider
    _override_provider = provider
    _cached_provider = None


def reset_provider_cache() -> None:
    global _cached_provider
    _cached_provider = None


def create_provider() -> LLMProvider:
    provider = (settings.LLM_PROVIDER or "auto").strip().lower()
    if provider == "none":
        raise LLMUnavailableError("LLM provider is disabled (LLM_PROVIDER=none)")
    if provider == "auto":
        if settings.groq_key():
            return GroqProvider()
        if settings.GEMINI_API_KEY:
            return GeminiProvider()
        if settings.OPENROUTER_API_KEY:
            return OpenRouterProvider()
        raise LLMUnavailableError("No LLM API key configured")
    if provider == "groq":
        if not settings.groq_key():
            raise LLMUnavailableError("GROQ_API_KEY is not configured")
        return GroqProvider()
    if provider == "gemini":
        if not settings.GEMINI_API_KEY:
            raise LLMUnavailableError("GEMINI_API_KEY is not configured")
        return GeminiProvider()
    if provider == "openrouter":
        if not settings.OPENROUTER_API_KEY:
            raise LLMUnavailableError("OPENROUTER_API_KEY is not configured")
        return OpenRouterProvider()
    raise LLMUnavailableError(f"Unsupported LLM_PROVIDER '{provider}'")


def get_provider() -> LLMProvider:
    global _cached_provider
    if _override_provider is not None:
        return _override_provider
    if _cached_provider is None:
        _cached_provider = create_provider()
    return _cached_provider
