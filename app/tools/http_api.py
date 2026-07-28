"""Allowlisted external HTTP API tool.

Tool не является универсальным fetcher'ом. Agent выбирает typed operation, а
приложение само формирует GitHub API URL и проверяет его по SSRF policy.
"""

import json
from typing import Any, Literal
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.core.http_security import validate_github_api_url
from app.tools.base import BaseTool, ToolExecutionContext, ToolExecutionError, ToolPolicyError

MAX_RESPONSE_BYTES = 64 * 1024
TEMPORARY_STATUSES = {408, 500, 502, 503, 504}


class HttpApiArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: Literal["get_github_repository", "get_github_latest_release"]
    owner: str = Field(min_length=1, max_length=39, pattern=r"^[A-Za-z0-9_.-]+$")
    repository: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.-]+$")


class HttpApiResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: str
    status_code: int
    url: str
    body: dict[str, Any]


class HttpApiTool(BaseTool[HttpApiArguments, HttpApiResult]):
    name = "http_api"
    version = "1"
    description = (
        "Выполняет только allowlisted GitHub API operations: получить репозиторий "
        "или latest release. Произвольные URL запрещены."
    )
    args_model = HttpApiArguments
    result_model = HttpApiResult
    timeout_seconds = 8.0
    cost_units = 2

    async def execute(
        self, arguments: HttpApiArguments, context: ToolExecutionContext
    ) -> HttpApiResult:
        url = _build_github_url(arguments)
        await validate_github_api_url(url)
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout_seconds),
            follow_redirects=False,
        ) as client:
            response = await _request_with_one_retry(client, url)
        _validate_response(response)
        return HttpApiResult(
            operation=arguments.operation,
            status_code=response.status_code,
            url=url,
            body=response.json(),
        )


def _build_github_url(arguments: HttpApiArguments) -> str:
    owner = quote(arguments.owner, safe="")
    repository = quote(arguments.repository, safe="")
    if arguments.operation == "get_github_repository":
        return f"https://api.github.com/repos/{owner}/{repository}"
    return f"https://api.github.com/repos/{owner}/{repository}/releases/latest"


async def _request_with_one_retry(client: httpx.AsyncClient, url: str) -> httpx.Response:
    response = await client.get(url, headers=_headers())
    if response.status_code in TEMPORARY_STATUSES:
        response = await client.get(url, headers=_headers())
    return response


def _headers() -> dict[str, str]:
    return {
        "Accept": "application/vnd.github+json",
        "User-Agent": "technical-research-agent",
    }


def _validate_response(response: httpx.Response) -> None:
    if response.is_redirect:
        raise ToolPolicyError("http_api does not follow redirects")
    if response.status_code == 429:
        retry_after = response.headers.get("Retry-After")
        detail = f"github api rate limited request; retry_after={retry_after or 'unknown'}"
        raise ToolExecutionError(detail, code="http_rate_limited", retryable=True)
    if response.status_code in TEMPORARY_STATUSES:
        raise ToolExecutionError(
            f"github api temporary error: {response.status_code}",
            code="http_temporary_error",
            retryable=True,
        )
    if response.status_code >= 400:
        raise ToolExecutionError(
            f"github api returned status {response.status_code}",
            code="http_api_error",
            retryable=False,
        )
    content_type = response.headers.get("Content-Type", "")
    if "json" not in content_type:
        raise ToolPolicyError("http_api accepts only JSON responses")
    if len(response.content) > MAX_RESPONSE_BYTES:
        raise ToolPolicyError("http_api response body is too large")
    try:
        response.json()
    except json.JSONDecodeError as exc:
        raise ToolPolicyError("http_api response is not valid JSON") from exc
