"""Общие FastAPI-зависимости.

Зависимости держатся в одном месте, чтобы в следующих этапах API endpoints не
создавали сетевые клиенты и подключения напрямую. Это упростит тестовые override.
"""

from collections.abc import AsyncIterator
from typing import Annotated, cast

from fastapi import Depends, Header, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.auth import ApiKeyStore, ApiPrincipal
from app.core.config import Settings
from app.core.health import HealthChecker
from app.core.rate_limiter import RateLimiter
from app.db.session import iter_session
from app.worker.queue import RunQueue


def get_app_settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def get_health_checker(request: Request) -> HealthChecker:
    return cast(HealthChecker, request.app.state.health_checker)


def get_api_key_store(request: Request) -> ApiKeyStore:
    return cast(ApiKeyStore, request.app.state.api_key_store)


def get_rate_limiter(request: Request) -> RateLimiter:
    return cast(RateLimiter, request.app.state.rate_limiter)


def get_run_queue(request: Request) -> RunQueue:
    return cast(RunQueue, request.app.state.run_queue)


def get_db_sessionmaker(request: Request) -> async_sessionmaker[AsyncSession]:
    return cast(async_sessionmaker[AsyncSession], request.app.state.db_sessionmaker)


async def get_db_session(
    sessionmaker: Annotated[async_sessionmaker[AsyncSession], Depends(get_db_sessionmaker)],
) -> AsyncIterator[AsyncSession]:
    async for session in iter_session(sessionmaker):
        yield session


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
HealthCheckerDep = Annotated[HealthChecker, Depends(get_health_checker)]
DbSessionDep = Annotated[AsyncSession, Depends(get_db_session)]


async def authenticate_api_key(
    api_key_store: Annotated[ApiKeyStore, Depends(get_api_key_store)],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> ApiPrincipal:
    if x_api_key is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="missing API key")
    principal = api_key_store.authenticate(x_api_key)
    if principal is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid API key")
    return principal


def require_scope(principal: ApiPrincipal, scope: str) -> None:
    if scope not in principal.scopes:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="insufficient scope")


async def enforce_rate_limit(
    request: Request,
    principal: ApiPrincipal,
    scope: str,
    response: Response,
) -> None:
    settings = get_app_settings(request)
    limiter = get_rate_limiter(request)
    decision = await limiter.check(
        f"{principal.key_id}:{scope}",
        limit=settings.rate_limit_requests,
        window_seconds=settings.rate_limit_window_seconds,
    )
    response.headers["X-RateLimit-Remaining"] = str(decision.remaining)
    if not decision.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="rate limit exceeded",
            headers={"Retry-After": str(decision.retry_after_seconds)},
        )


AuthPrincipalDep = Annotated[ApiPrincipal, Depends(authenticate_api_key)]
RunQueueDep = Annotated[RunQueue, Depends(get_run_queue)]
