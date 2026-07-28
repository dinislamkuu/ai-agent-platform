"""Проверки готовности внешних зависимостей.

Liveness отвечает только на вопрос, жив ли процесс. Readiness отдельно проверяет
PostgreSQL и Redis, потому что API не должен принимать рабочий трафик, если
источник истины или очередь недоступны.
"""

from typing import Literal, Protocol

import redis.asyncio as redis
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import Settings


class ReadinessResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok", "error"]
    checks: dict[str, Literal["ok", "error"]]


class HealthChecker(Protocol):
    async def ready(self) -> ReadinessResult:
        """Возвращает агрегированный статус зависимостей приложения."""


class DependencyHealthChecker:
    """Проверяет PostgreSQL и Redis короткими запросами без изменения данных."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def ready(self) -> ReadinessResult:
        checks = {
            "postgres": await self._check_postgres(),
            "redis": await self._check_redis(),
        }
        status: Literal["ok", "error"] = (
            "ok" if all(v == "ok" for v in checks.values()) else "error"
        )
        return ReadinessResult(status=status, checks=checks)

    async def _check_postgres(self) -> Literal["ok", "error"]:
        engine = create_async_engine(self._settings.database_url, pool_pre_ping=True)
        try:
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except (OSError, TimeoutError, SQLAlchemyError):
            return "error"
        finally:
            await engine.dispose()
        return "ok"

    async def _check_redis(self) -> Literal["ok", "error"]:
        client = redis.from_url(self._settings.redis_url, socket_connect_timeout=1.0)  # type: ignore[no-untyped-call]
        try:
            pong = await client.ping()
        except (OSError, TimeoutError, redis.RedisError):
            return "error"
        finally:
            await client.aclose()
        return "ok" if bool(pong) else "error"
