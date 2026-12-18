"""Flag signals that are part of a market-wide move (#354).

For a signal, ``same_day_count`` is the number of active tickers of its market that have a
signal from the same detector (and version), in the same direction, on the same date.
``same_day_share`` divides it by all active tickers of that market. The market is the one of
the #351 ratings (``app.markets.market_code``): all US stocks together, US ETFs separate.

Information only: nothing here feeds a rating, a filter or a sort order. The counts are read
at request time in one query, from stored signal events. The denominator is today's active
universe, also for a signal dated in the past.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from typing import Any, NamedTuple

from sqlalchemy import ColumnElement, case, func, select
from sqlalchemy.orm import Session

from app.markets import US_EXCHANGES
from app.models import SignalEvent, Ticker

MARKET_WIDE_MIN_SHARE_PCT = 5
MARKET_WIDE_MIN_COUNT = 10


class SameDayKey(NamedTuple):
    market: str
    detector_id: str
    detector_version: str
    direction: str
    signal_date: date


def is_market_wide(count: int, active: int) -> bool:
    """5% or more of the market's active tickers and at least 10 of them."""
    # Integer comparison: exactly 5% must pass.
    return count >= MARKET_WIDE_MIN_COUNT and count * 100 >= MARKET_WIDE_MIN_SHARE_PCT * active


def same_day_fields(count: int = 0, active: int = 0) -> dict[str, Any]:
    return {
        "same_day_count": count,
        "same_day_share": round(count / active, 4) if active else 0.0,
        "market_wide": is_market_wide(count, active),
    }


def market_code_sql() -> ColumnElement[str]:
    """``app.markets.market_code`` of a ``Ticker`` row, as SQL."""
    exchange = func.upper(func.trim(Ticker.exchange))
    return case(
        (
            exchange.in_(sorted(US_EXCHANGES)),
            case((func.lower(Ticker.asset_class) == "etf", "US_ETF"), else_="US_EQ"),
        ),
        else_=exchange,
    )


def load_same_day(db: Session, keys: Iterable[SameDayKey]) -> dict[SameDayKey, dict[str, Any]]:
    """``same_day_*`` and ``market_wide`` per key, in one query for any number of keys."""
    wanted = set(keys)
    if not wanted:
        return {}
    market = market_code_sql()
    universe = (
        select(market.label("market"), func.count().label("active"))
        .select_from(Ticker)
        .where(Ticker.is_active.is_(True))
        .group_by(market)
        .subquery()
    )
    event_cols = (
        SignalEvent.detector_id,
        SignalEvent.detector_version,
        SignalEvent.direction,
        SignalEvent.signal_date,
    )
    # Counted before the join to the universe: joined on the market CASE first, PostgreSQL
    # expects a handful of tickers and reads every ticker's signals one by one.
    counts = (
        select(
            market.label("market"),
            *event_cols,
            func.count(SignalEvent.ticker_id.distinct()).label("same_day"),
        )
        .select_from(SignalEvent)
        .join(Ticker, Ticker.id == SignalEvent.ticker_id)
        .where(
            Ticker.is_active.is_(True),
            # Two list filters, not (detector, version, direction, date) tuples: PostgreSQL
            # expands tuples into a long OR chain. The extra groups are dropped below.
            SignalEvent.detector_id.in_({k.detector_id for k in wanted}),
            SignalEvent.signal_date.in_({k.signal_date for k in wanted}),
        )
        .group_by(market, *event_cols)
        .subquery()
    )
    rows = db.execute(
        select(*counts.c, universe.c.active).join(universe, universe.c.market == counts.c.market)
    ).all()
    found = {SameDayKey(*row[:5]): same_day_fields(int(row[5]), int(row[6])) for row in rows}
    return {key: found.get(key, same_day_fields()) for key in wanted}
