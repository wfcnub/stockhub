"""Daily market regime per index (#144), written by ``python -m app.regime compute``.

One row per (index, date, regime_version). ``raw_state`` is the day's rule result; ``state`` is
the confirmed state after hysteresis. Inputs are stored next to the state so a tag can be
audited without recomputing.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base

REGIME_STATES = ("crisis", "bear", "bull_volatile", "bull", "neutral")
_STATES_SQL = ", ".join(f"'{s}'" for s in REGIME_STATES)


class MarketRegime(Base):
    __tablename__ = "market_regimes"
    __table_args__ = (
        UniqueConstraint("index_id", "date", "regime_version"),
        CheckConstraint(
            f"raw_state IS NULL OR raw_state IN ({_STATES_SQL})", name="raw_state_valid"
        ),
        CheckConstraint(f"state IS NULL OR state IN ({_STATES_SQL})", name="state_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    index_id: Mapped[int] = mapped_column(ForeignKey("indexes.id", ondelete="CASCADE"))
    date: Mapped[dt.date] = mapped_column(Date)
    regime_version: Mapped[str] = mapped_column(String(16))
    raw_state: Mapped[str | None] = mapped_column(String(16))
    state: Mapped[str | None] = mapped_column(String(16))
    close: Mapped[float] = mapped_column(Float)
    sma200: Mapped[float | None] = mapped_column(Float)
    sma50_slope: Mapped[float | None] = mapped_column(Float)
    vol_pct: Mapped[float | None] = mapped_column(Float)
    breadth: Mapped[float | None] = mapped_column(Float)
    computed_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
