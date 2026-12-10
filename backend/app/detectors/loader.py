"""Streaming per-ticker bar loader for low-memory historical scans (#131)."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import Any

from sqlalchemy import and_, text
from sqlalchemy.orm import Session

from app.detectors.base import MarketBar
from app.evaluation.loader import _normalize_requested_symbols
from app.models import DailyPrice, Index, TechnicalIndicator, Ticker, in_index
from app.services.divergence_detector import RSI_WINDOW_PERIOD

DEFAULT_REQUIRED_INPUTS: frozenset[str] = frozenset({"ohlcv", "rsi_14"})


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


def stream_ticker_bars(
    db: Session,
    *,
    index_code: str | None = None,
    symbols: Sequence[str] | None = None,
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

    if read_only:
        bind = db.get_bind()
        if bind is not None and bind.dialect.name == "postgresql":
            db.execute(text("SET TRANSACTION READ ONLY"))

    ticker_query = db.query(
        Ticker.id,
        Ticker.symbol,
        Ticker.is_active,
        Index.code.label("index_code"),
        Ticker.exchange,
        Ticker.asset_class,
    ).outerjoin(Index, Index.id == Ticker.index_id)

    if active_only:
        ticker_query = ticker_query.filter(Ticker.is_active.is_(True))
    if index_code is not None:
        ticker_query = ticker_query.filter(in_index(index_code, active_only=active_only))
    if symbols:
        normalized = _normalize_requested_symbols(db, symbols, index_code=index_code)
        ticker_query = ticker_query.filter(Ticker.symbol.in_(normalized))

    tickers = ticker_query.order_by(Ticker.symbol.asc()).all()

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

        bars: list[MarketBar] = []
        for row in rows:
            if row.high is None or row.low is None or row.close is None:
                continue
            indicators: dict[str, float] = {}
            if need_rsi and row.rsi_14 is not None:
                indicators["rsi_14"] = float(row.rsi_14)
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
