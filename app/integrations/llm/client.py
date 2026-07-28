"""OpenAI-compatible structured-output client.

Клиент работает с `/v1/chat/completions` через `httpx` и возвращает только
валидированную Pydantic-модель. Если provider вернул битый JSON или объект не
соответствует схеме, клиент делает ограниченный repair loop: просит вернуть тот
же результат строго по JSON Schema, не раскрывая system prompt в логах.
"""

import json
from collections.abc import Sequence
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.integrations.llm.errors import (
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMInvalidResponseError,
    LLMProviderError,
    LLMRateLimitedError,
    LLMTimeoutError,
)
from app.integrations.llm.schemas import (
    ChatCompletionPayload,
    LLMMessage,
    LLMUsage,
    StructuredLLMResult,
    json_schema_response_format,
)


class OpenAICompatibleLLMClient:
    def __init__(self, settings: Settings, http_client: httpx.AsyncClient | None = None) -> None:
        if not settings.llm_api_key:
            raise LLMConfigurationError("llm_api_key is required")

        timeout = httpx.Timeout(
            connect=settings.llm_connect_timeout_seconds,
            read=settings.llm_read_timeout_seconds,
            write=settings.llm_write_timeout_seconds,
            pool=settings.llm_pool_timeout_seconds,
        )
        self._settings = settings
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(
            base_url=settings.llm_base_url.rstrip("/"),
            timeout=timeout,
            headers={"Authorization": f"Bearer {settings.llm_api_key}"},
        )

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def complete_structured[T: BaseModel](
        self,
        *,
        messages: Sequence[LLMMessage],
        response_model: type[T],
    ) -> StructuredLLMResult[T]:
        total_usage = LLMUsage()
        repair_attempts = 0
        current_messages = list(messages)
        last_response_id: str | None = None
        last_error: str | None = None

        while repair_attempts <= self._settings.max_structured_output_repairs:
            payload = await self._post_chat_completion(current_messages, response_model)
            last_response_id = payload.id
            total_usage = _merge_usage(total_usage, _usage_from_payload(payload))
            content = payload.choices[0].message.content

            try:
                parsed = _parse_structured_content(content, response_model)
                return StructuredLLMResult(
                    output=parsed,
                    usage=total_usage,
                    repair_attempts=repair_attempts,
                    raw_response_id=last_response_id,
                )
            except LLMInvalidResponseError as exc:
                last_error = str(exc)
                repair_attempts += 1
                if repair_attempts > self._settings.max_structured_output_repairs:
                    break
                current_messages = [
                    *current_messages,
                    LLMMessage(role="assistant", content=content or "{}"),
                    LLMMessage(
                        role="user",
                        content=(
                            "Верни только валидный JSON, который соответствует "
                            "переданной JSON Schema. "
                            "Не добавляй markdown, пояснения или дополнительные поля."
                        ),
                    ),
                ]

        raise LLMInvalidResponseError(last_error or "provider returned invalid structured output")

    async def _post_chat_completion(
        self,
        messages: Sequence[LLMMessage],
        response_model: type[BaseModel],
    ) -> ChatCompletionPayload:
        body: dict[str, Any] = {
            "model": self._settings.llm_model,
            "messages": [message.model_dump() for message in messages],
            "response_format": json_schema_response_format(response_model),
        }
        try:
            response = await self._client.post("/v1/chat/completions", json=body)
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError("provider request timed out") from exc
        except httpx.TransportError as exc:
            raise LLMProviderError("provider transport error") from exc

        if response.status_code in {401, 403}:
            raise LLMAuthenticationError("provider rejected credentials")
        if response.status_code == 429:
            raise LLMRateLimitedError(_parse_retry_after(response.headers.get("Retry-After")))
        if 500 <= response.status_code <= 599:
            raise LLMProviderError("provider returned server error")
        if response.status_code >= 400:
            raise LLMInvalidResponseError("provider returned client error")

        try:
            return ChatCompletionPayload.model_validate(response.json())
        except (ValueError, ValidationError) as exc:
            raise LLMInvalidResponseError("provider returned invalid completion envelope") from exc


class FakeLLMClient:
    """Deterministic fake for tests and early graph integration.

    Fake принимает уже готовые Pydantic outputs. Это не mock transport: он
    проверяет тот же публичный contract, что и real client после HTTP boundary.
    """

    def __init__(self, outputs: Sequence[BaseModel]) -> None:
        self._outputs = list(outputs)
        self.calls: list[list[LLMMessage]] = []

    async def complete_structured[T: BaseModel](
        self,
        *,
        messages: Sequence[LLMMessage],
        response_model: type[T],
    ) -> StructuredLLMResult[T]:
        self.calls.append(list(messages))
        if not self._outputs:
            raise LLMInvalidResponseError("fake client has no outputs left")
        output = self._outputs.pop(0)
        if not isinstance(output, response_model):
            raise LLMInvalidResponseError("fake output does not match requested model")
        return StructuredLLMResult(
            output=output,
            usage=LLMUsage(),
            repair_attempts=0,
            raw_response_id="fake",
        )


def _parse_structured_content[T: BaseModel](content: str, response_model: type[T]) -> T:
    try:
        decoded = json.loads(content)
    except json.JSONDecodeError as exc:
        raise LLMInvalidResponseError("completion content is not valid JSON") from exc
    try:
        return response_model.model_validate(decoded)
    except ValidationError as exc:
        raise LLMInvalidResponseError("completion content does not match response model") from exc


def _usage_from_payload(payload: ChatCompletionPayload) -> LLMUsage:
    usage = payload.usage
    return LLMUsage(
        prompt_tokens=usage.prompt_tokens,
        completion_tokens=usage.completion_tokens,
        total_tokens=usage.total_tokens,
    )


def _merge_usage(left: LLMUsage, right: LLMUsage) -> LLMUsage:
    return LLMUsage(
        prompt_tokens=left.prompt_tokens + right.prompt_tokens,
        completion_tokens=left.completion_tokens + right.completion_tokens,
        total_tokens=left.total_tokens + right.total_tokens,
    )


def _parse_retry_after(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        parsed = int(value)
    except ValueError:
        return None
    return parsed if parsed >= 0 else None
