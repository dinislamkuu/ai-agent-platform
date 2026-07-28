from collections.abc import AsyncIterator
from typing import Literal

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.health import ReadinessResult
from app.main import create_app


class HealthyChecker:
    async def ready(self) -> ReadinessResult:
        return ReadinessResult(status="ok", checks={"postgres": "ok", "redis": "ok"})


class UnhealthyChecker:
    async def ready(self) -> ReadinessResult:
        checks: dict[str, Literal["ok", "error"]] = {"postgres": "error", "redis": "ok"}
        return ReadinessResult(status="error", checks=checks)


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    app = create_app()
    async with app.router.lifespan_context(app):
        app.state.health_checker = HealthyChecker()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as test_client:
            yield test_client
