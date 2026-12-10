"""Corporate actions per ticker (#192): cash dividends and stock splits from Yahoo.

One row per (ticker, ex-date, type). ``value`` is the cash dividend per share in the quote
currency, or the split ratio as new shares per old share (5.0 for a 1:5 split, 0.1 for a 10:1
reverse split). Yahoo has no rights issues; a rights issue shows up only when Yahoo books it
as a split, so rights are a known gap.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base

ACTION_TYPES = ("dividend", "split")


class CorporateAction(Base):
    __tablename__ = "corporate_actions"
    __table_args__ = (
        UniqueConstraint("ticker_id", "ex_date", "action_type"),
        CheckConstraint("action_type IN ('dividend', 'split')", name="action_type_valid"),
        CheckConstraint("value > 0", name="value_positive"),
        Index("ix_corporate_actions_ticker_id_ex_date", "ticker_id", "ex_date"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ticker_id: Mapped[int] = mapped_column(ForeignKey("tickers.id", ondelete="CASCADE"))
    ex_date: Mapped[dt.date] = mapped_column(Date)
    action_type: Mapped[str] = mapped_column(String(16))
    value: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(16), default="yahoo", server_default="yahoo")
    detected_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
