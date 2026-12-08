"""Deterministic synthetic OHLCV + RSI(14) dataset for testing and offline evaluation.

Generates multi-ticker daily series containing:
- Realistic random-walk segments with Wilder RSI(14),
- Embedded bullish divergence motifs (regular and hidden),
- Embedded converging triangle formations with bullish and bearish breakouts.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np

from app.evaluation.evaluator import EvalBar


def _wilder_rsi(closes: np.ndarray, period: int = 14) -> list[float | None]:
    """Plain Wilder RSI(14) matching StockHub's indicator definition."""
    n = len(closes)
    out: list[float | None] = [None] * n
    if n <= period:
        return out

    deltas = np.diff(closes)
    gains = np.where(deltas > 0.0, deltas, 0.0)
    losses = np.where(deltas < 0.0, -deltas, 0.0)

    avg_gain = float(np.mean(gains[:period]))
    avg_loss = float(np.mean(losses[:period]))

    def _rsi_val(g: float, loss_val: float) -> float:
        if loss_val == 0.0:
            return 100.0 if g > 0.0 else 50.0
        rs = g / loss_val
        return 100.0 - (100.0 / (1.0 + rs))

    out[period] = _rsi_val(avg_gain, avg_loss)
    for i in range(period, len(deltas)):
        avg_gain = ((avg_gain * (period - 1)) + float(gains[i])) / period
        avg_loss = ((avg_loss * (period - 1)) + float(losses[i])) / period
        out[i + 1] = _rsi_val(avg_gain, avg_loss)
    return out


def _trading_dates(start: date, count: int) -> list[date]:
    days: list[date] = []
    cur = start
    while len(days) < count:
        if cur.weekday() < 5:
            days.append(cur)
        cur += timedelta(days=1)
    return days


def _build_triangle_segment(
    *,
    rng: np.random.Generator,
    base_price: float,
    direction: str,
    post_drift: float,
) -> tuple[list[float], list[float], list[float], list[float]]:
    """Build a 60-bar converging symmetrical triangle + 30-bar post-breakout segment."""
    n_form = 60
    highs: list[float] = []
    lows: list[float] = []
    closes: list[float] = []
    volumes: list[float] = []

    # Converging upper/lower envelopes with clear 3-bar swing pivots
    # Upper: base * 1.12 -> base * 1.03; Lower: base * 0.88 -> base * 0.97
    upper_peaks = {8, 22, 36, 48}
    lower_troughs = {14, 28, 42, 53}

    for i in range(n_form - 1):
        frac = i / (n_form - 1)
        upper = base_price * (1.12 - 0.09 * frac)
        lower = base_price * (0.88 + 0.09 * frac)
        mid = 0.5 * (upper + lower)

        if i in upper_peaks:
            h = upper
            c = upper - (upper - lower) * 0.15
            lo = mid
        elif i in lower_troughs:
            lo = lower
            c = lower + (upper - lower) * 0.15
            h = mid
        else:
            # Oscillate smoothly inside the channel without piercing boundaries
            phase = np.sin(2.0 * np.pi * i / 14.0)
            c = mid + 0.25 * (upper - lower) * float(phase)
            h = min(upper * 0.992, c + (upper - lower) * 0.12)
            lo = max(lower * 1.008, c - (upper - lower) * 0.12)
        highs.append(float(h))
        lows.append(float(lo))
        closes.append(float(c))
        volumes.append(float(1_000_000.0 * rng.uniform(0.8, 1.2)))

    # Bar 59: clean breakout bar
    upper_last = base_price * 1.03
    lower_last = base_price * 0.97
    if direction == "bullish":
        c_brk = upper_last * 1.025
        h_brk = c_brk * 1.01
        l_brk = upper_last * 0.995
    else:
        c_brk = lower_last * 0.975
        l_brk = c_brk * 0.99
        h_brk = lower_last * 1.005

    highs.append(float(h_brk))
    lows.append(float(l_brk))
    closes.append(float(c_brk))
    volumes.append(float(2_200_000.0))

    # 30 post-breakout bars
    cur = c_brk
    for _ in range(30):
        step = float(rng.normal(post_drift, 0.014))
        cur = max(50.0, cur * (1.0 + step))
        spread = cur * float(rng.uniform(0.008, 0.018))
        highs.append(cur + spread)
        lows.append(max(10.0, cur - spread))
        closes.append(cur)
        volumes.append(float(1_100_000.0 * rng.uniform(0.7, 1.4)))

    return highs, lows, closes, volumes


