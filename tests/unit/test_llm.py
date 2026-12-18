import httpx
import pytest
from openai import AuthenticationError, BadRequestError, RateLimitError

from src.agent.llm import (
    AuthFailed,
    ContextTooLong,
    LLMError,
    NotConfigured,
    RateLimited,
    _billing,
    complete,
    translate,
)

LITELLM_USAGE = {
    "completion_tokens": 70,
    "prompt_tokens": 2422,
    "total_tokens": 2492,
    "completion_tokens_details": {"audio_tokens": 0, "reasoning_tokens": 0},
    "prompt_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0},
    "cost": 0.0004053,
    "is_byok": False,
}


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


def test_only_whole_token_counts_are_billed():
    assert _billing(LITELLM_USAGE)["usage_details"] == {
        "prompt_tokens": 2422,
        "completion_tokens": 70,
        "total_tokens": 2492,
    }


def test_nested_token_details_never_reach_langfuse():
    details = _billing(LITELLM_USAGE)["usage_details"]
    assert all(isinstance(value, int) for value in details.values())
    assert "completion_tokens_details" not in details
    assert "is_byok" not in details


def test_cost_is_reported_separately_from_tokens():
    assert _billing(LITELLM_USAGE)["cost_details"] == {"total": 0.0004053}


def test_a_free_call_reports_no_cost():
    assert "cost_details" not in _billing({"prompt_tokens": 9, "cost": 0})


def test_usage_the_proxy_never_sent_is_skipped():
    assert _billing({}) == {}
