import json
from typing import Annotated, Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models import (
    CorporateAction,
    DailyPrice,
    Index,
    KeyMetric,
    TechnicalIndicator,
    Ticker,
    in_index,
)
from app.routers.market_filters import MarketFilter
from app.schemas.common import (
    DIGITS_ONLY,
    INT32_MAX,
    NO_NUL_PATTERN,
    NoNulStr,
    QueryInt,
    errors,
)
from app.schemas.market import (
    ChartResponse,
    CorporateActionsResponse,
    TickerDetail,
    TickerListResponse,
)
from app.services.ticker_lookup import find_ticker


def _market_fields(t: Ticker) -> dict[str, Any]:
    return {
        "exchange": t.exchange,
        "currency": t.currency,
        "asset_class": t.asset_class,
        "timezone": t.timezone,
        "canonical_id": t.canonical_id,
    }


router = APIRouter(prefix="/tickers", tags=["tickers"])


@router.get("/", response_model=TickerListResponse, responses=errors(400))
def get_tickers(
    search: Optional[str] = Query(
        None, pattern=NO_NUL_PATTERN, description="Search by symbol or name"
    ),
    index: Optional[str] = Query(None, pattern=NO_NUL_PATTERN, description="Filter by index code"),
    sector: Optional[str] = Query(None, pattern=NO_NUL_PATTERN, description="Filter by sector"),
    exchange: Optional[str] = Query(
        None,
        pattern=NO_NUL_PATTERN,
        description="Filter by exchange code, comma-separated for several (e.g. IDX,NASDAQ)",
    ),
    asset_class: Optional[str] = Query(
        None,
        pattern=NO_NUL_PATTERN,
        description="Filter by asset class, comma-separated for several (e.g. equity,etf)",
    ),
    limit: QueryInt = Query(50, ge=1, le=500),
    offset: QueryInt = Query(0, ge=0, le=INT32_MAX),
    skip: Annotated[
        Optional[int], Query(ge=0, le=INT32_MAX, description="Alias for offset"), DIGITS_ONLY
    ] = None,
    sort_by: str = Query(
        "symbol", pattern=NO_NUL_PATTERN, description="Sort field: symbol or name"
    ),
    sort_order: str = Query("asc", pattern=NO_NUL_PATTERN, description="Sort order: asc or desc"),
    db: Session = Depends(get_db),
):
    """
    Get all tickers with optional filters.

    Supports pagination and filtering by index, sector, and search.
    """
    query = db.query(Ticker).filter(Ticker.is_active == True)

    # Apply filters
    if index:
        index_obj = db.query(Index).filter(Index.code == index.upper()).first()
        if index_obj:
            query = query.filter(in_index(index_obj.id))

    if sector:
        query = query.filter(Ticker.sector.ilike(f"%{sector}%"))

    for clause in MarketFilter(exchange, asset_class).clauses():
        query = query.filter(clause)

    if search:
        search_term = f"%{search.upper()}%"
        query = query.filter(
            or_(Ticker.symbol.ilike(search_term), Ticker.name.ilike(f"%{search}%"))
        )

    sort_field = sort_by.lower()
    sort_direction = sort_order.lower()

    if sort_field not in {"symbol", "name"}:
        raise HTTPException(status_code=400, detail="Invalid sort_by. Use 'symbol' or 'name'.")

    if sort_direction not in {"asc", "desc"}:
        raise HTTPException(status_code=400, detail="Invalid sort_order. Use 'asc' or 'desc'.")

    sort_column = Ticker.symbol if sort_field == "symbol" else Ticker.name
    primary_sort = sort_column.desc() if sort_direction == "desc" else sort_column.asc()

    if sort_field == "name":
        query = query.order_by(primary_sort, Ticker.symbol.asc())
    else:
        query = query.order_by(primary_sort)

    effective_offset = skip if skip is not None else offset

    # Get total count before pagination
    total = query.count()

    # Apply pagination
    tickers = query.offset(effective_offset).limit(limit).all()

    return {
        "total": total,
        "data": [
            {
                "symbol": t.symbol,
                "name": t.name,
                "sector": t.sector,
                "industry": t.industry,
                "index": t.index.code if t.index else None,
                **_market_fields(t),
            }
            for t in tickers
        ],
    }


