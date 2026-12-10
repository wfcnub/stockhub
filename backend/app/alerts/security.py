"""API key generation and lookup, webhook signing, and the per-key rate limiter (#155)."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time

KEY_PREFIX = "shk_"
_LOOKUP_LENGTH = 12  # "shk_" + 8 characters, stored in clear for lookup only
SCOPE_SIGNALS_READ = "signals:read"


def generate_api_key() -> tuple[str, str, str]:
    """Return ``(plaintext_key, lookup_prefix, sha256_hex)``; the plaintext is shown once."""
    key = KEY_PREFIX + secrets.token_urlsafe(32)
    return key, key[:_LOOKUP_LENGTH], hash_api_key(key)


def hash_api_key(key: str) -> str:
    # SHA-256 is enough: keys are random with 256 bits of entropy, so a slow hash adds nothing.
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def key_lookup_prefix(key: str) -> str:
    return key[:_LOOKUP_LENGTH]


def verify_api_key(key: str, stored_hash: str) -> bool:
    return hmac.compare_digest(hash_api_key(key), stored_hash)


def sign_webhook(secret: str, timestamp: str, body: bytes) -> str:
    """``sha256=<hex>`` HMAC over ``"<timestamp>.<body>"``."""
    mac = hmac.new(secret.encode("utf-8"), timestamp.encode("ascii") + b"." + body, hashlib.sha256)
    return "sha256=" + mac.hexdigest()


class TokenBucketLimiter:
    """Per-key token bucket. State is per process: valid for a single uvicorn worker."""

    def __init__(self, per_minute: int, *, clock=time.monotonic) -> None:
        self.capacity = float(max(1, per_minute))
        self.rate = self.capacity / 60.0
        self._clock = clock
        self._lock = threading.Lock()
        self._state: dict[int, tuple[float, float]] = {}

    def acquire(self, key_id: int) -> float:
        """Take a token. Returns 0.0 when allowed, else seconds until one is available."""
        now = self._clock()
        with self._lock:
            tokens, stamp = self._state.get(key_id, (self.capacity, now))
            tokens = min(self.capacity, tokens + (now - stamp) * self.rate)
            if tokens >= 1.0:
                self._state[key_id] = (tokens - 1.0, now)
                return 0.0
            self._state[key_id] = (tokens, now)
            return (1.0 - tokens) / self.rate
