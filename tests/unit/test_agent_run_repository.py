from collections.abc import AsyncIterator
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.agent.enums import AgentRunStatus
from app.db.base import Base
from app.db.repositories import AgentRunRepository


@pytest.fixture
async def sessionmaker() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    maker = async_sessionmaker(engine, expire_on_commit=False)
    yield maker

    await engine.dispose()


async def test_create_and_read_run(sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    owner_id = uuid4()

    async with sessionmaker() as session:
        repository = AgentRunRepository(session)
        created = await repository.create_run(
            owner_id=owner_id,
            user_query="Собери краткое резюме по rate limiting",
            max_steps=6,
            max_cost_usd=Decimal("0.10"),
        )
        await session.commit()

    async with sessionmaker() as session:
        repository = AgentRunRepository(session)
        loaded = await repository.get_owned(run_id=created.id, owner_id=owner_id)

    assert loaded is not None
    assert loaded.status == AgentRunStatus.QUEUED.value
    assert loaded.owner_id == owner_id
    assert loaded.max_steps == 6
    assert loaded.max_cost_usd == Decimal("0.10")


async def test_get_owned_returns_none_for_another_owner(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    async with sessionmaker() as session:
        repository = AgentRunRepository(session)
        created = await repository.create_run(
            owner_id=uuid4(),
            user_query="Проверить owner isolation",
            max_steps=4,
            max_cost_usd=None,
        )
        await session.commit()

    async with sessionmaker() as session:
        repository = AgentRunRepository(session)
        loaded = await repository.get_owned(run_id=created.id, owner_id=uuid4())

    assert loaded is None


async def test_append_event_assigns_stable_sequences(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    async with sessionmaker() as session:
        repository = AgentRunRepository(session)
        run = await repository.create_run(
            owner_id=uuid4(),
            user_query="Проверить events",
            max_steps=3,
            max_cost_usd=None,
        )

        first = await repository.append_event(
            run_id=run.id,
            event_type="run_created",
            data={"source": "test"},
        )
        second = await repository.append_event(
            run_id=run.id,
            event_type="run_queued",
            data={},
        )
        await session.commit()

    async with sessionmaker() as session:
        repository = AgentRunRepository(session)
        events = await repository.list_events(run_id=run.id)

    assert first.sequence == 1
    assert second.sequence == 2
    assert [event.event_type for event in events] == ["run_created", "run_queued"]


async def test_save_and_load_latest_checkpoint(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    async with sessionmaker() as session:
        repository = AgentRunRepository(session)
        run = await repository.create_run(
            owner_id=uuid4(),
            user_query="Проверить checkpoint",
            max_steps=3,
            max_cost_usd=None,
        )
        first = await repository.save_checkpoint(
            run_id=run.id,
            step=1,
            node_name="classify_request",
            state={"status": "running", "current_step": 1},
        )
        second = await repository.save_checkpoint(
            run_id=run.id,
            step=2,
            node_name="create_plan",
            state={"status": "running", "current_step": 2},
        )
        await session.commit()

    async with sessionmaker() as session:
        repository = AgentRunRepository(session)
        latest = await repository.get_latest_checkpoint(run.id)

    assert first.state_checksum != second.state_checksum
    assert latest is not None
    assert latest.node_name == "create_plan"
    assert latest.state == {"status": "running", "current_step": 2}
