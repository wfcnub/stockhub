"""Strategy lab (#153): audit a combination of stored detector signals as a portfolio.

Read-only: ``POST /lab/audit`` is a POST only because the strategy is a JSON body; nothing is
stored. ``GET /lab/shadow`` is the live leaderboard with shadow paper portfolios (#154).
"""

from __future__ import annotations

from datetime import date
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.detectors import list_detectors
from app.lab.service import LabError, LabNotFoundError, run_audit
from app.lab.shadow import DEFAULT_MIN_TRADES, LIVE_LAG_DAYS, leaderboard_row, load_live_trades
from app.models import Index
from app.schemas.common import NoNulStr, errors
from app.schemas.lab import LabAuditRequest, LabAuditResponse, ShadowLeaderboardResponse

router = APIRouter(prefix="/lab", tags=["lab"])


@router.post("/audit", response_model=LabAuditResponse, responses=errors(400, 404))
def lab_audit(req: LabAuditRequest, db: Session = Depends(get_db)) -> Any:
    """Historical audit of stored signals matching any of the rules, as one portfolio."""
    try:
        return run_audit(db, req)
    except LabNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LabError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/shadow", response_model=ShadowLeaderboardResponse, responses=errors(400, 404))
def lab_shadow(
    horizon: Optional[int] = Query(
        None, ge=1, le=365, description="Grading horizon; default each detector's default"
    ),
    index_code: Optional[NoNulStr] = Query(None, max_length=20),
    window_days: int = Query(90, ge=7, le=730),
    min_trades: int = Query(DEFAULT_MIN_TRADES, ge=1, le=1000),
    max_positions: int = Query(10, ge=1, le=100),
    as_of: Optional[NoNulStr] = Query(
        None,
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="End of the rolling window, ISO date (YYYY-MM-DD); default today",
    ),
    db: Session = Depends(get_db),
) -> Any:
    """Live detector leaderboard with shadow paper portfolios (#154). Read-only."""
    code = index_code.strip().upper() if index_code else None
    if code and db.execute(select(Index.id).where(Index.code == code)).first() is None:
        raise HTTPException(status_code=404, detail=f"Index '{index_code}' not found")
    try:
        day = date.fromisoformat(as_of) if as_of else date.today()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid as_of date: {as_of}") from exc
    data = load_live_trades(db, horizon=horizon, index_code=code)
    rows = [
        leaderboard_row(
            det.id,
            det.version,
            data.trades[det.id],
            live_signals=data.live[det.id],
            pending=data.pending[det.id],
            resolved_before_entry=data.resolved_before_entry[det.id],
            as_of=day,
            window_days=window_days,
            min_trades=min_trades,
            max_positions=max_positions,
        )
        for det in list_detectors()
    ]
    rows.sort(
        key=lambda r: (
            r["window_expectancy_pct"] is None,
            -(r["window_expectancy_pct"] or 0.0),
            r["detector_id"],
        )
    )
    return {
        "as_of": day.isoformat(),
        "window_days": window_days,
        "min_trades": min_trades,
        "live_lag_days": LIVE_LAG_DAYS,
        "index_code": code,
        "detectors": rows,
    }
