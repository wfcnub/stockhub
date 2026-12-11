"""Response shapes of the calendar events API (#282)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

EventKind = Literal["earnings", "fomc", "boj", "bi_rdg"]


class CalendarEventItem(BaseModel):
    kind: EventKind
    symbol: Optional[str] = Field(None, description="Ticker symbol; null for central-bank events")
    event_date: str = Field(
        description="YYYY-MM-DD: earnings date, or the decision day of a meeting"
    )
    starts_on: Optional[str] = Field(None, description="First day of a multi-day meeting")
    status: Literal["scheduled", "reported"]
    source: str = Field(description="yahoo, fed, boj or bi")
    source_url: Optional[str] = None
    first_seen_at: str = Field(description="When this date was first stored (ISO 8601, UTC)")
    superseded_at: Optional[str] = Field(
        None, description="When the source moved this date; only with as_of in the past"
    )


class CalendarEventsResponse(BaseModel):
    total: int
    data: list[CalendarEventItem]
