from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.agent.enums import AgentRunStatus, ToolCallStatus
from app.db.base import Base
from app.db.models.agent_run import AgentToolCall
from app.db.repositories import AgentRunRepository
from app.tools.base import ToolExecutionContext
from app.tools.usage_statistics import UsageStatisticsTool


async def make_sessionmaker() -> async_sessionmaker[AsyncSession]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


def context(session: AsyncSession | None = None) -> ToolExecutionContext:
    return ToolExecutionContext(run_id=str(uuid4()), owner_id=str(uuid4()), db_session=session)


async def test_usage_statistics_returns_daily_aggregates() -> None:
    maker = await make_sessionmaker()
    owner_id = uuid4()
    day = date(2026, 7, 28)
    created_at = datetime(2026, 7, 28, 10, 0, tzinfo=UTC)

    async with maker() as session:
        repository = AgentRunRepository(session)
        first = await repository.create_run(
            owner_id=owner_id,
            user_query="first",
            max_steps=3,
            max_cost_usd=Decimal("0.10"),
        )
        first.status = AgentRunStatus.SUCCEEDED.value
        first.final_answer = {"summary": "ok"}
        first.used_prompt_tokens = 10
        first.used_completion_tokens = 4
        first.created_at = created_at

        second = await repository.create_run(
            owner_id=owner_id,
            user_query="second",
            max_steps=3,
            max_cost_usd=None,
        )
        second.status = AgentRunStatus.FAILED.value
        second.used_prompt_tokens = 2
        second.used_completion_tokens = 1
        second.created_at = created_at

        session.add(
            AgentToolCall(
                run_id=first.id,
                step=1,
                tool_name="calculator",
                arguments={"expression": "2+2"},
                status=ToolCallStatus.SUCCEEDED.value,
                attempt=1,
                retryable=False,
                idempotency_key="run-1-tool-1",
                created_at=created_at,
            )
        )
        await session.commit()

    async with maker() as session:
        result = await UsageStatisticsTool().run(
            {"date_from": day.isoformat(), "date_to": day.isoformat()},
            context(session),
        )

    assert result.success is True
    assert result.data is not None
    assert result.data["total_runs"] == 2
    assert result.data["successful_runs"] == 1
    assert result.data["failed_runs"] == 1
    assert result.data["total_tool_calls"] == 1
    assert result.data["total_prompt_tokens"] == 12
    assert result.data["daily"][0]["day"] == day.isoformat()


async def test_usage_statistics_returns_empty_aggregate_for_empty_range() -> None:
    maker = await make_sessionmaker()

    async with maker() as session:
        result = await UsageStatisticsTool().run(
            {"date_from": "2026-07-28", "date_to": "2026-07-28"},
            context(session),
        )

    assert result.success is True
    assert result.data is not None
    assert result.data["total_runs"] == 0
    assert result.data["daily"] == []


async def test_usage_statistics_rejects_range_over_90_days() -> None:
    result = await UsageStatisticsTool().run(
        {"date_from": "2026-01-01", "date_to": "2026-05-01"},
        context(),
    )

    assert result.success is False
    assert result.error_code == "invalid_tool_arguments"


async def test_usage_statistics_requires_database_session() -> None:
    result = await UsageStatisticsTool().run(
        {"date_from": "2026-07-28", "date_to": "2026-07-28"},
        context(),
    )

    assert result.success is False
    assert result.error_code == "usage_statistics_policy_violation"


async def test_usage_statistics_rejects_sql_injection_in_date_field() -> None:
    result = await UsageStatisticsTool().run(
        {"date_from": "2026-07-28'; DROP TABLE agent_runs; --", "date_to": "2026-07-28"},
        context(),
    )

    assert result.success is False
    assert result.error_code == "invalid_tool_arguments"
