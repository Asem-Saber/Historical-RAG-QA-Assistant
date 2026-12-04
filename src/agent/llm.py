import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from openai import (
    AsyncOpenAI,
    AuthenticationError,
    BadRequestError,
    OpenAIError,
    RateLimitError,
)

from src.core.config import (
    LLM_API_KEY,
    LLM_BASE_URL,
    LLM_MAX_RETRIES,
    LLM_MAX_TOKENS,
    LLM_MODEL,
    LLM_TEMPERATURE,
    LLM_TIMEOUT,
)

log = logging.getLogger(__name__)


class LLMError(Exception):
    pass


class NotConfigured(LLMError):
    pass


class RateLimited(LLMError):
    pass


class ContextTooLong(LLMError):
    pass


class AuthFailed(LLMError):
    pass


@dataclass(slots=True)
class Completion:
    text: str
    model: str
    usage: dict[str, Any] = field(default_factory=dict)

    @property
    def cost(self) -> float:
        return float(self.usage.get("cost") or 0.0)


@lru_cache(maxsize=2)
def _client(api_key: str) -> AsyncOpenAI:
    return AsyncOpenAI(
        base_url=LLM_BASE_URL,
        api_key=api_key,
        timeout=LLM_TIMEOUT,
        max_retries=max(0, LLM_MAX_RETRIES),
    )


def client() -> AsyncOpenAI:
    if not LLM_API_KEY:
        raise NotConfigured("LITELLM_MASTER_KEY is not set; cannot reach the proxy")
    return _client(LLM_API_KEY)


def translate(exc: Exception) -> LLMError:
    message = f"{type(exc).__name__}: {exc}"
    if isinstance(exc, RateLimitError):
        return RateLimited(message)
    if isinstance(exc, AuthenticationError):
        return AuthFailed(message)
    if isinstance(exc, BadRequestError) and "context" in str(exc).lower():
        return ContextTooLong(message)
    return LLMError(message)


def _usage_of(response: Any, headers: Any) -> dict[str, Any]:
    usage = getattr(response, "usage", None)
    data = usage.model_dump(exclude_none=True) if usage else {}
    cost = headers.get("x-litellm-response-cost")
    if cost is not None:
        data["cost"] = float(cost)
    return data


async def complete(
    messages: list[dict[str, Any]],
    model: str = LLM_MODEL,
    temperature: float = LLM_TEMPERATURE,
    max_tokens: int = LLM_MAX_TOKENS,
) -> Completion:
    try:
        raw = await client().chat.completions.with_raw_response.create(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        response = raw.parse()
    except LLMError:
        raise
    except OpenAIError as exc:
        raise translate(exc) from exc

    if not response.choices:
        raise LLMError("the model returned no choices")

    text = (response.choices[0].message.content or "").strip()
    if not text:
        raise LLMError("the model returned an empty message")

    return Completion(
        text=text,
        model=raw.headers.get("x-litellm-model-name") or response.model or model,
        usage=_usage_of(response, raw.headers),
    )


async def stream(
    messages: list[dict[str, Any]],
    model: str = LLM_MODEL,
    temperature: float = LLM_TEMPERATURE,
    max_tokens: int = LLM_MAX_TOKENS,
    info: dict[str, Any] | None = None,
) -> AsyncIterator[str]:
    try:
        raw = await client().chat.completions.with_raw_response.create(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=True,
            stream_options={"include_usage": True},
        )
        if info is not None:
            info["model"] = raw.headers.get("x-litellm-model-name") or model

        async for chunk in raw.parse():
            if info is not None and chunk.usage:
                info["usage"] = chunk.usage.model_dump(exclude_none=True)
            if not chunk.choices:
                continue
            piece = chunk.choices[0].delta.content
            if piece:
                yield piece
    except LLMError:
        raise
    except OpenAIError as exc:
        raise translate(exc) from exc
