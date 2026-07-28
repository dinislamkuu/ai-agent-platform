"""Typed database tool for aggregate usage statistics.

Инструмент не принимает SQL и не возвращает сырые строки. Он строит фиксированные
SQLAlchemy-запросы по заранее заданному диапазону дат, поэтому пользовательский
ввод может влиять только на параметры фильтра.
"""

from collections import defaultdict
from datetime import date, datetime, time
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, model_validator
from sqlalchemy import func, select
from sqlalchemy.sql.elements import ColumnElement

from app.agent.enums import AgentRunStatus
from app.db.models.agent_run import AgentRun, AgentToolCall
from app.tools.base import BaseTool, ToolExecutionContext, ToolPolicyError


class UsageStatisticsArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date_from: date
    date_to: date
    group_by: Literal["day"] = "day"

    @model_validator(mode="after")
    def validate_date_range(self) -> "UsageStatisticsArguments":
        if self.date_to < self.date_from:
            raise ValueError("date_to must not be earlier than date_from")
        if (self.date_to - self.date_from).days > 90:
            raise ValueError("date range must not exceed 90 days")
        return self


class DailyUsage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    day: date
    total_runs: int
    successful_runs: int
    failed_runs: int
    cancelled_runs: int
    total_tool_calls: int
    total_prompt_tokens: int
    total_completion_tokens: int


class UsageStatisticsResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date_from: date
    date_to: date
    total_runs: int
    successful_runs: int
    failed_runs: int
    cancelled_runs: int
    total_tool_calls: int
    total_prompt_tokens: int
    total_completion_tokens: int
    daily: list[DailyUsage]


class UsageStatisticsTool(BaseTool[UsageStatisticsArguments, UsageStatisticsResult]):
    name = "usage_statistics"
    version = "1"
    description = "Returns aggregate agent run and tool-call usage grouped by day."
    args_model = UsageStatisticsArguments
    result_model = UsageStatisticsResult
    timeout_seconds = 3.0
    cost_units = 1

    async def execute(
        self,
        arguments: UsageStatisticsArguments,
        context: ToolExecutionContext,
    ) -> UsageStatisticsResult:
        if context.db_session is None:
            raise UsageStatisticsPolicyError("database session is required")

        start_at = datetime.combine(arguments.date_from, time.min)
        end_at = datetime.combine(arguments.date_to, time.max)
        session = context.db_session

        run_rows = await session.execute(
            select(
                func.date(AgentRun.created_at).label("day"),
                func.count(AgentRun.id).label("total_runs"),
                func.sum(_status_case(AgentRun.status, AgentRunStatus.SUCCEEDED.value)).label(
                    "successful_runs"
                ),
                func.sum(_status_case(AgentRun.status, AgentRunStatus.FAILED.value)).label(
                    "failed_runs"
                ),
                func.sum(_status_case(AgentRun.status, AgentRunStatus.CANCELLED.value)).label(
                    "cancelled_runs"
                ),
                func.coalesce(func.sum(AgentRun.used_prompt_tokens), 0).label("prompt_tokens"),
                func.coalesce(func.sum(AgentRun.used_completion_tokens), 0).label(
                    "completion_tokens"
                ),
            )
            .where(AgentRun.created_at >= start_at, AgentRun.created_at <= end_at)
            .group_by(func.date(AgentRun.created_at))
            .order_by(func.date(AgentRun.created_at))
            .limit(91)
        )
        tool_rows = await session.execute(
            select(
                func.date(AgentToolCall.created_at).label("day"),
                func.count(AgentToolCall.id).label("tool_calls"),
            )
            .where(AgentToolCall.created_at >= start_at, AgentToolCall.created_at <= end_at)
            .group_by(func.date(AgentToolCall.created_at))
            .limit(91)
        )

        tool_calls_by_day = {_coerce_day(row.day): int(row.tool_calls or 0) for row in tool_rows}
        daily = []
        totals: defaultdict[str, int] = defaultdict(int)
        for row in run_rows:
            day = _coerce_day(row.day)
            item = DailyUsage(
                day=day,
                total_runs=int(row.total_runs or 0),
                successful_runs=int(row.successful_runs or 0),
                failed_runs=int(row.failed_runs or 0),
                cancelled_runs=int(row.cancelled_runs or 0),
                total_tool_calls=tool_calls_by_day.get(day, 0),
                total_prompt_tokens=int(row.prompt_tokens or 0),
                total_completion_tokens=int(row.completion_tokens or 0),
            )
            daily.append(item)
            for field in (
                "total_runs",
                "successful_runs",
                "failed_runs",
                "cancelled_runs",
                "total_tool_calls",
                "total_prompt_tokens",
                "total_completion_tokens",
            ):
                totals[field] += int(getattr(item, field))

        return UsageStatisticsResult(
            date_from=arguments.date_from,
            date_to=arguments.date_to,
            total_runs=totals["total_runs"],
            successful_runs=totals["successful_runs"],
            failed_runs=totals["failed_runs"],
            cancelled_runs=totals["cancelled_runs"],
            total_tool_calls=totals["total_tool_calls"],
            total_prompt_tokens=totals["total_prompt_tokens"],
            total_completion_tokens=totals["total_completion_tokens"],
            daily=daily,
        )


class UsageStatisticsPolicyError(ToolPolicyError):
    code = "usage_statistics_policy_violation"


def _status_case(column: Any, value: str) -> ColumnElement[int]:
    from sqlalchemy import case

    return cast(ColumnElement[int], case((column == value, 1), else_=0))


def _coerce_day(value: object) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, str):
        return date.fromisoformat(value)
    raise UsageStatisticsPolicyError("database returned an unsupported date value")
