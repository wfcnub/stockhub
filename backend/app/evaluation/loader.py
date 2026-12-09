"""Read-only database loader for signal evaluation.

Never writes to the database: sets PostgreSQL transactions to READ ONLY and
reads only `tickers`, `daily_prices`, and `technical_indicators` (RSI-14).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import and_, text
from sqlalchemy.orm import Session

from app.evaluation.evaluator import EvalBar
from app.models import DailyPrice, Index, TechnicalIndicator, Ticker
from app.services.divergence_detector import RSI_WINDOW_PERIOD


@dataclass(frozen=True)
class LoadedBars:
    """Loaded bars plus active/inactive counts for survivorship reporting."""

    bars_by_symbol: dict[str, list[EvalBar]]
    active_symbols: set[str]
    inactive_with_bars: int
    inactive_without_bars: int


def _normalize_requested_symbols(
    db: Session,
    symbols: Sequence[str],
    *,
    index_code: str | None = None,
) -> list[str]:
    """Normalize `--symbols` values to match bare DB symbols (stripping exchange suffixes)."""
    suffix_query = db.query(Index.yfinance_suffix).filter(
        Index.yfinance_suffix.isnot(None), Index.yfinance_suffix != ""
    )
    if index_code is not None:
        suffix_query = suffix_query.filter(Index.code == index_code.upper())

    suffixes = sorted(
        {s.strip().upper() for (s,) in suffix_query.distinct().all() if s and s.strip()} | {".JK"},
        key=len,
        reverse=True,
    )

    candidates: list[str] = []
    seen: set[str] = set()
    for raw in symbols:
        sym = raw.strip().upper()
        if not sym:
            continue
        stripped = sym
        for suffix in suffixes:
            if stripped.endswith(suffix) and len(stripped) > len(suffix):
                stripped = stripped[: -len(suffix)]
                break
        for item in (stripped, sym):
            if item not in seen:
                seen.add(item)
                candidates.append(item)
    return candidates


def load_bars_with_metadata(
    db: Session,
    *,
    index_code: str | None = None,
    symbols: Sequence[str] | None = None,
    active_only: bool = True,
) -> LoadedBars:
    """Load OHLCV + RSI(14) series per ticker plus active/inactive metadata in read-only mode."""
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        db.execute(text("SET TRANSACTION READ ONLY"))

    ticker_query = db.query(Ticker.id, Ticker.symbol, Ticker.is_active)
    if active_only:
        ticker_query = ticker_query.filter(Ticker.is_active.is_(True))
    if index_code is not None:
        ticker_query = ticker_query.join(Index, Index.id == Ticker.index_id).filter(
            Index.code == index_code.upper()
        )
    if symbols:
        normalized = _normalize_requested_symbols(db, symbols, index_code=index_code)
        ticker_query = ticker_query.filter(Ticker.symbol.in_(normalized))

    tickers = ticker_query.order_by(Ticker.symbol.asc()).all()
    if not tickers:
        return LoadedBars(
            bars_by_symbol={},
            active_symbols=set(),
            inactive_with_bars=0,
            inactive_without_bars=0,
        )

    bars_by_symbol: dict[str, list[EvalBar]] = {}
    active_symbols: set[str] = set()
    inactive_with_bars = 0
    inactive_without_bars = 0

    for ticker_id, symbol, is_active in tickers:
        if is_active:
            active_symbols.add(symbol)

        rows = (
            db.query(
                DailyPrice.date.label("date"),
                DailyPrice.high.label("high"),
                DailyPrice.low.label("low"),
                DailyPrice.close.label("close"),
                DailyPrice.volume.label("volume"),
                TechnicalIndicator.value.label("rsi"),
            )
            .outerjoin(
                TechnicalIndicator,
                and_(
                    TechnicalIndicator.ticker_id == DailyPrice.ticker_id,
                    TechnicalIndicator.date == DailyPrice.date,
                    TechnicalIndicator.indicator_type == "rsi",
                    TechnicalIndicator.window_period == RSI_WINDOW_PERIOD,
                ),
            )
            .filter(
                DailyPrice.ticker_id == ticker_id,
                DailyPrice.high.isnot(None),
                DailyPrice.low.isnot(None),
                DailyPrice.close.isnot(None),
            )
            .order_by(DailyPrice.date.asc())
            .all()
        )

        bars: list[EvalBar] = []
        for row in rows:
            if row.high is None or row.low is None or row.close is None:
                continue
            bars.append(
                EvalBar(
                    date=row.date,
                    high=float(row.high),
                    low=float(row.low),
                    close=float(row.close),
                    volume=float(row.volume) if row.volume is not None else None,
                    rsi=float(row.rsi) if row.rsi is not None else None,
                )
            )
        if bars:
            bars_by_symbol[symbol] = bars
            if not is_active:
                inactive_with_bars += 1
        elif not is_active:
            inactive_without_bars += 1

    return LoadedBars(
        bars_by_symbol=bars_by_symbol,
        active_symbols=active_symbols,
        inactive_with_bars=inactive_with_bars,
        inactive_without_bars=inactive_without_bars,
    )


def load_bars_from_db(
    db: Session,
    *,
    index_code: str | None = None,
    symbols: Sequence[str] | None = None,
    active_only: bool = True,
) -> dict[str, list[EvalBar]]:
    """Load OHLCV + RSI(14) series per ticker from PostgreSQL in read-only mode."""
    return load_bars_with_metadata(
        db,
        index_code=index_code,
        symbols=symbols,
        active_only=active_only,
    ).bars_by_symbol
