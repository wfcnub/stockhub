"""Liquidity helpers for screener and signal context filtering."""

from __future__ import annotations

import statistics
from collections import defaultdict
from typing import Sequence

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.price import DailyPrice

DEFAULT_LIQUIDITY_WINDOW_BARS = 20


def compute_median_traded_value(
    bars_close_volume: Sequence[tuple[float | None, int | None]],
    window: int = DEFAULT_LIQUIDITY_WINDOW_BARS,
) -> float | None:
    """Compute the median daily traded value (``close * volume``) over the trailing ``window`` bars.

    Expects ``bars_close_volume`` ordered chronologically ascending; takes the most recent
    ``window`` entries and ignores bars with null or negative price/volume.
    """
    if window <= 0 or not bars_close_volume:
        return None

    recent = bars_close_volume[-window:]
    values: list[float] = []
    for close_val, vol_val in recent:
        if close_val is None or vol_val is None:
            continue
        c = float(close_val)
        v = float(vol_val)
        if c < 0.0 or v < 0.0:
            continue
        values.append(c * v)

    if not values:
        return None
    return float(statistics.median(values))


def fetch_ticker_median_traded_values(
    db: Session,
    ticker_ids: Sequence[int],
    window: int = DEFAULT_LIQUIDITY_WINDOW_BARS,
) -> dict[int, float]:
    """Fetch the trailing ``window``-day median ``close * volume`` per ticker in one SQL query."""
    if not ticker_ids or window <= 0:
        return {}

    ranked = (
        db.query(
            DailyPrice.ticker_id.label("ticker_id"),
            DailyPrice.close.label("close"),
            DailyPrice.volume.label("volume"),
            func.row_number()
            .over(
                partition_by=DailyPrice.ticker_id,
                order_by=DailyPrice.date.desc(),
            )
            .label("rn"),
        )
        .filter(
            DailyPrice.ticker_id.in_(list(ticker_ids)),
            DailyPrice.close.is_not(None),
            DailyPrice.volume.is_not(None),
        )
        .subquery()
    )

    rows = (
        db.query(ranked.c.ticker_id, ranked.c.close, ranked.c.volume)
        .filter(ranked.c.rn <= window)
        .all()
    )

    by_ticker: dict[int, list[float]] = defaultdict(list)
    for ticker_id, close_val, vol_val in rows:
        if close_val is None or vol_val is None:
            continue
        c = float(close_val)
        v = float(vol_val)
        if c < 0.0 or v < 0.0:
            continue
        by_ticker[int(ticker_id)].append(c * v)

    return {tid: float(statistics.median(vals)) for tid, vals in by_ticker.items() if vals}


def filter_ticker_ids_by_liquidity(
    db: Session,
    ticker_ids: Sequence[int],
    min_traded_value: float,
    window: int = DEFAULT_LIQUIDITY_WINDOW_BARS,
) -> set[int]:
    """Return the subset of ``ticker_ids`` meeting ``min_traded_value``."""
    medians = fetch_ticker_median_traded_values(db, ticker_ids, window=window)
    return {tid for tid, val in medians.items() if val >= min_traded_value}
