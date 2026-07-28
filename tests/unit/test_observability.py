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


async def test_metrics_use_route_template_instead_of_raw_uuid(client: AsyncClient) -> None:
    run_id = "00000000-0000-0000-0000-000000000001"

    await client.get(f"/v1/agent/runs/{run_id}/events")
    response = await client.get("/metrics/")

    assert run_id not in response.text
    assert "/v1/agent/runs/{run_id}/events" in response.text
