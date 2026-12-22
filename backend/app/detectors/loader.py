"""Streaming per-ticker bar loader for low-memory historical scans (#131)."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import Any

from sqlalchemy import and_, select, text
from sqlalchemy.orm import Session

from app.detectors.base import MarketBar
from app.evaluation.loader import _normalize_requested_symbols
from app.macro.series import index_level_series_for
from app.markets import has_equity_benchmark
from app.models import DailyPrice, Index, TechnicalIndicator, Ticker, in_index
from app.models.macro import MacroObservation, MacroSeries
from app.services.divergence_detector import RSI_WINDOW_PERIOD

DEFAULT_REQUIRED_INPUTS: frozenset[str] = frozenset({"ohlcv", "rsi_14"})


def _index_levels(
    db: Session,
    index_code: str | None,
    cache: dict[str, dict[Any, float]],
    exchange: str | None = None,
) -> dict[Any, float]:
    """Daily close of the ticker's home index by date (macro series, #150); empty if none.

    A home index without a level series (LQ45) falls back to its exchange's broad index (#278).
    """
    series = index_level_series_for(index_code, exchange)
    if series is None:
        return {}
    if series not in cache:
        rows = db.execute(
            select(MacroObservation.date, MacroObservation.value)
            .join(MacroSeries, MacroSeries.id == MacroObservation.series_id)
            .where(MacroSeries.code == series)
        ).all()
        cache[series] = {d: float(v) for d, v in rows if v is not None and v > 0}
    return cache[series]


@dataclass(frozen=True)
class TickerBarsBatch:
    """One ticker's chronologically ascending ``MarketBar`` series."""

    ticker_id: int
    symbol: str
    is_active: bool
    index_code: str | None
    bars: list[MarketBar]
    exchange: str = "IDX"
    asset_class: str = "equity"


def _ticker_query(
    db: Session,
    *,
    index_code: str | None,
    symbols: Sequence[str] | None,
    ticker_ids: Sequence[int] | None,
    active_only: bool,
) -> Any:
    query = db.query(
        Ticker.id,
        Ticker.symbol,
        Ticker.is_active,
        Index.code.label("index_code"),
        Ticker.exchange,
        Ticker.asset_class,
    ).outerjoin(Index, Index.id == Ticker.index_id)
    if active_only:
        query = query.filter(Ticker.is_active.is_(True))
    if index_code is not None:
        query = query.filter(in_index(index_code, active_only=active_only))
    if symbols:
        normalized = _normalize_requested_symbols(db, symbols, index_code=index_code)
        query = query.filter(Ticker.symbol.in_(normalized))
    if ticker_ids is not None:
        query = query.filter(Ticker.id.in_(ticker_ids))
    return query.order_by(Ticker.symbol.asc())


def select_ticker_ids(
    db: Session,
    *,
    index_code: str | None = None,
    symbols: Sequence[str] | None = None,
    ticker_ids: Sequence[int] | None = None,
    active_only: bool = True,
) -> list[int]:
    """Ids of the tickers ``stream_ticker_bars`` yields for the same arguments, in its order."""
    query = _ticker_query(
        db,
        index_code=index_code,
        symbols=symbols,
        ticker_ids=ticker_ids,
        active_only=active_only,
    )
    return [int(row.id) for row in query]


def stream_ticker_bars(
    db: Session,
    *,
    index_code: str | None = None,
    symbols: Sequence[str] | None = None,
    ticker_ids: Sequence[int] | None = None,
    active_only: bool = True,
    required_inputs: AbstractSet[str] | None = None,
    limit_bars: int | None = None,
    read_only: bool = False,
) -> Iterator[TickerBarsBatch]:
    """Yield one ticker's ``MarketBar`` series at a time to keep peak RAM bounded.

    When ``limit_bars`` is given, loads only the trailing ``limit_bars`` rows per ticker
    (returned in chronological ascending order), intended for incremental post-sync scans.
    Calls ``db.expire_all()`` after each ticker so SQLAlchemy does not accumulate objects.
    """
    inputs = required_inputs if required_inputs is not None else DEFAULT_REQUIRED_INPUTS
    need_rsi = "rsi_14" in inputs
    need_index = "index_close" in inputs
    index_cache: dict[str, dict[Any, float]] = {}

    if read_only:
        bind = db.get_bind()
        if bind is not None and bind.dialect.name == "postgresql":
            db.execute(text("SET TRANSACTION READ ONLY"))

    ticker_query = _ticker_query(
        db,
        index_code=index_code,
        symbols=symbols,
        ticker_ids=ticker_ids,
        active_only=active_only,
    )
    tickers = ticker_query.all()

    for ticker_id, symbol, is_active, idx_code, exchange, asset_class in tickers:
        base_q: Any
        if need_rsi:
            base_q = db.query(
                DailyPrice.date.label("date"),
                DailyPrice.open.label("open"),
                DailyPrice.high.label("high"),
                DailyPrice.low.label("low"),
                DailyPrice.close.label("close"),
                DailyPrice.volume.label("volume"),
                TechnicalIndicator.value.label("rsi_14"),
            ).outerjoin(
                TechnicalIndicator,
                and_(
                    TechnicalIndicator.ticker_id == DailyPrice.ticker_id,
                    TechnicalIndicator.date == DailyPrice.date,
                    TechnicalIndicator.indicator_type == "rsi",
                    TechnicalIndicator.window_period == RSI_WINDOW_PERIOD,
                ),
            )
        else:
            base_q = db.query(
                DailyPrice.date.label("date"),
                DailyPrice.open.label("open"),
                DailyPrice.high.label("high"),
                DailyPrice.low.label("low"),
                DailyPrice.close.label("close"),
                DailyPrice.volume.label("volume"),
            )

        base_q = base_q.filter(
            DailyPrice.ticker_id == ticker_id,
            DailyPrice.high.isnot(None),
            DailyPrice.low.isnot(None),
            DailyPrice.close.isnot(None),
        )

        if limit_bars is not None and limit_bars > 0:
            rows = list(reversed(base_q.order_by(DailyPrice.date.desc()).limit(limit_bars).all()))
        else:
            rows = base_q.order_by(DailyPrice.date.asc()).all()

        # A rates, credit or commodity ETF gets no equity index level: no RS line (#142).
        levels = (
            _index_levels(db, idx_code, index_cache, exchange)
            if need_index and has_equity_benchmark(symbol, exchange, asset_class)
            else {}
        )
        bars: list[MarketBar] = []
        for row in rows:
            if row.high is None or row.low is None or row.close is None:
                continue
            indicators: dict[str, float] = {}
            if need_rsi and row.rsi_14 is not None:
                indicators["rsi_14"] = float(row.rsi_14)
            if row.date in levels:
                indicators["index_close"] = levels[row.date]
            bars.append(
                MarketBar(
                    date=row.date,
                    open=float(row.open) if row.open is not None else None,
                    high=float(row.high),
                    low=float(row.low),
                    close=float(row.close),
                    volume=float(row.volume) if row.volume is not None else None,
                    indicators=indicators,
                )
            )

        yield TickerBarsBatch(
            ticker_id=int(ticker_id),
            symbol=str(symbol),
            is_active=bool(is_active),
            index_code=str(idx_code) if idx_code is not None else None,
            exchange=str(exchange or "IDX"),
            asset_class=str(asset_class or "equity"),
            bars=bars,
        )
        db.expire_all()
