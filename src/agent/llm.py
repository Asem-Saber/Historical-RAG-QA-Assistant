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

from src.core import tracing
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


_TOKEN_KEYS = ("prompt_tokens", "completion_tokens", "total_tokens")


def _billing(usage: dict[str, Any]) -> dict[str, Any]:
    tokens = {
        key: int(usage[key])
        for key in _TOKEN_KEYS
        if isinstance(usage.get(key), (int, float))
    }
    fields: dict[str, Any] = {"usage_details": tokens} if tokens else {}
    if usage.get("cost"):
        fields["cost_details"] = {"total": float(usage["cost"])}
    return fields


async def complete(
    messages: list[dict[str, Any]],
    model: str = LLM_MODEL,
    temperature: float = LLM_TEMPERATURE,
    max_tokens: int = LLM_MAX_TOKENS,
) -> Completion:
    with tracing.span("completion", as_type="generation") as gen:
        tracing.record(
            gen,
            input=messages,
            model=model,
            model_parameters={"temperature": temperature, "max_tokens": max_tokens},
        )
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
            tracing.record(gen, level="ERROR", status_message=str(exc))
            raise translate(exc) from exc

        if not response.choices:
            raise LLMError("the model returned no choices")

        text = (response.choices[0].message.content or "").strip()
        if not text:
            raise LLMError("the model returned an empty message")

        usage = _usage_of(response, raw.headers)
        served = raw.headers.get("x-litellm-model-name") or response.model or model
        tracing.record(gen, output=text, model=served, **_billing(usage))

        return Completion(text=text, model=served, usage=usage)


async def stream(
    messages: list[dict[str, Any]],
    model: str = LLM_MODEL,
    temperature: float = LLM_TEMPERATURE,
    max_tokens: int = LLM_MAX_TOKENS,
    info: dict[str, Any] | None = None,
    trace_context: dict[str, str] | None = None,
) -> AsyncIterator[str]:
    gen = tracing.open_span(
        "completion", as_type="generation", trace_context=trace_context
    )
    tracing.record(
        gen,
        input=messages,
        model=model,
        model_parameters={"temperature": temperature, "max_tokens": max_tokens},
    )

    parts: list[str] = []
    usage: dict[str, Any] = {}
    try:
        raw = await client().chat.completions.with_raw_response.create(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=True,
            stream_options={"include_usage": True},
        )
        served = raw.headers.get("x-litellm-model-name") or model
        if info is not None:
            info["model"] = served

        async for chunk in raw.parse():
            if chunk.usage:
                usage = chunk.usage.model_dump(exclude_none=True)
                if info is not None:
                    info["usage"] = usage
            if not chunk.choices:
                continue
            piece = chunk.choices[0].delta.content
            if piece:
                parts.append(piece)
                yield piece

        tracing.record(gen, output="".join(parts), model=served, **_billing(usage))
    except LLMError:
        raise
    except OpenAIError as exc:
        tracing.record(
            gen, output="".join(parts), level="ERROR", status_message=str(exc)
        )
        raise translate(exc) from exc
    finally:
        tracing.end(gen)
