"""Calendar events (#282): earnings dates per ticker and central-bank meeting dates.

One row per (kind, ticker, event date). Rows are append-only so a past date stays as it was
published: when a source moves a not-yet-passed date, the old row gets ``superseded_at`` and a
new row is added (``first_seen_at`` = when we first saw that date). ``GET /calendar/events``
can replay the calendar as known at an instant (``as_of``), so a backtest has no look-ahead.
"""

from __future__ import annotations

import datetime as dt
from typing import Optional

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base

EVENT_KINDS = ("earnings", "fomc", "boj", "bi_rdg")
EVENT_STATUSES = ("scheduled", "reported")


class CalendarEvent(Base):
    __tablename__ = "calendar_events"
    __table_args__ = (
        CheckConstraint("kind IN ('earnings', 'fomc', 'boj', 'bi_rdg')", name="kind_valid"),
        CheckConstraint("status IN ('scheduled', 'reported')", name="status_valid"),
        CheckConstraint(
            "(kind = 'earnings') = (ticker_id IS NOT NULL)", name="ticker_only_for_earnings"
        ),
        Index(
            "uq_calendar_events_kind_ticker_id_event_date",
            "kind",
            "ticker_id",
            "event_date",
            unique=True,
            postgresql_where=text("ticker_id IS NOT NULL"),
        ),
        Index(
            "uq_calendar_events_kind_event_date",
            "kind",
            "event_date",
            unique=True,
            postgresql_where=text("ticker_id IS NULL"),
        ),
        Index("ix_calendar_events_event_date", "event_date"),
        Index("ix_calendar_events_ticker_id_event_date", "ticker_id", "event_date"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))
    ticker_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("tickers.id", ondelete="CASCADE"), nullable=True
    )
    event_date: Mapped[dt.date] = mapped_column(Date)
    starts_on: Mapped[Optional[dt.date]] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="scheduled", server_default="scheduled")
    source: Mapped[str] = mapped_column(String(16))
    source_url: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    first_seen_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_seen_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    superseded_at: Mapped[Optional[dt.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
