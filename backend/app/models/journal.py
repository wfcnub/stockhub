"""Manual trade journal (#191). Read-only bookkeeping: no broker link, no order execution.

`symbol` is stored on the row so a trade survives a ticker or index hard delete
(`ticker_id` is then set to NULL). A deleted signal event unlinks the trade the same way.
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
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base

JOURNAL_SIDES = ("long", "short")
JOURNAL_SYMBOL_MAX_LENGTH = 20
JOURNAL_TEXT_MAX_LENGTH = 2000


class JournalTrade(Base):
    __tablename__ = "journal_trades"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    symbol: Mapped[str] = mapped_column(String(JOURNAL_SYMBOL_MAX_LENGTH), nullable=False)
    ticker_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("tickers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    side: Mapped[str] = mapped_column(String(8), nullable=False)
    entry_date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    entry_price: Mapped[float] = mapped_column(Float, nullable=False)
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    entry_fees: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0, server_default=text("0")
    )
    exit_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    exit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    exit_fees: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0, server_default=text("0")
    )
    stop_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    target_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    signal_event_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("signal_events.id", ondelete="SET NULL"), nullable=True, index=True
    )
    thesis: Mapped[str | None] = mapped_column(String(JOURNAL_TEXT_MAX_LENGTH), nullable=True)
    exit_note: Mapped[str | None] = mapped_column(String(JOURNAL_TEXT_MAX_LENGTH), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        CheckConstraint("side IN ('long', 'short')", name="side_valid"),
        CheckConstraint("entry_price > 0 AND quantity > 0", name="entry_positive"),
        CheckConstraint("entry_fees >= 0 AND exit_fees >= 0", name="fees_non_negative"),
        CheckConstraint("(exit_date IS NULL) = (exit_price IS NULL)", name="exit_complete"),
        CheckConstraint("exit_price IS NULL OR exit_price > 0", name="exit_price_positive"),
        CheckConstraint("exit_date IS NULL OR exit_date >= entry_date", name="exit_after_entry"),
        CheckConstraint(
            "(stop_price IS NULL OR stop_price > 0) AND (target_price IS NULL OR target_price > 0)",
            name="levels_positive",
        ),
    )

    def __repr__(self) -> str:
        return f"<JournalTrade(symbol={self.symbol}, side={self.side}, entry={self.entry_date})>"
