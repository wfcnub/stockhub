"""Volatility squeeze release detector (#150).

Bollinger Bands inside the Keltner Channel mark a squeeze: realized volatility is lower than
the average true range implies. The signal fires on the first bar after a squeeze of at least
``min_squeeze_bars`` bars in which the bands are back outside the channel (Carter, *Mastering
the Trade*, "TTM Squeeze"; Bollinger, *Bollinger on Bollinger Bands*).

- Bollinger: SMA(close, ``bb_period``) +- ``bb_mult`` population standard deviations.
- Keltner: SMA(close, ``kc_period``) +- ``kc_mult`` x Wilder ATR(``kc_period``).
- Direction at the release bar: close above the Keltner midline is bullish, below is bearish
  (equal: no signal).
- Invalidation: the far side of the squeeze range (lowest low for bullish, highest high for
  bearish), so a close back through the whole range cancels the idea. No target.

Every series uses bars up to and including bar ``i`` only, so a signal at ``i`` is causal.
The dedup key is the release date and direction, so rescanning a shorter trailing window
cannot create a second event for the same release.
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
    "bb_period": 20,
    "bb_mult": 2.0,
    "kc_period": 20,
    "kc_mult": 1.5,
    "min_squeeze_bars": 6,
    "volume_window": 20,
}

SHORT_SQUEEZE_BARS = 10
LONG_SQUEEZE_BARS = 20


def _merge(params: Mapping[str, Any] | None) -> dict[str, Any]:
    merged = dict(DEFAULT_PARAMS)
    if params:
        merged.update({k: v for k, v in params.items() if k in DEFAULT_PARAMS})
    return merged


def classify_squeeze_tier(squeeze_bars: int) -> str:
    """short < 10 bars, medium 10-19, long >= 20."""
    if squeeze_bars >= LONG_SQUEEZE_BARS:
        return "long"
    if squeeze_bars >= SHORT_SQUEEZE_BARS:
        return "medium"
    return "short"


def classify_volume_tier(volume_ratio: float | None) -> str:
    """Release-bar volume vs the prior mean: >= 1.2x high, 0.7-1.2x normal, < 0.7x low."""
    if volume_ratio is None:
        return "unknown"
    if volume_ratio >= 1.2:
        return "high"
    if volume_ratio >= 0.7:
        return "normal"
    return "low"


def bollinger_std(bars: Sequence[MarketBar], period: int) -> list[float | None]:
    """Population standard deviation of close over the trailing ``period`` bars."""
    out: list[float | None] = [None] * len(bars)
    for i in range(period - 1, len(bars)):
        window = [b.close for b in bars[i - period + 1 : i + 1]]
        mean = sum(window) / period
        out[i] = math.sqrt(sum((c - mean) ** 2 for c in window) / period)
    return out


def squeeze_flags(bars: Sequence[MarketBar], params: Mapping[str, Any]) -> list[bool | None]:
    """True where Bollinger Bands sit strictly inside the Keltner Channel; None in warm-up."""
    bb_mid = sma_close(bars, int(params["bb_period"]))
    bb_sd = bollinger_std(bars, int(params["bb_period"]))
    kc_mid = sma_close(bars, int(params["kc_period"]))
    atr = wilder_atr(bars, int(params["kc_period"]))
    bb_mult, kc_mult = float(params["bb_mult"]), float(params["kc_mult"])
    out: list[bool | None] = [None] * len(bars)
    for i in range(len(bars)):
        m, s, k, a = bb_mid[i], bb_sd[i], kc_mid[i], atr[i]
        if m is None or s is None or k is None or a is None:
            continue
        out[i] = (m + bb_mult * s < k + kc_mult * a) and (m - bb_mult * s > k - kc_mult * a)
    return out


@register_detector
class VolatilitySqueezeDetectorPlugin:
    id: str = "volatility_squeeze"
    name: str = "Volatility squeeze release"
    version: str = "1.0.0"
    description: str = (
        "Bollinger Bands inside the Keltner Channel for several bars, then the first bar where "
        "they are back outside; direction from the close vs the channel midline."
    )
    directions: tuple[Direction, ...] = ("bullish", "bearish")
    sub_types: tuple[str, ...] = ("release",)
    overlay_kind: str = "markers"
    default_params: Mapping[str, Any] = DEFAULT_PARAMS
    required_inputs: frozenset[str] = frozenset({"ohlcv"})
    min_bars: int = 40
    lookback_bars: int = 120
    grading_config: GradingConfig = GradingConfig(
        horizons=(5, 10, 20, 60),
        default_horizon=20,
        invalidation_rule="close_beyond_level",
        target_rule=None,
        dedup_cooldown_bars=0,
    )
    bucket_keys: tuple[str, ...] = ("direction", "squeeze_tier", "volume_tier")
    maturity: Maturity = "experimental"
    strategy_maturities: Mapping[str, Maturity] = {"release": "experimental"}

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
        min_run = int(p["min_squeeze_bars"])
        vol_window = int(p["volume_window"])
        flags = squeeze_flags(bars, p)
        mid = sma_close(bars, int(p["kc_period"]))
        signals: list[DetectedSignal] = []

        run_start: int | None = None
        for i, flag in enumerate(flags):
            if flag:
                if run_start is None:
                    run_start = i
                continue
            if run_start is None or flag is None:
                run_start = None
                continue
            run_len = i - run_start
            start, run_start = run_start, None
            if run_len < min_run or i < start_idx:
                continue
            midline = mid[i]
            close = bars[i].close
            if midline is None or close == midline:
                continue
            direction: Direction = "bullish" if close > midline else "bearish"
            squeeze = bars[start:i]
            if direction == "bullish":
                invalidation = min(b.low for b in squeeze)
                if invalidation >= close:
                    continue
            else:
                invalidation = max(b.high for b in squeeze)
                if invalidation <= close:
                    continue

            volume_ratio: float | None = None
            prior = [b.volume for b in bars[max(0, i - vol_window) : i] if b.volume]
            if bars[i].volume is not None and len(prior) == vol_window:
                volume_ratio = bars[i].volume / (sum(prior) / vol_window)  # type: ignore[operator]

            signals.append(
                DetectedSignal(
                    detector_id=self.id,
                    detector_version=self.version,
                    params_hash=p_hash,
                    dedup_key=f"{bars[i].date.isoformat()}:{direction}",
                    sub_type="release",
                    direction=direction,
                    signal_index=i,
                    signal_date=bars[i].date,
                    signal_timestamp=date_to_unix_seconds(bars[i].date),
                    entry_price=close,
                    invalidation_level=invalidation,
                    target_level=None,
                    geometry={
                        "squeeze_start_timestamp": date_to_unix_seconds(bars[start].date),
                        "squeeze_high": max(b.high for b in squeeze),
                        "squeeze_low": min(b.low for b in squeeze),
                    },
                    context={
                        "squeeze_bars": run_len,
                        "midline": midline,
                        "volume_ratio": volume_ratio,
                    },
                    bucket={
                        "direction": direction,
                        "squeeze_tier": classify_squeeze_tier(run_len),
                        "volume_tier": classify_volume_tier(volume_ratio),
                    },
                )
            )
        return signals
