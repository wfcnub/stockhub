"""Batched price downloads for one sync job (#142).

With ``YFINANCE_BATCH_SIZE > 1`` the runner splits the job's tickers (in sync order) into chunks
and gives every ticker service a ``fetch_bars`` from a ``BatchPrefetcher``. The first ticker of a
chunk to ask downloads the whole chunk in one request; the others read from that result. Each
chunk starts at the earliest start any of its tickers needs, and each ticker's frame is cut back
to its own start, so the stored result is the same as with one request per ticker. A symbol the
batch has no rows for (or a failed batch) falls back to its own single download, which keeps the
"no data" error of an unknown symbol exactly as before.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

import pandas as pd

logger = logging.getLogger(__name__)

# (symbol, start, end, suffix) -> frame, the DataSyncService.fetch_bars signature
FetchBars = Callable[[str, str, str, str], pd.DataFrame]
# (full symbols, start, end) -> {full symbol: frame}
FetchBarsBatch = Callable[[list[str], str, str], dict[str, pd.DataFrame]]


@dataclass
class _Chunk:
    symbols: list[str]
    start: str
    lock: threading.Lock = field(default_factory=threading.Lock)
    frames: Optional[dict[str, pd.DataFrame]] = None


class BatchPrefetcher:
    """Lazily downloads one chunk per first request; thread-safe."""

    def __init__(
        self,
        targets: Sequence[tuple[str, str]],
        *,
        batch_size: int,
        fetch_batch: FetchBarsBatch,
        fetch_single: FetchBars,
    ) -> None:
        """``targets`` is ``[(full symbol, start date ISO), ...]`` in sync order."""
        self._fetch_batch = fetch_batch
        self._fetch_single = fetch_single
        self._chunk_of: dict[str, _Chunk] = {}
        size = max(1, batch_size)
        for i in range(0, len(targets), size):
            part = targets[i : i + size]
            chunk = _Chunk(
                symbols=[sym for sym, _ in part],
                start=min(start for _, start in part),
            )
            for sym, _ in part:
                self._chunk_of[sym] = chunk
        self.batch_requests = 0
        self.single_fallbacks = 0
        self._stats_lock = threading.Lock()

    def fetch_bars(self, symbol: str, start: str, end: str, suffix: str) -> pd.DataFrame:
        full = f"{symbol}{suffix}" if suffix else symbol
        chunk = self._chunk_of.get(full)
        frame: Optional[pd.DataFrame] = None
        if chunk is not None:
            with chunk.lock:
                if chunk.frames is None:
                    chunk.frames = self._download(chunk, end)
            frame = chunk.frames.get(full)
        if frame is None or frame.empty:
            with self._stats_lock:
                self.single_fallbacks += 1
            return self._fetch_single(symbol, start, end, suffix)
        start_d = date.fromisoformat(start[:10])
        return frame[frame["Date"] >= start_d].reset_index(drop=True).copy()

    def _download(self, chunk: _Chunk, end: str) -> dict[str, pd.DataFrame]:
        with self._stats_lock:
            self.batch_requests += 1
        try:
            return self._fetch_batch(list(chunk.symbols), chunk.start, end)
        except Exception as exc:
            # The single-download fallback still applies per ticker (and records its own error).
            logger.warning(
                "Batch download of %d symbols failed (%s: %s); falling back to single downloads",
                len(chunk.symbols),
                type(exc).__name__,
                exc,
            )
            return {}
