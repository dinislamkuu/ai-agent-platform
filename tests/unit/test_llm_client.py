from decimal import Decimal

import httpx
import pytest
import respx
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import Settings
from app.integrations.llm import (
    FakeLLMClient,
    LLMMessage,
    LLMUsage,
    ModelPricing,
    OpenAICompatibleLLMClient,
)
from app.integrations.llm.errors import (
    LLMConfigurationError,
    LLMInvalidResponseError,
    LLMRateLimitedError,
    LLMTimeoutError,
)


class ExampleOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: str = Field(min_length=1)


def make_settings(
    *,
    llm_api_key: str | None = "test-key",
    max_structured_output_repairs: int = 2,
) -> Settings:
    return Settings(
        _env_file=None,
        llm_base_url="https://llm.example.test",
        llm_api_key=llm_api_key,
        llm_model="test-model",
        max_structured_output_repairs=max_structured_output_repairs,
    )


def user_message() -> list[LLMMessage]:
    return [LLMMessage(role="user", content="Верни JSON")]


def completion(
    content: str,
    *,
    prompt_tokens: int = 1,
    completion_tokens: int = 1,
) -> dict[str, object]:
    return {
        "id": "chatcmpl-test",
        "choices": [{"message": {"content": content}}],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        },
    }


@respx.mock
async def test_structured_completion_success() -> None:
    route = respx.post("https://llm.example.test/v1/chat/completions").mock(
        return_value=httpx.Response(200, json=completion('{"answer":"ok"}'))
    )
    client = OpenAICompatibleLLMClient(make_settings())

    result = await client.complete_structured(
        messages=user_message(),
        response_model=ExampleOutput,
    )
    await client.aclose()

    assert route.called
    assert result.output.answer == "ok"
    assert result.usage.total_tokens == 2
    assert result.repair_attempts == 0
    request_json = route.calls[0].request.content.decode()
    assert "test-key" not in request_json
    assert "json_schema" in request_json


@respx.mock
async def test_invalid_json_is_repaired_once() -> None:
    route = respx.post("https://llm.example.test/v1/chat/completions").mock(
        side_effect=[
            httpx.Response(200, json=completion("not-json", prompt_tokens=2, completion_tokens=1)),
            httpx.Response(
                200,
                json=completion('{"answer":"fixed"}', prompt_tokens=3, completion_tokens=2),
            ),
        ]
    )
    client = OpenAICompatibleLLMClient(make_settings())

    result = await client.complete_structured(
        messages=user_message(),
        response_model=ExampleOutput,
    )
    await client.aclose()

    assert route.call_count == 2
    assert result.output.answer == "fixed"
    assert result.repair_attempts == 1
    assert result.usage.prompt_tokens == 5
    assert result.usage.completion_tokens == 3


@respx.mock
async def test_invalid_json_fails_after_repair_budget() -> None:
    respx.post("https://llm.example.test/v1/chat/completions").mock(
        return_value=httpx.Response(200, json=completion("not-json"))
    )
    client = OpenAICompatibleLLMClient(make_settings(max_structured_output_repairs=0))

    with pytest.raises(LLMInvalidResponseError):
        await client.complete_structured(messages=user_message(), response_model=ExampleOutput)
    await client.aclose()


@respx.mock
async def test_rate_limit_error_keeps_retry_after() -> None:
    respx.post("https://llm.example.test/v1/chat/completions").mock(
        return_value=httpx.Response(429, headers={"Retry-After": "7"})
    )
    client = OpenAICompatibleLLMClient(make_settings())

    with pytest.raises(LLMRateLimitedError) as exc_info:
        await client.complete_structured(messages=user_message(), response_model=ExampleOutput)
    await client.aclose()

    assert exc_info.value.retry_after_seconds == 7
    assert exc_info.value.retryable is True


async def test_timeout_error_is_typed() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    transport = httpx.MockTransport(handler)
    http_client = httpx.AsyncClient(base_url="https://llm.example.test", transport=transport)
    client = OpenAICompatibleLLMClient(make_settings(), http_client=http_client)

    with pytest.raises(LLMTimeoutError):
        await client.complete_structured(messages=user_message(), response_model=ExampleOutput)
    await http_client.aclose()


async def test_missing_api_key_is_configuration_error() -> None:
    with pytest.raises(LLMConfigurationError):
        OpenAICompatibleLLMClient(make_settings(llm_api_key=None))


async def test_fake_client_returns_typed_output() -> None:
    client = FakeLLMClient([ExampleOutput(answer="fake")])

    result = await client.complete_structured(
        messages=user_message(),
        response_model=ExampleOutput,
    )

    assert result.output.answer == "fake"
    assert len(client.calls) == 1


def test_model_pricing_estimates_decimal_cost() -> None:
    pricing = ModelPricing(
        prompt_usd_per_million_tokens=Decimal("1.00"),
        completion_usd_per_million_tokens=Decimal("2.00"),
    )

    cost = pricing.estimate_cost(result_usage := completion_usage(1000, 2000))

    assert result_usage.total_tokens == 3000
    assert cost == Decimal("0.005")


def completion_usage(prompt_tokens: int, completion_tokens: int) -> LLMUsage:
    return LLMUsage(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=prompt_tokens + completion_tokens,
    )
