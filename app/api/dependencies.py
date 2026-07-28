"""Общие FastAPI-зависимости.

Зависимости держатся в одном месте, чтобы в следующих этапах API endpoints не
создавали сетевые клиенты и подключения напрямую. Это упростит тестовые override.
"""

from typing import Annotated, cast

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.health import HealthChecker
from app.db.session import iter_session


def get_app_settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def get_health_checker(request: Request) -> HealthChecker:
    return cast(HealthChecker, request.app.state.health_checker)


def get_db_sessionmaker(request: Request) -> async_sessionmaker[AsyncSession]:
    return cast(async_sessionmaker[AsyncSession], request.app.state.db_sessionmaker)


async def get_db_session(
    sessionmaker: Annotated[async_sessionmaker[AsyncSession], Depends(get_db_sessionmaker)],
) -> AsyncSession:
    async for session in iter_session(sessionmaker):
        return session
    raise RuntimeError("database session generator did not yield")


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
HealthCheckerDep = Annotated[HealthChecker, Depends(get_health_checker)]
DbSessionDep = Annotated[AsyncSession, Depends(get_db_session)]
