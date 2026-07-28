"""Schemas for OpenAI-compatible chat completions.

Модели описывают только transport contract и usage accounting. Конкретные
structured outputs агента будут передаваться как Pydantic-модели из узлов.
"""

from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class LLMMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["system", "developer", "user", "assistant"]
    content: str = Field(min_length=1)


class LLMUsage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)


class ModelPricing(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt_usd_per_million_tokens: Decimal = Field(ge=Decimal("0"))
    completion_usd_per_million_tokens: Decimal = Field(ge=Decimal("0"))

    def estimate_cost(self, usage: LLMUsage) -> Decimal:
        prompt_cost = (
            Decimal(usage.prompt_tokens) * self.prompt_usd_per_million_tokens / Decimal("1000000")
        )
        completion_cost = (
            Decimal(usage.completion_tokens)
            * self.completion_usd_per_million_tokens
            / Decimal("1000000")
        )
        return prompt_cost + completion_cost


class StructuredLLMResult[T: BaseModel](BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    output: T
    usage: LLMUsage
    repair_attempts: int
    raw_response_id: str | None = None


class ChatCompletionUsagePayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)


class ChatCompletionMessagePayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    content: str


class ChatCompletionChoicePayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    message: ChatCompletionMessagePayload


class ChatCompletionPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str | None = None
    choices: list[ChatCompletionChoicePayload] = Field(min_length=1)
    usage: ChatCompletionUsagePayload = Field(default_factory=ChatCompletionUsagePayload)


def json_schema_response_format(schema_model: type[BaseModel]) -> dict[str, Any]:
    return {
        "type": "json_schema",
        "json_schema": {
            "name": schema_model.__name__,
            "strict": True,
            "schema": schema_model.model_json_schema(),
        },
    }
