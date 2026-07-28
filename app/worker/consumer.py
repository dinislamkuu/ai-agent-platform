"""Worker orchestration around queue, lock and run executor."""

from dataclasses import dataclass
from uuid import UUID

from app.agent.enums import AgentRunStatus
from app.db.repositories.agent_runs import AgentRunRepository
from app.services.agent_run_executor import AgentRunExecutor
from app.worker.locks import RunLock
from app.worker.queue import AgentRunJob, RunQueue


@dataclass(frozen=True)
class WorkerJobResult:
    run_id: UUID
    processed: bool
    acked: bool
    reason: str | None = None


class AgentWorker:
    def __init__(
        self,
        *,
        queue: RunQueue,
        lock: RunLock,
        executor: AgentRunExecutor,
    ) -> None:
        self._queue = queue
        self._lock = lock
        self._executor = executor

    async def handle_job(self, *, message_id: str, job: AgentRunJob) -> WorkerJobResult:
        acquired = await self._lock.acquire(str(job.run_id))
        if not acquired:
            return WorkerJobResult(
                job.run_id, processed=False, acked=False, reason="lock_contended"
            )
        try:
            state = await self._executor.execute(job.run_id)
            await self._queue.ack(message_id)
            if state is None:
                return WorkerJobResult(
                    job.run_id, processed=False, acked=True, reason="run_not_found"
                )
            return WorkerJobResult(job.run_id, processed=True, acked=True)
        finally:
            await self._lock.release(str(job.run_id))


class PendingRunRecovery:
    def __init__(self, *, repository: AgentRunRepository, queue: RunQueue) -> None:
        self._repository = repository
        self._queue = queue

    async def enqueue_recoverable_runs(self) -> int:
        runs = await self._repository.list_by_statuses(
            [
                AgentRunStatus.QUEUED,
                AgentRunStatus.RUNNING,
                AgentRunStatus.CANCEL_REQUESTED,
            ]
        )
        count = 0
        for run in runs:
            await self._queue.enqueue(AgentRunJob(run_id=run.id))
            count += 1
        return count
