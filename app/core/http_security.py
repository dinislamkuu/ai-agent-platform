"""SSRF policy для outbound HTTP tools.

Модель выбирает только operation, но не URL. Этот модуль всё равно валидирует
итоговый URL перед запросом: так future changes в tool не смогут случайно
обойти сетевую policy.
"""

import asyncio
import ipaddress
import socket
from collections.abc import Callable
from urllib.parse import urlsplit

GITHUB_API_HOST = "api.github.com"

ResolvedAddresses = list[str]
Resolver = Callable[[str], ResolvedAddresses]


class UrlPolicyError(ValueError):
    pass


async def validate_github_api_url(url: str, *, resolver: Resolver | None = None) -> None:
    parsed = urlsplit(url)
    if parsed.scheme != "https":
        raise UrlPolicyError("outbound request must use https")
    if parsed.username or parsed.password:
        raise UrlPolicyError("userinfo is not allowed in outbound URL")
    if parsed.port is not None:
        raise UrlPolicyError("explicit ports are not allowed in outbound URL")
    if parsed.hostname != GITHUB_API_HOST:
        raise UrlPolicyError("outbound host is not allowlisted")

    addresses = await _resolve_host(parsed.hostname, resolver=resolver)
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if not ip.is_global:
            raise UrlPolicyError("outbound host resolved to non-public IP")


async def _resolve_host(hostname: str, *, resolver: Resolver | None) -> ResolvedAddresses:
    if resolver is not None:
        return resolver(hostname)
    return await asyncio.to_thread(_socket_resolve_host, hostname)


def _socket_resolve_host(hostname: str) -> ResolvedAddresses:
    records = socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)
    return sorted({str(record[4][0]) for record in records})
