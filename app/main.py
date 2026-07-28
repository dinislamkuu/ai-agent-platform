"""Точка сборки FastAPI-приложения.

Модуль оставляет создание приложения явной функцией, чтобы тесты и worker могли
поднимать тот же объект с переопределёнными зависимостями без побочных эффектов
на этапе import.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from prometheus_client import make_asgi_app
from redis.asyncio import Redis

from app.api.middleware import RequestObservabilityMiddleware
from app.api.router import api_router
from app.core.auth import ApiKeyStore
from app.core.config import Settings, get_settings
from app.core.health import DependencyHealthChecker
from app.core.logging import configure_logging
from app.core.rate_limiter import InMemoryRateLimiter
from app.db.session import create_sessionmaker
from app.worker.queue import RedisRunQueue


def create_app(settings: Settings | None = None) -> FastAPI:
    """Создаёт приложение и регистрирует только инфраструктурные endpoints этапа 1."""

    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = resolved_settings
        app.state.health_checker = DependencyHealthChecker(resolved_settings)
        app.state.db_sessionmaker = create_sessionmaker(resolved_settings)
        app.state.api_key_store = ApiKeyStore.from_records(resolved_settings.api_key_records)
        app.state.rate_limiter = InMemoryRateLimiter()
        app.state.redis_client = Redis.from_url(resolved_settings.redis_url, decode_responses=True)
        app.state.run_queue = RedisRunQueue(app.state.redis_client)
        app.state.idempotency_keys = {}
        yield
        await app.state.redis_client.aclose()

    app = FastAPI(
        title=resolved_settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if resolved_settings.enable_openapi else None,
        redoc_url="/redoc" if resolved_settings.enable_openapi else None,
    )
    app.add_middleware(RequestObservabilityMiddleware)
    app.include_router(api_router)
    app.mount("/metrics", make_asgi_app())
    return app


app = create_app()
