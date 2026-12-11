"""Mean-reversion z-score detector (#150).

The z-score of the close against its own ``period``-bar mean and population standard deviation
(Bollinger's %b in standard-deviation units). A close that first stretches ``entry_z`` or more
below the mean is an ``oversold`` (bullish) signal, and ``entry_z`` or more above it is an
``overbought`` (bearish) one. Only the first bar of a stretch fires, so a long slide gives one
signal, not one per bar (Connors and Alvarez, *Short Term Trading Strategies That Work*, test
the same buy-the-stretch idea in and against the 200-day trend).

- Target: the ``period``-bar mean at the signal bar (the reversion the signal bets on).
- Invalidation: ``stop_atr`` Wilder ATR(14) beyond the entry close (the stretch keeps going).
- Buckets: direction; trend, meaning the close vs the 200-day SMA (``with_trend`` when the
  stretch is against it, e.g. oversold above the SMA200, ``against_trend`` otherwise,
  ``unknown`` before 200 bars); depth (``extreme`` at ``|z| >= extreme_z``, else ``normal``).

Every series uses bars up to and including bar ``i`` only, so the signal is causal.
``lookback_bars`` covers the SMA200, so the incremental scan sees the same trend bucket as
the backfill. The dedup key is the signal date and direction.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from app.detectors.base import (
    DetectedSignal,
    Direction,
    GradingConfig,
    MarketBar,
    Maturity,
    canonical_params_hash,
    date_to_unix_seconds,
)
from app.detectors.features import sma_close, wilder_atr
from app.detectors.registry import register_detector

DEFAULT_PARAMS: dict[str, Any] = {
    "period": 20,
    "entry_z": 2.0,
    "extreme_z": 3.0,
    "trend_sma": 200,
    "stop_atr": 2.0,
}


def _merge(params: Mapping[str, Any] | None) -> dict[str, Any]:
    merged = dict(DEFAULT_PARAMS)
    if params:
        merged.update({k: v for k, v in params.items() if k in DEFAULT_PARAMS})
    return merged


def zscores(bars: Sequence[MarketBar], period: int) -> list[float | None]:
    """(close - mean) / population std over the trailing ``period`` closes; None in warm-up
    or when the window is flat."""
    out: list[float | None] = [None] * len(bars)
    for i in range(period - 1, len(bars)):
        window = [b.close for b in bars[i - period + 1 : i + 1]]
        mean = sum(window) / period
        sd = math.sqrt(sum((c - mean) ** 2 for c in window) / period)
        if sd > 0:
            out[i] = (bars[i].close - mean) / sd
    return out


def classify_trend(direction: Direction, close: float, sma200: float | None) -> str:
    """``with_trend`` when the stretch runs against the 200-day trend (a dip in an uptrend or
    a spike in a downtrend), ``against_trend`` otherwise, ``unknown`` without an SMA200."""
    if sma200 is None:
        return "unknown"
    above = close > sma200
    return "with_trend" if above == (direction == "bullish") else "against_trend"


@register_detector
class MeanReversionDetectorPlugin:
    id: str = "mean_reversion"
    name: str = "Mean-reversion z-score"
    version: str = "1.0.0"
    description: str = (
        "First close 2 or more standard deviations below (bullish) or above (bearish) its "
        "20-day mean; target the mean, invalidation 2 ATR beyond the entry."
    )
    directions: tuple[Direction, ...] = ("bullish", "bearish")
    sub_types: tuple[str, ...] = ("oversold", "overbought")
    overlay_kind: str = "markers"
    default_params: Mapping[str, Any] = DEFAULT_PARAMS
    required_inputs: frozenset[str] = frozenset({"ohlcv"})
    min_bars: int = 21
    lookback_bars: int = 260
    grading_config: GradingConfig = GradingConfig(
        horizons=(5, 10, 20, 60),
        default_horizon=20,
        invalidation_rule="close_beyond_level",
        target_rule="mean_at_signal",
        dedup_cooldown_bars=0,
    )
    bucket_keys: tuple[str, ...] = ("direction", "trend", "depth")
    maturity: Maturity = "experimental"
    strategy_maturities: Mapping[str, Maturity] = {
        "oversold": "experimental",
        "overbought": "experimental",
    }

    def params_hash(self, params: Mapping[str, Any] | None = None) -> str:
        return canonical_params_hash(_merge(params))

    def scan(
        self,
        bars: Sequence[MarketBar],
        params: Mapping[str, Any] | None = None,
        *,
        start_idx: int = 0,
    ) -> list[DetectedSignal]:
        p = _merge(params)
        p_hash = canonical_params_hash(p)
        period = int(p["period"])
        entry, extreme = float(p["entry_z"]), float(p["extreme_z"])
        z = zscores(bars, period)
        mean = sma_close(bars, period)
        trend = sma_close(bars, int(p["trend_sma"]))
        atr = wilder_atr(bars, 14)
        stop = float(p["stop_atr"])
        signals: list[DetectedSignal] = []
        for i in range(max(1, start_idx), len(bars)):
            zi, zp, m, a = z[i], z[i - 1], mean[i], atr[i]
            if zi is None or zp is None or m is None or a is None:
                continue
            if zi <= -entry < zp:
                direction: Direction = "bullish"
                sub_type = "oversold"
            elif zi >= entry > zp:
                direction = "bearish"
                sub_type = "overbought"
            else:
                continue
            close = bars[i].close
            sign = 1.0 if direction == "bullish" else -1.0
            invalidation = close - sign * stop * a
            if a <= 0 or (direction == "bullish" and invalidation <= 0):
                continue
            signals.append(
                DetectedSignal(
                    detector_id=self.id,
                    detector_version=self.version,
                    params_hash=p_hash,
                    dedup_key=f"{bars[i].date.isoformat()}:{direction}",
                    sub_type=sub_type,
                    direction=direction,
                    signal_index=i,
                    signal_date=bars[i].date,
                    signal_timestamp=date_to_unix_seconds(bars[i].date),
                    entry_price=close,
                    invalidation_level=invalidation,
                    target_level=m,
                    geometry={"mean": m, "sma200": trend[i]},
                    context={"z": zi, "atr": a},
                    bucket={
                        "direction": direction,
                        "trend": classify_trend(direction, close, trend[i]),
                        "depth": "extreme" if abs(zi) >= extreme else "normal",
                    },
                )
            )
        return signals
