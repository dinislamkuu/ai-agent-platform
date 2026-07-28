"""Единый envelope для результатов tool execution.

Graph и trace не должны знать внутренние exception details инструмента. Envelope
сохраняет только безопасный код ошибки, признак retryable и краткое сообщение.
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ToolExecutionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    success: bool
    data: dict[str, Any] | None
    error_code: str | None = Field(default=None, max_length=120)
    error_message: str | None = Field(default=None, max_length=500)
    retryable: bool = False
    duration_ms: int = Field(ge=0)
    metadata: dict[str, Any] = Field(default_factory=dict)
