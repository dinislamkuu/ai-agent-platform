"""Entry point Redis worker процесса.

API только публикует job в stream. Этот процесс держит consumer group, читает
messages и подтверждает их только после выполнения `AgentWorker.handle_job`.
"""

import asyncio
import signal

from redis.asyncio import Redis

from app.core.config import Settings
from app.db.repositories.agent_runs import AgentRunRepository
from app.db.session import create_sessionmaker
from app.services.agent_run_executor import AgentRunExecutor
from app.worker.consumer import AgentWorker, PendingRunRecovery
from app.worker.locks import RedisRunLock
from app.worker.queue import RedisRunQueue


async def run_worker(settings: Settings | None = None) -> None:
    resolved_settings = settings or Settings()
    redis = Redis.from_url(resolved_settings.redis_url, decode_responses=True)
    queue = RedisRunQueue(redis)
    await queue.ensure_group()
    stop_event = asyncio.Event()
    _install_signal_handlers(stop_event)
    sessionmaker = create_sessionmaker(resolved_settings)
    async with sessionmaker() as session:
        repository = AgentRunRepository(session)
        await PendingRunRecovery(repository=repository, queue=queue).enqueue_recoverable_runs()
        worker = AgentWorker(
            queue=queue,
            lock=RedisRunLock(redis),
            executor=AgentRunExecutor(repository=repository),
        )
        while not stop_event.is_set():
            messages = await queue.read(consumer_name="worker-1", block_ms=1_000, count=10)
            for message in messages:
                await worker.handle_job(message_id=message.message_id, job=message.job)
                await session.commit()
    await redis.aclose()


def _install_signal_handlers(stop_event: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(signum, stop_event.set)


def main() -> None:
    asyncio.run(run_worker())


if __name__ == "__main__":
    main()
