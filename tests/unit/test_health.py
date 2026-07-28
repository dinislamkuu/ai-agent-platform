from httpx import AsyncClient

from app.main import create_app
from tests.conftest import UnhealthyChecker


async def test_app_starts_with_expected_title() -> None:
    app = create_app()

    assert app.title == "Technical Research Agent"


async def test_liveness_endpoint(client: AsyncClient) -> None:
    response = await client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_readiness_endpoint_reports_dependencies(client: AsyncClient) -> None:
    response = await client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"postgres": "ok", "redis": "ok"}}


async def test_readiness_endpoint_returns_503_when_dependency_fails() -> None:
    app = create_app()
    async with app.router.lifespan_context(app):
        app.state.health_checker = UnhealthyChecker()
        from httpx import ASGITransport

        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "error", "checks": {"postgres": "error", "redis": "ok"}}
