"""Builders shared by the divergence and triangle detector tests. No database, no network.

The detectors are tested through their pure parts: `DivergenceDetectorService.detect_for_ticker`
takes `points=` and `TriangleDetectorService` is given bars by replacing `_fetch_prices`. The
service is built with `db=None`, which both paths never touch.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, cast

from sqlalchemy.orm import Session

from app.services.divergence_detector import (
    DivergenceConfig,
    DivergenceDetectorService,
    PriceRsiPoint,
)
from app.services.triangle_detector import PriceBar, TriangleConfig, TriangleDetectorService
from tests.reference.indicators_stdlib import rsi as reference_rsi

D0 = date(2025, 1, 1)
NO_DB = cast(Session, None)

CONFIRMED = "BULLISH_CONFIRMED"
AGGRESSIVE = "BULLISH_AGGRESSIVE"
EMERGING = "BULLISH_EMERGING"

DIVERGENCE_EVENT_KEYS = {
    "strategy_type",
    "type",
    "logic_type",
    "line_style",
    "color_hex",
    "grade",
    "confirmation_degree",
    "p1",
    "p2",
    "trough_timestamp",
    "confirmation_timestamp",
    "signal_timestamp",
    "invalidation_level",
    "action",
}
TRIANGLE_EVENT_KEYS = {
    "triangle_type",
    "state",
    "breakout_direction",
    "line_style",
    "color_hex",
    "confidence_level",
    "confidence_score",
    "upper_touch_count",
    "lower_touch_count",
    "total_touch_count",
    "breakout_close_count",
    "volume_ratio",
    "upper_line",
    "lower_line",
    "formation_start_timestamp",
    "apex_timestamp",
    "signal_timestamp",
    "invalidation_level",
    "action",
}


def ts(day: date) -> int:
    """Unix seconds of a date at 00:00 UTC (what the detectors put in their events)."""
    return int(datetime.combine(day, time.min, tzinfo=timezone.utc).timestamp())


def day_ts(index: int) -> int:
    """Timestamp of bar `index` in a series that starts at D0 with one bar per calendar day."""
    return ts(D0 + timedelta(days=index))


# ---------------------------------------------------------------- divergence


def divergence_detector(config: DivergenceConfig | None = None) -> DivergenceDetectorService:
    return DivergenceDetectorService(NO_DB, config)


def make_points(lows: Sequence[float], rsis: Sequence[float]) -> list[PriceRsiPoint]:
    """Hand-made series: close = low + 1, one bar per calendar day from D0."""
    assert len(lows) == len(rsis)
    return [
        PriceRsiPoint(D0 + timedelta(days=i), float(low), float(low) + 1.0, float(r))
        for i, (low, r) in enumerate(zip(lows, rsis))
    ]


def closes_from_legs(
    legs: Sequence[tuple[int, float]], noise_seed: int, start: float = 1000.0, noise: float = 0.006
) -> list[float]:
    """Zig-zag price path: each leg is (length, drift per bar), plus seeded gaussian noise."""
    rng = random.Random(noise_seed)
    price, out = start, []
    for length, drift in legs:
        for _ in range(length):
            price = max(1.0, price * (1.0 + drift + rng.gauss(0.0, noise)))
            out.append(price)
    return out


def points_from_closes(closes: Sequence[float], wick_seed: int = 0) -> list[PriceRsiPoint]:
    """Price/RSI(14) points as the DB join would produce them (warm-up bars without RSI dropped)."""
    rsi_values = reference_rsi(list(closes), 14)
    rng = random.Random(wick_seed)
    points = []
    for i, close in enumerate(closes):
        if math.isnan(rsi_values[i]):
            continue
        low = close * (1.0 - abs(rng.gauss(0.0, 0.004)))
        points.append(PriceRsiPoint(D0 + timedelta(days=i), low, close, rsi_values[i]))
    return points


def event_key(event: dict[str, Any]) -> tuple[int, int, str]:
    return event["p1"]["timestamp"], event["p2"]["timestamp"], event["type"]


def position_of(points: Sequence[PriceRsiPoint], timestamp: int) -> int:
    for i, point in enumerate(points):
        if ts(point.date) == timestamp:
            return i
    raise AssertionError(f"timestamp {timestamp} is not a bar of the series")


# Hand-made series (checked by hand against the rules in divergence_detector.py):
#   idx 7  = p1: a strict low (90 < the five lows before it) whose next 14 lows are higher,
#            RSI 25, the lowest RSI of its +-5 bars  -> "historical" pivot (right count >= 5).
#   idx 22 = p2: a lower low (85), RSI 30 (higher than p1) and the lowest RSI of its window.
BASE_LOWS = [
    100,
    99,
    98,
    97,
    96,
    95,
    94,
    90,
    92,
    93,
    94,
    95,
    96,
    97,
    98,
    99,
    100,
    99,
    98,
    97,
    96,
    95,
]
BASE_RSI = [50, 48, 46, 44, 42, 40, 38, 25, 30, 34, 38, 42, 46, 50, 52, 54, 56, 50, 46, 42, 40, 38]
P1, P2 = 7, 22


def regular_series(right_bars: int) -> list[PriceRsiPoint]:
    """Regular bullish divergence p1=7, p2=22 followed by `right_bars` bars that stay above p2."""
    lows = BASE_LOWS + [85, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96][: right_bars + 1]
    rsis = BASE_RSI + [30, 33, 36, 38, 40, 42, 44, 46, 48, 50, 52, 54][: right_bars + 1]
    return make_points(lows, rsis)


# ---------------------------------------------------------------- triangle


def triangle_detector(
    bars: Sequence[PriceBar], config: TriangleConfig | None = None
) -> TriangleDetectorService:
    service = TriangleDetectorService(NO_DB, config)
    service._fetch_prices = lambda ticker_id: list(bars)  # type: ignore[method-assign]
    return service


def triangle_bars(
    n: int = 60,
    upper_start: float = 1100.0,
    upper_slope: float = -1.5,
    lower_start: float = 900.0,
    lower_slope: float = 1.5,
    period: int = 6,
    last_close: float | None = None,
    noise_seed: int | None = None,
    noise: float = 0.0,
) -> list[PriceBar]:
    """Bars hugging an upper and a lower line.

    Every `period`-th bar touches a line, the bars in between stay 12-14 away from it, closes sit
    mid-channel. `last_close` replaces the final close (and widens that bar to include it).
    """
    rng = random.Random(noise_seed)
    bars = []
    for i in range(n):
        upper = upper_start + upper_slope * i
        lower = lower_start + lower_slope * i
        peak = i % period == 0 and 0 < i < n - 1
        trough = i % period == period // 2 and i < n - 1
        high = upper if peak else upper - 12 - (i % 3)
        low = lower if trough else lower + 12 + (i % 3)
        close = (upper + lower) / 2
        if noise:
            high += abs(rng.gauss(0.0, noise))
            low -= abs(rng.gauss(0.0, noise))
            high, low = max(high, low), min(high, low)
        bars.append(PriceBar(D0 + timedelta(days=i), high, low, close, 1000.0 + i))
    if last_close is not None:
        last = bars[-1]
        bars[-1] = PriceBar(
            last.date,
            max(last.high, last_close),
            min(last.low, last_close),
            last_close,
            last.volume * 2 if last.volume else None,
        )
    return bars


def converging_bars(
    apex_index: int,
    apex_price: float,
    upper_slope_pct: float,
    lower_slope_pct: float,
    last_close_move: float | None = None,
    period: int = 6,
    noise_seed: int | None = None,
    noise: float = 0.0,
) -> list[PriceBar]:
    """Channel whose two lines meet at (apex_index, apex_price); slopes are percent of the apex
    price per bar. `last_close_move` puts the final close that fraction above (+) the upper line
    or below (-) the lower line, as a fraction of the apex price; None leaves it mid-channel."""
    n = 60
    upper_slope = apex_price * upper_slope_pct / 100.0
    lower_slope = apex_price * max(lower_slope_pct, upper_slope_pct + 0.1) / 100.0
    upper_start = apex_price - upper_slope * apex_index
    lower_start = apex_price - lower_slope * apex_index
    last_close = None
    if last_close_move is not None:
        edge = (
            upper_start + upper_slope * (n - 1)
            if last_close_move >= 0
            else lower_start + lower_slope * (n - 1)
        )
        last_close = edge + apex_price * last_close_move
    return triangle_bars(
        n, upper_start, upper_slope, lower_start, lower_slope, period, last_close, noise_seed, noise
    )


def random_walk_bars(seed: int, n: int = 60, vol: float = 0.015) -> list[PriceBar]:
    rng = random.Random(seed)
    price, bars = 1000.0, []
    for i in range(n):
        price = max(1.0, price * (1.0 + rng.gauss(0.0, vol)))
        high = price * (1.0 + abs(rng.gauss(0.0, 0.006)))
        low = price * (1.0 - abs(rng.gauss(0.0, 0.006)))
        volume = None if rng.random() < 0.05 else float(rng.randint(0, 5000))
        bars.append(PriceBar(D0 + timedelta(days=i), high, low, price, volume))
    return bars
