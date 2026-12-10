"""SSRF guard and pinned HTTPS POST for webhooks (#155).

The hostname is resolved once, every resolved address must be public, and the connection goes
to that vetted address (TLS still verifies the original hostname), so DNS rebinding cannot
swap in a private address between check and connect. Redirects are never followed.
"""

from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from urllib.parse import urlsplit

from app.config import settings

Resolver = Callable[[str, int], list[str]]


class UnsafeUrlError(ValueError):
    """The webhook URL is not allowed (scheme, credentials, or a non-public address)."""


def _system_resolver(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


def _parse_ip(address: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    ip = ipaddress.ip_address(address.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip


def _is_public(address: str) -> bool:
    ip = _parse_ip(address)
    return ip.is_global and not ip.is_multicast


# Cloud metadata endpoints that are not covered by is_link_local (AWS IPv6, Alibaba).
_METADATA_ADDRESSES = frozenset(
    {
        ipaddress.ip_address("fd00:ec2::254"),
        ipaddress.ip_address("100.100.100.200"),
    }
)


def _is_lan_allowed(address: str) -> bool:
    """Addresses an allow-listed target may use: private LAN ranges, never the dangerous ones."""
    ip = _parse_ip(address)
    if (
        ip.is_loopback
        or ip.is_link_local
        or ip.is_unspecified
        or ip.is_multicast
        or ip.is_reserved
        or ip in _METADATA_ADDRESSES
    ):
        return False
    return True


def _normalize_allowed(allowed: Iterable[str] | None) -> frozenset[str]:
    items = settings.ALERT_WEBHOOK_ALLOWED_TARGETS if allowed is None else allowed
    out: set[str] = set()
    for item in items:
        text = item.strip().lower()
        if not text:
            continue
        try:
            out.add(str(_parse_ip(text)))
        except ValueError:
            out.add(text)
    return frozenset(out)


def _host_key(host: str) -> str:
    text = host.strip().lower().rstrip(".")
    try:
        return str(_parse_ip(text))
    except ValueError:
        return text


@dataclass(frozen=True)
class VettedTarget:
    host: str
    port: int
    path: str
    ip: str


def vet_url(
    url: str,
    *,
    resolver: Resolver = _system_resolver,
    allowed_targets: Iterable[str] | None = None,
) -> VettedTarget:
    """Validate ``url`` and return the vetted address to connect to.

    ``allowed_targets`` (default: ``ALERT_WEBHOOK_ALLOWED_TARGETS``) lists exact hosts or IPs that
    may resolve to private LAN addresses (#218). Matching is on the URL host only, never a
    suffix or range. Loopback, link-local, metadata, unspecified and multicast stay blocked.
    """
    if len(url) > 500:
        raise UnsafeUrlError("url is too long")
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise UnsafeUrlError("only https URLs are allowed")
    if parts.username is not None or parts.password is not None:
        raise UnsafeUrlError("credentials in the URL are not allowed")
    host = parts.hostname
    if not host:
        raise UnsafeUrlError("url has no host")
    try:
        port = parts.port or 443
    except ValueError as exc:
        raise UnsafeUrlError("invalid port") from exc
    try:
        addresses = resolver(host, port)
    except OSError as exc:
        raise UnsafeUrlError(f"cannot resolve host: {host}") from exc
    if not addresses:
        raise UnsafeUrlError(f"cannot resolve host: {host}")
    lan_ok = _host_key(host) in _normalize_allowed(allowed_targets)
    for address in addresses:
        try:
            allowed = _is_lan_allowed(address) if lan_ok else _is_public(address)
        except ValueError as exc:
            raise UnsafeUrlError("host resolves to an invalid address") from exc
        if not allowed:
            raise UnsafeUrlError("host resolves to a non-public address")
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    return VettedTarget(host=host, port=port, path=path, ip=addresses[0])


@dataclass(frozen=True)
class PostResult:
    status: int
    body: bytes


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPS to a fixed IP while verifying the certificate for the original hostname."""

    def __init__(self, target: VettedTarget, timeout: float, context: ssl.SSLContext) -> None:
        super().__init__(target.host, target.port, timeout=timeout, context=context)
        self._tls_context = context
        self._pinned_ip = target.ip
        self._target_host = target.host

    def connect(self) -> None:
        sock = socket.create_connection((self._pinned_ip, self.port), self.timeout)
        self.sock = self._tls_context.wrap_socket(sock, server_hostname=self._target_host)


def post_pinned(
    target: VettedTarget,
    body: bytes,
    headers: dict[str, str],
    *,
    timeout: float,
    max_response_bytes: int,
    context: ssl.SSLContext | None = None,
) -> PostResult:
    """POST ``body`` to the vetted address. No redirects; the response body is capped."""
    ctx = context or ssl.create_default_context()
    conn = _PinnedHTTPSConnection(target, timeout, ctx)
    try:
        conn.request("POST", target.path, body=body, headers=headers)
        response = conn.getresponse()
        data = response.read(max_response_bytes)
        return PostResult(status=response.status, body=data)
    finally:
        conn.close()
