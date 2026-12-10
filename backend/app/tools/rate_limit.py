"""Process-wide pacing and 429 backoff for Yahoo requests (#142).

All sync worker threads share one Yahoo session (see app.tools.yfinance), so they also share
one pacer: at most one request starts every ``YFINANCE_RATE_LIMIT_DELAY`` seconds, plus a random
jitter of up to half that delay so the request pattern is not a fixed beat. A "Too Many
Requests" answer is retried up to ``YFINANCE_MAX_RETRIES`` times with exponential backoff
(``YFINANCE_BACKOFF_SECONDS`` * 2^attempt, plus jitter); other errors are raised at once.
"""

from __future__ import annotations

import logging
import random
import threading
import time
from collections.abc import Callable
from typing import TypeVar

logger = logging.getLogger(__name__)

_T = TypeVar("_T")


class Pacer:
    """Spaces request starts at least ``delay`` (+ jitter) seconds apart across threads."""

    def __init__(
        self,
        delay: float,
        *,
        jitter_ratio: float = 0.5,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        rand: Callable[[], float] = random.random,
    ) -> None:
        self.delay = max(0.0, delay)
        self.jitter_ratio = max(0.0, jitter_ratio)
        self._clock = clock
        self._sleep = sleep
        self._rand = rand
        self._lock = threading.Lock()
        self._next_start = 0.0

    def wait(self) -> float:
        """Block until this caller may start a request; returns the seconds waited."""
        if self.delay <= 0:
            return 0.0
        with self._lock:
            now = self._clock()
            start = max(now, self._next_start)
            gap = self.delay * (1.0 + self.jitter_ratio * self._rand())
            self._next_start = start + gap
        waited = start - now
        if waited > 0:
            self._sleep(waited)
        return waited


def is_rate_limited(exc: BaseException) -> bool:
    """True for yfinance's YFRateLimitError or any HTTP 429 / "Too Many Requests" error."""
    if type(exc).__name__ == "YFRateLimitError":
        return True
    status = getattr(getattr(exc, "response", None), "status_code", None)
    if status == 429:
        return True
    text = str(exc).lower()
    return "too many requests" in text or "429" in text.split()


def call_with_backoff(
    fn: Callable[[], _T],
    *,
    pacer: Pacer | None,
    retries: int,
    backoff: float,
    what: str,
    sleep: Callable[[float], None] = time.sleep,
    rand: Callable[[], float] = random.random,
) -> _T:
    """Run ``fn`` after the pacer; retry rate-limit errors with exponential backoff."""
    attempts = max(0, retries) + 1
    for attempt in range(attempts):
        if pacer is not None:
            pacer.wait()
        try:
            return fn()
        except Exception as exc:
            if not is_rate_limited(exc) or attempt == attempts - 1:
                raise
            pause = backoff * (2**attempt) * (1.0 + 0.25 * rand())
            logger.warning(
                "Yahoo rate limit on %s (attempt %d/%d); backing off %.1fs",
                what,
                attempt + 1,
                attempts,
                pause,
            )
            sleep(pause)
    raise AssertionError("unreachable")  # pragma: no cover
