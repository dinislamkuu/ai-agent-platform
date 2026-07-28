"""Health endpoints для контейнеров, балансировщика и локальной разработки."""

from typing import Literal

from fastapi import APIRouter, Response, status
from pydantic import BaseModel, ConfigDict

from app.api.dependencies import HealthCheckerDep

router = APIRouter(tags=["health"])


class LiveResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"]


class ReadyResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok", "error"]
    checks: dict[str, Literal["ok", "error"]]


@router.get("/health/live", response_model=LiveResponse)
async def live() -> LiveResponse:
    return LiveResponse(status="ok")


@router.get("/health/ready", response_model=ReadyResponse)
async def ready(health_checker: HealthCheckerDep, response: Response) -> ReadyResponse:
    result = await health_checker.ready()
    if result.status != "ok":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadyResponse(status=result.status, checks=result.checks)
