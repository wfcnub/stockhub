"""Log of late signal dates corrected in place, with what is needed to put them back (#381)."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class SignalLateDateFix(Base):
    """One signal event changed by one ``fix-late-dates --write`` run."""

    __tablename__ = "signal_late_date_fixes"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    run_id: Mapped[int] = mapped_column(Integer)  # same number for every row of one write
    event_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("signal_events.id", ondelete="CASCADE")
    )
    symbol: Mapped[str] = mapped_column(String(32))
    market: Mapped[str] = mapped_column(String(32))
    detector_id: Mapped[str] = mapped_column(String(64))
    old_date: Mapped[dt.date] = mapped_column(Date)
    new_date: Mapped[dt.date] = mapped_column(Date)
    fixed_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    restored_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    # Prior values of the event's dependent fields and of its outcome rows.
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)

    __table_args__ = (
        Index("ix_signal_late_date_fixes_run", "run_id"),
        Index("ix_signal_late_date_fixes_event", "event_id"),
    )
