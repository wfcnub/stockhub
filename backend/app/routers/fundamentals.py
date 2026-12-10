"""Fundamentals screener (#194): latest Yahoo key metrics per ticker with range filters, sort,
liquidity and active-signal filters, plus a per-field coverage report.

Data comes from the existing company-info sync (`key_metrics`). Units: dividend_yield and roe in
percent, pe_ratio and pbv as ratios, market_cap in the quote currency. Ticker counts are small
(about 1,000 per index), so filtering and sorting run in Python on one snapshot.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.detectors import get_detector
from app.detectors.base import DEFAULT_HORIZON
from app.models import DailyPrice, Index, KeyMetric, SignalEvent, SignalOutcome, Ticker, in_index
from app.routers.market_filters import MarketFilter, asset_class_query, exchange_query
from app.schemas.common import NO_NUL_PATTERN, errors
from app.schemas.fundamentals import FundamentalsCoverageResponse, FundamentalsScreenerResponse
from app.services.liquidity import fetch_ticker_median_traded_values

router = APIRouter(prefix="/screener/fundamentals", tags=["fundamentals"])

FIELDS = ("pe_ratio", "pbv", "dividend_yield", "roe", "eps", "market_cap")
STALE_AFTER_DAYS = 14
SortField = Literal[
    "symbol",
    "pe_ratio",
    "pbv",
    "dividend_yield",
    "roe",
    "eps",
    "market_cap",
    "avg_traded_value_20d",
    "as_of",
]
_BOUND = 1e15


def _bound(description: str) -> Any:
    return Query(None, ge=-_BOUND, le=_BOUND, allow_inf_nan=False, description=description)


def _resolve_index(db: Session, index_code: str | None) -> Index | None:
    if index_code is None or not index_code.strip():
        return None
    index = db.execute(
        select(Index).where(Index.code == index_code.strip().upper())
    ).scalar_one_or_none()
    if index is None:
        raise HTTPException(status_code=404, detail=f"Index '{index_code}' not found")
    return index


def _tickers(
    db: Session, index: Index | None, market: MarketFilter | None = None
) -> list[tuple[Ticker, str]]:
    stmt = (
        select(Ticker, Index.code)
        .join(Index, Index.id == Ticker.index_id)
        .where(Ticker.is_active.is_(True), Index.is_active.is_(True))
    )
    if market is not None:
        stmt = stmt.where(*market.clauses())
    if index is not None:
        stmt = stmt.where(in_index(index.id))
    return [(t, str(code)) for t, code in db.execute(stmt.order_by(Ticker.symbol)).all()]


def _latest_metrics(db: Session, ticker_ids: Sequence[int]) -> dict[int, KeyMetric]:
    rows = db.execute(
        select(KeyMetric)
        .where(KeyMetric.ticker_id.in_(ticker_ids))
        .order_by(KeyMetric.ticker_id, KeyMetric.observation_date.desc())
        .ext(distinct_on(KeyMetric.ticker_id))
    ).scalars()
    return {int(m.ticker_id): m for m in rows}


def _latest_closes(db: Session, ticker_ids: Sequence[int]) -> dict[int, tuple[dt.date, float]]:
    rows = db.execute(
        select(DailyPrice.ticker_id, DailyPrice.date, DailyPrice.close)
        .where(DailyPrice.ticker_id.in_(ticker_ids), DailyPrice.close.is_not(None))
        .order_by(DailyPrice.ticker_id, DailyPrice.date.desc())
        .ext(distinct_on(DailyPrice.ticker_id))
    ).all()
    return {int(tid): (day, float(close)) for tid, day, close in rows}


def _active_signal_counts(
    db: Session, ticker_ids: Sequence[int], detector_id: str | None
) -> dict[int, int]:
    stmt = (
        select(SignalEvent.ticker_id, func.count())
        .join(SignalOutcome, SignalOutcome.event_id == SignalEvent.id)
        .where(
            SignalEvent.ticker_id.in_(ticker_ids),
            SignalOutcome.horizon_bars == DEFAULT_HORIZON,
            SignalOutcome.status == "pending",
        )
        .group_by(SignalEvent.ticker_id)
    )
    if detector_id is not None:
        stmt = stmt.where(SignalEvent.detector_id == detector_id)
    return {int(tid): int(n) for tid, n in db.execute(stmt).all()}


def _is_stale(as_of: dt.date | None, newest: dt.date | None) -> bool:
    if as_of is None or newest is None:
        return True
    return (newest - as_of).days > STALE_AFTER_DAYS


def _in_range(value: float | None, low: float | None, high: float | None) -> bool:
    if low is None and high is None:
        return True
    if value is None:
        return False
    return (low is None or value >= low) and (high is None or value <= high)


@router.get(
    "",
    response_model=FundamentalsScreenerResponse,
    responses=errors(400, 404),
)
def fundamentals_screener(
    index_code: str | None = Query(
        None, max_length=32, pattern=NO_NUL_PATTERN, description="Index code, e.g. JCI"
    ),
    sector: str | None = Query(
        None, max_length=100, pattern=NO_NUL_PATTERN, description="Sector, case-insensitive"
    ),
    min_pe: float | None = _bound("Minimum P/E"),
    max_pe: float | None = _bound("Maximum P/E"),
    min_pbv: float | None = _bound("Minimum P/BV"),
    max_pbv: float | None = _bound("Maximum P/BV"),
    min_dividend_yield: float | None = _bound("Minimum dividend yield, percent"),
    max_dividend_yield: float | None = _bound("Maximum dividend yield, percent"),
    min_roe: float | None = _bound("Minimum ROE, percent"),
    max_roe: float | None = _bound("Maximum ROE, percent"),
    min_market_cap: float | None = _bound("Minimum market cap, quote currency"),
    max_market_cap: float | None = _bound("Maximum market cap, quote currency"),
    min_traded_value: float | None = Query(
        None,
        ge=0,
        le=_BOUND,
        allow_inf_nan=False,
        description="Minimum 20-day median close * volume",
    ),
    has_active_signal: bool | None = Query(
        None, description="true: only tickers with a pending signal; false: only without"
    ),
    signal_detector: str | None = Query(
        None,
        max_length=64,
        pattern=NO_NUL_PATTERN,
        description="Count only this detector's signals for has_active_signal and active_signals",
    ),
    exchange: str | None = exchange_query(),
    asset_class: str | None = asset_class_query(),
    exclude_stale: bool = Query(False, description="Drop rows whose metrics are stale"),
    sort: SortField = Query("market_cap", description="Sort field; nulls always last"),
    order: Literal["asc", "desc"] = Query("desc"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0, le=100_000),
    db: Session = Depends(get_db),
):
    """Active tickers with their latest fundamentals. A range filter drops rows where that
    field is missing; leave it unset to keep them."""
    for low, high, name in (
        (min_pe, max_pe, "pe"),
        (min_pbv, max_pbv, "pbv"),
        (min_dividend_yield, max_dividend_yield, "dividend_yield"),
        (min_roe, max_roe, "roe"),
        (min_market_cap, max_market_cap, "market_cap"),
    ):
        if low is not None and high is not None and low > high:
            raise HTTPException(status_code=400, detail=f"min_{name} is greater than max_{name}")
    detector_id = None
    if signal_detector is not None and signal_detector.strip():
        detector_id = signal_detector.strip()
        try:
            get_detector(detector_id)
        except KeyError as exc:
            raise HTTPException(
                status_code=404, detail=f"Unknown detector: {signal_detector}"
            ) from exc

    market = MarketFilter(exchange, asset_class)
    index = _resolve_index(db, index_code)
    tickers = _tickers(db, index, market)
    if sector and sector.strip():
        wanted = sector.strip().lower()
        tickers = [(t, c) for t, c in tickers if (t.sector or "").lower() == wanted]
    ids = [int(t.id) for t, _ in tickers]
    metrics = _latest_metrics(db, ids) if ids else {}
    newest = max((m.observation_date for m in metrics.values()), default=None)
    closes = _latest_closes(db, ids) if ids else {}
    signals = _active_signal_counts(db, ids, detector_id) if ids else {}
    liquidity = fetch_ticker_median_traded_values(db, ids) if ids else {}

    rows: list[dict[str, Any]] = []
    for ticker, code in tickers:
        tid = int(ticker.id)
        m = metrics.get(tid)
        values = {f: (getattr(m, f) if m is not None else None) for f in FIELDS}
        as_of = m.observation_date if m is not None else None
        last = closes.get(tid)
        row: dict[str, Any] = {
            "symbol": ticker.symbol,
            "name": ticker.name,
            "sector": ticker.sector,
            "index_code": code,
            "exchange": ticker.exchange,
            "currency": ticker.currency,
            "asset_class": ticker.asset_class,
            "as_of": as_of,
            "stale": _is_stale(as_of, newest),
            **values,
            "missing": [f for f in FIELDS if values[f] is None],
            "last_date": last[0] if last else None,
            "last_close": last[1] if last else None,
            "avg_traded_value_20d": liquidity.get(tid),
            "active_signals": signals.get(tid, 0),
        }
        if not (
            _in_range(row["pe_ratio"], min_pe, max_pe)
            and _in_range(row["pbv"], min_pbv, max_pbv)
            and _in_range(row["dividend_yield"], min_dividend_yield, max_dividend_yield)
            and _in_range(row["roe"], min_roe, max_roe)
            and _in_range(row["market_cap"], min_market_cap, max_market_cap)
            and _in_range(row["avg_traded_value_20d"], min_traded_value, None)
        ):
            continue
        if has_active_signal is not None and (row["active_signals"] > 0) != has_active_signal:
            continue
        if exclude_stale and row["stale"]:
            continue
        rows.append(row)

    key = sort
    present = [r for r in rows if r[key] is not None]
    absent = [r for r in rows if r[key] is None]
    present.sort(key=lambda r: r[key], reverse=order == "desc")
    absent.sort(key=lambda r: r["symbol"])
    ordered = present + absent
    return {
        "total": len(ordered),
        "newest_as_of": newest,
        "stale_after_days": STALE_AFTER_DAYS,
        "results": ordered[offset : offset + limit],
    }


@router.get("/coverage", response_model=FundamentalsCoverageResponse, responses=errors(400, 404))
def fundamentals_coverage(
    index_code: str | None = Query(
        None, max_length=32, pattern=NO_NUL_PATTERN, description="Index code, e.g. JCI"
    ),
    exchange: str | None = exchange_query(),
    asset_class: str | None = asset_class_query(),
    db: Session = Depends(get_db),
):
    """How many active tickers have each fundamental field in their latest metrics row."""
    market = MarketFilter(exchange, asset_class)
    index = _resolve_index(db, index_code)
    tickers = _tickers(db, index, market)
    ids = [int(t.id) for t, _ in tickers]
    metrics = _latest_metrics(db, ids) if ids else {}
    dates = [m.observation_date for m in metrics.values()]
    newest = max(dates, default=None)
    total = len(ids)
    fields = []
    for field in FIELDS:
        available = sum(1 for m in metrics.values() if getattr(m, field) is not None)
        fields.append(
            {
                "field": field,
                "available": available,
                "coverage_pct": available / total * 100.0 if total else None,
            }
        )
    return {
        "index_code": index.code if index is not None else None,
        "active_tickers": total,
        "with_metrics": len(metrics),
        "stale": sum(1 for tid in ids if _is_stale(_as_of(metrics, tid), newest)),
        "newest_as_of": newest,
        "oldest_as_of": min(dates, default=None),
        "stale_after_days": STALE_AFTER_DAYS,
        "fields": fields,
    }


def _as_of(metrics: dict[int, KeyMetric], ticker_id: int) -> dt.date | None:
    m = metrics.get(ticker_id)
    return m.observation_date if m is not None else None
