"""Macro and cross-asset series (#143): one row per series, one row per observation.

Series definitions live in code (``app.macro.series.SERIES``); the sync upserts them into
``macro_series`` so observations have a foreign key and the last run is recorded.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base

MACRO_SOURCES = ("yahoo", "fred")
MACRO_FREQUENCIES = ("daily", "monthly")


class MacroSeries(Base):
    __tablename__ = "macro_series"
    __table_args__ = (
        CheckConstraint("source IN ('yahoo', 'fred')", name="source_valid"),
        CheckConstraint("frequency IN ('daily', 'monthly')", name="frequency_valid"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    source: Mapped[str] = mapped_column(String(16))
    source_symbol: Mapped[str] = mapped_column(String(40))
    unit: Mapped[str] = mapped_column(String(24))
    frequency: Mapped[str] = mapped_column(
        String(16), default="daily", server_default=text("'daily'")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    last_synced_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class MacroObservation(Base):
    __tablename__ = "macro_observations"

    series_id: Mapped[int] = mapped_column(
        ForeignKey("macro_series.id", ondelete="CASCADE"), primary_key=True
    )
    date: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    value: Mapped[float] = mapped_column(Float)
    fetched_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
