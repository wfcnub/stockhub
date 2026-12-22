"""Data-health endpoint (#193): read-only checks computed on request."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.health.checks import run_data_checks
from app.models import Index
from app.schemas.common import NO_NUL_PATTERN, errors
from app.schemas.health import DataHealthResponse

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/data", response_model=DataHealthResponse, responses=errors(404))
def data_health(
    index: str | None = Query(
        None,
        max_length=32,
        pattern=NO_NUL_PATTERN,
        description="Index code, e.g. JCI. Default: all active indexes",
    ),
    db: Session = Depends(get_db),
):
    """Post-sync data checks: stale bars, missing sessions, zero/null OHLC, history rewrites,
    missed syncs and results of the scheduled jobs. The overall status is the worst check status."""
    scoped = None
    if index is not None and index.strip():
        scoped = db.scalar(select(Index).where(Index.code == index.strip().upper()))
        if scoped is None:
            raise HTTPException(status_code=404, detail="Index not found")
    return run_data_checks(db, scoped)
