"""Redis Streams queue adapter для agent runs."""

from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from redis.asyncio import Redis

STREAM_NAME = "agent-runs"
GROUP_NAME = "agent-workers"


@dataclass(frozen=True)
class AgentRunJob:
    run_id: UUID


@dataclass(frozen=True)
class QueueMessage:
    message_id: str
    job: AgentRunJob


class RunQueue(Protocol):
    async def enqueue(self, job: AgentRunJob) -> str:
        """Публикует job в очередь."""

    async def ack(self, message_id: str) -> None:
        """Подтверждает обработку message."""

    async def read(self, *, consumer_name: str, block_ms: int, count: int) -> list[QueueMessage]:
        """Читает новые messages из consumer group."""


class RedisRunQueue:
    def __init__(
        self, redis: Redis, *, stream_name: str = STREAM_NAME, group_name: str = GROUP_NAME
    ):
        self._redis = redis
        self._stream_name = stream_name
        self._group_name = group_name

    async def ensure_group(self) -> None:
        try:
            await self._redis.xgroup_create(
                self._stream_name, self._group_name, id="0", mkstream=True
            )
        except Exception as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    async def enqueue(self, job: AgentRunJob) -> str:
        message_id = await self._redis.xadd(self._stream_name, {"run_id": str(job.run_id)})
        return str(message_id)

    async def ack(self, message_id: str) -> None:
        await self._redis.xack(self._stream_name, self._group_name, message_id)

    async def read(self, *, consumer_name: str, block_ms: int, count: int) -> list[QueueMessage]:
        raw_streams = await self._redis.xreadgroup(
            self._group_name,
            consumer_name,
            streams={self._stream_name: ">"},
            count=count,
            block=block_ms,
        )
        messages: list[QueueMessage] = []
        for _stream_name, raw_messages in raw_streams:
            for message_id, fields in raw_messages:
                messages.append(parse_queue_message(str(message_id), fields))
        return messages


def parse_queue_message(message_id: str, fields: dict[Any, Any]) -> QueueMessage:
    raw_run_id = fields.get("run_id") or fields.get(b"run_id")
    if isinstance(raw_run_id, bytes):
        raw_run_id = raw_run_id.decode("utf-8")
    return QueueMessage(message_id=message_id, job=AgentRunJob(run_id=UUID(str(raw_run_id))))
