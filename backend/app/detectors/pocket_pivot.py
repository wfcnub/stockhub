"""Pocket pivot detector (#150).

An up day on volume above every down-day volume of the prior ten sessions, inside an uptrend
and close to the 10-day line (Morales and Kacher, *Trade Like an O'Neil Disciple*, chapter
on pocket pivots):

- the close is above the previous close and in the upper half of the day's range;
- the volume is above the largest volume of the down days (close below the previous close)
  among the ``volume_lookback`` prior bars; at least one such down day is required;
- the close is above the 50-day SMA (uptrend) and above the 10-day SMA by at most
  ``max_extension`` (an extended stock is not a pocket pivot).

Invalidation: a close below the lower of the pivot bar's low and its 10-day SMA (the book's
"violates the 10-day line" sell rule). No target. Every series uses bars up to and including
bar ``i`` only, so the signal is causal. The dedup key is the signal date.
"""

from __future__ import annotations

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
from app.detectors.features import sma_close
from app.detectors.registry import register_detector

DEFAULT_PARAMS: dict[str, Any] = {
    "volume_lookback": 10,
    "fast_sma": 10,
    "trend_sma": 50,
    "max_extension": 0.05,
}

STRONG_VOLUME_RATIO = 1.5
TIGHT_EXTENSION = 0.02


def _merge(params: Mapping[str, Any] | None) -> dict[str, Any]:
    merged = dict(DEFAULT_PARAMS)
    if params:
        merged.update({k: v for k, v in params.items() if k in DEFAULT_PARAMS})
    return merged


def classify_volume_tier(ratio: float) -> str:
    """Pivot volume vs the largest prior down-day volume: >= 1.5x strong, else normal."""
    return "strong" if ratio >= STRONG_VOLUME_RATIO else "normal"


def classify_extension_tier(extension: float) -> str:
    """Close above the 10-day SMA: <= 2% tight, above that extended."""
    return "tight" if extension <= TIGHT_EXTENSION else "extended"


def max_down_volume(bars: Sequence[MarketBar], i: int, lookback: int) -> float | None:
    """Largest volume of a down day among the ``lookback`` bars before ``i`` (None if none)."""
    vols: list[float] = []
    for k in range(max(1, i - lookback), i):
        v = bars[k].volume
        if v is not None and bars[k].close < bars[k - 1].close:
            vols.append(float(v))
    return max(vols) if vols else None


@register_detector
class PocketPivotDetectorPlugin:
    id: str = "pocket_pivot"
    name: str = "Pocket pivot"
    version: str = "1.0.0"
    description: str = (
        "Up day in the upper half of its range on volume above every down-day volume of the "
        "prior 10 sessions, above the 50-day SMA and at most 5% above the 10-day SMA."
    )
    directions: tuple[Direction, ...] = ("bullish",)
    sub_types: tuple[str, ...] = ("pivot",)
    overlay_kind: str = "markers"
    default_params: Mapping[str, Any] = DEFAULT_PARAMS
    required_inputs: frozenset[str] = frozenset({"ohlcv"})
    min_bars: int = 51
    lookback_bars: int = 120
    grading_config: GradingConfig = GradingConfig(
        horizons=(5, 10, 20, 60),
        default_horizon=20,
        invalidation_rule="close_beyond_level",
        target_rule=None,
        dedup_cooldown_bars=0,
    )
    bucket_keys: tuple[str, ...] = ("volume_tier", "extension_tier")
    maturity: Maturity = "experimental"
    strategy_maturities: Mapping[str, Maturity] = {"pivot": "experimental"}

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
        lookback = int(p["volume_lookback"])
        max_ext = float(p["max_extension"])
        fast = sma_close(bars, int(p["fast_sma"]))
        trend = sma_close(bars, int(p["trend_sma"]))
        signals: list[DetectedSignal] = []
        for i in range(max(1, start_idx), len(bars)):
            b, prev = bars[i], bars[i - 1]
            f, t = fast[i], trend[i]
            if f is None or t is None or b.volume is None or b.close <= prev.close:
                continue
            if b.high > b.low and (b.close - b.low) / (b.high - b.low) < 0.5:
                continue
            if b.close <= t or b.close <= f:
                continue
            extension = b.close / f - 1.0
            if extension > max_ext:
                continue
            down = max_down_volume(bars, i, lookback)
            if down is None or down <= 0 or b.volume <= down:
                continue
            ratio = float(b.volume) / down
            invalidation = min(b.low, f)
            if invalidation >= b.close:
                continue
            signals.append(
                DetectedSignal(
                    detector_id=self.id,
                    detector_version=self.version,
                    params_hash=p_hash,
                    dedup_key=b.date.isoformat(),
                    sub_type="pivot",
                    direction="bullish",
                    signal_index=i,
                    signal_date=b.date,
                    signal_timestamp=date_to_unix_seconds(b.date),
                    entry_price=b.close,
                    invalidation_level=invalidation,
                    target_level=None,
                    geometry={"sma10": f, "sma50": t},
                    context={"volume_ratio": ratio, "extension": extension},
                    bucket={
                        "volume_tier": classify_volume_tier(ratio),
                        "extension_tier": classify_extension_tier(extension),
                    },
                )
            )
        return signals
