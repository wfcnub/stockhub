"""Calendar events (#282): read-only. The data comes from ``python -m app.calendar_events``."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.calendar_events.service import list_events
from app.db.database import get_db
from app.models.calendar_event import EVENT_KINDS
from app.schemas.calendar import CalendarEventsResponse
from app.schemas.common import NoNulStr, errors
from app.services.ticker_lookup import find_ticker

DATE_PATTERN = r"^\d{4}-\d{2}-\d{2}$"

router = APIRouter(prefix="/calendar", tags=["calendar"])


@router.get("/events", response_model=CalendarEventsResponse, responses=errors(400, 404))
def get_calendar_events(
    symbol: Optional[NoNulStr] = Query(
        None, max_length=40, description="Add this ticker's earnings dates"
    ),
    from_: Optional[str] = Query(
        None,
        alias="from",
        pattern=DATE_PATTERN,
        description="First event date, YYYY-MM-DD (inclusive)",
    ),
    to: Optional[str] = Query(
        None, pattern=DATE_PATTERN, description="Last event date, YYYY-MM-DD (inclusive)"
    ),
    kinds: Optional[NoNulStr] = Query(
        None, max_length=80, description="Comma-separated kinds; default all"
    ),
    as_of: Optional[str] = Query(
        None,
        max_length=40,
        pattern=r"^\d{4}-\d{2}-\d{2}([T ][0-9:.]+(Z|[+-]\d{2}:?\d{2})?)?$",
        description="Replay the calendar as known at this instant (ISO 8601)",
    ),
    limit: int = Query(500, ge=1, le=2000),
    db: Session = Depends(get_db),
) -> Any:
    """Earnings dates of a ticker and FOMC, BoJ and BI meeting dates. Read-only."""
    wanted = [k.strip() for k in kinds.split(",") if k.strip()] if kinds else list(EVENT_KINDS)
    unknown = sorted(set(wanted) - set(EVENT_KINDS))
    if unknown:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown kind(s): {', '.join(unknown)}. Allowed: {', '.join(EVENT_KINDS)}",
        )
    try:
        start = date.fromisoformat(from_) if from_ else None
        end = date.fromisoformat(to) if to else None
        as_of_dt = datetime.fromisoformat(as_of.replace("Z", "+00:00")) if as_of else None
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date or timestamp") from None
    if start and end and start > end:
        raise HTTPException(status_code=400, detail="from must be on or before to")
    ticker_id = None
    if symbol:
        ticker = find_ticker(db, symbol)
        if not ticker:
            raise HTTPException(status_code=404, detail="Ticker not found")
        ticker_id = ticker.id
    if as_of_dt is not None and as_of_dt.tzinfo is None:
        as_of_dt = as_of_dt.replace(tzinfo=timezone.utc)
    total, rows = list_events(
        db, ticker_id=ticker_id, start=start, end=end, kinds=wanted, as_of=as_of_dt, limit=limit
    )
    return {
        "total": total,
        "data": [
            {
                "kind": ev.kind,
                "symbol": sym,
                "event_date": ev.event_date.isoformat(),
                "starts_on": ev.starts_on.isoformat() if ev.starts_on else None,
                "status": ev.status,
                "source": ev.source,
                "source_url": ev.source_url,
                "first_seen_at": ev.first_seen_at.isoformat(),
                "superseded_at": ev.superseded_at.isoformat() if ev.superseded_at else None,
            }
            for ev, sym in rows
        ],
    }
