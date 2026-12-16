from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.routers.market_filters import MarketFilter, asset_class_query, exchange_query
from app.schemas.common import NoNulStr, errors
from app.schemas.signals import DivergenceScreenerResponse, TickerDivergencesResponse
from app.services.divergence_detector import (
    DEFAULT_CONFIRMED_RIGHT_MAX,
    DivergenceConfig,
    DivergenceDetectorService,
)
from app.services.ticker_lookup import find_ticker
from app.signals.edge import annotate_screener_rows

router = APIRouter(tags=["divergences"])


def _build_divergence_config(
    pivot_left_window: int,
    confirmed_right_min: int,
    confirmed_right_max: int,
    aggressive_right_min: int,
    aggressive_right_max: int,
) -> DivergenceConfig:
    if confirmed_right_min > confirmed_right_max:
        raise HTTPException(
            status_code=400,
            detail="confirmed_right_min cannot be greater than confirmed_right_max",
        )
    if aggressive_right_min > aggressive_right_max:
        raise HTTPException(
            status_code=400,
            detail="aggressive_right_min cannot be greater than aggressive_right_max",
        )
    if confirmed_right_min <= aggressive_right_max:
        raise HTTPException(
            status_code=400,
            detail="confirmed_right_min must be greater than aggressive_right_max (no overlap)",
        )
    if confirmed_right_max >= pivot_left_window:
        raise HTTPException(
            status_code=400,
            detail="confirmed_right_max must be less than pivot_left_window",
        )

    return DivergenceConfig(
        pivot_left_window=pivot_left_window,
        confirmed_right_min=confirmed_right_min,
        confirmed_right_max=confirmed_right_max,
        aggressive_right_min=aggressive_right_min,
        aggressive_right_max=aggressive_right_max,
    )


@router.get(
    "/charts/{ticker_symbol}/divergences",
    response_model=TickerDivergencesResponse,
    responses=errors(400, 404),
)
def get_ticker_divergences(
    ticker_symbol: NoNulStr,
    pivot_left_window: int = Query(
        5,
        ge=1,
        le=20,
        description="Number of bars to the left of a pivot that must be higher",
    ),
    confirmed_right_min: int = Query(
        2,
        ge=0,
        le=10,
        description="Minimum right bars for a pivot to be confirmed",
    ),
    confirmed_right_max: int = Query(
        DEFAULT_CONFIRMED_RIGHT_MAX,
        ge=0,
        le=10,
        description="Maximum right bars for a confirmed pivot",
    ),
    aggressive_right_min: int = Query(
        0,
        ge=0,
        le=10,
        description="Minimum right bars for an aggressive pivot",
    ),
    aggressive_right_max: int = Query(
        1,
        ge=0,
        le=10,
        description="Maximum right bars for an aggressive pivot",
    ),
    include_invalidated: bool = Query(
        False,
        description="Include invalidated aggressive/emerging events",
    ),
    db: Session = Depends(get_db),
):
    ticker = find_ticker(db, ticker_symbol, active_only=True)

    if not ticker:
        raise HTTPException(status_code=404, detail="Ticker not found")

    config = _build_divergence_config(
        pivot_left_window,
        confirmed_right_min,
        confirmed_right_max,
        aggressive_right_min,
        aggressive_right_max,
    )

    detector = DivergenceDetectorService(db, config=config)
    raw_events = detector.detect_for_ticker(ticker.id)
    points = detector._fetch_joined_price_rsi(ticker_id=ticker.id, limit_bars=None)

    events = []
    for event in raw_events:
        is_invalidated = detector._is_event_invalidated(points, event)
        if is_invalidated and not include_invalidated:
            continue
        events.append({**event, "is_invalidated": is_invalidated})

    return {
        "symbol": ticker.symbol,
        "include_invalidated": include_invalidated,
        "events": events,
    }


@router.get(
    "/screener/divergences",
    response_model=DivergenceScreenerResponse,
    responses=errors(400),
)
def get_divergence_screener(
    days: int = Query(
        7,
        ge=1,
        le=30,
        description="Return divergence signals within the last N days",
    ),
    include_invalidated: bool = Query(
        False,
        description="Include invalidated aggressive events for audit mode",
    ),
    limit: int = Query(
        500,
        ge=1,
        le=5000,
        description="Maximum number of rows returned",
    ),
    pivot_left_window: int = Query(
        5,
        ge=1,
        le=20,
        description="Number of bars to the left of a pivot that must be higher",
    ),
    confirmed_right_min: int = Query(
        2,
        ge=0,
        le=10,
        description="Minimum right bars for a pivot to be confirmed",
    ),
    confirmed_right_max: int = Query(
        DEFAULT_CONFIRMED_RIGHT_MAX,
        ge=0,
        le=10,
        description="Maximum right bars for a confirmed pivot",
    ),
    aggressive_right_min: int = Query(
        0,
        ge=0,
        le=10,
        description="Minimum right bars for an aggressive pivot",
    ),
    aggressive_right_max: int = Query(
        1,
        ge=0,
        le=10,
        description="Maximum right bars for an aggressive pivot",
    ),
    min_traded_value: Optional[float] = Query(
        None,
        ge=0,
        le=1e18,
        description="Minimum 20-day median daily traded value (close * volume)",
    ),
    exchange: Optional[str] = exchange_query(),
    asset_class: Optional[str] = asset_class_query(),
    db: Session = Depends(get_db),
):
    market = MarketFilter(exchange, asset_class)
    config = _build_divergence_config(
        pivot_left_window,
        confirmed_right_min,
        confirmed_right_max,
        aggressive_right_min,
        aggressive_right_max,
    )

    detector = DivergenceDetectorService(db, config=config)
    results = detector.detect_recent_market_divergences(
        days=days,
        include_invalidated=include_invalidated,
        min_traded_value=min_traded_value,
        ticker_filters=market.clauses(),
    )

    if limit:
        results = results[:limit]

    # #186 edge gate: label each row from its strategy's 20-bar baseline-excess CI.
    annotate_screener_rows(
        db,
        "divergence",
        results,
        lambda row: str(row["strategy_type"]) if row.get("strategy_type") else None,
        direction_of=lambda _row: "bullish",
    )

    return {
        "lookback_days": days,
        "include_invalidated": include_invalidated,
        "min_traded_value": min_traded_value,
        "count": len(results),
        "results": results,
    }
