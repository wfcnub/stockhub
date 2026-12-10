"""Stored closes that the data source later changed (#193, ``history_rewrites`` check)."""

from __future__ import annotations

import datetime as dt

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class PriceRevision(Base):
    """One changed close: written by the sync just before the upsert overwrites it.

    Pruned after ``DATA_HEALTH_RETENTION_DAYS`` by ``python -m app.health check``.
    """

    __tablename__ = "price_revisions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ticker_id: Mapped[int] = mapped_column(ForeignKey("tickers.id", ondelete="CASCADE"))
    date: Mapped[dt.date] = mapped_column(Date)
    old_close: Mapped[float]
    new_close: Mapped[float]
    detected_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    sync_id: Mapped[str | None] = mapped_column(String(100))

    __table_args__ = (
        Index("ix_price_revisions_detected_at", "detected_at"),
        Index("ix_price_revisions_ticker_id_date", "ticker_id", "date"),
    )

    def __repr__(self) -> str:
        return (
            f"<PriceRevision(ticker_id={self.ticker_id}, date={self.date}, "
            f"{self.old_close} -> {self.new_close})>"
        )
