"""Multi-timeframe confluence: a daily trigger in the direction of the weekly trend (#150).

The weekly trend comes from completed ISO weeks only (the week's last daily close), so a bar
never sees its own unfinished week:

- weekly uptrend: last completed weekly close above its ``weekly_sma``-week SMA, and that SMA
  higher than one week earlier. Downtrend is the mirror.
- daily trigger: the close crosses the ``daily_sma``-day SMA in the weekly direction (previous
  close at or beyond the previous SMA, current close past the current SMA), i.e. a pullback
  inside the weekly trend that resumes (Elder, *Trading for a Living*: triple screen idea, the
  longer timeframe sets the side, the shorter one times the entry).

Sub-types ``bullish_resume`` and ``bearish_resume``. Invalidation: a close beyond the extreme
low (bullish) or high (bearish) of the last ``stop_bars`` bars. No target. Buckets: sub_type;
``weekly_strength`` (``strong`` when the weekly close is at least ``strong_pct`` percent past
its SMA, else ``moderate``); ``pullback`` (``short`` when the close sat on the wrong side of
the daily SMA for at most ``short_pullback`` bars before the cross, ``long`` otherwise).

Causal: bar ``i`` uses daily bars up to ``i`` and weeks that ended before bar ``i``'s week.
The dedup key is the signal date, so it does not depend on the scan window.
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
    "weekly_sma": 10,
    "daily_sma": 20,
    "short_pullback": 3,
    "stop_bars": 10,
    "strong_pct": 5.0,
}


def _merge(params: Mapping[str, Any] | None) -> dict[str, Any]:
    merged = dict(DEFAULT_PARAMS)
    if params:
        merged.update({k: v for k, v in params.items() if k in DEFAULT_PARAMS})
    return merged


def weekly_closes(bars: Sequence[MarketBar]) -> tuple[list[float], list[int]]:
    """Closes of each ISO week in order, and per bar the count of weeks completed before it.

    ``done[i]`` is the number of weeks in ``closes`` that ended before bar ``i``'s week, so
    ``closes[: done[i]]`` is what bar ``i`` may see.
    """
    closes: list[float] = []
    done: list[int] = []
    prev_key: tuple[int, int] | None = None
    for b in bars:
        iso = b.date.isocalendar()
        key = (iso[0], iso[1])
        if key != prev_key:
            closes.append(b.close)
            prev_key = key
        else:
            closes[-1] = b.close
        done.append(len(closes) - 1)
    return closes, done


def weekly_trend(
    closes: Sequence[float], n_done: int, period: int
) -> tuple[Direction, float] | None:
    """Direction and percent distance of the last completed week vs its SMA; None if flat."""
    if n_done < period + 1:
        return None
    sma_now = sum(closes[n_done - period : n_done]) / period
    sma_prev = sum(closes[n_done - period - 1 : n_done - 1]) / period
    last = closes[n_done - 1]
    if sma_now <= 0:
        return None
    dist = (last / sma_now - 1.0) * 100.0
    if last > sma_now and sma_now > sma_prev:
        return "bullish", dist
    if last < sma_now and sma_now < sma_prev:
        return "bearish", -dist
    return None


@register_detector
class MtfConfluenceDetectorPlugin:
    id: str = "mtf_confluence"
    name: str = "Multi-timeframe confluence"
    version: str = "1.0.0"
    description: str = (
        "Daily close crosses its 20-day SMA in the direction of the weekly trend "
        "(completed weeks: close vs a rising or falling 10-week SMA)."
    )
    directions: tuple[Direction, ...] = ("bullish", "bearish")
    sub_types: tuple[str, ...] = ("bullish_resume", "bearish_resume")
    overlay_kind: str = "markers"
    default_params: Mapping[str, Any] = DEFAULT_PARAMS
    required_inputs: frozenset[str] = frozenset({"ohlcv"})
    min_bars: int = 80
    lookback_bars: int = 120
    grading_config: GradingConfig = GradingConfig(
        horizons=(5, 10, 20, 60),
        default_horizon=20,
        invalidation_rule="close_beyond_level",
        target_rule=None,
        dedup_cooldown_bars=0,
    )
    bucket_keys: tuple[str, ...] = ("sub_type", "weekly_strength", "pullback")
    maturity: Maturity = "experimental"
    strategy_maturities: Mapping[str, Maturity] = {
        "bullish_resume": "experimental",
        "bearish_resume": "experimental",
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
        stop_bars = int(p["stop_bars"])
        strong_pct = float(p["strong_pct"])
        daily = sma_close(bars, int(p["daily_sma"]))
        closes, done = weekly_closes(bars)
        signals: list[DetectedSignal] = []
        for i in range(max(1, start_idx), len(bars)):
            s_now, s_prev = daily[i], daily[i - 1]
            if s_now is None or s_prev is None:
                continue
            c_now, c_prev = bars[i].close, bars[i - 1].close
            if c_prev <= s_prev and c_now > s_now:
                cross: Direction = "bullish"
            elif c_prev >= s_prev and c_now < s_now:
                cross = "bearish"
            else:
                continue
            wk = weekly_trend(closes, done[i], int(p["weekly_sma"]))
            if wk is None or wk[0] != cross:
                continue
            window = bars[max(0, i - stop_bars + 1) : i + 1]
            if cross == "bullish":
                invalidation = min(b.low for b in window)
                if invalidation >= c_now:
                    continue
            else:
                invalidation = max(b.high for b in window)
                if invalidation <= c_now:
                    continue
            below = 0  # bars before i on the wrong side of the daily SMA
            for k in range(i - 1, max(-1, i - 61), -1):
                sk = daily[k]
                if sk is None:
                    break
                wrong = bars[k].close <= sk if cross == "bullish" else bars[k].close >= sk
                if not wrong:
                    break
                below += 1
            sub_type = f"{cross}_resume"
            signals.append(
                DetectedSignal(
                    detector_id=self.id,
                    detector_version=self.version,
                    params_hash=p_hash,
                    dedup_key=bars[i].date.isoformat(),
                    sub_type=sub_type,
                    direction=cross,
                    signal_index=i,
                    signal_date=bars[i].date,
                    signal_timestamp=date_to_unix_seconds(bars[i].date),
                    entry_price=c_now,
                    invalidation_level=invalidation,
                    target_level=None,
                    geometry={"daily_sma": s_now},
                    context={"weekly_distance_pct": round(wk[1], 4), "pullback_bars": below},
                    bucket={
                        "sub_type": sub_type,
                        "weekly_strength": "strong" if wk[1] >= strong_pct else "moderate",
                        "pullback": "short" if below <= int(p["short_pullback"]) else "long",
                    },
                )
            )
        return signals
