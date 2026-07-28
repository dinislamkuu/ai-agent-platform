from collections.abc import AsyncIterator
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.agent.enums import AgentRunStatus
from app.agent.state import AgentState
from app.db.base import Base
from app.db.repositories.agent_runs import AgentRunRepository
from app.services.agent_run_executor import AgentRunExecutor
from app.worker.consumer import AgentWorker, PendingRunRecovery
from app.worker.locks import InMemoryRunLock
from app.worker.queue import AgentRunJob, QueueMessage, RunQueue


class FakeQueue(RunQueue):
    def __init__(self) -> None:
        self.enqueued: list[AgentRunJob] = []
        self.acked: list[str] = []

    async def enqueue(self, job: AgentRunJob) -> str:
        self.enqueued.append(job)
        return str(len(self.enqueued))

    async def ack(self, message_id: str) -> None:
        self.acked.append(message_id)

    async def read(self, *, consumer_name: str, block_ms: int, count: int) -> list[QueueMessage]:
        return []


@pytest.fixture
async def session_factory() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    try:
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


async def create_run(
    session: AsyncSession, *, status: AgentRunStatus = AgentRunStatus.QUEUED
) -> UUID:
    repository = AgentRunRepository(session)
    run = await repository.create_run(
        owner_id=uuid4(),
        user_query="Ответь без инструментов",
        max_steps=6,
        max_cost_usd=Decimal("0.10"),
    )
    run.status = status.value
    if status == AgentRunStatus.SUCCEEDED:
        run.final_answer = {"text": "готово"}
    await session.commit()
    return run.id


async def test_worker_executes_and_acknowledges_job(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        run_id = await create_run(session)
        repository = AgentRunRepository(session)
        queue = FakeQueue()
        worker = AgentWorker(
            queue=queue,
            lock=InMemoryRunLock(),
            executor=AgentRunExecutor(repository=repository),
        )

        result = await worker.handle_job(message_id="1-0", job=AgentRunJob(run_id=run_id))
        await session.commit()
        run = await repository.get_by_id(run_id)

    assert result.processed is True
    assert queue.acked == ["1-0"]
    assert run is not None
    assert run.status == AgentRunStatus.SUCCEEDED.value


async def test_duplicate_delivery_does_not_reexecute_terminal_run(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        run_id = await create_run(session)
        repository = AgentRunRepository(session)
        queue = FakeQueue()
        worker = AgentWorker(
            queue=queue,
            lock=InMemoryRunLock(),
            executor=AgentRunExecutor(repository=repository),
        )

        first = await worker.handle_job(message_id="1-0", job=AgentRunJob(run_id=run_id))
        second = await worker.handle_job(message_id="1-1", job=AgentRunJob(run_id=run_id))
        events = await repository.list_events(run_id=run_id)

    assert first.processed is True
    assert second.processed is True
    assert [event.event_type for event in events].count("worker.run_started") == 1


async def test_worker_resumes_from_latest_checkpoint(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        run_id = await create_run(session, status=AgentRunStatus.RUNNING)
        repository = AgentRunRepository(session)
        checkpoint_state = AgentState(
            run_id=run_id,
            owner_id=uuid4(),
            user_query="Ответь без инструментов",
            plan=["подготовить прямой ответ"],
            current_step=2,
            max_steps=6,
            status=AgentRunStatus.RUNNING,
        )
        await repository.save_checkpoint(
            run_id=run_id,
            step=2,
            node_name="create_plan",
            state=checkpoint_state.model_dump(mode="json"),
        )
        await session.commit()

        await AgentRunExecutor(repository=repository).execute(run_id)
        run = await repository.get_by_id(run_id)

    assert run is not None
    assert run.status == AgentRunStatus.SUCCEEDED.value
    assert run.current_step == 6


async def test_worker_does_not_ack_when_lock_is_contended(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        run_id = await create_run(session)
        queue = FakeQueue()
        lock = InMemoryRunLock()
        await lock.acquire(str(run_id))
        worker = AgentWorker(
            queue=queue,
            lock=lock,
            executor=AgentRunExecutor(repository=AgentRunRepository(session)),
        )

        result = await worker.handle_job(message_id="1-0", job=AgentRunJob(run_id=run_id))

    assert result.processed is False
    assert result.acked is False
    assert queue.acked == []


async def test_recovery_requeues_pending_runs(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        queued_id = await create_run(session, status=AgentRunStatus.QUEUED)
        running_id = await create_run(session, status=AgentRunStatus.RUNNING)
        await create_run(session, status=AgentRunStatus.SUCCEEDED)
        queue = FakeQueue()

        count = await PendingRunRecovery(
            repository=AgentRunRepository(session),
            queue=queue,
        ).enqueue_recoverable_runs()

    assert count == 2
    assert {job.run_id for job in queue.enqueued} == {queued_id, running_id}


async def test_worker_persists_cancellation(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        run_id = await create_run(session, status=AgentRunStatus.CANCEL_REQUESTED)
        repository = AgentRunRepository(session)

        await AgentRunExecutor(repository=repository).execute(run_id)
        run = await repository.get_by_id(run_id)

    assert run is not None
    assert run.status == AgentRunStatus.CANCELLED.value
