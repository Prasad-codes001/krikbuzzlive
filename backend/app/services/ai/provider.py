from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
import time
from typing import Dict, Optional

import httpx

from app.config import settings

logger = logging.getLogger("krikbuzz.ai.provider")


class LLMError(Exception):
    pass


class LLMUnavailableError(LLMError):
    """No real provider is configured or provider is disabled."""


class LLMRequestError(LLMError):
    """Provider call failed after retries or returned an unusable response."""


class LLMRateLimitError(LLMRequestError):
    """Provider rejected the request due to rate limiting (HTTP 429)."""

    def __init__(self, message: str, retry_after: float = 0.0) -> None:
        super().__init__(message)
        self.retry_after = retry_after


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
        max_retries: Optional[int] = None,
    ) -> str:  # pragma: no cover - interface
        raise NotImplementedError


_rate_lock = threading.Lock()
_rate_limited_until: Dict[str, float] = {}
_DURATION_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(ms|s|m|h)", re.IGNORECASE)


def _parse_reset_seconds(raw: Optional[str], default: float) -> float:
    if not raw:
        return default
    try:
        return min(120.0, max(1.0, float(raw)))
    except ValueError:
        pass
    total = 0.0
    for val_str, unit in _DURATION_RE.findall(raw):
        val = float(val_str)
        u = unit.lower()
        if u == "ms":
            total += val / 1000.0
        elif u == "s":
            total += val
        elif u == "m":
            total += val * 60.0
        elif u == "h":
            total += val * 3600.0
    if total <= 0:
        return default
    return min(120.0, max(1.0, total))


def mark_provider_rate_limited(provider_name: str, cooldown_seconds: float) -> None:
    if cooldown_seconds <= 0:
        return
    until = time.monotonic() + min(120.0, max(1.0, cooldown_seconds))
    with _rate_lock:
        prev = _rate_limited_until.get(provider_name, 0.0)
        if until > prev:
            _rate_limited_until[provider_name] = until


def provider_cooldown_remaining(provider_name: str) -> float:
    now = time.monotonic()
    with _rate_lock:
        until = _rate_limited_until.get(provider_name, 0.0)
        if until <= now:
            _rate_limited_until.pop(provider_name, None)
            return 0.0
        return until - now


def is_provider_rate_limited(provider_name: str) -> bool:
    return provider_cooldown_remaining(provider_name) > 0.0


def clear_rate_limits() -> None:
    with _rate_lock:
        _rate_limited_until.clear()


