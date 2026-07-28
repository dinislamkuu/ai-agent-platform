from httpx import AsyncClient


async def test_request_id_header_is_preserved(client: AsyncClient) -> None:
    response = await client.get("/health/live", headers={"X-Request-ID": "req-test"})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "req-test"


async def test_metrics_include_http_request_counter(client: AsyncClient) -> None:
    await client.get("/health/live")

    response = await client.get("/metrics/")

    assert response.status_code == 200
    assert "technical_agent_http_requests_total" in response.text
