"""Causal (point-in-time) bar features for detector filters (#187).

Every series is aligned to the input bars: ``out[i]`` uses bars ``0..i`` only and is
``None`` until enough history exists. No value ever depends on a later bar.
"""

from __future__ import annotations

from collections.abc import Sequence
from statistics import median

from app.detectors.base import MarketBar


def true_ranges(bars: Sequence[MarketBar]) -> list[float | None]:
    """Wilder true range; ``None`` for bar 0 (no previous close)."""
    out: list[float | None] = [None] * len(bars)
    for i in range(1, len(bars)):
        h, lo, pc = bars[i].high, bars[i].low, bars[i - 1].close
        out[i] = max(h - lo, abs(h - pc), abs(lo - pc))
    return out


def wilder_atr(bars: Sequence[MarketBar], period: int = 14) -> list[float | None]:
    """Average true range with Wilder's smoothing (Wilder 1978, *New Concepts*, ch. on ATR).

    Seeded with the simple mean of the first ``period`` true ranges (bars 1..period,
    so the first value is at index ``period``, matching TA-Lib), then
    ``ATR_t = (ATR_{t-1} * (period - 1) + TR_t) / period``.
    """
    if period < 1:
        raise ValueError("period must be >= 1")
    n = len(bars)
    out: list[float | None] = [None] * n
    if n <= period:
        return out
    tr = true_ranges(bars)
    seed = [t for t in tr[1 : period + 1] if t is not None]
    atr = sum(seed) / period
    out[period] = atr
    for i in range(period + 1, n):
        t = tr[i]
        assert t is not None
        atr = (atr * (period - 1) + t) / period
        out[i] = atr
    return out


def sma_close(bars: Sequence[MarketBar], period: int) -> list[float | None]:
    """Simple moving average of close over the trailing ``period`` bars."""
    if period < 1:
        raise ValueError("period must be >= 1")
    out: list[float | None] = [None] * len(bars)
    running = 0.0
    for i, bar in enumerate(bars):
        running += bar.close
        if i >= period:
            running -= bars[i - period].close
        if i >= period - 1:
            out[i] = running / period
    return out


def median_traded_value(bars: Sequence[MarketBar], window: int = 20) -> list[float | None]:
    """Trailing median of ``close * volume`` over ``window`` bars (bars with no volume skipped).

    Same definition as the screener liquidity filter (#128), but evaluated as of each bar
    so a historical signal is filtered on the liquidity it had then, not today.
    """
    out: list[float | None] = [None] * len(bars)
    for i in range(len(bars)):
        lo = max(0, i - window + 1)
        vals = [
            b.close * b.volume
            for b in bars[lo : i + 1]
            if b.volume is not None and b.close is not None
        ]
        if i - lo + 1 == window and vals:
            out[i] = float(median(vals))
    return out