def _build_synthetic_ticker(
    *,
    rng: np.random.Generator,
    start_date: date,
    base_price: float,
    include_bullish_triangle: bool,
    include_bearish_triangle: bool,
) -> list[EvalBar]:
    """Generate ~320 daily bars with mean-reverting swings (divergences) and triangles."""
    highs: list[float] = []
    lows: list[float] = []
    closes: list[float] = []
    volumes: list[float] = []

    # 140 bars of oscillating random walk with periodic sharp selloffs that
    # naturally generate regular and hidden bullish RSI divergences.
    price = base_price
    for i in range(140):
        cycle = -0.008 * np.sin(2.0 * np.pi * i / 28.0)
        shock = float(rng.normal(0.0005 + float(cycle), 0.018))
        price = max(50.0, price * (1.0 + shock))
        spread = price * float(rng.uniform(0.007, 0.02))
        highs.append(price + spread)
        lows.append(max(10.0, price - spread))
        closes.append(price)
        volumes.append(float(1_000_000.0 * rng.uniform(0.7, 1.5)))

    if include_bullish_triangle:
        th, tl, tc, tv = _build_triangle_segment(
            rng=rng,
            base_price=closes[-1],
            direction="bullish",
            post_drift=0.0025,
        )
        highs.extend(th)
        lows.extend(tl)
        closes.extend(tc)
        volumes.extend(tv)

    if include_bearish_triangle:
        th, tl, tc, tv = _build_triangle_segment(
            rng=rng,
            base_price=closes[-1],
            direction="bearish",
            post_drift=-0.0025,
        )
        highs.extend(th)
        lows.extend(tl)
        closes.extend(tc)
        volumes.extend(tv)

    # Trailing random walk bars so late signals still have 20-bar forward windows
    price = closes[-1]
    for _ in range(40):
        shock = float(rng.normal(0.0003, 0.015))
        price = max(50.0, price * (1.0 + shock))
        spread = price * float(rng.uniform(0.007, 0.016))
        highs.append(price + spread)
        lows.append(max(10.0, price - spread))
        closes.append(price)
        volumes.append(float(1_000_000.0 * rng.uniform(0.7, 1.4)))

    close_arr = np.array(closes, dtype=np.float64)
    rsis = _wilder_rsi(close_arr, period=14)
    dates = _trading_dates(start_date, len(closes))

    return [
        EvalBar(
            date=d,
            high=h,
            low=lo,
            close=c,
            volume=v,
            rsi=r,
        )
        for d, h, lo, c, v, r in zip(dates, highs, lows, closes, volumes, rsis)
    ]


def generate_synthetic_dataset(
    *,
    num_tickers: int = 12,
    seed: int = 42,
    start_date: date = date(2024, 1, 2),
) -> dict[str, list[EvalBar]]:
    """Generate a deterministic synthetic multi-ticker dataset for offline evaluation."""
    rng = np.random.default_rng(seed)
    dataset: dict[str, list[EvalBar]] = {}
    for idx in range(num_tickers):
        symbol = f"SYN{idx + 1:02d}.JK"
        base_price = float(rng.uniform(500.0, 5000.0))
        dataset[symbol] = _build_synthetic_ticker(
            rng=rng,
            start_date=start_date,
            base_price=base_price,
            include_bullish_triangle=(idx % 2 == 0),
            include_bearish_triangle=(idx % 2 == 1),
        )
    return dataset
