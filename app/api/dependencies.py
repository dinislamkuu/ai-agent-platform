"""Общие FastAPI-зависимости.

Зависимости держатся в одном месте, чтобы в следующих этапах API endpoints не
создавали сетевые клиенты и подключения напрямую. Это упростит тестовые override.
"""

from typing import Annotated, cast

from fastapi import Depends, Request

from app.core.config import Settings
from app.core.health import HealthChecker


def get_app_settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def get_health_checker(request: Request) -> HealthChecker:
    return cast(HealthChecker, request.app.state.health_checker)


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
HealthCheckerDep = Annotated[HealthChecker, Depends(get_health_checker)]