@router.get("/{symbol}", response_model=TickerDetail, responses=errors(404))
def get_ticker(symbol: NoNulStr, db: Session = Depends(get_db)):
    """
    Get ticker details by symbol.

    Includes the most recent fundamental metrics.
    """
    ticker = find_ticker(db, symbol)
    if not ticker:
        raise HTTPException(status_code=404, detail="Ticker not found")

    # Get latest key metrics
    latest_metrics = (
        db.query(KeyMetric)
        .filter(KeyMetric.ticker_id == ticker.id)
        .order_by(KeyMetric.observation_date.desc())
        .first()
    )

    # Get index info
    index = db.query(Index).filter(Index.id == ticker.index_id).first()

    response: dict[str, Any] = {
        "symbol": ticker.symbol,
        "name": ticker.name,
        "sector": ticker.sector,
        "industry": ticker.industry,
        "index": index.code if index else None,
        **_market_fields(ticker),
    }

    # Add key metrics if available
    if latest_metrics:
        response["key_metrics"] = {
            "market_cap": latest_metrics.market_cap,
            "pe_ratio": latest_metrics.pe_ratio,
            "pbv": latest_metrics.pbv,
            "dividend_yield": latest_metrics.dividend_yield,
            "eps": latest_metrics.eps,
            "roe": latest_metrics.roe,
            "observation_date": latest_metrics.observation_date.isoformat(),
        }
    else:
        response["key_metrics"] = None

    return response


@router.get("/{symbol}/actions", response_model=CorporateActionsResponse, responses=errors(404))
def get_ticker_actions(symbol: NoNulStr, db: Session = Depends(get_db)):
    """Stored dividends and splits of a ticker, oldest first (#192)."""
    from app.actions.service import split_checks

    ticker = find_ticker(db, symbol)
    if not ticker:
        raise HTTPException(status_code=404, detail="Ticker not found")
    actions = db.scalars(
        select(CorporateAction)
        .where(CorporateAction.ticker_id == ticker.id)
        .order_by(CorporateAction.ex_date, CorporateAction.action_type)
    ).all()
    history = {c.ex_date: c.status for c in split_checks(db, [ticker])}
    return {
        "symbol": ticker.symbol,
        "currency": ticker.currency,
        "source": "yahoo",
        "actions": [
            {
                "ex_date": a.ex_date.isoformat(),
                "action_type": a.action_type,
                "value": a.value,
                "history": history.get(a.ex_date) if a.action_type == "split" else None,
            }
            for a in actions
        ],
    }


