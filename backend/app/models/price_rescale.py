"""Dividend price rewrites: the exactly-once log and the open problems (#372)."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class PriceRescale(Base):
    """One dividend factor applied to one ticker, with what is needed to reverse it."""

    __tablename__ = "price_rescales"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ticker_id: Mapped[int] = mapped_column(ForeignKey("tickers.id", ondelete="CASCADE"))
    ex_date: Mapped[dt.date] = mapped_column(Date)
    dividend: Mapped[float]
    factor: Mapped[float]
    step_date: Mapped[dt.date] = mapped_column(Date)  # bars before this date were multiplied
    first_date: Mapped[dt.date | None] = mapped_column(Date)
    last_date: Mapped[dt.date | None] = mapped_column(Date)
    row_count: Mapped[int] = mapped_column(Integer)
    signal_count: Mapped[int] = mapped_column(Integer)
    outcome_count: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(16))  # sync | repair
    applied_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    undone_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    # Prior values of the bars, signals and outcomes this row changed; {} once cleared (#380).
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)

    __table_args__ = (
        CheckConstraint("source IN ('sync', 'repair')", name="source_valid"),
        Index(
            "uq_price_rescales_active",
            "ticker_id",
            "ex_date",
            unique=True,
            postgresql_where=text("undone_at IS NULL"),
        ),
    )


class PriceRescaleReport(Base):
    """A rewrite that was needed but not done; removed once the ticker is rewritten."""

    __tablename__ = "price_rescale_reports"

    ticker_id: Mapped[int] = mapped_column(
        ForeignKey("tickers.id", ondelete="CASCADE"), primary_key=True
    )
    ex_date: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    reason: Mapped[str] = mapped_column(String(16))
    detail: Mapped[str | None] = mapped_column(String(300))
    detected_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "reason IN ('disagree', 'no_dividend', 'split', 'over_limit')", name="reason_valid"
        ),
    )
