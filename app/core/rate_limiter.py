"""Fixed-window rate limiter with Redis and in-memory backends."""

import time
from dataclasses import dataclass
from typing import Protocol

from redis.asyncio import Redis


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    remaining: int
    retry_after_seconds: int


class RateLimiter(Protocol):
    async def check(self, key: str, *, limit: int, window_seconds: int) -> RateLimitDecision:
        """Проверяет и учитывает один request для ключа лимита."""


class InMemoryRateLimiter:
    def __init__(self) -> None:
        self._windows: dict[str, tuple[int, int]] = {}

    async def check(self, key: str, *, limit: int, window_seconds: int) -> RateLimitDecision:
        now = int(time.time())
        window_start = now - (now % window_seconds)
        stored_start, count = self._windows.get(key, (window_start, 0))
        if stored_start != window_start:
            stored_start, count = window_start, 0
        count += 1
        self._windows[key] = (stored_start, count)
        remaining = max(0, limit - count)
        retry_after = max(1, stored_start + window_seconds - now)
        return RateLimitDecision(count <= limit, remaining, retry_after)


class RedisRateLimiter:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def check(self, key: str, *, limit: int, window_seconds: int) -> RateLimitDecision:
        now = int(time.time())
        window_start = now - (now % window_seconds)
        redis_key = f"rate-limit:{key}:{window_start}"
        count = int(await self._redis.incr(redis_key))
        if count == 1:
            await self._redis.expire(redis_key, window_seconds)
        retry_after = max(1, window_start + window_seconds - now)
        return RateLimitDecision(count <= limit, max(0, limit - count), retry_after)
