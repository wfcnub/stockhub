"""Market regime per index (#144): read-only. The data comes from ``python -m app.regime``."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.regime import MarketRegime
from app.regime.classifier import CURRENT_VERSION, REGIME_PARAMS
from app.regime.service import RegimeError, get_index, stored
from app.schemas.common import NoNulStr, errors
from app.schemas.regime import MarketRegimeResponse, RegimeDayOut

router = APIRouter(prefix="/market", tags=["market"])

# Versions Mirabel signed off as a bucket key (#144). Until then the regime is a badge only.
VALIDATED_VERSIONS: frozenset[str] = frozenset()

# Without ``start`` the history covers this many calendar days up to ``end`` or the latest
# stored day (#255); pass ``start`` for more (the full history is about 400 KB).
DEFAULT_WINDOW_DAYS = 365


def _r(x: Optional[float]) -> Optional[float]:
    return None if x is None else round(float(x), 4)


def _out(row: MarketRegime) -> RegimeDayOut:
    return RegimeDayOut(
        date=row.date.isoformat(),
        state=row.state,  # type: ignore[arg-type]
        raw_state=row.raw_state,  # type: ignore[arg-type]
        close=round(float(row.close), 4),
        sma200=_r(row.sma200),
        sma50_slope=_r(row.sma50_slope),
        vol_pct=_r(row.vol_pct),
        breadth=_r(row.breadth),
    )


@router.get(
    "/regime",
    response_model=MarketRegimeResponse,
    responses=errors(400, 404),
    summary="Daily market regime of an index",
)
def get_market_regime(
    index_code: NoNulStr = Query(
        "JCI",
        description="Index code: JCI, SP500 or NDX (404 until the index is onboarded)",
    ),
    version: Optional[NoNulStr] = Query(None, description="regime_version; default current"),
    start: Optional[date] = Query(
        None,
        description=(
            "First history date (inclusive). Default: 365 days before end, or before the latest"
            " stored day when end is not given"
        ),
    ),
    end: Optional[date] = Query(None, description="Last history date (inclusive)"),
    db: Session = Depends(get_db),
) -> MarketRegimeResponse:
    v = version or CURRENT_VERSION
    if v not in REGIME_PARAMS:
        raise HTTPException(status_code=400, detail=f"unknown regime version {v}")
    if start and end and start > end:
        raise HTTPException(status_code=400, detail="start must be on or before end")
    try:
        index = get_index(db, index_code)
    except RegimeError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if start is None:
        anchor = end or db.scalar(
            select(func.max(MarketRegime.date)).where(
                MarketRegime.index_id == index.id,
                MarketRegime.regime_version == v,
                MarketRegime.state.is_not(None),
            )
        )
        if anchor is not None:
            start = anchor - timedelta(days=DEFAULT_WINDOW_DAYS)
    rows = [r for r in stored(db, index.id, v, start, end) if r.state is not None]
    history = [_out(r) for r in rows]
    return MarketRegimeResponse(
        index_code=index.code,
        regime_version=v,
        validated=v in VALIDATED_VERSIONS,
        latest=history[-1] if history else None,
        history=history,
    )
