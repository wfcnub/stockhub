"""Unit tests (no database) for signal alert security primitives (#155)."""

from __future__ import annotations

import hashlib
import hmac

import pytest

from app.alerts.security import (
    KEY_PREFIX,
    TokenBucketLimiter,
    generate_api_key,
    hash_api_key,
    key_lookup_prefix,
    sign_webhook,
    verify_api_key,
)
from app.alerts.service import AlertFilter
from app.alerts.ssrf import UnsafeUrlError, vet_url
from app.signals.edge import derive_edge_status


def test_api_key_roundtrip_and_prefix() -> None:
    key, prefix, digest = generate_api_key()
    assert key.startswith(KEY_PREFIX) and len(key) >= 40
    assert prefix == key_lookup_prefix(key) and key.startswith(prefix)
    assert digest == hash_api_key(key) and len(digest) == 64
    assert verify_api_key(key, digest)
    assert not verify_api_key(key + "x", digest)
    assert generate_api_key()[0] != key


def test_sign_webhook_matches_documented_scheme() -> None:
    body = b'{"a":1}'
    expected = hmac.new(b"s3cret", b"1700000000." + body, hashlib.sha256).hexdigest()
    assert sign_webhook("s3cret", "1700000000", body) == "sha256=" + expected


def test_token_bucket_limits_and_refills() -> None:
    now = [0.0]
    limiter = TokenBucketLimiter(2, clock=lambda: now[0])
    assert limiter.acquire(1) == 0.0
    assert limiter.acquire(1) == 0.0
    wait = limiter.acquire(1)
    assert wait == pytest.approx(30.0)
    assert limiter.acquire(2) == 0.0  # other keys are independent
    now[0] = 30.0
    assert limiter.acquire(1) == 0.0


def _resolver(*addresses: str):
    return lambda host, port: list(addresses)


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/hook",
        "ftp://example.com/hook",
        "https://user:pw@example.com/hook",
        "https:///nohost",
        "https://example.com:notaport/x",
    ],
)
def test_vet_url_rejects_bad_urls(url: str) -> None:
    with pytest.raises(UnsafeUrlError):
        vet_url(url, resolver=_resolver("93.184.216.34"))


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.0.0.5",
        "192.168.100.54",
        "172.16.0.1",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",
        "::1",
        "fe80::1",
        "fc00::1",
        "::ffff:10.0.0.1",
        "224.0.0.1",
    ],
)
def test_vet_url_rejects_non_public_addresses(address: str) -> None:
    with pytest.raises(UnsafeUrlError):
        vet_url("https://hook.example.com/x", resolver=_resolver(address))


def test_vet_url_rejects_when_any_address_is_private() -> None:
    with pytest.raises(UnsafeUrlError):
        vet_url("https://hook.example.com/x", resolver=_resolver("93.184.216.34", "10.0.0.1"))


def test_vet_url_unresolvable() -> None:
    def boom(host: str, port: int) -> list[str]:
        raise OSError("nxdomain")

    with pytest.raises(UnsafeUrlError):
        vet_url("https://hook.example.com/x", resolver=boom)


def test_vet_url_pins_first_public_address() -> None:
    target = vet_url(
        "https://hook.example.com:8443/a/b?x=1", resolver=_resolver("93.184.216.34", "1.1.1.1")
    )
    assert (target.host, target.port, target.path, target.ip) == (
        "hook.example.com",
        8443,
        "/a/b?x=1",
        "93.184.216.34",
    )


def test_edge_derivation_and_default_filter() -> None:
    assert derive_edge_status(low_sample=True, ci_low=0.5, ci_high=1.0) == "unproven"
    assert derive_edge_status(low_sample=False, ci_low=None, ci_high=None) == "unproven"
    assert derive_edge_status(low_sample=False, ci_low=0.1, ci_high=1.0) == "edge"
    assert derive_edge_status(low_sample=False, ci_low=-1.0, ci_high=-0.1) == "no_edge"
    assert derive_edge_status(low_sample=False, ci_low=-1.0, ci_high=1.0) == "unproven"

    default = AlertFilter()
    assert default.allows_edge("edge") and default.allows_edge("unproven")
    assert not default.allows_edge("no_edge")
    assert AlertFilter(include_experimental=True).allows_edge("no_edge")
    only = AlertFilter(edge_statuses=frozenset({"edge"}))
    assert only.allows_edge("edge") and not only.allows_edge("unproven")
    assert AlertFilter.from_json({"edge_statuses": ["no_edge"]}).allows_edge("no_edge")

    # actionable_only bypasses the default pooled no_edge gate, while keeping explicit edge_statuses
    act_no_edge = {"edge_status": "no_edge", "actionable": True}
    non_act_edge = {"edge_status": "edge", "actionable": False}
    assert not default.allows_alert(act_no_edge)
    assert default.allows_alert(non_act_edge)
    act_only = AlertFilter(actionable_only=True)
    assert act_only.allows_alert(act_no_edge)
    assert not act_only.allows_alert(non_act_edge)
    act_with_explicit = AlertFilter(actionable_only=True, edge_statuses=frozenset({"edge"}))
    assert not act_with_explicit.allows_alert(act_no_edge)
    assert act_with_explicit.allows_alert({"edge_status": "edge", "actionable": True})


