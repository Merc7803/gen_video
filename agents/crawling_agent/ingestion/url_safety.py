from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable, Sequence
from urllib.parse import urlsplit

from crawling_agent.ingestion.base import SourceFetchError


ResolvedAddress = tuple[object, object, object, str, tuple[str, int]]
Resolver = Callable[[str, int], Sequence[ResolvedAddress]]


class UnsafeUrlError(SourceFetchError):
    """Raised when a fetch URL can target local or otherwise unsafe networks."""


def default_resolver(host: str, port: int) -> Sequence[ResolvedAddress]:
    return socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)


def validate_fetch_url(url: str, resolver: Resolver = default_resolver) -> None:
    parsed = urlsplit(url)
    if parsed.scheme != "https":
        raise UnsafeUrlError("fetch URL must use https")
    if not parsed.hostname:
        raise UnsafeUrlError("fetch URL must include a hostname")
    if parsed.username or parsed.password:
        raise UnsafeUrlError("fetch URL must not include credentials")

    host = parsed.hostname.rstrip(".").lower()
    if host == "localhost" or host.endswith(".localhost"):
        raise UnsafeUrlError("fetch URL must not target localhost")

    try:
        port = parsed.port or 443
    except ValueError as exc:
        raise UnsafeUrlError("fetch URL has an invalid port") from exc

    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        _validate_resolved_addresses(url, host, port, resolver)
    else:
        _validate_ip(url, address)


def _validate_resolved_addresses(url: str, host: str, port: int, resolver: Resolver) -> None:
    try:
        resolved = resolver(host, port)
    except OSError as exc:
        raise UnsafeUrlError(f"unable to resolve host for fetch URL: {host}") from exc

    if not resolved:
        raise UnsafeUrlError(f"host did not resolve for fetch URL: {host}")

    for item in resolved:
        sockaddr = item[4]
        try:
            address = ipaddress.ip_address(sockaddr[0])
        except ValueError as exc:
            raise UnsafeUrlError(f"resolved invalid IP for fetch URL: {url}") from exc
        _validate_ip(url, address)


def _validate_ip(url: str, address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> None:
    if not address.is_global:
        raise UnsafeUrlError(f"fetch URL resolves to a non-public IP: {url}")
