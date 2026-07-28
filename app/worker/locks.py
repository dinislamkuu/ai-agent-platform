"""Locks for idempotent worker execution."""

from collections.abc import Awaitable
from dataclasses import dataclass
from typing import Any, Protocol, cast
from uuid import uuid4

from redis.asyncio import Redis


class RunLock(Protocol):
    async def acquire(self, run_id: str) -> bool:
        """Возвращает true, если текущий worker получил право исполнять run."""

    async def release(self, run_id: str) -> None:
        """Освобождает lock, если он принадлежит текущему worker."""


class RedisRunLock:
    def __init__(self, redis: Redis, *, ttl_ms: int = 60_000) -> None:
        self._redis = redis
        self._ttl_ms = ttl_ms
        self._tokens: dict[str, str] = {}

    async def acquire(self, run_id: str) -> bool:
        token = uuid4().hex
        acquired = await self._redis.set(_key(run_id), token, nx=True, px=self._ttl_ms)
        if acquired:
            self._tokens[run_id] = token
        return bool(acquired)

    async def release(self, run_id: str) -> None:
        token = self._tokens.pop(run_id, None)
        if token is None:
            return
        await cast(
            Awaitable[Any],
            self._redis.eval(
                "if redis.call('get', KEYS[1]) == ARGV[1] "
                "then return redis.call('del', KEYS[1]) else return 0 end",
                1,
                _key(run_id),
                token,
            ),
        )


@dataclass
class InMemoryRunLock:
    locked: set[str]

    def __init__(self) -> None:
        self.locked = set()

    async def acquire(self, run_id: str) -> bool:
        if run_id in self.locked:
            return False
        self.locked.add(run_id)
        return True

    async def release(self, run_id: str) -> None:
        self.locked.discard(run_id)


def _key(run_id: str) -> str:
    return f"agent-run-lock:{run_id}"
