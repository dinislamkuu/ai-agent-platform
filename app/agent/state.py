"""Типизированное состояние agent run.

State machine хранит только данные, нужные для восстановления выполнения и
публичного trace. Скрытые рассуждения модели сюда не попадают: для решений
разрешены только короткие `reasoning_summary` в structured output следующих
этапов.
"""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

from app.agent.enums import AgentMessageRole, AgentRunStatus, ContentTrustLevel, ToolCallStatus

TERMINAL_STATUSES = frozenset(
    {
        AgentRunStatus.SUCCEEDED,
        AgentRunStatus.FAILED,
        AgentRunStatus.CANCELLED,
        AgentRunStatus.STEP_LIMIT_EXCEEDED,
        AgentRunStatus.BUDGET_EXCEEDED,
    }
)


def utc_now() -> datetime:
    return datetime.now(UTC)


class AgentError(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=120)
    message: str = Field(min_length=1, max_length=500)
    retryable: bool = False
    details: dict[str, Any] = Field(default_factory=dict)


class AgentMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: AgentMessageRole
    content: dict[str, Any]
    trust_level: ContentTrustLevel
    created_at: datetime = Field(default_factory=utc_now)


class ToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID = Field(default_factory=uuid4)
    tool_name: str = Field(min_length=1, max_length=120)
    arguments: dict[str, Any]
    status: ToolCallStatus = ToolCallStatus.PENDING
    attempt: int = Field(default=1, ge=1)
    result: dict[str, Any] | None = None
    error_code: str | None = Field(default=None, max_length=120)
    retryable: bool = False
    created_at: datetime = Field(default_factory=utc_now)
    finished_at: datetime | None = None


class AgentState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: UUID
    owner_id: UUID
    user_query: str = Field(min_length=1, max_length=8000)
    plan: list[str] = Field(default_factory=list, max_length=6)
    messages: list[AgentMessage] = Field(default_factory=list)
    tool_calls: list[ToolCall] = Field(default_factory=list)
    current_step: int = Field(default=0, ge=0)
    max_steps: int = Field(default=6, ge=1, le=10)
    used_prompt_tokens: int = Field(default=0, ge=0)
    used_completion_tokens: int = Field(default=0, ge=0)
    estimated_cost_usd: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    max_cost_usd: Decimal | None = Field(default=None, gt=Decimal("0"))
    final_answer: str | None = None
    status: AgentRunStatus = AgentRunStatus.QUEUED
    last_error: AgentError | None = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    @field_validator("plan")
    @classmethod
    def validate_plan_steps(cls, value: list[str]) -> list[str]:
        if any(not step.strip() for step in value):
            raise ValueError("plan steps must not be blank")
        return value

    @field_validator("max_cost_usd")
    @classmethod
    def validate_reasonable_budget(cls, value: Decimal | None) -> Decimal | None:
        if value is not None and value > Decimal("100"):
            raise ValueError("max_cost_usd is too high for a demo agent run")
        return value

    @field_validator("updated_at")
    @classmethod
    def validate_updated_at_not_before_created_at(
        cls,
        value: datetime,
        info: ValidationInfo,
    ) -> datetime:
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        created_at = info.data.get("created_at")
        if isinstance(created_at, datetime) and created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=UTC)
        if isinstance(created_at, datetime) and value < created_at:
            raise ValueError("updated_at must not be earlier than created_at")
        return value

    @model_validator(mode="after")
    def validate_terminal_answer_contract(self) -> "AgentState":
        if self.status == AgentRunStatus.SUCCEEDED and not self.final_answer:
            raise ValueError("final_answer is required for succeeded runs")
        if self.status in TERMINAL_STATUSES and any(
            tool_call.status == ToolCallStatus.RUNNING for tool_call in self.tool_calls
        ):
            raise ValueError("terminal runs cannot contain running tool calls")
        return self

    @property
    def is_terminal(self) -> bool:
        return self.status in TERMINAL_STATUSES
