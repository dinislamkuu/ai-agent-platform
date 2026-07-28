from collections.abc import AsyncIterator
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.auth import ApiKeyStore
from app.core.config import Settings
from app.core.rate_limiter import InMemoryRateLimiter
from app.db.base import Base
from app.db.repositories.agent_runs import AgentRunRepository
from app.main import create_app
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
async def api_client() -> AsyncIterator[
    tuple[AsyncClient, UUID, async_sessionmaker[AsyncSession], FakeQueue]
]:
    owner_id = uuid4()
    settings = Settings(
        app_env="test",
        database_url="sqlite+aiosqlite:///:memory:",
        rate_limit_requests=2,
        rate_limit_window_seconds=60,
    )
    engine = create_async_engine(settings.database_url)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        app.state.db_sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
        app.state.api_key_store = ApiKeyStore.from_plaintext(
            key_id="test-key",
            owner_id=owner_id,
            key="secret-test-key",
            scopes={"runs:create", "runs:read"},
        )
        app.state.rate_limiter = InMemoryRateLimiter()
        app.state.run_queue = FakeQueue()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield client, owner_id, app.state.db_sessionmaker, app.state.run_queue
    await engine.dispose()


async def test_create_run_rejects_invalid_key(
    api_client: tuple[AsyncClient, UUID, async_sessionmaker[AsyncSession], FakeQueue],
) -> None:
    client, _, _, _ = api_client

    response = await client.post(
        "/v1/agent/runs",
        headers={"X-API-Key": "wrong"},
        json={"query": "test"},
    )

    assert response.status_code == 401


async def test_create_run_is_idempotent(
    api_client: tuple[AsyncClient, UUID, async_sessionmaker[AsyncSession], FakeQueue],
) -> None:
    client, _, _, queue = api_client
    headers = {"X-API-Key": "secret-test-key", "Idempotency-Key": "same-request"}

    first = await client.post("/v1/agent/runs", headers=headers, json={"query": "test"})
    second = await client.post("/v1/agent/runs", headers=headers, json={"query": "test"})

    assert first.status_code == 202
    assert second.status_code == 202
    assert first.json()["id"] == second.json()["id"]
    assert len(queue.enqueued) == 1


async def test_read_events_hides_foreign_run(
    api_client: tuple[AsyncClient, UUID, async_sessionmaker[AsyncSession], FakeQueue],
) -> None:
    client, _, sessionmaker, _ = api_client
    async with sessionmaker() as session:
        run = await AgentRunRepository(session).create_run(
            owner_id=uuid4(),
            user_query="foreign",
            max_steps=6,
            max_cost_usd=None,
        )
        await session.commit()

    response = await client.get(
        f"/v1/agent/runs/{run.id}/events",
        headers={"X-API-Key": "secret-test-key"},
    )

    assert response.status_code == 404


async def test_rate_limit_returns_retry_after(
    api_client: tuple[AsyncClient, UUID, async_sessionmaker[AsyncSession], FakeQueue],
) -> None:
    client, _, _, _ = api_client
    headers = {"X-API-Key": "secret-test-key"}

    assert (
        await client.post("/v1/agent/runs", headers=headers, json={"query": "one"})
    ).status_code == 202
    assert (
        await client.post("/v1/agent/runs", headers=headers, json={"query": "two"})
    ).status_code == 202
    response = await client.post("/v1/agent/runs", headers=headers, json={"query": "three"})

    assert response.status_code == 429
    assert "Retry-After" in response.headers


async def test_scope_enforcement_returns_403() -> None:
    owner_id = uuid4()
    settings = Settings(app_env="test", database_url="sqlite+aiosqlite:///:memory:")
    engine = create_async_engine(settings.database_url)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        app.state.db_sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
        app.state.api_key_store = ApiKeyStore.from_plaintext(
            key_id="read-only",
            owner_id=owner_id,
            key="read-key",
            scopes={"runs:read"},
        )
        app.state.rate_limiter = InMemoryRateLimiter()
        app.state.run_queue = FakeQueue()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/v1/agent/runs",
                headers={"X-API-Key": "read-key"},
                json={"query": "test"},
            )
    await engine.dispose()

    assert response.status_code == 403
