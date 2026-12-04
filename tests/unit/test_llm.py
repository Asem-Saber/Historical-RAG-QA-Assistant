import httpx
import pytest
from openai import AuthenticationError, BadRequestError, RateLimitError

from src.agent.llm import (
    AuthFailed,
    ContextTooLong,
    LLMError,
    NotConfigured,
    RateLimited,
    complete,
    translate,
)


def api_error(cls, message: str):
    request = httpx.Request("POST", "http://proxy/v1/chat/completions")
    response = httpx.Response(400, request=request, json={"error": {"message": message}})
    return cls(message, response=response, body=None)


async def test_missing_api_key_raises():
    with pytest.raises(NotConfigured, match="LITELLM_MASTER_KEY"):
        await complete([{"role": "user", "content": "hi"}])


def test_rate_limit_is_translated():
    assert isinstance(translate(api_error(RateLimitError, "slow down")), RateLimited)


def test_auth_failure_is_translated():
    assert isinstance(translate(api_error(AuthenticationError, "bad key")), AuthFailed)


def test_context_overflow_is_translated():
    error = api_error(BadRequestError, "maximum context length is 8192 tokens")
    assert isinstance(translate(error), ContextTooLong)


def test_other_bad_requests_stay_generic():
    error = api_error(BadRequestError, "unsupported parameter")
    assert type(translate(error)) is LLMError
