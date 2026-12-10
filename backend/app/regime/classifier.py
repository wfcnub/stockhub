"""Causal 5-state market regime classifier (#144, Mirabel's spec on the issue).

Every input on day t uses closes up to and including t only:

- trend: index close vs its SMA200, and the sign of the 20-day change of its SMA50;
- volatility: the 20-day realized volatility, as a percentile of its trailing 252 values;
- breadth: the share of index members closing above their own SMA50.

Rules, in order: crisis, bear, bull_volatile, bull, else neutral. A new state must hold
``confirm_days`` consecutive days before the confirmed state flips (hysteresis); both the raw
and the confirmed state are kept. Thresholds are versioned parameters (``REGIME_PARAMS``), so a
change ships as a new ``regime_version`` and old tags stay reproducible.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

STATES = ("crisis", "bear", "bull_volatile", "bull", "neutral")


@dataclass(frozen=True)
class RegimeParams:
    sma_long: int = 200
    sma_mid: int = 50
    slope_days: int = 20
    vol_days: int = 20
    vol_window: int = 252
    crisis_vol_pct: float = 90.0
    volatile_vol_pct: float = 75.0
    bull_breadth: float = 0.5
    confirm_days: int = 3


CURRENT_VERSION = "1.0.0"
REGIME_PARAMS: dict[str, RegimeParams] = {"1.0.0": RegimeParams()}


@dataclass
class RegimeDay:
    date: date
    close: float
    sma200: float | None
    sma50_slope: float | None
    vol_pct: float | None
    breadth: float | None
    raw_state: str | None
    state: str | None


def raw_state(
    close: float,
    sma200: float | None,
    slope: float | None,
    vol_pct: float | None,
    breadth: float | None,
    p: RegimeParams,
) -> str | None:
    """The unconfirmed state of one day; None until SMA200 exists.

    A missing volatility percentile fails the volatility conditions. A missing breadth (fewer
    than the minimum members with an SMA50 that day) leaves ``bull`` to trend and slope alone.
    """
    if sma200 is None:
        return None
    above, below = close > sma200, close < sma200
    if vol_pct is not None and vol_pct >= p.crisis_vol_pct and below:
        return "crisis"
    if below and slope is not None and slope < 0:
        return "bear"
    if above and vol_pct is not None and vol_pct >= p.volatile_vol_pct:
        return "bull_volatile"
    if above and slope is not None and slope > 0 and (breadth is None or breadth >= p.bull_breadth):
        return "bull"
    return "neutral"


def confirm(raw: Sequence[str | None], days: int) -> list[str | None]:
    """Hysteresis: the confirmed state flips only after ``days`` equal raw states in a row."""
    out: list[str | None] = []
    current: str | None = None
    run_state: str | None = None
    run = 0
    for state in raw:
        if state is None:
            out.append(current)
            continue
        run = run + 1 if state == run_state else 1
        run_state = state
        if current is None or (state != current and run >= days):
            current = state
        out.append(current)
    return out


def _percentile_of_last(window: np.ndarray) -> float:
    """Share (in %) of the window at or below its last value."""
    last = window[-1]
    return float(np.mean(window <= last) * 100.0)


def classify(
    closes: pd.Series,
    breadth: Mapping[date, float] | None = None,
    params: RegimeParams | None = None,
) -> list[RegimeDay]:
    """Classify each day of an index close series (date index, ascending)."""
    p = params or REGIME_PARAMS[CURRENT_VERSION]
    closes = closes.astype(float).sort_index()
    breadth = breadth or {}
    sma200 = closes.rolling(p.sma_long, min_periods=p.sma_long).mean()
    sma50 = closes.rolling(p.sma_mid, min_periods=p.sma_mid).mean()
    slope = sma50 - sma50.shift(p.slope_days)
    log_ret = np.log(closes / closes.shift(1))
    vol = log_ret.rolling(p.vol_days, min_periods=p.vol_days).std() * math.sqrt(252)
    vol_pct = vol.rolling(p.vol_window, min_periods=p.vol_window).apply(
        _percentile_of_last, raw=True
    )

    def opt(x: float) -> float | None:
        return None if x is None or (isinstance(x, float) and math.isnan(x)) else float(x)

    days: list[RegimeDay] = []
    for d, c in closes.items():
        day = d.date() if hasattr(d, "date") else d
        s200, sl, vp = opt(sma200[d]), opt(slope[d]), opt(vol_pct[d])
        b = breadth.get(day)
        days.append(
            RegimeDay(day, float(c), s200, sl, vp, b, raw_state(float(c), s200, sl, vp, b, p), None)
        )
    for day, state in zip(days, confirm([x.raw_state for x in days], p.confirm_days)):
        day.state = state
    return days


def flips_per_year(states: Sequence[str | None], dates: Sequence[date]) -> float | None:
    """Confirmed-state changes per year over the tagged span."""
    tagged = [(d, s) for d, s in zip(dates, states) if s is not None]
    if len(tagged) < 2:
        return None
    flips = sum(1 for (_, a), (_, b) in zip(tagged, tagged[1:]) if a != b)
    years = (tagged[-1][0] - tagged[0][0]).days / 365.25
    return flips / years if years > 0 else None
