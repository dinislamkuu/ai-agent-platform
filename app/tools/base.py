"""Base interface для allowlisted tools.

Инструменты создаются кодом приложения и не загружаются динамически по запросу
пользователя или модели. Это защищает agent runtime от tool shadowing и
случайного исполнения произвольных модулей.
"""

import asyncio
from abc import ABC, abstractmethod
from time import monotonic
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.embeddings import EmbeddingClient
from app.tools.result import ToolExecutionResult


class ToolExecutionContext(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    run_id: str
    owner_id: str
    db_session: AsyncSession | None = Field(default=None, exclude=True)
    embedding_client: EmbeddingClient | None = Field(default=None, exclude=True)


class BaseTool[ArgsT: BaseModel, ResultT: BaseModel](ABC):
    name: ClassVar[str]
    version: ClassVar[str] = "1"
    description: ClassVar[str]
    args_model: ClassVar[type[ArgsT]]
    result_model: ClassVar[type[ResultT]]
    timeout_seconds: ClassVar[float] = 5.0
    cost_units: ClassVar[int] = 1

    async def run(
        self,
        raw_arguments: dict[str, Any],
        context: ToolExecutionContext,
    ) -> ToolExecutionResult:
        started = monotonic()
        try:
            arguments = self.args_model.model_validate(raw_arguments)
            result = await asyncio.wait_for(
                self.execute(arguments, context),
                timeout=self.timeout_seconds,
            )
        except TimeoutError:
            return self._failure(
                "tool_timeout", "tool execution timed out", started, retryable=True
            )
        except ValidationError as exc:
            return self._failure("invalid_tool_arguments", str(exc), started, retryable=False)
        except ToolExecutionError as exc:
            return self._failure(exc.code, str(exc), started, retryable=exc.retryable)
        except ToolPolicyError as exc:
            return self._failure(exc.code, str(exc), started, retryable=False)
        except Exception:
            return self._failure(
                "internal_tool_error",
                "tool execution failed",
                started,
                retryable=False,
            )

        return ToolExecutionResult(
            success=True,
            data=result.model_dump(mode="json"),
            error_code=None,
            error_message=None,
            retryable=False,
            duration_ms=_duration_ms(started),
            metadata={"tool": self.name, "version": self.version},
        )

    @abstractmethod
    async def execute(self, arguments: ArgsT, context: ToolExecutionContext) -> ResultT:
        """Выполняет инструмент с уже провалидированными аргументами."""

    def _failure(
        self,
        code: str,
        message: str,
        started: float,
        *,
        retryable: bool,
    ) -> ToolExecutionResult:
        return ToolExecutionResult(
            success=False,
            data=None,
            error_code=code,
            error_message=message,
            retryable=retryable,
            duration_ms=_duration_ms(started),
            metadata={"tool": self.name, "version": self.version},
        )


class ToolPolicyError(ValueError):
    code = "policy_violation"


class ToolExecutionError(ValueError):
    def __init__(self, message: str, *, code: str, retryable: bool) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


def _duration_ms(started: float) -> int:
    return max(0, int((monotonic() - started) * 1000))
