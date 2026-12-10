"""Named watchlists of tickers (#190). Single-user for now: no owner column."""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base

if TYPE_CHECKING:
    from app.models.ticker import Ticker

WATCHLIST_NAME_MAX_LENGTH = 80
WATCHLIST_NOTE_MAX_LENGTH = 500


class Watchlist(Base):
    __tablename__ = "watchlists"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(WATCHLIST_NAME_MAX_LENGTH), nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    items: Mapped[list[WatchlistItem]] = relationship(
        back_populates="watchlist",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="WatchlistItem.added_at",
    )

    __table_args__ = (
        UniqueConstraint("name", name="uq_watchlists_name"),
        CheckConstraint("length(btrim(name)) > 0", name="name_not_blank"),
    )

    def __repr__(self) -> str:
        return f"<Watchlist(name={self.name})>"


class WatchlistItem(Base):
    __tablename__ = "watchlist_items"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    watchlist_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("watchlists.id", ondelete="CASCADE"), nullable=False
    )
    ticker_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tickers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    note: Mapped[str | None] = mapped_column(String(WATCHLIST_NOTE_MAX_LENGTH), nullable=True)
    added_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    watchlist: Mapped[Watchlist] = relationship(back_populates="items")
    ticker: Mapped[Ticker] = relationship()

    __table_args__ = (
        UniqueConstraint("watchlist_id", "ticker_id", name="uq_watchlist_items_watchlist_ticker"),
    )