def all_providers_rate_limited(provider: LLMProvider) -> bool:
    if isinstance(provider, AutoFallbackProvider):
        return all(is_provider_rate_limited(c.name) for c in provider._providers)
    return is_provider_rate_limited(provider.name)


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
    *,
    max_retries: Optional[int] = None,
) -> dict:
    retries = settings.LLM_MAX_RETRIES if max_retries is None else max_retries
    attempts = max(0, retries) + 1
    last_error = "unknown error"
    async with httpx.AsyncClient(timeout=timeout) as client:
        for attempt in range(attempts):
            try:
                response = await client.post(url, headers=headers, json=body)
                if response.status_code == 429:
                    cooldown = _parse_reset_seconds(
                        response.headers.get("retry-after")
                        or response.headers.get("x-ratelimit-reset-tokens")
                        or response.headers.get("x-ratelimit-reset-requests"),
                        settings.LLM_RATE_LIMIT_COOLDOWN_SECONDS,
                    )
                    mark_provider_rate_limited(provider_name, cooldown)
                    raise LLMRateLimitError(
                        f"{provider_name} rate limited (HTTP 429, cooldown {cooldown:.1f}s)",
                        retry_after=cooldown,
                    )
                if response.status_code in (500, 502, 503, 504):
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
                remaining = response.headers.get("x-ratelimit-remaining-requests")
                if remaining is not None:
                    try:
                        if int(remaining) <= 0:
                            cooldown = _parse_reset_seconds(
                                response.headers.get("x-ratelimit-reset-requests"),
                                settings.LLM_RATE_LIMIT_COOLDOWN_SECONDS,
                            )
                            mark_provider_rate_limited(provider_name, cooldown)
                    except ValueError:
                        pass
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

    async def generate(self, system_prompt, user_prompt, *, max_tokens=None, temperature=None, json_mode=False, max_retries=None) -> str:
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": settings.LLM_TEMPERATURE if temperature is None else temperature,
            "max_tokens": max_tokens or settings.LLM_MAX_OUTPUT_TOKENS,
        }
        extra = {"max_retries": max_retries} if max_retries is not None else {}
        data = await _post_json(
            self.name,
            f"{self.base_url}/chat/completions",
            {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            body,
            settings.LLM_TIMEOUT_SECONDS,
            **extra,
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

    async def generate(self, system_prompt, user_prompt, *, max_tokens=None, temperature=None, json_mode=False, max_retries=None) -> str:
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": settings.LLM_TEMPERATURE if temperature is None else temperature,
            "max_tokens": max_tokens or settings.LLM_MAX_OUTPUT_TOKENS,
        }
        extra = {"max_retries": max_retries} if max_retries is not None else {}
        data = await _post_json(
            self.name,
            f"{self.base_url}/chat/completions",
            {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            body,
            settings.LLM_TIMEOUT_SECONDS,
            **extra,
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

    async def generate(self, system_prompt, user_prompt, *, max_tokens=None, temperature=None, json_mode=False, max_retries=None) -> str:
        body = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": settings.LLM_TEMPERATURE if temperature is None else temperature,
                "maxOutputTokens": max_tokens or settings.LLM_MAX_OUTPUT_TOKENS,
            },
        }
        extra = {"max_retries": max_retries} if max_retries is not None else {}
        data = await _post_json(
            self.name,
            f"{self.base_url}/models/{self.model}:generateContent?key={self.api_key}",
            {"Content-Type": "application/json"},
            body,
            settings.LLM_TIMEOUT_SECONDS,
            **extra,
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


class AutoFallbackProvider(LLMProvider):
    """Try configured real providers in priority order when LLM_PROVIDER=auto."""

    def __init__(self, providers: list[LLMProvider]) -> None:
        self._providers = providers
        self.name = providers[0].name
        self.model = providers[0].model

    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        json_mode: bool = False,
        max_retries: Optional[int] = None,
    ) -> str:
        last_exc: Optional[LLMError] = None
        skipped_cooldown: Optional[float] = None
        for candidate in self._providers:
            remaining = provider_cooldown_remaining(candidate.name)
            if remaining > 0:
                if skipped_cooldown is None or remaining < skipped_cooldown:
                    skipped_cooldown = remaining
                continue
            try:
                result = await candidate.generate(
                    system_prompt,
                    user_prompt,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    json_mode=json_mode,
                    max_retries=max_retries,
                )
                self.name = candidate.name
                self.model = candidate.model
                return result
            except LLMError as exc:
                last_exc = exc
                logger.warning(
                    "LLM provider %s failed (%s); trying next configured provider",
                    candidate.name,
                    str(exc)[:160],
                )
        if last_exc is not None:
            raise last_exc
        wait_s = skipped_cooldown or settings.LLM_RATE_LIMIT_COOLDOWN_SECONDS
        raise LLMRateLimitError(
            f"All configured LLM providers are cooling down from rate limits ({wait_s:.1f}s)",
            retry_after=wait_s,
        )


_override_provider: Optional[LLMProvider] = None
_cached_provider: Optional[LLMProvider] = None


def set_provider_override(provider: Optional[LLMProvider]) -> None:
    global _override_provider, _cached_provider
    _override_provider = provider
    _cached_provider = None
    clear_rate_limits()


def reset_provider_cache() -> None:
    global _cached_provider
    _cached_provider = None
    clear_rate_limits()


def create_provider() -> LLMProvider:
    provider = (settings.LLM_PROVIDER or "auto").strip().lower()
    if provider == "none":
        raise LLMUnavailableError("LLM provider is disabled (LLM_PROVIDER=none)")
    if provider == "auto":
        candidates: list[LLMProvider] = []
        if settings.groq_key():
            candidates.append(GroqProvider())
        if settings.GEMINI_API_KEY:
            candidates.append(GeminiProvider())
        if settings.OPENROUTER_API_KEY:
            candidates.append(OpenRouterProvider())
        if not candidates:
            raise LLMUnavailableError("No LLM API key configured")
        return candidates[0] if len(candidates) == 1 else AutoFallbackProvider(candidates)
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
