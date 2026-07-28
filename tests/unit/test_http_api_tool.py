from uuid import uuid4

import pytest
import respx
from httpx import Response

from app.tools.base import ToolExecutionContext
from app.tools.http_api import HttpApiTool


def context() -> ToolExecutionContext:
    return ToolExecutionContext(run_id=str(uuid4()), owner_id=str(uuid4()))


@pytest.fixture(autouse=True)
def github_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    async def allow_url(_url: str) -> None:
        return None

    monkeypatch.setattr("app.tools.http_api.validate_github_api_url", allow_url)


@respx.mock
async def test_http_api_gets_github_repository() -> None:
    route = respx.get("https://api.github.com/repos/openai/openai-python").mock(
        return_value=Response(
            200,
            json={"full_name": "openai/openai-python"},
            headers={"Content-Type": "application/json"},
        )
    )

    result = await HttpApiTool().run(
        {
            "operation": "get_github_repository",
            "owner": "openai",
            "repository": "openai-python",
        },
        context(),
    )

    assert route.called
    assert result.success is True
    assert result.data is not None
    assert result.data["body"]["full_name"] == "openai/openai-python"


@respx.mock
async def test_http_api_blocks_redirects() -> None:
    respx.get("https://api.github.com/repos/openai/openai-python").mock(
        return_value=Response(
            302,
            headers={
                "Location": "http://127.0.0.1/admin",
                "Content-Type": "application/json",
            },
        )
    )

    result = await HttpApiTool().run(
        {
            "operation": "get_github_repository",
            "owner": "openai",
            "repository": "openai-python",
        },
        context(),
    )

    assert result.success is False
    assert result.error_code == "policy_violation"


@respx.mock
async def test_http_api_handles_rate_limit_as_retryable_failure() -> None:
    respx.get("https://api.github.com/repos/openai/openai-python/releases/latest").mock(
        return_value=Response(
            429,
            json={"message": "rate limit"},
            headers={"Content-Type": "application/json", "Retry-After": "60"},
        )
    )

    result = await HttpApiTool().run(
        {
            "operation": "get_github_latest_release",
            "owner": "openai",
            "repository": "openai-python",
        },
        context(),
    )

    assert result.success is False
    assert result.error_code == "http_rate_limited"
    assert result.retryable is True


@respx.mock
async def test_http_api_limits_response_body_size() -> None:
    respx.get("https://api.github.com/repos/openai/openai-python").mock(
        return_value=Response(
            200,
            content=b"{" + b'"x":"' + (b"a" * (64 * 1024 + 1)) + b'"}',
            headers={"Content-Type": "application/json"},
        )
    )

    result = await HttpApiTool().run(
        {
            "operation": "get_github_repository",
            "owner": "openai",
            "repository": "openai-python",
        },
        context(),
    )

    assert result.success is False
    assert result.error_code == "policy_violation"
