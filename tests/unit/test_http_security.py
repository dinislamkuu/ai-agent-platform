import pytest

from app.core.http_security import UrlPolicyError, validate_github_api_url


async def test_github_api_url_allows_public_github_host() -> None:
    await validate_github_api_url(
        "https://api.github.com/repos/openai/openai-python",
        resolver=lambda _: ["140.82.112.6"],
    )


@pytest.mark.parametrize(
    ("url", "resolved_addresses"),
    [
        ("http://api.github.com/repos/openai/openai-python", ["140.82.112.6"]),
        ("https://user:pass@api.github.com/repos/openai/openai-python", ["140.82.112.6"]),
        ("https://api.github.com:8443/repos/openai/openai-python", ["140.82.112.6"]),
        ("https://example.com/repos/openai/openai-python", ["140.82.112.6"]),
        ("https://api.github.com/repos/openai/openai-python", ["127.0.0.1"]),
        ("https://api.github.com/repos/openai/openai-python", ["169.254.169.254"]),
        ("https://api.github.com/repos/openai/openai-python", ["::1"]),
    ],
)
async def test_github_api_url_blocks_ssrf_inputs(
    url: str,
    resolved_addresses: list[str],
) -> None:
    with pytest.raises(UrlPolicyError):
        await validate_github_api_url(url, resolver=lambda _: resolved_addresses)
