"""Macro and cross-asset series (#143): read-only. The data comes from ``python -m app.macro``."""

from __future__ import annotations

from datetime import date
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.macro.series import SERIES, SERIES_BY_CODE
from app.models.macro import MacroObservation, MacroSeries
from app.schemas.common import NoNulStr, errors
from app.schemas.macro import MacroSeriesListResponse, MacroSeriesObservationsResponse

router = APIRouter(prefix="/macro", tags=["macro"])

_ORDER = {s.code: i for i, s in enumerate(SERIES)}


def _summary(row: MacroSeries, stats: tuple[Any, Any, int]) -> dict[str, Any]:
    latest_date, latest_value, n = stats
    return {
        "code": row.code,
        "name": row.name,
        "source": row.source,
        "source_symbol": row.source_symbol,
        "unit": row.unit,
        "frequency": row.frequency,
        "is_active": row.is_active,
        "latest_date": latest_date.isoformat() if latest_date else None,
        "latest_value": float(latest_value) if latest_value is not None else None,
        "observation_count": int(n),
        "last_synced_at": row.last_synced_at.isoformat() if row.last_synced_at else None,
        "last_error": row.last_error,
    }


def _stats(db: Session, series_ids: list[int]) -> dict[int, tuple[Any, Any, int]]:
    if not series_ids:
        return {}
    counts = dict(
        db.execute(
            select(MacroObservation.series_id, func.count())
            .where(MacroObservation.series_id.in_(series_ids))
            .group_by(MacroObservation.series_id)
        ).all()
    )
    newest = (
        select(MacroObservation.series_id, func.max(MacroObservation.date).label("d"))
        .where(MacroObservation.series_id.in_(series_ids))
        .group_by(MacroObservation.series_id)
        .subquery()
    )
    latest = {
        sid: (d, v)
        for sid, d, v in db.execute(
            select(MacroObservation.series_id, MacroObservation.date, MacroObservation.value).join(
                newest,
                (newest.c.series_id == MacroObservation.series_id)
                & (newest.c.d == MacroObservation.date),
            )
        ).all()
    }
    result: dict[int, tuple[Any, Any, int]] = {}
    for sid in series_ids:
        newest_date, newest_value = latest.get(sid, (None, None))
        result[sid] = (newest_date, newest_value, counts.get(sid, 0))
    return result


def series_summaries(db: Session) -> list[dict[str, Any]]:
    """All stored series in registry order (series removed from the registry come last)."""
    rows = sorted(
        db.scalars(select(MacroSeries)).all(),
        key=lambda r: (_ORDER.get(r.code, len(_ORDER)), r.code),
    )
    stats = _stats(db, [r.id for r in rows])
    return [_summary(r, stats[r.id]) for r in rows]


@router.get("/series", response_model=MacroSeriesListResponse)
def list_macro_series(db: Session = Depends(get_db)):
    """Tracked macro series with their newest observation. Empty until the first macro sync."""
    data = series_summaries(db)
    return {"total": len(data), "data": data}


@router.get("/series/{code}", response_model=MacroSeriesObservationsResponse, responses=errors(404))
def get_macro_series(
    code: NoNulStr,
    start_date: Optional[date] = Query(None, description="First date (YYYY-MM-DD), inclusive"),
    end_date: Optional[date] = Query(None, description="Last date (YYYY-MM-DD), inclusive"),
    db: Session = Depends(get_db),
):
    """Observations of one series, oldest first. Codes are case-insensitive."""
    key = code.strip().upper()
    row = db.scalar(select(MacroSeries).where(MacroSeries.code == key))
    if row is None:
        hint = " (not synced yet)" if key in SERIES_BY_CODE else ""
        raise HTTPException(status_code=404, detail=f"Macro series {code} not found{hint}")
    query = select(MacroObservation).where(MacroObservation.series_id == row.id)
    if start_date:
        query = query.where(MacroObservation.date >= start_date)
    if end_date:
        query = query.where(MacroObservation.date <= end_date)
    obs = db.scalars(query.order_by(MacroObservation.date)).all()
    return {
        "series": _summary(row, _stats(db, [row.id])[row.id]),
        "data": [{"date": o.date.isoformat(), "value": float(o.value)} for o in obs],
        "count": len(obs),
    }