@router.get(
    "/{symbol}/chart",
    response_model=ChartResponse,
    responses=errors(400, 404),
    response_model_exclude_unset=True,
)
def get_ticker_chart(
    symbol: NoNulStr,
    range: str = Query(
        "ALL", pattern=NO_NUL_PATTERN, description="Preset range: 1M, 3M, 6M, 1Y, 5Y, ALL"
    ),
    ma_periods: str = Query(
        "10,15,20,50,100,200", pattern=NO_NUL_PATTERN, description="Comma-separated MA periods"
    ),
    macd_ma_type: str = Query(
        "sma", pattern=NO_NUL_PATTERN, description="MACD moving-average mode: sma or ema"
    ),
    db: Session = Depends(get_db),
):
    """
    Get chart data for ticker.

    Returns unified time-series data for Price + Technical Indicators.
    """
    from datetime import date, timedelta

    ticker = find_ticker(db, symbol)
    if not ticker:
        raise HTTPException(status_code=404, detail="Ticker not found")

    requested_macd_ma_type = (macd_ma_type or "sma").lower()
    if requested_macd_ma_type not in {"sma", "ema"}:
        raise HTTPException(status_code=400, detail="Invalid macd_ma_type. Use 'sma' or 'ema'.")

    # Map range to days
    range_map = {
        "1M": 30,
        "3M": 90,
        "6M": 180,
        "1Y": 365,
        "5Y": 1825,
        "ALL": 3650,  # 10 years
    }
    days = range_map.get(range.upper(), 3650)
    start_date = date.today() - timedelta(days=days)

    # Get price data
    prices = (
        db.query(DailyPrice)
        .filter(and_(DailyPrice.ticker_id == ticker.id, DailyPrice.date >= start_date))
        .order_by(DailyPrice.date.asc())
        .all()
    )

    if not prices:
        raise HTTPException(status_code=404, detail="No price data available for this ticker")

    # Parse MA periods
    # TODO: ma_periods is parsed but not applied (API_CONTRACT says it filters MAs); fix separately.
    ma_periods_list = [int(p.strip()) for p in ma_periods.split(",") if p.strip().isdigit()]  # noqa: F841

    # Get all indicators for the date range
    indicator_data = (
        db.query(TechnicalIndicator)
        .filter(
            and_(TechnicalIndicator.ticker_id == ticker.id, TechnicalIndicator.date >= start_date)
        )
        .order_by(TechnicalIndicator.date.asc())
        .all()
    )

    # Group indicators by date
    indicators_by_date: dict[date, dict[str, Any]] = {}

    def parse_macd_payload(indicator: TechnicalIndicator, default_ma_type: str):
        macd_data = {
            "value": float(indicator.value),
            "signal": None,
            "histogram": None,
            "ma_type": default_ma_type,
        }

        if indicator.extra_data:
            try:
                extra_data = json.loads(indicator.extra_data)
                if isinstance(extra_data, dict):
                    if extra_data.get("signal") is not None:
                        macd_data["signal"] = float(extra_data["signal"])
                    if extra_data.get("histogram") is not None:
                        macd_data["histogram"] = float(extra_data["histogram"])
                    if extra_data.get("ma_type") in {"sma", "ema"}:
                        macd_data["ma_type"] = str(extra_data["ma_type"])
            except TypeError, ValueError:
                pass

        return macd_data

    for ind in indicator_data:
        if ind.date not in indicators_by_date:
            indicators_by_date[ind.date] = {}

        date_indicators = indicators_by_date[ind.date]

        if ind.indicator_type == "sma":
            date_indicators[f"ma_{ind.window_period}"] = ind.value
        elif ind.indicator_type == "rsi":
            date_indicators["rsi_14"] = ind.value
        elif ind.indicator_type in {"macd", "macd_sma", "macd_ema"}:
            resolved_ma_type = "sma" if ind.indicator_type == "macd_sma" else "ema"
            macd_modes = date_indicators.setdefault("macd_modes", {})
            payload = parse_macd_payload(ind, resolved_ma_type)

            # Legacy `macd` rows map to EMA mode and should not override explicit `macd_ema` rows.
            if ind.indicator_type == "macd":
                macd_modes.setdefault("ema", payload)
            else:
                macd_modes[resolved_ma_type] = payload

    for _, values in indicators_by_date.items():
        macd_modes = values.get("macd_modes")
        if not isinstance(macd_modes, dict):
            continue

        selected_macd = (
            macd_modes.get(requested_macd_ma_type) or macd_modes.get("sma") or macd_modes.get("ema")
        )
        if selected_macd:
            values["macd"] = selected_macd

    # Build chart data
    chart_data: dict[str, Any] = {
        "symbol": ticker.symbol,
        "range": range,
        "macd_ma_type": requested_macd_ma_type,
        "data": [],
    }

    for p in prices:
        date_str = p.date.isoformat()
        data_point = {
            "date": date_str,
            "price": {
                "open": float(p.open) if p.open is not None else None,
                "high": float(p.high) if p.high is not None else None,
                "low": float(p.low) if p.low is not None else None,
                "close": float(p.close),
                "volume": int(p.volume) if p.volume is not None else None,
            },
            "indicators": indicators_by_date.get(p.date, {}),
        }
        chart_data["data"].append(data_point)

    return chart_data
