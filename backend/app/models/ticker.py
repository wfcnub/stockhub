from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    ColumnElement,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
    event,
    func,
    select,
    text,
)
from sqlalchemy import Index as DbIndex
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Mapped, Mapper, mapped_column, relationship

from app.db.database import Base
from app.markets import canonical_id

if TYPE_CHECKING:
    from app.models.index import Index
    from app.models.indicator import TechnicalIndicator
    from app.models.key_metric import KeyMetric
    from app.models.price import DailyPrice, SyncStatus


class Ticker(Base):
    __tablename__ = "tickers"
    __table_args__ = (UniqueConstraint("exchange", "symbol", name="uq_tickers_exchange_symbol"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    symbol: Mapped[str] = mapped_column(String(20))
    name: Mapped[str | None] = mapped_column(String(255))
    # Home index: the index that first listed the ticker. Membership is ``index_tickers``.
    index_id: Mapped[int] = mapped_column(ForeignKey("indexes.id", ondelete="CASCADE"), index=True)
    exchange: Mapped[str] = mapped_column(String(16), default="IDX", server_default=text("'IDX'"))
    currency: Mapped[str] = mapped_column(String(3), default="IDR", server_default=text("'IDR'"))
    asset_class: Mapped[str] = mapped_column(
        String(16), default="equity", server_default=text("'equity'")
    )
    timezone: Mapped[str] = mapped_column(
        String(64), default="Asia/Jakarta", server_default=text("'Asia/Jakarta'")
    )
    # Data-source symbol when it is not ``symbol`` + the home index suffix (e.g. "BRK-B").
    provider_symbol: Mapped[str | None] = mapped_column(String(32))
    sector: Mapped[str | None] = mapped_column(String(100))
    industry: Mapped[str | None] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(default=True, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Last full-history signal scan (#374); NULL = the daily update must do one first.
    signals_backfilled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    index: Mapped[Index] = relationship(back_populates="tickers")
    memberships: Mapped[list[IndexTicker]] = relationship(
        back_populates="ticker", cascade="all, delete-orphan", passive_deletes=True
    )
    prices: Mapped[list[DailyPrice]] = relationship(
        back_populates="ticker", cascade="all, delete-orphan", passive_deletes=True
    )
    indicators: Mapped[list[TechnicalIndicator]] = relationship(
        back_populates="ticker", cascade="all, delete-orphan", passive_deletes=True
    )
    key_metrics: Mapped[list[KeyMetric]] = relationship(
        back_populates="ticker", cascade="all, delete-orphan", passive_deletes=True
    )
    sync_status: Mapped[SyncStatus | None] = relationship(
        back_populates="ticker", cascade="all, delete-orphan", passive_deletes=True
    )

    @property
    def canonical_id(self) -> str:
        """``EXCHANGE:SYMBOL`` (e.g. ``IDX:BBCA``)."""
        return canonical_id(self.exchange or "IDX", self.symbol)

    def __repr__(self) -> str:
        return f"<Ticker(symbol={self.symbol}, exchange={self.exchange})>"


class IndexTicker(Base):
    """Many-to-many index membership (#140): a ticker can belong to several indexes."""

    __tablename__ = "index_tickers"

    index_id: Mapped[int] = mapped_column(
        ForeignKey("indexes.id", ondelete="CASCADE"), primary_key=True
    )
    ticker_id: Mapped[int] = mapped_column(
        ForeignKey("tickers.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    is_active: Mapped[bool] = mapped_column(default=True, server_default=text("true"))
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    index: Mapped[Index] = relationship(back_populates="memberships")
    ticker: Mapped[Ticker] = relationship(back_populates="memberships")

    def __repr__(self) -> str:
        return f"<IndexTicker(index_id={self.index_id}, ticker_id={self.ticker_id})>"


class IndexMembershipPeriod(Base):
    """One stay of a ticker in an index (#355). A ticker that returns gets a second row.

    Written by the ``index_tickers_membership_history`` database trigger (migration 0019),
    never by the application.
    """

    __tablename__ = "index_membership_periods"
    __table_args__ = (
        DbIndex("ix_index_membership_periods_ticker", "ticker_id", "index_id"),
        DbIndex(
            "uq_index_membership_periods_open",
            "index_id",
            "ticker_id",
            unique=True,
            postgresql_where=text("removed_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    index_id: Mapped[int] = mapped_column(ForeignKey("indexes.id", ondelete="CASCADE"))
    ticker_id: Mapped[int] = mapped_column(ForeignKey("tickers.id", ondelete="CASCADE"))
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # True only for departures older than the history table, whose real date was never stored.
    removed_at_estimated: Mapped[bool] = mapped_column(default=False, server_default=text("false"))


@event.listens_for(Ticker, "after_insert")
def _add_home_membership(_mapper: Mapper[Ticker], connection: Connection, target: Ticker) -> None:
    """Every new ticker is a member of its home index (#140), whatever code created it."""
    connection.execute(
        pg_insert(IndexTicker)
        .values(index_id=target.index_id, ticker_id=target.id, is_active=bool(target.is_active))
        .on_conflict_do_nothing()
    )


def in_index(index: int | str, *, active_only: bool = True) -> ColumnElement[bool]:
    """``Ticker`` filter: member of an index given by id or code (via ``index_tickers``).

    With ``active_only`` the membership itself must be active, so a ticker that left one
    index but is still listed in another is not returned for the first one.
    """
    from app.models.index import Index

    members = select(IndexTicker.ticker_id)
    if isinstance(index, str):
        members = members.join(Index, Index.id == IndexTicker.index_id).where(
            Index.code == index.strip().upper()
        )
    else:
        members = members.where(IndexTicker.index_id == index)
    if active_only:
        members = members.where(IndexTicker.is_active.is_(True))
    return Ticker.id.in_(members)
