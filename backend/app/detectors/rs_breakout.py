"""Relative strength breakout vs the home index (#150).

The relative strength (RS) line is the ticker close divided by its home index close on the
same date (JCI -> ``JKSE``, SP500 -> ``SPX``, NDX -> ``NDX100``, from the macro series). A
breakout is the RS line closing above its highest value of the prior ``rs_lookback`` bars
after at least ``min_base`` bars without a new RS high, so a stock that keeps outperforming
fires once per base, not every day (O'Neil, *How to Make Money in Stocks*: the RS line making
new highs, ideally before the price does).

- ``leading``: price is still below its own prior ``rs_lookback``-bar closing high (RS leads).
- ``confirmed``: price makes a new ``rs_lookback``-bar closing high at the same time.
- Invalidation: a close below the lowest low of the ``stop_bars`` bars up to the signal.
  No target. Bullish only.
- Buckets: sub_type; trend, meaning the close vs its 50-day SMA (``above``/``below``).

Bars without an index close on the same date (index holiday, or the index bar not synced yet)
have no RS value and are skipped, never filled. The index level comes from the 06:30 WIB macro
sync, so a live signal on day t appears with the next day's scan (#254); the incremental
scan revisits the last 10 bars, so it is not lost. Every input uses bars up to and including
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
    "rs_lookback": 60,
    "min_base": 10,
    "stop_bars": 20,
    "trend_sma": 50,
}


def _merge(params: Mapping[str, Any] | None) -> dict[str, Any]:
    merged = dict(DEFAULT_PARAMS)
    if params:
        merged.update({k: v for k, v in params.items() if k in DEFAULT_PARAMS})
    return merged


def rs_line(bars: Sequence[MarketBar]) -> list[float | None]:
    """close / index close per bar; None without a positive index close that day."""
    out: list[float | None] = []
    for b in bars:
        idx = b.indicators.get("index_close")
        out.append(b.close / idx if idx and idx > 0 else None)
    return out


@register_detector
class RsBreakoutDetectorPlugin:
    id: str = "rs_breakout"
    name: str = "Relative strength breakout"
    version: str = "1.0.0"
    description: str = (
        "The ticker/index relative strength line closes above its prior 60-bar high after a "
        "10-bar base; leading when price is not at a new 60-bar high yet."
    )
    directions: tuple[Direction, ...] = ("bullish",)
    sub_types: tuple[str, ...] = ("leading", "confirmed")
    overlay_kind: str = "markers"
    default_params: Mapping[str, Any] = DEFAULT_PARAMS
    required_inputs: frozenset[str] = frozenset({"ohlcv", "index_close"})
    min_bars: int = 61
    lookback_bars: int = 120
    grading_config: GradingConfig = GradingConfig(
        horizons=(5, 10, 20, 60),
        default_horizon=20,
        invalidation_rule="close_beyond_level",
        target_rule=None,
        dedup_cooldown_bars=0,
    )
    bucket_keys: tuple[str, ...] = ("sub_type", "trend")
    maturity: Maturity = "experimental"
    strategy_maturities: Mapping[str, Maturity] = {
        "leading": "experimental",
        "confirmed": "experimental",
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
        lookback, base, stop_bars = int(p["rs_lookback"]), int(p["min_base"]), int(p["stop_bars"])
        rs = rs_line(bars)
        trend = sma_close(bars, int(p["trend_sma"]))
        signals: list[DetectedSignal] = []
        for i in range(max(lookback, start_idx), len(bars)):
            r = rs[i]
            if r is None:
                continue
            prior = [(k, v) for k in range(i - lookback, i) if (v := rs[k]) is not None]
            if len(prior) < lookback // 2:
                continue  # too few index-dated bars to call a high
            k_high, rs_high = max(prior, key=lambda kv: (kv[1], kv[0]))
            if r <= rs_high or i - k_high < base:
                continue
            close = bars[i].close
            price_high = max(b.close for b in bars[i - lookback : i])
            sub_type = "confirmed" if close > price_high else "leading"
            invalidation = min(b.low for b in bars[max(0, i - stop_bars + 1) : i + 1])
            if invalidation >= close:
                continue
            t = trend[i]
            signals.append(
                DetectedSignal(
                    detector_id=self.id,
                    detector_version=self.version,
                    params_hash=p_hash,
                    dedup_key=bars[i].date.isoformat(),
                    sub_type=sub_type,
                    direction="bullish",
                    signal_index=i,
                    signal_date=bars[i].date,
                    signal_timestamp=date_to_unix_seconds(bars[i].date),
                    entry_price=close,
                    invalidation_level=invalidation,
                    target_level=None,
                    geometry={
                        "rs": r,
                        "rs_prior_high": rs_high,
                        "rs_prior_high_timestamp": date_to_unix_seconds(bars[k_high].date),
                    },
                    context={
                        "base_bars": i - k_high,
                        "index_close": bars[i].indicators.get("index_close"),
                    },
                    bucket={
                        "sub_type": sub_type,
                        "trend": "unknown" if t is None else ("above" if close > t else "below"),
                    },
                )
            )
        return signals
