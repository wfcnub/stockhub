from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.indicator import TechnicalIndicator
from app.models.ticker import Ticker
from app.schemas.common import INT32_MAX, NO_NUL_PATTERN, NoNulStr, NotFoundBody
from app.schemas.market import (
    AvailableIndicatorTypesResponse,
    IndicatorsResponse,
    LatestIndicatorsResponse,
)

router = APIRouter(prefix="/indicators", tags=["indicators"])


# Static paths must be registered before "/{ticker_symbol}", which would otherwise capture them.
@router.get(
    "/available-types",
    response_model=AvailableIndicatorTypesResponse,
    response_model_exclude_unset=True,
)
def get_available_indicator_types():
    """List all available indicator types that can be computed"""
    return {
        "indicator_types": [
            {
                "type": "sma",
                "name": "Simple Moving Average",
                "default_periods": [5, 10, 15, 20, 50, 100, 200],
            },
            {
                "type": "ema",
                "name": "Exponential Moving Average",
                "default_periods": [5, 10, 15, 20, 50, 100, 200],
            },
            {
                "type": "macd",
                "name": "MACD (Moving Average Convergence Divergence)",
                "default_periods": [9],  # Signal line period
                "params": {"fast": 12, "slow": 26},
                "modes": ["sma", "ema"],
                "default_mode": "sma",
                "storage_types": ["macd_sma", "macd_ema"],
            },
            {"type": "rsi", "name": "Relative Strength Index", "default_periods": [14]},
            {
                "type": "vwap",
                "name": "Volume Weighted Average Price",
                "default_periods": None,  # Daily calculation
            },
        ]
    }


@router.get(
    "/{ticker_symbol}",
    response_model=IndicatorsResponse | NotFoundBody,
    response_model_exclude_unset=True,
)
def get_indicators(
    ticker_symbol: NoNulStr,
    indicator_type: Optional[str] = Query(
        None,
        pattern=NO_NUL_PATTERN,
        description="Filter by indicator type: sma, ema, macd, macd_sma, macd_ema, rsi, vwap",
    ),
    window_period: Optional[int] = Query(
        None,
        ge=1,
        le=INT32_MAX,
        description="Filter by window period (e.g., 14 for RSI, 20 for SMA)",
    ),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    """
    Get technical indicators for a ticker.

    - **ticker_symbol**: Stock symbol (e.g., 'BBCA')
    - **indicator_type**: Optional filter - sma, ema, macd, macd_sma, macd_ema, rsi, vwap
    - **window_period**: Optional filter for MA periods
    """
    ticker = db.query(Ticker).filter(Ticker.symbol == ticker_symbol.upper()).first()
    if not ticker:
        return {"error": "Ticker not found"}

    query = db.query(TechnicalIndicator).filter(TechnicalIndicator.ticker_id == ticker.id)

    if indicator_type:
        normalized_type = indicator_type.lower()
        if normalized_type == "macd":
            query = query.filter(
                TechnicalIndicator.indicator_type.in_(["macd", "macd_sma", "macd_ema"])
            )
        else:
            query = query.filter(TechnicalIndicator.indicator_type == normalized_type)

    if window_period:
        query = query.filter(TechnicalIndicator.window_period == window_period)

    indicators = query.order_by(TechnicalIndicator.date.desc()).limit(limit).all()

    return {
        "ticker": ticker_symbol.upper(),
        "indicators": [
            {
                "date": ind.date.isoformat(),
                "indicator_type": ind.indicator_type,
                "window_period": ind.window_period,
                "value": float(ind.value) if ind.value else None,
                "extra_data": ind.extra_data,
            }
            for ind in indicators
        ],
    }


@router.get(
    "/{ticker_symbol}/latest",
    response_model=LatestIndicatorsResponse | NotFoundBody,
    response_model_exclude_unset=True,
)
def get_latest_indicators(ticker_symbol: NoNulStr, db: Session = Depends(get_db)):
    """
    Get the most recent indicator values for a ticker.
    Returns the latest computed values for all indicator types.
    """
    ticker = db.query(Ticker).filter(Ticker.symbol == ticker_symbol.upper()).first()
    if not ticker:
        return {"error": "Ticker not found"}

    # Get latest date for this ticker's indicators
    latest_row = (
        db.query(TechnicalIndicator.date)
        .filter(TechnicalIndicator.ticker_id == ticker.id)
        .order_by(TechnicalIndicator.date.desc())
        .first()
    )

    if not latest_row:
        return {"ticker": ticker_symbol.upper(), "date": None, "indicators": []}

    latest_date = latest_row[0]

    # Get all indicators for that date
    indicators = (
        db.query(TechnicalIndicator)
        .filter(TechnicalIndicator.ticker_id == ticker.id, TechnicalIndicator.date == latest_date)
        .all()
    )

    return {
        "ticker": ticker_symbol.upper(),
        "date": latest_date.isoformat(),
        "indicators": [
            {
                "indicator_type": ind.indicator_type,
                "window_period": ind.window_period,
                "value": float(ind.value) if ind.value else None,
                "extra_data": ind.extra_data,
            }
            for ind in indicators
        ],
    }