def test_post_pinned_connects_to_vetted_ip_and_verifies_original_host(monkeypatch) -> None:
    import socket

    from app.alerts import ssrf

    connected: list[tuple] = []
    wrapped: list[str] = []

    class FakeSock:
        def __init__(self) -> None:
            self.sent = b""

        def sendall(self, data: bytes) -> None:
            self.sent += data

        def makefile(self, *_a, **_k):
            import io

            return io.BytesIO(b"HTTP/1.1 302 Found\r\nLocation: https://10.0.0.1/\r\n\r\n")

        def close(self) -> None:
            pass

    class FakeContext:
        def wrap_socket(self, sock, server_hostname):
            wrapped.append(server_hostname)
            return sock

    def fake_connect(address, timeout=None):
        connected.append(address)
        return FakeSock()

    monkeypatch.setattr(socket, "create_connection", fake_connect)
    target = ssrf.VettedTarget(host="hook.example.com", port=443, path="/in", ip="93.184.216.34")
    result = ssrf.post_pinned(
        target,
        b"{}",
        {"Content-Type": "application/json"},
        timeout=5,
        max_response_bytes=100,
        context=FakeContext(),  # type: ignore[arg-type]
    )
    assert connected == [("93.184.216.34", 443)]  # never re-resolves the hostname
    assert wrapped == ["hook.example.com"]
    assert result.status == 302  # redirects are returned, not followed


LAN_HOST = "https://hooks.lan:8443/x"


@pytest.mark.parametrize("address", ["192.168.100.54", "10.0.0.5", "172.16.0.1", "fc00::1"])
def test_allow_listed_host_may_use_lan_addresses(address: str) -> None:
    target = vet_url(LAN_HOST, resolver=_resolver(address), allowed_targets=["hooks.lan"])
    assert (target.host, target.port, target.ip) == ("hooks.lan", 8443, address)


def test_allow_list_is_off_by_default_and_exact() -> None:
    with pytest.raises(UnsafeUrlError):
        vet_url(LAN_HOST, resolver=_resolver("192.168.100.54"), allowed_targets=[])
    for other in ("https://sub.hooks.lan/x", "https://hooks.lan.evil.com/x", "https://lan/x"):
        with pytest.raises(UnsafeUrlError):
            vet_url(other, resolver=_resolver("192.168.100.54"), allowed_targets=["hooks.lan"])


def test_allow_list_matching_is_case_insensitive_and_ignores_port() -> None:
    target = vet_url(
        "https://Hooks.LAN./x", resolver=_resolver("10.1.2.3"), allowed_targets=["HOOKS.lan"]
    )
    assert target.ip == "10.1.2.3"


def test_allow_listed_ip_literal() -> None:
    target = vet_url(
        "https://192.168.100.54:9443/hook",
        resolver=_resolver("192.168.100.54"),
        allowed_targets=["192.168.100.54"],
    )
    assert (target.ip, target.port) == ("192.168.100.54", 9443)
    with pytest.raises(UnsafeUrlError):
        vet_url(
            "https://192.168.100.55/hook",
            resolver=_resolver("192.168.100.55"),
            allowed_targets=["192.168.100.54"],
        )


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "::1",
        "169.254.169.254",
        "fe80::1",
        "fd00:ec2::254",
        "100.100.100.200",
        "0.0.0.0",
        "224.0.0.1",
        "::ffff:127.0.0.1",
        "::ffff:169.254.169.254",
    ],
)
def test_allow_listed_target_still_blocks_dangerous_addresses(address: str) -> None:
    with pytest.raises(UnsafeUrlError):
        vet_url(LAN_HOST, resolver=_resolver(address), allowed_targets=["hooks.lan"])
    with pytest.raises(UnsafeUrlError):
        vet_url(
            f"https://[{address}]/x" if ":" in address else f"https://{address}/x",
            resolver=_resolver(address),
            allowed_targets=[address],
        )


def test_allow_listed_target_blocked_when_any_address_is_dangerous() -> None:
    with pytest.raises(UnsafeUrlError):
        vet_url(
            LAN_HOST, resolver=_resolver("192.168.1.5", "127.0.0.1"), allowed_targets=["hooks.lan"]
        )


def test_allow_list_uses_settings_by_default(monkeypatch) -> None:
    from app.config import settings

    monkeypatch.setattr(settings, "ALERT_WEBHOOK_ALLOWED_TARGETS", ["hooks.lan"])
    assert vet_url(LAN_HOST, resolver=_resolver("192.168.100.54")).ip == "192.168.100.54"


def test_allowed_targets_setting_parses_and_rejects_patterns(monkeypatch) -> None:
    from pydantic import ValidationError

    from app.config import Settings

    monkeypatch.setenv("ALERT_WEBHOOK_ALLOWED_TARGETS", "Hooks.LAN, 192.168.100.54 ,fd00::5")
    assert Settings().ALERT_WEBHOOK_ALLOWED_TARGETS == ["hooks.lan", "192.168.100.54", "fd00::5"]
    for bad in ("*.lan", "10.0.0.0/24", "https://hooks.lan", "hooks.lan:8443"):
        monkeypatch.setenv("ALERT_WEBHOOK_ALLOWED_TARGETS", bad)
        with pytest.raises(ValidationError):
            Settings()
    monkeypatch.delenv("ALERT_WEBHOOK_ALLOWED_TARGETS")
    assert Settings().ALERT_WEBHOOK_ALLOWED_TARGETS == []
