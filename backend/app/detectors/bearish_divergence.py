"""Bearish RSI divergence detector (#150).

Two swing highs in price whose RSI(14) disagrees with them (Wilder, *New Concepts in Technical
Trading Systems*; Brown, *Technical Analysis for the Trading Professional*):

- ``regular``: price makes a higher high while RSI makes a lower high, so upside momentum fades.
- ``hidden``: price makes a lower high while RSI makes a higher high, so a downtrend is
  likely to continue.

A swing high at bar ``j`` is a high strictly above the ``pivot_window`` highs before it and
at or above the ``pivot_window`` highs after it, so it is known only at bar
``j + pivot_window``. The signal is stamped on that confirming bar. The earlier pivot ``p1``
is the most recent confirmed swing high ``min_separation`` to ``max_separation`` bars before
``p2`` that meets the rule. Every high strictly between the two must stay below the straight
line joining them (line of sight), so the two highs really are consecutive peaks.

Invalidation: a close above the ``p2`` high (the bearish idea fails). No target. Every input
uses bars up to and including the confirming bar only, so the signal is causal. The dedup key
holds the two pivot dates and the sub-type, so rescanning a shorter trailing window cannot
create a second event for the same pair.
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
from app.detectors.registry import register_detector

DEFAULT_PARAMS: dict[str, Any] = {
    "pivot_window": 5,
    "min_separation": 5,
    "max_separation": 60,
    "min_rsi_gap": 2.0,
}

OVERBOUGHT_RSI = 70.0
ELEVATED_RSI = 60.0


def _merge(params: Mapping[str, Any] | None) -> dict[str, Any]:
    merged = dict(DEFAULT_PARAMS)
    if params:
        merged.update({k: v for k, v in params.items() if k in DEFAULT_PARAMS})
    return merged


def classify_rsi_zone(rsi: float) -> str:
    """RSI at the first swing high: >= 70 overbought, 60-70 elevated, < 60 neutral."""
    if rsi >= OVERBOUGHT_RSI:
        return "overbought"
    if rsi >= ELEVATED_RSI:
        return "elevated"
    return "neutral"


def is_swing_high(bars: Sequence[MarketBar], j: int, window: int) -> bool:
    """True when ``bars[j]`` is a swing high; needs ``window`` bars on both sides."""
    if j < window or j + window >= len(bars):
        return False
    h = bars[j].high
    return all(b.high < h for b in bars[j - window : j]) and all(
        b.high <= h for b in bars[j + 1 : j + window + 1]
    )


def has_line_of_sight(bars: Sequence[MarketBar], p1: int, p2: int) -> bool:
    """Every high strictly between ``p1`` and ``p2`` lies below the line joining their highs."""
    h1, h2 = bars[p1].high, bars[p2].high
    span = p2 - p1
    return all(bars[k].high < h1 + (h2 - h1) * (k - p1) / span for k in range(p1 + 1, p2))


@register_detector
class BearishDivergenceDetectorPlugin:
    id: str = "bearish_divergence"
    name: str = "Bearish RSI divergence"
    version: str = "1.0.0"
    description: str = (
        "Two swing highs where RSI(14) disagrees with price: regular (higher price high, lower "
        "RSI high) or hidden (lower price high, higher RSI high); stamped at the bar that "
        "confirms the second high, invalidated by a close above it."
    )
    directions: tuple[Direction, ...] = ("bearish",)
    sub_types: tuple[str, ...] = ("regular", "hidden")
    overlay_kind: str = "lines"
    default_params: Mapping[str, Any] = DEFAULT_PARAMS
    required_inputs: frozenset[str] = frozenset({"ohlcv", "rsi_14"})
    min_bars: int = 2 * DEFAULT_PARAMS["pivot_window"] + DEFAULT_PARAMS["min_separation"] + 1
    lookback_bars: int = 120
    grading_config: GradingConfig = GradingConfig(
        horizons=(5, 10, 20, 60),
        default_horizon=20,
        invalidation_rule="close_beyond_level",
        target_rule=None,
        dedup_cooldown_bars=0,
    )
    bucket_keys: tuple[str, ...] = ("sub_type", "rsi_zone")
    maturity: Maturity = "experimental"
    strategy_maturities: Mapping[str, Maturity] = {
        "regular": "experimental",
        "hidden": "experimental",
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
        window = int(p["pivot_window"])
        min_sep, max_sep = int(p["min_separation"]), int(p["max_separation"])
        gap = float(p["min_rsi_gap"])

        pivots: list[int] = []  # confirmed swing highs with RSI, ascending
        signals: list[DetectedSignal] = []
        for c in range(2 * window, len(bars)):
            j = c - window
            if not is_swing_high(bars, j, window) or bars[j].rsi_14 is None:
                continue
            rsi2 = float(bars[j].rsi_14)  # type: ignore[arg-type]
            found: set[str] = set()
            for p1 in reversed(pivots):
                sep = j - p1
                if sep < min_sep:
                    continue
                if sep > max_sep:
                    break
                rsi1 = float(bars[p1].rsi_14)  # type: ignore[arg-type]
                h1, h2 = bars[p1].high, bars[j].high
                if h2 > h1 and rsi2 < rsi1 - gap:
                    sub_type = "regular"
                elif h2 < h1 and rsi2 > rsi1 + gap:
                    sub_type = "hidden"
                else:
                    continue
                if sub_type in found or not has_line_of_sight(bars, p1, j):
                    continue
                found.add(sub_type)
                if c < start_idx or bars[c].close >= h2:
                    continue
                signals.append(self._signal(bars, p1, j, c, sub_type, rsi1, rsi2, p_hash))
            pivots.append(j)
        return signals

    def _signal(
        self,
        bars: Sequence[MarketBar],
        p1: int,
        p2: int,
        c: int,
        sub_type: str,
        rsi1: float,
        rsi2: float,
        p_hash: str,
    ) -> DetectedSignal:
        return DetectedSignal(
            detector_id=self.id,
            detector_version=self.version,
            params_hash=p_hash,
            dedup_key=f"{bars[p1].date.isoformat()}:{bars[p2].date.isoformat()}:{sub_type}",
            sub_type=sub_type,
            direction="bearish",
            signal_index=c,
            signal_date=bars[c].date,
            signal_timestamp=date_to_unix_seconds(bars[c].date),
            entry_price=bars[c].close,
            invalidation_level=bars[p2].high,
            target_level=None,
            geometry={
                "p1": {
                    "timestamp": date_to_unix_seconds(bars[p1].date),
                    "price": bars[p1].high,
                    "rsi": rsi1,
                },
                "p2": {
                    "timestamp": date_to_unix_seconds(bars[p2].date),
                    "price": bars[p2].high,
                    "rsi": rsi2,
                },
            },  # fmt: skip
            context={"separation_bars": p2 - p1, "rsi_gap": abs(rsi1 - rsi2)},
            bucket={"sub_type": sub_type, "rsi_zone": classify_rsi_zone(rsi1)},
        )
